"""RQ3. Run trusted fixtures with PYTHONPATH=src:. python3.13 research/replay.py.

Each checker process gets only certificate.py and observations.py in a new
temporary directory outside the checkout. Python isolation is not a sandbox.
Only the integer replay drivers differ from the original observation drivers.
The two modes test different claims. A resealed false record is internally
consistent so integrity alone is expected to leave its behavior unverified.
"""

import argparse
import copy
import json
import os
import platform
import shutil
import struct
import subprocess
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from benchmarks.binary64_matrix import libraries
from benchmarks.semantic_matrix import LIBRARIES
from tests.integration.test_language_matrix import fixture

from codeweaver import certificate, observations
from codeweaver.evidence import MANIFEST, digest, encode
from codeweaver.pipeline import MigrationOptions, run_batch
from codeweaver.probes import verify
from codeweaver.validation import ExecutionPolicy

# The list edit changes caller-visible contents without changing the return.
LIST_PROGRAM = """def score(xs: list[int], ys: list[int]) -> int:
    xs.append(7)
    return len(ys)
"""
PROGRAMS = {
    "integer": (
        LIBRARIES,
        {lang: text.replace("x - y", "x + y") for lang, text in LIBRARIES.items()},
    ),
    "binary64": (libraries("*"), libraries("+")),
    "alias": ({"python": LIST_PROGRAM}, {"python": LIST_PROGRAM.replace("append(7)", "append(8)")}),
}
CASES = {
    # Keep subtraction and the replacement addition within signed int32.
    "integer": [[0, 0], [5, 2], [-3, 4], [2147483646, 1], [-2147483647, -1]],
    "binary64": [[-0.0, 2.0], [0.1, 0.2], [5e-324, 1.0], [-1.25, 2.5], [sys.float_info.max, 2.0]],
    "alias": [[[1], [1]], [[1], {"ref": 0}]],
}
ORACLES = {
    "integer": [x - y for x, y in CASES["integer"]],
    "binary64": [["F" + struct.pack(">d", x * y).hex()] for x, y in CASES["binary64"]],
    "alias": [["I1", "L1,7", "L1"], ["I2", "L1,7", "L1,7"]],
}
# Symbolic statuses require both the exit code and the expected diagnostic.
EXPECTED = {
    "valid": ("unverified", "matched"),
    "sourceEdit": ("changedFile", "changedFile"),
    "targetEdit": ("changedFile", "changedFile"),
    "evidenceEdit": ("badSeal", "badSeal"),
    "resealedObservation": ("unverified", "wrongSource"),
    "resealedTarget": ("unverified", "wrongTarget"),
}
MODES = ("integrity", "execution")
REJECTIONS = {
    "invalid or missing return certificate": "badSeal",
    "source replay disagrees with certificate": "wrongSource",
    "target replay disagrees with certificate": "wrongTarget",
}


def elapsed(start: float) -> float:
    return round(1000 * (perf_counter() - start), 2)


def classify(proc: subprocess.CompletedProcess, count: int) -> str:
    if proc.returncode == 1:
        prefix = "certificate rejected: "
        if proc.stderr.startswith(prefix):
            reason = proc.stderr.strip()[len(prefix) :]
            if reason.startswith("changed file: "):
                return "changedFile"
            return REJECTIONS.get(reason, "error")
    if proc.returncode in (0, 3):
        try:
            body = json.loads(proc.stdout)
        except ValueError:
            return "error"
        if proc.returncode == 3 and body == {"integrity": "matched", "behavior": "unverified"}:
            return "unverified"
        if proc.returncode == 0 and body == {
            "integrity": "matched",
            "behavior": "matched",
            "cases": count,
        }:
            return "matched"
    return "error"


def invoke(checker: Path, src: Path, out: Path, count: int, execute: bool) -> list:
    command = [sys.executable, "-I", "-S", str(checker), str(src), str(out)]
    if execute:
        command.append("--allow-tests")
    start = perf_counter()
    try:
        proc = subprocess.run(
            command,
            cwd=checker.parent,
            text=True,
            capture_output=True,
            timeout=120,
            env={k: v for k, v in os.environ.items() if k != "PYTHONPATH"},
        )
    except subprocess.TimeoutExpired:
        return ["timeout", elapsed(start)]
    return [classify(proc, count), elapsed(start)]


def scenarios(program: str, clean: dict, alternate_outputs: dict):
    """Mutate only disposable records. Inputs and outputs are isolated per condition."""
    yield "valid", False, False, clean
    yield "sourceEdit", True, False, clean
    yield "targetEdit", False, True, clean
    tampered = copy.deepcopy(clean)
    witness = tampered["witness"]
    for key in ("sourceValues", "targetValues"):
        if program == "integer":
            witness[key][0] += 1
        elif program == "binary64":
            # Replace -0 with +0, retaining every other bit.
            witness[key][0][0] = "F0000000000000000"
        else:
            witness[key][0][1] = "L1,8"
    yield "evidenceEdit", False, False, tampered
    seal = certificate.seal if program == "integer" else observations.seal
    resealed = copy.deepcopy(tampered)
    resealed["witness"]["certificate"] = seal(resealed, resealed["witness"])
    yield "resealedObservation", False, False, resealed
    stale = copy.deepcopy(clean)
    stale["outputs"] = alternate_outputs
    stale["witness"]["certificate"] = seal(stale, stale["witness"])
    yield "resealedTarget", False, True, stale


def measure(checker: Path, program: str, source: str, target: str, base: Path) -> dict:
    src, out = base / "src", base / "out" / target
    cases = CASES[program]
    start = perf_counter()
    result = verify(
        src,
        out,
        ExecutionPolicy(allow_tests=True),
        "score",
        cases,
        observe_types=program != "integer",
    )
    issuance = elapsed(start)
    data = json.loads((out / MANIFEST).read_bytes())
    witness = data["witness"]
    if (
        result["behavior"] != "matched"
        or witness["cases"] != cases
        or any(witness[k] != ORACLES[program] for k in ("sourceValues", "targetValues"))
    ):
        raise RuntimeError(f"issuance disagrees with oracle for {program} {source}->{target}")
    alt = base / "alt" / target
    outputs = json.loads((alt / MANIFEST).read_bytes())["outputs"]
    if outputs == data["outputs"]:
        raise RuntimeError("target mutation did not change any file")
    checks = {}
    for name, edit_src, edit_target, record in scenarios(program, data, outputs):
        origin = base / "other" if edit_src else src
        destination = alt if edit_target else out
        (destination / MANIFEST).write_text(encode(record))
        checks[name] = [
            invoke(checker, origin, destination, len(cases), flag) for flag in (False, True)
        ]
    return {
        "program": program,
        "pair": f"{source}->{target}",
        "issueMs": issuance,
        "checks": checks,
    }


def summary(rows: list[dict]) -> dict:
    totals = {}
    for index, mode in enumerate(MODES):
        counts = Counter(correct=0, falseAcceptance=0, falseRejection=0, wrongReason=0, error=0)
        durations = []
        for row in rows:
            for name, expected in EXPECTED.items():
                status, ms = row["checks"][name][index]
                durations.append(ms)
                if status == expected[index]:
                    counts["correct"] += 1
                elif status in ("error", "timeout"):
                    counts["error"] += 1
                elif status == "unverified" and mode == "execution":
                    counts["wrongReason"] += 1
                elif status in ("matched", "unverified"):
                    counts["falseAcceptance"] += 1
                elif expected[index] in ("matched", "unverified"):
                    counts["falseRejection"] += 1
                else:
                    counts["wrongReason"] += 1
        totals[mode] = {"attempts": len(durations), **counts, "totalMs": round(sum(durations), 2)}
    return totals


def run() -> dict:
    start = perf_counter()
    rows = []
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        standalone = work / "checker"
        standalone.mkdir()
        for module in (certificate, observations):
            shutil.copy(module.__file__, standalone)
        checker = standalone / "certificate.py"
        for program, versions in PROGRAMS.items():
            for source in versions[0]:
                base = work / program / source
                targets = [lang for lang in LIBRARIES if lang != source]
                for texts, folder, destination in zip(
                    versions, ("src", "other"), ("out", "alt"), strict=True
                ):
                    fixture(base / folder, source, texts)
                    runs = run_batch(
                        base / folder,
                        base / destination,
                        targets,
                        MigrationOptions(run_validation=False),
                        source_language=source,
                    )
                    for run_result in runs.values():
                        report = run_result.report
                        if (
                            report.errors
                            or report.unsupported_total
                            or report.counts.translated != 1
                        ):
                            raise RuntimeError(f"fixture generation failed for {source} {program}")
                for target in targets:
                    row = measure(checker, program, source, target, base)
                    rows.append(row)
                    print(program, row["pair"], len(rows), flush=True)
        scripts = {path.name: digest(path) for path in standalone.glob("*.py")}
    wall = elapsed(start)
    tools = {}
    for tool in ("cc", "c++", "javac", "java", "tsc", "node"):
        proc = subprocess.run(
            [tool, "--version"], capture_output=True, text=True, timeout=15, check=True
        )
        tools[tool] = (proc.stdout or proc.stderr).splitlines()[0]
    return {
        "question": "RQ3",
        "command": "PYTHONPATH=src:. python3.13 research/replay.py",
        "runtime": {
            "python": platform.python_version(),
            "platform": platform.system(),
            "architecture": platform.machine(),
            **tools,
        },
        "checkerSHA256": scripts,
        "changes": {
            "integer": "subtraction to addition, or first recorded value 0 to 1",
            "binary64": "multiplication to addition, or first recorded value -0 to +0",
            "alias": "append 8 instead of 7, or change first recorded list effect only",
        },
        "limits": [
            "Three deterministic programs. Directions and controls are repeated conditions.",
            "Typed issuance and replay share observations.py. Integer replay uses separate drivers. Both trust local toolchains.",
            "Checksums are unsigned. Integrity-only success leaves behavior unverified.",
            "Elapsed milliseconds include process startup and any compilation on one host. Python -I -S is not a sandbox.",
        ],
        "cases": CASES,
        "expectedObservations": ORACLES,
        "modes": MODES,
        "cell": "[status, elapsedMs] per mode",
        "expected": EXPECTED,
        "recordCounts": dict(Counter(row["program"] for row in rows)),
        "directions": len({row["pair"] for row in rows}),
        "issuanceMs": round(sum(row["issueMs"] for row in rows), 2),
        "wallMs": wall,
        "summary": summary(rows),
        "rows": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("research/results/replay.json"))
    args = parser.parse_args()
    results = run()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(results, allow_nan=False, separators=(",", ":")) + "\n")
    print(json.dumps(results["summary"]))
    if any(group["correct"] != group["attempts"] for group in results["summary"].values()):
        sys.exit(1)


if __name__ == "__main__":
    main()
