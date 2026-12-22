"""One authoritative source tree, independently editable projections."""

from __future__ import annotations

import json
import os
import tempfile
from difflib import SequenceMatcher
from pathlib import Path

from codeweaver.errors import CodeWeaverError
from codeweaver.evidence import MANIFEST, encode, manifest
from codeweaver.pipeline import MigrationOptions, run_batch
from codeweaver.project_intake.paths import normalise_root
from codeweaver.project_intake.scanner import ScanOptions, scan_project
from codeweaver.validation import validate_project

STATE = ".codeweaver-sync.json"


def merge_text(base: str, local: str, incoming: str) -> str | None:
    """Return None for overlapping edits. Never insert conflict markers into code."""
    if local in (base, incoming):
        return incoming
    if base == incoming:
        return local
    lines = base.splitlines(keepends=True)
    edits: list[tuple[int, int, list[str]]] = []
    for variant in (local, incoming):
        after = variant.splitlines(keepends=True)
        for tag, a, b, i, j in SequenceMatcher(None, lines, after, autojunk=False).get_opcodes():
            if tag == "equal":
                continue
            change = (a, b, after[i:j])
            if change in edits:
                continue
            if any(a == start or (a < end and b > start) for start, end, _ in edits):
                return None
            edits.append(change)
    for a, b, replacement in sorted(edits, reverse=True):
        lines[a:b] = replacement
    return "".join(lines)


def safe_file(root: Path, relative: str) -> Path:
    path = Path(relative)
    if not path.parts or path.is_absolute() or ".." in path.parts:
        raise CodeWeaverError(f"unsafe path: {relative}")
    current = root
    for part in path.parts:
        current = current / part
        if current.is_symlink():
            raise CodeWeaverError(f"refusing symlink: {current}")
    return current


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent)
    tmp = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        if path.exists():
            tmp.chmod(path.stat().st_mode & 0o777)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def snapshot(root: Path, source: str, scan: ScanOptions) -> dict[str, str]:
    return {f.path: f.sha256 for f in scan_project(root, scan).files_for(source)}


def sync_once(
    root: Path, output: Path, source: str, targets: list[str], options: MigrationOptions
) -> dict:
    root, output = normalise_root(root), output.expanduser().resolve()
    if output.is_relative_to(root) or root.is_relative_to(output):
        raise CodeWeaverError("sync requires disjoint source and output trees")
    state_path = safe_file(output, STATE)
    identity = [str(root), source, sorted(targets)]
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    if not isinstance(state, dict) or not isinstance(state.get("baseline", {}), dict):
        raise CodeWeaverError("invalid sync state")
    if state and state.get("identity") != identity:
        raise CodeWeaverError("existing sync belongs to a different source or target set")
    previous = state.get("baseline", {})
    if any(not isinstance(value, str) for value in previous.values()):
        raise CodeWeaverError("invalid sync baseline")
    before = snapshot(root, source, options.scan)
    if not before:
        raise CodeWeaverError("no input files to synchronize")
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        runs = run_batch(
            root,
            stage,
            targets,
            MigrationOptions(scan=options.scan, run_validation=False),
            source_language=source,
        )
        baseline = {}
        conflicts = {}
        writes = {}
        edited = []
        for target, run in runs.items():
            if run.report.errors or run.report.unsupported_total or run.analysis.parse_failures:
                raise CodeWeaverError(f"{target}: translation incomplete, no sync published")
            for filename in run.written_files:
                if filename == MANIFEST:
                    continue
                key = f"{target}/{filename}"
                generated = safe_file(stage, key)
                incoming = generated.read_bytes().decode()
                baseline[key] = incoming
                path = safe_file(output, key)
                local = path.read_bytes().decode() if path.exists() else None
                base = previous.get(key)
                if base is None:
                    merged = incoming if local in (None, incoming) else None
                elif local is None:
                    merged = None
                else:
                    merged = merge_text(base, local, incoming)
                if merged is None:
                    conflicts[key] = {"previous": base, "incoming": incoming}
                    continue
                if merged != incoming:
                    edited.append(key)
                    generated.write_bytes(merged.encode())
                if local != merged:
                    writes[key] = (local, merged)
        manifests = {f"{target}/{MANIFEST}" for target in targets}
        retired = sorted(set(previous) - set(baseline) - manifests)
        result: dict = {
            "conflicts": conflicts,
            "retired": retired,
            "localEdits": edited,
            "updated": [],
            "validation": {},
        }
        if conflicts:
            return result
        if options.run_validation:
            for target in targets:
                checks = validate_project(stage / target, target=target, policy=options.policy)
                runs[target].report.validation = checks
                result["validation"][target] = checks.summary()
                if checks.has_failures:
                    raise CodeWeaverError(
                        f"{target}: merged code failed validation, no sync published"
                    )
        for target in targets:
            key = f"{target}/{MANIFEST}"
            path = safe_file(output, key)
            local = path.read_text() if path.exists() else None
            run = runs[target]
            evidence = manifest(run.analysis, run.report, stage / target, options.scan)
            evidence["localEdits"] = [name for name in edited if name.startswith(target + "/")]
            baseline[key] = encode(evidence)
            base = previous.get(key)
            if local != base and local != baseline[key]:
                # Verification adds observations without changing the generated baseline.
                try:
                    observed = json.loads(local or "null")
                    prior = json.loads(base or "null")
                except ValueError:
                    observed = prior = None
                if (
                    not isinstance(observed, dict)
                    or not isinstance(prior, dict)
                    or not isinstance(observed.get("witness"), dict)
                    or {
                        **prior,
                        "witness": observed["witness"],
                        "preserved": observed.get("preserved"),
                    }
                    != observed
                ):
                    conflicts[key] = {"previous": base, "incoming": baseline[key]}
                    return result
                if all(prior[field] == evidence[field] for field in ("inputs", "outputs")):
                    evidence["witness"] = observed["witness"]
                    evidence["preserved"] = observed["preserved"]
            encoded = encode(evidence)
            if encoded != local:
                writes[key] = (local, encoded)
        if snapshot(root, source, options.scan) != before:
            raise CodeWeaverError("source changed during sync, retry")
        for key, (original, _) in writes.items():
            path = safe_file(output, key)
            if (path.read_bytes().decode() if path.exists() else None) != original:
                raise CodeWeaverError(f"destination changed during sync: {key}")
        for key, (_, merged) in writes.items():
            atomic_write(safe_file(output, key), merged.encode())
        atomic_write(
            state_path,
            json.dumps({"identity": identity, "baseline": baseline}, sort_keys=True).encode(),
        )
        result["updated"] = sorted(writes)
        return result
