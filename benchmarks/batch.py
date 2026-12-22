"""Compare four independent migrations with one batch, alternating run order.

Run with PYTHONPATH=src:. python3 benchmarks/batch.py --modules 64.
"""

import argparse
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from language_matrix import fingerprint, populate
from tests.integration.test_language_matrix import SOURCES

from codeweaver.pipeline import MigrationOptions, run_batch, run_migration


def measure(source: str, modules: int, runs: int) -> None:
    targets = [target for target in SOURCES if target != source]
    samples: dict[bool, list[float]] = {False: [], True: []}
    with TemporaryDirectory() as directory:
        root = Path(directory) / "input"
        populate(root / "app", source, modules)
        for i in range(runs):
            digests = {}
            for batch in (bool(i % 2), not bool(i % 2)):
                out = root.parent / f"run-{i}-{batch}"
                start = perf_counter()
                if batch:
                    results = run_batch(
                        root,
                        out,
                        targets,
                        MigrationOptions(run_validation=False),
                        source_language=source,
                    )
                else:
                    results = {
                        target: run_migration(
                            root,
                            out / target,
                            MigrationOptions(target=target, run_validation=False),
                            source_language=source,
                        )
                        for target in targets
                    }
                samples[batch].append((perf_counter() - start) * 1000)
                for item in results.values():
                    if (
                        item.report.errors
                        or item.report.unsupported_total
                        or item.report.counts.translated != modules
                    ):
                        raise RuntimeError(item.report.to_dict())
                digests[batch] = fingerprint(out)
                del results, item
            if digests[False] != digests[True]:
                raise RuntimeError(f"Output mismatch for {source} run {i}")
    single, batch_time = median(samples[False]), median(samples[True])
    print(f"{source:10}  {single:8.2f} ms  {batch_time:8.2f} ms  {single / batch_time:.2f}x")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--modules", type=int, default=64)
    parser.add_argument("--runs", type=int, default=6)
    args = parser.parse_args()
    if min(args.modules, args.runs) < 1:
        parser.error("modules and runs must be positive")
    print("Source       Separate       Batch   Speedup")
    for language in SOURCES:
        measure(language, args.modules, args.runs)
