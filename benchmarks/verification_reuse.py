"""Compare cold and repeated verification of trusted fixtures for all 20 pairs."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from benchmarks.tuning_matrix import CASES, LIBRARIES
from tests.integration.test_language_matrix import fixture

from codeweaver.pipeline import MigrationOptions, run_batch
from codeweaver.probes import verify
from codeweaver.validation import ExecutionPolicy


def main() -> None:
    policy = ExecutionPolicy(allow_tests=True)
    with TemporaryDirectory() as tmp:
        for source in LIBRARIES:
            root = Path(tmp) / source
            fixture(root, source, LIBRARIES)
            targets = [key for key in LIBRARIES if key != source]
            out = Path(tmp) / (source + "-out")
            run_batch(
                root, out, targets, MigrationOptions(run_validation=False), source_language=source
            )
            for target in targets:
                pair = f"{source}->{target}"
                cache = Path(tmp) / (pair + "-cache")
                measurements = {}
                for phase, hits in (("cold", 0), ("repeat", len(CASES))):
                    start = perf_counter()
                    result = verify(root, out / target, policy, "score", CASES, incremental=cache)
                    measurements[phase] = (perf_counter() - start) * 1000
                    if result["behavior"] != "matched" or any(
                        side["hits"] != hits or side["executed"] != len(CASES) - hits
                        for side in result["incremental"].values()
                    ):
                        raise RuntimeError(f"{pair} {phase}: {result}")
                print(json.dumps({"pair": pair, "ms": measurements}), flush=True)


if __name__ == "__main__":
    main()
