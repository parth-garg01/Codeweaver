"""Run with PYTHONPATH=src:. python3 benchmarks/language_matrix.py --modules 64."""

import argparse
import hashlib
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from tests.integration.test_language_matrix import SOURCES, SUFFIX

from codeweaver.pipeline import MigrationOptions, run_migration


def populate(root: Path, source: str, count: int) -> None:
    root.mkdir(parents=True)
    for i in range(count):
        program = (
            SOURCES[source]
            .replace("Mathbox", f"Lib{i}")
            .replace("score", f"score{i}")
            .replace("square", f"square{i}")
        )
        (root / f"lib{i}.{SUFFIX[source]}").write_text(program, encoding="utf-8")


def fingerprint(out: Path) -> str:
    """Compare the entire output tree, including manifests and runtime files."""
    files = {
        path.relative_to(out).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in out.rglob("*")
        if path.is_file()
    }
    if not files:
        raise RuntimeError("No output files")
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--modules", type=int, default=1)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    if min(args.modules, args.runs) < 1:
        parser.error("modules and runs must be positive")
    rows = {}
    with TemporaryDirectory() as directory:
        for source in SOURCES:
            root = Path(directory) / source
            populate(root / "app", source, args.modules)
            for target in SOURCES:
                if target == source:
                    continue
                times = []
                options = MigrationOptions(target=target, run_validation=False)
                for i in range(args.runs):
                    out = root.parent / f"{source}-{target}-{i}"
                    start = perf_counter()
                    result = run_migration(root, out, options, source_language=source)
                    times.append((perf_counter() - start) * 1000)
                    report = result.report
                    if (
                        report.errors
                        or report.unsupported_total
                        or report.counts.translated != args.modules
                    ):
                        raise RuntimeError(report.to_dict())
                    digest = fingerprint(out)
                    if not i:
                        reference = digest
                    elif digest != reference:
                        raise RuntimeError("Generated files changed across runs")
                    del result
                rows[f"{source}->{target}"] = {"ms": times, "sha256": reference}
                print(f"{source:10} {target:10} {median(times):8.3f} ms")
    if args.json:
        args.json.write_text(json.dumps({"modules": args.modules, "pairs": rows}, indent=2) + "\n")


if __name__ == "__main__":
    main()
