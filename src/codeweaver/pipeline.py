"""The migration pipeline.

This is the one place that knows the order of the stages, so the CLI and the UI
cannot drift apart: both call the same functions and get the same records.

Three safety rules are enforced here rather than left to callers:

* output never lands inside the source project unless the user explicitly
  passes a path that does, and even then the source files themselves are never
  rewritten;
* an existing non-empty output directory is refused unless overwriting was
  asked for;
* generation is cancellable, and a cancelled run leaves whatever it had already
  written in place rather than deleting a half-finished tree.
"""

from __future__ import annotations

import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# Importing the adapters module is what populates the language registry; the
# pipeline is the lowest layer that needs a populated registry, so it owns the
# import rather than relying on a caller having done it.
import codeweaver.adapters  # noqa: F401
from codeweaver.diagnostics import DiagnosticBag, SourceSpan
from codeweaver.errors import CodeWeaverError, UnsupportedPairError
from codeweaver.evidence import MANIFEST, encode, manifest
from codeweaver.graph import DependencyGraph, build_dependency_graph, build_symbol_index
from codeweaver.graph.project_index import ProjectIndex
from codeweaver.ir import IR_SCHEMA_VERSION
from codeweaver.ir.base import IRUnsupported
from codeweaver.ir.declarations import IRModule
from codeweaver.ir.schema import validate_module
from codeweaver.language_registry import registry
from codeweaver.planner import MigrationPlan, build_plan
from codeweaver.planner.plan import group_unsupported
from codeweaver.project_intake.manifests import Manifest, detect_manifests
from codeweaver.project_intake.paths import normalise_root
from codeweaver.project_intake.scanner import ScanOptions, ScanResult, scan_project
from codeweaver.reporting import FileCounts, MigrationReport
from codeweaver.reporting.report import UnsupportedEntry
from codeweaver.transforms import default_pipeline, project_pipeline
from codeweaver.transforms.construction import ClassConstructionPass
from codeweaver.transforms.inference import inference_order
from codeweaver.transforms.inheritance import collect_inherited_fields
from codeweaver.validation import ExecutionPolicy, validate_project

__all__ = [
    "AnalysisResult",
    "MigrationOptions",
    "MigrationOutcome",
    "OutputDirectoryError",
    "analyse_project",
    "plan_migration",
    "run_batch",
    "run_migration",
]

#: Called with (stage, current, total, detail) as work progresses.
ProgressCallback = Callable[[str, int, int, str], None]

#: Called between units of work; returning ``True`` cancels the run.
CancelCallback = Callable[[], bool]


class OutputDirectoryError(CodeWeaverError):
    """The requested output directory cannot be written to safely."""


@dataclass(frozen=True, slots=True)
class MigrationOptions:
    """Everything the caller can decide about one run."""

    target: str = "typescript"
    project_name: str = "codeweaver-output"
    overwrite: bool = False
    scan: ScanOptions = field(default_factory=ScanOptions)
    policy: ExecutionPolicy = field(default_factory=ExecutionPolicy)
    run_validation: bool = True
    ts_entries: tuple[str, ...] = ()


@dataclass
class AnalysisResult:
    """What ``analyze`` learned: IR modules, symbols, graph and diagnostics."""

    root: Path
    scan: ScanResult
    manifests: list[Manifest] = field(default_factory=list)
    modules: list[IRModule] = field(default_factory=list)
    graph: DependencyGraph = field(default_factory=DependencyGraph)
    diagnostics: DiagnosticBag = field(default_factory=DiagnosticBag)
    parse_failures: list[str] = field(default_factory=list)
    source_language: str = ""

    @property
    def counts(self) -> FileCounts:
        return FileCounts(
            discovered=len(self.scan.files),
            parsed=len(self.modules),
            skipped=len(self.scan.skipped),
            failed=len(self.parse_failures),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "root": str(self.root),
            "sourceLanguage": self.source_language,
            "scan": self.scan.to_dict(),
            "manifests": [item.to_dict() for item in self.manifests],
            "modules": [
                {
                    "name": module.name,
                    "path": module.path,
                    "functions": len(module.functions),
                    "classes": len(module.classes),
                    "unsupported": len(module.unsupported_nodes()),
                }
                for module in self.modules
            ],
            "graph": self.graph.to_dict(),
            "symbols": len(self.graph.symbols),
            "diagnostics": self.diagnostics.to_list(),
            "parseFailures": list(self.parse_failures),
            "counts": self.counts.to_dict(),
        }


@dataclass
class MigrationOutcome:
    """The result of a full run."""

    report: MigrationReport
    analysis: AnalysisResult
    plan: MigrationPlan
    written_files: list[str] = field(default_factory=list)
    cancelled: bool = False


def analyse_project(
    root: Path | str,
    *,
    source_language: str = "python",
    options: ScanOptions | None = None,
    ts_entries: tuple[str, ...] = (),
    progress: ProgressCallback | None = None,
) -> AnalysisResult:
    """Scan *root*, parse every supported file and build the project model."""
    resolved = normalise_root(root)
    scan_options = options or ScanOptions()
    scan = scan_project(resolved, scan_options)
    diagnostics = DiagnosticBag()
    diagnostics.extend(list(scan.diagnostics))
    result = AnalysisResult(
        root=resolved,
        scan=scan,
        manifests=detect_manifests(resolved, diagnostics),
        diagnostics=diagnostics,
        source_language=source_language,
    )

    frontend = registry.frontends.get(source_language)
    if frontend is None:
        diagnostics.error(
            "CW0800",
            f"no frontend is registered for source language {source_language!r}",
            stage="analyze",
        )
        return result

    candidates = scan.files_for(source_language)
    if ts_entries:
        if source_language != "typescript":
            raise CodeWeaverError("--ts-entry requires TypeScript input")
        from codeweaver.frontends.ts_numeric import parse_entry

        scanned = {r.path: r for r in candidates}
        if len(set(ts_entries)) != len(ts_entries) or not set(ts_entries) <= scanned.keys():
            raise CodeWeaverError(
                "select distinct scanned TypeScript entry files relative to the project"
            )
        candidates = [scanned[p] for p in ts_entries]

        def read_dependency(path: str) -> str:
            if path not in scanned:
                raise ValueError(f"unavailable TypeScript constant module {path}")
            from codeweaver.sync import safe_file

            return safe_file(resolved, path).read_text(encoding="utf-8")

    total = len(candidates)
    for index, record in enumerate(candidates, start=1):
        if progress is not None:
            progress("analyze", index, total, record.path)
        try:
            text = (resolved / record.path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            diagnostics.error(
                "CW0801",
                f"could not read source file: {exc}",
                stage="analyze",
                span=SourceSpan(record.path),
            )
            result.parse_failures.append(record.path)
            continue
        if ts_entries:
            try:
                parsed = parse_entry(text, record.path, read_dependency)
            except (ValueError, OSError, CodeWeaverError) as exc:
                diagnostics.error(
                    "CW0420", str(exc), stage="frontend/typescript", span=SourceSpan(record.path)
                )
                result.parse_failures.append(record.path)
                continue
        else:
            parsed = frontend.parse_module(text, record.path)
        diagnostics.extend(list(parsed.diagnostics))
        if parsed.module is None:
            result.parse_failures.append(record.path)
            continue
        schema_issues = validate_module(parsed.module)
        if schema_issues.has_errors:
            diagnostics.extend(schema_issues.errors)
            result.parse_failures.append(record.path)
            continue
        result.modules.append(parsed.module)

    result.modules.sort(key=lambda module: module.name)
    symbols = build_symbol_index(result.modules)
    result.graph = build_dependency_graph(result.modules, symbols=symbols, diagnostics=diagnostics)
    return result


def plan_migration(analysis: AnalysisResult, *, target: str = "typescript") -> MigrationPlan:
    """Build the migration plan for an analysed project."""
    frontend, backend, pair = registry.resolve(analysis.source_language, target)
    # Planning only needs executable presence. Validation probes versions and
    # runs the actual compiler, including when a local tool overrides PATH.
    missing = tuple(name for name in backend.required_toolchains if not shutil.which(name))
    return build_plan(
        analysis.modules,
        analysis.graph,
        source_language=analysis.source_language,
        target_language=target,
        support_level=pair.level.value,
        required_toolchains=backend.required_toolchains,
        missing_toolchains=missing,
        known_limitations=tuple(frontend.known_limitations) + tuple(backend.known_limitations),
    )


def prepare_output_dir(
    output_dir: Path | str, source_root: Path, *, overwrite: bool = False
) -> Path:
    """Validate and create the output directory.

    Refuses to write into the source project, and refuses a non-empty
    destination unless *overwrite* was requested.  Nothing is deleted even
    then: existing files are replaced individually as they are written, so an
    unrelated file in the directory survives.
    """
    output = Path(output_dir).expanduser()
    resolved_source = source_root.resolve()
    candidate = output.resolve()
    if candidate == resolved_source or resolved_source in candidate.parents:
        raise OutputDirectoryError(
            f"output directory {candidate} is inside the source project "
            f"{resolved_source}; choose a directory outside it"
        )
    if candidate.exists():
        if not candidate.is_dir():
            raise OutputDirectoryError(f"output path is not a directory: {candidate}")
        if any(candidate.iterdir()) and not overwrite:
            raise OutputDirectoryError(
                f"output directory {candidate} is not empty; pass overwrite to replace files in it"
            )
    candidate.mkdir(parents=True, exist_ok=True)
    return candidate


def run_migration(
    root: Path | str,
    output_dir: Path | str,
    options: MigrationOptions | None = None,
    *,
    source_language: str = "python",
    progress: ProgressCallback | None = None,
    should_cancel: CancelCallback | None = None,
) -> MigrationOutcome:
    """Run the whole pipeline and return the report."""
    options = options or MigrationOptions()
    started = time.monotonic()
    started_at = datetime.now(UTC).isoformat(timespec="seconds")

    analysis = analyse_project(
        root,
        source_language=source_language,
        options=options.scan,
        progress=progress,
        ts_entries=options.ts_entries,
    )
    return _generate(analysis, output_dir, options, started, started_at, progress, should_cancel)


def run_batch(
    root: Path | str,
    output_dir: Path | str,
    targets: list[str],
    options: MigrationOptions | None = None,
    *,
    source_language: str = "python",
) -> dict[str, MigrationOutcome]:
    """Translate one snapshot into one subdirectory per target.

    The target list overrides options.target. Only this call shares analysis
    and read-only transformed modules. Every backend validates independently.
    """
    options = options or MigrationOptions()
    if not targets or len(set(targets)) != len(targets):
        raise UnsupportedPairError("provide a nonempty list of distinct target languages")
    for target in targets:
        registry.resolve(source_language, target)
    started = time.monotonic()
    started_at = datetime.now(UTC).isoformat(timespec="seconds")
    snapshot = analyse_project(
        root, source_language=source_language, options=options.scan, ts_entries=options.ts_entries
    )
    base = Path(output_dir).expanduser().resolve()
    for target in targets:
        destination = base / target
        if destination.is_symlink() or destination.parent != base:
            raise OutputDirectoryError(f"unsafe target directory: {destination}")
        prepare_output_dir(destination, snapshot.root, overwrite=options.overwrite)

    prepared: dict[bool, _Prepared] = {}
    outcomes = {}
    for target in targets:
        # Diagnostics emitted by one backend must not leak into another report.
        analysis = replace(snapshot, diagnostics=DiagnosticBag())
        analysis.diagnostics.extend(list(snapshot.diagnostics))
        outcomes[target] = _generate(
            analysis,
            base / target,
            replace(options, target=target),
            started,
            started_at,
            None,
            None,
            prepared,
        )
        # The first target accounts for shared setup, later ones for incremental work.
        started = time.monotonic()
        started_at = datetime.now(UTC).isoformat(timespec="seconds")
    return outcomes


@dataclass
class _Prepared:
    modules: list[IRModule]
    index: ProjectIndex | None
    applied: list[str]
    skipped: list[str]
    diagnostics: DiagnosticBag
    shareable: bool


def _transform(analysis: AnalysisResult, target: str, infer: bool) -> _Prepared:
    diagnostics = DiagnosticBag()
    shareable = True
    transformed: list[IRModule] = []
    applied: list[str] = []
    skipped: list[str] = []
    inherited_fields = collect_inherited_fields(analysis.modules)
    for module in analysis.modules:
        # The construction pass needs project-wide knowledge, so it is built
        # per module from the symbol index rather than bundled with the
        # module-local default passes.
        pipeline = default_pipeline(target, inherited_fields=inherited_fields)
        pipeline.passes.insert(0, ClassConstructionPass.for_module(module, analysis.graph.symbols))
        if any(p.targets for p in pipeline.passes):
            shareable = False
        result = pipeline.run(module, diagnostics)
        transformed.append(result.module)
        _merge_pass_names(result, applied, skipped)

    # Project-level passes need every module's local passes to have run first:
    # type inference reads fields the field pass declared in other modules.
    index = ProjectIndex.build(transformed) if infer else None
    # Imported modules first, so inferred module-variable types reach importers.
    finished: dict[str, IRModule] = {}
    project = project_pipeline(target, index)
    if any(p.targets for p in project.passes):
        shareable = False
    for module in inference_order(transformed):
        result = project.run(module, diagnostics)
        finished[module.name] = result.module
        _merge_pass_names(result, applied, skipped)
    transformed = [finished[module.name] for module in transformed]
    if index is not None:
        # Backends resolve names against the final, fully typed IR.
        index = ProjectIndex.build(transformed)
    # A pass that had work to do in any module counts as applied; listing it as
    # both applied and skipped would tell the reader nothing.
    skipped = [name for name in skipped if name not in applied]

    return _Prepared(transformed, index, applied, skipped, diagnostics, shareable)


def _generate(
    analysis: AnalysisResult,
    output_dir: Path | str,
    options: MigrationOptions,
    started: float,
    started_at: str,
    progress: ProgressCallback | None,
    should_cancel: CancelCallback | None,
    cache: dict[bool, _Prepared] | None = None,
) -> MigrationOutcome:
    source_language = analysis.source_language
    resolved_root = analysis.root

    try:
        frontend, backend, pair = registry.resolve(source_language, options.target)
    except UnsupportedPairError as exc:
        analysis.diagnostics.error("CW0802", str(exc), stage="plan")
        report = _report_for(analysis, None, started_at, time.monotonic() - started, options)
        return MigrationOutcome(report=report, analysis=analysis, plan=MigrationPlan())

    plan = plan_migration(analysis, target=options.target)
    output = prepare_output_dir(output_dir, resolved_root, overwrite=options.overwrite)

    infer = getattr(backend, "uses_type_inference", False)
    prepared = cache.get(infer) if cache is not None else None
    if prepared is None:
        prepared = _transform(analysis, options.target, infer)
        if cache is not None and prepared.shareable:
            cache[infer] = prepared
    analysis.diagnostics.extend(list(prepared.diagnostics))
    transformed, index = prepared.modules, prepared.index
    applied, skipped = list(prepared.applied), list(prepared.skipped)

    written: list[str] = []
    backend_gaps: list[IRUnsupported] = []
    translated = 0
    cancelled = False
    mappings: dict[str, list[dict[str, Any]]] = {}
    ordered = _ordered_modules(transformed, plan)
    total = len(ordered)
    layout = backend.create_layout(transformed, index)
    for position, module in enumerate(ordered, start=1):
        if should_cancel is not None and should_cancel():
            cancelled = True
            analysis.diagnostics.warning(
                "CW0803",
                f"migration was cancelled after {len(written)} file(s)",
                stage="migrate",
                hint="already generated files were left in place",
            )
            break
        if progress is not None:
            progress("migrate", position, total, module.name)
        for generated in backend.generate_files(module, layout, diagnostics=analysis.diagnostics):
            _write(output, generated.path, generated.contents)
            written.append(generated.path)
            backend_gaps.extend(generated.gaps)
            if generated.mappings:
                mappings[generated.path] = generated.mappings
        translated += 1

    if not cancelled:
        for relative, contents in backend.project_files(options.project_name, layout).items():
            _write(output, relative, contents)
            written.append(relative)

    report = _report_for(
        analysis,
        plan,
        started_at,
        time.monotonic() - started,
        options,
        output=output,
        written=written,
        applied=applied,
        skipped=skipped,
        support_level=pair.level.value,
        supported_constructs=list(frontend.supported_constructs),
        mappings=mappings,
        cancelled=cancelled,
        translated=translated,
    )
    report.unsupported = merge_backend_gaps(report.unsupported, backend_gaps)
    if not cancelled:
        evidence = manifest(analysis, report, output, options.scan)
        _write(output, MANIFEST, encode(evidence))
        written.append(MANIFEST)
        report.generated_files = sorted(written)
        report.duration_seconds = time.monotonic() - started
    return MigrationOutcome(
        report=report, analysis=analysis, plan=plan, written_files=written, cancelled=cancelled
    )


def merge_backend_gaps(
    planned: list[UnsupportedEntry], backend_gaps: list[IRUnsupported]
) -> list[UnsupportedEntry]:
    """Add the constructs only the target backend could not express.

    The plan counts what the frontend could not represent.  A backend also
    meets IR it has no spelling for (a ``dict`` in C, say), and those gaps make
    the migration just as incomplete.  A frontend gap the backend passed
    through is already in the plan and is not counted twice.
    """
    known = {location for entry in planned for location in entry.locations}
    seen: set[tuple[str, str, str]] = set()
    extra: list[IRUnsupported] = []
    for gap in backend_gaps:
        location = str(gap.span) if gap.span else ""
        key = (gap.source_kind, gap.reason, location)
        if (location and location in known) or key in seen:
            continue
        seen.add(key)
        extra.append(gap)
    return [*planned, *group_unsupported(extra)] if extra else planned


def _merge_pass_names(result: Any, applied: list[str], skipped: list[str]) -> None:
    for name in result.applied_passes:
        if name not in applied:
            applied.append(name)
    for name in result.skipped_passes:
        if name not in skipped:
            skipped.append(name)


def _write(output: Path, relative: str, contents: str) -> None:
    from codeweaver.sync import safe_file

    target_path = safe_file(output, relative)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(contents, encoding="utf-8")


def _ordered_modules(modules: list[IRModule], plan: MigrationPlan) -> list[IRModule]:
    by_name = {module.name: module for module in modules}
    order = plan.module_order
    planned = set(order)
    ordered = [by_name[name] for name in order if name in by_name]
    remaining = [module for module in modules if module.name not in planned]
    return [*ordered, *remaining]


def _report_for(
    analysis: AnalysisResult,
    plan: MigrationPlan | None,
    started_at: str,
    duration: float,
    options: MigrationOptions,
    *,
    output: Path | None = None,
    written: list[str] | None = None,
    applied: list[str] | None = None,
    skipped: list[str] | None = None,
    support_level: str = "",
    supported_constructs: list[str] | None = None,
    mappings: dict[str, list[dict[str, Any]]] | None = None,
    cancelled: bool = False,
    translated: int = 0,
) -> MigrationReport:
    counts = analysis.counts
    counts.translated = translated
    report = MigrationReport(
        source_language=analysis.source_language,
        target_language=options.target,
        support_level=support_level or (plan.support_level if plan else ""),
        source_root=str(analysis.root),
        output_dir=str(output) if output is not None else "",
        started_at=started_at,
        duration_seconds=duration,
        ir_schema_version=IR_SCHEMA_VERSION,
        counts=counts,
        generated_files=sorted(written or []),
        supported_constructs=supported_constructs or [],
        unsupported=plan.unsupported if plan else [],
        unresolved_imports=plan.unresolved_imports if plan else [],
        dependency_cycles=plan.cycles if plan else [],
        cycle_handling=plan.cycle_handling if plan else "",
        applied_passes=applied or [],
        skipped_passes=skipped or [],
        diagnostics=list(analysis.diagnostics),
    )
    if output is not None and options.run_validation and not cancelled:
        report.validation = validate_project(
            output, target=options.target, policy=options.policy, mappings=mappings or {}
        )
        report.tool_versions = dict(report.validation.tool_versions)
    return report
