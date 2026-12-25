"""Deterministic, independently checkable translation evidence."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from codeweaver.errors import CodeWeaverError
from codeweaver.project_intake.scanner import ScanOptions, scan_project
from codeweaver.semantic_risks import differences

if TYPE_CHECKING:
    from codeweaver.pipeline import AnalysisResult
    from codeweaver.reporting import MigrationReport

MANIFEST = "codeweaver.verify.json"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def encode(data: dict) -> str:
    return json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n"


def manifest(
    analysis: AnalysisResult, report: MigrationReport, output: Path, scan: ScanOptions
) -> dict:
    source, target = report.source_language, report.target_language
    policies = {
        "integer": "signed 32-bit operations wrap"
        if any(m.meta.get("integerSemantics") == "wrap32" for m in analysis.modules)
        else "overflow outside portable range is unverified",
        "precision": "binary64, one-argument round ties to even"
        if target == "typescript"
        else "binary64",
        "ownership": "stable local container aliases borrow"
        if target == "cpp"
        else "target runtime",
        "mutability": "container identity beyond local bindings unverified",
        "exceptions": "exception handlers unsupported"
        if target == "c"
        else "try/else outside handlers, exception type identity unverified",
        "concurrency": "scheduling, cancellation and races unverified",
    }
    return {
        "version": 1,
        "source": source,
        "target": target,
        "scan": {
            "max_file_bytes": scan.max_file_bytes,
            "max_files": scan.max_files,
            "use_default_ignores": scan.use_default_ignores,
        },
        "inputs": {item.path: item.sha256 for item in analysis.scan.files_for(source)},
        "outputs": {
            name: digest(output / name) for name in report.generated_files if name != MANIFEST
        },
        "checks": [
            {"name": check.name, "outcome": check.outcome.value}
            for check in report.validation.checks
        ],
        "policies": policies,
        **(
            {"numericEntries": {m.path: m.meta["constantSource"] for m in analysis.modules}}
            if analysis.modules and all("constantSource" in m.meta for m in analysis.modules)
            else {}
        ),
        **(
            {"numericDomain": "binary64"}
            if any(m.meta.get("numericDomain") == "binary64" for m in analysis.modules)
            else {}
        ),
        "semanticRisks": differences(analysis.modules, target),
        "preserved": [],
        "unverified": [
            "behavior outside recorded input cases",
            "side effects",
            "termination",
            "resource usage",
            "exception identity",
            "concurrency",
        ],
        "unpreserved": [item.to_dict() for item in report.warnings if item.code == "CW0678"],
        "unsupported": [item.to_dict() for item in report.unsupported],
        "failedInputs": analysis.parse_failures,
        "warnings": sorted({item.code for item in report.warnings}),
        "translationStatus": report.status.value,
    }


def inspect_manifest(root: Path, output: Path) -> dict[str, Any]:
    """Verify file identities without loading or executing project code."""
    from codeweaver.sync import safe_file

    data = json.loads(safe_file(output, MANIFEST).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1:
        raise CodeWeaverError("unrecognized verification format")
    scan = data.get("scan")
    if (
        not isinstance(scan, dict)
        or set(scan) != {"max_file_bytes", "max_files", "use_default_ignores"}
        or type(scan["max_files"]) is not int
        or type(scan["max_file_bytes"]) is not int
        or type(scan["use_default_ignores"]) is not bool
    ):
        raise CodeWeaverError("invalid verification scan options")
    sources = scan_project(root, ScanOptions(**scan)).files_for(data.get("source", ""))
    if not sources or {item.path: item.sha256 for item in sources} != data.get("inputs"):
        raise CodeWeaverError("source set or contents differ from translation")
    outputs = data.get("outputs")
    if not isinstance(outputs, dict) or not outputs:
        raise CodeWeaverError("missing output fingerprints")
    for name, expected in outputs.items():
        path = safe_file(output, name)
        if not path.is_file() or digest(path) != expected:
            raise CodeWeaverError(f"translated file changed or missing: {name}")
    return data
