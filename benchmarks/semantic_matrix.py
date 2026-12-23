"""Run with PYTHONPATH=src:. python3 benchmarks/semantic_matrix.py.

For each directed pair, independently replay a correct subtraction, then ask
generated probes to expose a plus-for-minus error invisible at (0, 0).
Add --repair to validate a separate fix while preserving the failed translation.
Only trusted fixtures are executed, all in temporary directories.
"""

import argparse
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.integration.test_language_matrix import fixture

from codeweaver.certificate import check
from codeweaver.evidence import MANIFEST, digest, encode
from codeweaver.pipeline import MigrationOptions, run_batch
from codeweaver.probes import verify
from codeweaver.repair import repair
from codeweaver.validation import ExecutionPolicy

C_FUNCTION = "int score(int x, int y) { return x - y; }"
LIBRARIES = {
    "c": C_FUNCTION,
    "cpp": C_FUNCTION,
    "java": "class Mathbox { public static " + C_FUNCTION + " }",
    "typescript": "export function score(x: number, y: number): number { return x - y; }",
    "python": "def score(x: int, y: int) -> int:\n    return x - y\n",
}
OPERATORS = {
    "c": ("cw_sub_i64(x, y)", "cw_add_i64(x, y)"),
    "cpp": ("cw::checked_sub(x, y)", "cw::checked_add(x, y)"),
    "java": ("Py.sub(x, y)", "Py.add(x, y)"),
    "typescript": ("x - y", "x + y"),
    "python": ("x - y", "x + y"),
}


def mutate(original: Path, copy: Path, target: str) -> None:
    """Model a backend error before verification, preserving any wraparound."""
    shutil.copytree(original, copy)
    path = copy / MANIFEST
    data = json.loads(path.read_bytes())
    old, new = OPERATORS[target]
    (name,) = [
        p
        for p in data["outputs"]
        if Path(p).stem.lower() == "mathbox" and old in (copy / p).read_text()
    ]
    library = copy / name
    text = library.read_text()
    if text.count(old) != 1:
        raise RuntimeError(f"expected one subtraction in {library}")
    library.write_text(text.replace(old, new))
    data["outputs"][name] = digest(library)
    path.write_text(encode(data))


def snapshot(root: Path) -> dict[Path, str]:
    return {p.relative_to(root): digest(p) for p in root.rglob("*") if p.is_file()}


def run_pair(
    root: Path, original: Path, copy: Path, source: str, target: str, *, attempt_repair: bool
) -> dict:
    pair = f"{source}->{target}"
    policy = ExecutionPolicy(allow_tests=True)
    mutate(original, copy, target)
    good = verify(root, original, policy, "score", [[0, 0]], generate_cases=True)
    replay = check(root, original, allow_tests=True)
    if good["behavior"] != "matched" or replay["behavior"] != "matched":
        raise RuntimeError(f"{pair} rejected the original")
    bad = verify(root, copy, policy, "score", [[0, 0]], generate_cases=True)
    data = json.loads((copy / MANIFEST).read_bytes())
    witness = data["witness"]
    if bad["behavior"] != "different" or "certificate" in witness or data["preserved"]:
        raise RuntimeError(f"{pair} accepted the mutant")
    if (
        not bad["counterexamples"]
        or 0 in bad["mismatches"]
        or good["selection"] != bad["selection"]
    ):
        raise RuntimeError(f"{pair} failed to isolate the error with generated inputs")

    def expected(n: int) -> int:
        return (n + 2**31) % 2**32 - 2**31 if source == "java" else n

    rows = [[0, 0], *good["selection"]["added"]]
    if (
        replay["cases"] != len(rows)
        or witness["cases"] != rows
        or witness["sourceValues"] != [expected(x - y) for x, y in rows]
        or witness["targetValues"] != [expected(x + y) for x, y in rows]
    ):
        raise RuntimeError(f"{pair} observed unexpected values")
    result = {"pair": pair, "replay": replay, "counterexamples": bad["counterexamples"]}
    if attempt_repair:
        before = snapshot(copy)
        fixed = copy.with_name(f"{target}-fixed")
        correction = repair(root, copy, fixed, policy, data)
        verified = check(root, fixed, allow_tests=True)
        proof = json.loads((fixed / MANIFEST).read_bytes())
        calls = proof["witness"]["cases"]
        oracle = [expected(x - y) for x, y in calls]
        if (
            verified["behavior"] != "matched"
            or calls[: len(rows)] != rows
            or proof["witness"]["sourceValues"] != oracle
            or proof["witness"]["targetValues"] != oracle
            or proof["repair"]["originalOutputs"] != data["outputs"]
            or proof["repair"]["failedCases"] != [row["inputs"] for row in bad["counterexamples"]]
        ):
            raise RuntimeError(
                f"{pair} repair did not match the subtraction oracle or failure record"
            )
        if snapshot(copy) != before:
            raise RuntimeError(f"{pair} repair modified the faulty translation or its evidence")
        result["repair"] = {
            "method": correction["method"],
            "replay": verified,
            "originalUnchanged": True,
        }
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--repair",
        action="store_true",
        help="repair and independently replay each faulty translation",
    )
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        for source in LIBRARIES:
            root = Path(tmp) / source
            fixture(root, source, LIBRARIES)
            targets = [name for name in LIBRARIES if name != source]
            out = Path(tmp) / f"{source}-out"
            run_batch(
                root, out, targets, MigrationOptions(run_validation=False), source_language=source
            )
            for target in targets:
                result = run_pair(
                    root,
                    out / target,
                    out / f"{target}-mutant",
                    source,
                    target,
                    attempt_repair=args.repair,
                )
                print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
