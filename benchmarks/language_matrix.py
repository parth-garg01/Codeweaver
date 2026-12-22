"""Run with PYTHONPATH=src:. python3 benchmarks/language_matrix.py."""

from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from tests.integration.test_language_matrix import SOURCES, fixture

from codeweaver.pipeline import MigrationOptions, run_migration


def main() -> None:
    with TemporaryDirectory() as directory:
        for source in SOURCES:
            root = Path(directory) / source
            fixture(root, source)
            for target in SOURCES:
                if target == source:
                    continue
                times = []
                options = MigrationOptions(target=target, run_validation=False)
                for i in range(5):
                    out = root.parent / f"{source}-{target}-{i}"
                    start = perf_counter()
                    result = run_migration(root, out, options, source_language=source)
                    times.append(perf_counter() - start)
                    files = {
                        p.relative_to(out): p.read_bytes() for p in out.rglob("*") if p.is_file()
                    }
                    if result.report.errors or result.report.unsupported_total or not files:
                        raise RuntimeError(result.report.to_dict())
                    if not i:
                        reference = files
                    elif files != reference:
                        raise RuntimeError("Generated files changed across runs")
                print(f"{source:10} {target:10} {1000 * median(times):8.3f} ms")


if __name__ == "__main__":
    main()
