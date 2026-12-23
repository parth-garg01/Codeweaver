"""Run with PYTHONPATH=src:. python3 benchmarks/binary64_matrix.py.

Translate multiplication across every pair, compare both return streams with
binary64 reference bits, then replay the certificate in an isolated interpreter.
Use --all-operators to repeat with addition and subtraction. Executes only the
trusted temporary fixtures below. Requires all five local toolchains.
"""

import argparse
import json
import operator
import struct
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.integration.test_language_matrix import fixture

from codeweaver import certificate
from codeweaver.evidence import MANIFEST, digest, encode
from codeweaver.observations import library
from codeweaver.pipeline import MigrationOptions, run_batch
from codeweaver.probes import verify
from codeweaver.validation import ExecutionPolicy

OPERATORS = {"*": operator.mul, "+": operator.add, "-": operator.sub}
CASES = [
    [0.0, 0.0],
    [-0.0, 0.0],
    [-0.0, -0.0],
    [0.0, -3.5],
    [-1.25, 2.5],
    [0.1, 0.2],
    [1.0, 1.1102230246251565e-16],
    [1.0000000000000002, 0.9999999999999999],
    [5e-324, 1.0],
    [-5e-324, 0.5],
    [5e-324, 1.5],
    [sys.float_info.min, 0.5],
    [sys.float_info.max, 1.0],
    [sys.float_info.max, 2.0],
    [-sys.float_info.max, 2.0],
    [sys.float_info.max, sys.float_info.max],
    [sys.float_info.max, -sys.float_info.max],
]


def libraries(op: str) -> dict[str, str]:
    expr = f"x {op} y"
    native = "double score(double x, double y) { return " + expr + "; }"
    return {
        "python": f"def score(x: float, y: float) -> float:\n    return {expr}\n",
        "c": native,
        "cpp": native,
        "java": "class Mathbox { public static " + native + " }",
        "typescript": "// codeweaver: binary64\n"
        f"export function score(x: number, y: number): number {{ return {expr}; }}",
    }


def run_pair(root: Path, out: Path, source: str, target: str, op: str) -> dict:
    pair = f"{source}->{target}"
    values = [["F" + struct.pack(">d", OPERATORS[op](x, y)).hex()] for x, y in CASES]
    result = verify(
        root, out, ExecutionPolicy(allow_tests=True), "score", CASES, observe_types=True
    )
    if result["behavior"] != "matched":
        raise RuntimeError(f"{pair} {op} mismatch: {result['mismatches']}")
    witness = json.loads((out / MANIFEST).read_bytes())["witness"]
    for side in ("sourceValues", "targetValues"):
        for row, expected, actual in zip(CASES, values, witness[side], strict=True):
            if actual != expected:
                raise RuntimeError(
                    f"{pair} {op} {side} for {row}: expected {expected}, got {actual}"
                )
    proc = subprocess.run(
        [sys.executable, "-I", certificate.__file__, str(root), str(out), "--allow-tests"],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if proc.returncode:
        raise RuntimeError(f"{pair} {op} certificate rejected: {proc.stderr}")
    replay = json.loads(proc.stdout)
    if replay["behavior"] != "matched" or replay["cases"] != len(CASES):
        raise RuntimeError(f"{pair} {op} replay failed: {replay}")
    return {"pair": pair, "operator": op, "bitExactCases": len(CASES), "replay": replay}


def sign_fault(root: Path, out: Path, target: str) -> dict:
    """Apply an unsound simplification in the disposable output after clean replay."""
    manifest = out / MANIFEST
    data = json.loads(manifest.read_bytes())
    path = library(data["outputs"], target)
    text = (out / path).read_text()
    if text.count("return x * y") != 1:
        raise RuntimeError(f"unexpected product in {path}")
    (out / path).write_text(text.replace("return x * y", "return x * y + 0.0"))
    data["outputs"][str(path)] = digest(out / path)
    data.pop("witness")
    manifest.write_text(encode(data))
    result = verify(
        root,
        out,
        ExecutionPolicy(allow_tests=True),
        "score",
        [[1.0, 1.0]],
        observe_types=True,
        generate_cases=True,
    )
    failures = result["mismatches"]
    if (
        not failures
        or any(
            f["case"] == 0
            or f["source"] != "F8000000000000000"
            or f["target"] != "F0000000000000000"
            for f in failures
        )
        or "certificate" in json.loads(manifest.read_bytes())["witness"]
    ):
        raise RuntimeError(f"expected a rejected signed zero change on {target}")
    return {"added": len(result["selection"]["added"]), "detected": len(failures)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all-operators", action="store_true")
    parser.add_argument(
        "--sign-fault", action="store_true", help="inject signed zero loss after product replay"
    )
    args = parser.parse_args()
    for op in OPERATORS if args.all_operators else ("*",):
        programs = libraries(op)
        with TemporaryDirectory() as tmp:
            for source in programs:
                root, out = Path(tmp) / source, Path(tmp) / f"{source}-out"
                fixture(root, source, programs)
                targets = [lang for lang in programs if lang != source]
                runs = run_batch(
                    root,
                    out,
                    targets,
                    MigrationOptions(run_validation=False),
                    source_language=source,
                )
                for target in targets:
                    report = runs[target].report
                    if report.errors or report.unsupported_total or report.counts.translated != 1:
                        raise RuntimeError(f"{source}->{target} {op}: {report.to_dict()}")
                    result = run_pair(root, out / target, source, target, op)
                    if args.sign_fault and op == "*":
                        result["signFault"] = sign_fault(root, out / target, target)
                    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
