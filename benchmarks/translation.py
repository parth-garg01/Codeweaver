"""Measure Python-to-TypeScript migration time, excluding compiler validation.

Run with PYTHONPATH=src python3 benchmarks/translation.py. Each run writes
a fresh project. Output comparisons happen outside the timed interval.
"""

from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from codeweaver.pipeline import MigrationOptions, run_migration


def main() -> None:
    count = 1500
    timings: list[float] = []
    options = MigrationOptions(run_validation=False)
    with TemporaryDirectory() as directory:
        root = Path(directory) / "input"
        root.mkdir()
        for i in range(count):
            (root / f"m{i}.py").write_text(f"VALUE = {i}\n", encoding="utf-8")
        for run in range(5):
            output = root.parent / str(run)
            start = perf_counter()
            result = run_migration(root, output, options)
            timings.append(perf_counter() - start)
            files = {p.name: p.read_bytes() for p in output.glob("*.ts")}
            if len(result.analysis.modules) != count or len(files) != count:
                raise RuntimeError("Incomplete translation")
            if run == 0:
                reference = files
            elif files != reference:
                raise RuntimeError("Output changed between runs")
    print(f"{count} modules, median of {len(timings)} runs: {median(timings) * 1000:.1f} ms")


if __name__ == "__main__":
    main()
