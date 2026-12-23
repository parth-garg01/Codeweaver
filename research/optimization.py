"""RQ4. Run PYTHONPATH=src:. python3.13 research/optimization.py on an idle host.

Use the shipping tuner, then rebuild both schedules for fresh measurements.
This executes only the trusted fixtures below. Programs are experimental units;
directions and timed repetitions are repeated observations of the same program.
"""

import json
import platform
import random
import subprocess
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from tests.integration.test_language_matrix import fixture

from codeweaver.evidence import inspect_manifest
from codeweaver.pipeline import MigrationOptions, _generate, analyse_project
from codeweaver.probes import _MEASURE, _command, _driver, sample
from codeweaver.tuning import _variant, check_tuning, tune
from codeweaver.validation import ExecutionPolicy, detect_toolchain

SEED = 20261224
TRIALS = 8
LIMIT_MIB = 256
LABELS = ("baseline", "shared")
POLICY = ExecutionPolicy(allow_tests=True)
EXPRESSION = "(x-y)*(x-y)+(x+y)*(x+y)-(x-y)*(x+y)"
NATIVE = "int score(int x, int y) { return " + EXPRESSION + "; }"
LIBRARIES = {
    "c": NATIVE,
    "cpp": NATIVE,
    "java": "class Mathbox { public static " + NATIVE + " }",
    "typescript": "export function score(x:number,y:number):number { return " + EXPRESSION + "; }",
    "python": f"def score(x: int, y: int) -> int:\n    return {EXPRESSION}\n",
}
TRAIN = [[0, 0], [12, -9], [14, 98], [-845, 96], [-48, -23], [511, 41], [47, 36], [31, -244]]
OUTPUT = Path(__file__).parent / "results/tuning.json"


def held_out() -> list[list[int]]:
    # |x|,|y| <= 20,000 keeps every intermediate below 2**31. In particular
    # (x-y)**2 + (x+y)**2 = 2*(x*x + y*y) <= 1,600,000,000.
    rng = random.Random(SEED)
    return [[rng.randint(-20_000, 20_000) for _ in range(2)] for _ in range(32)]


def oracle(source: str, cases: list[list[int]]) -> list[int]:
    # Algebraic expansion is also valid modulo 2**32 for Java's internal wraps.
    values = [x * x + 3 * y * y for x, y in cases]
    if source == "java":
        return [(v + 2**31) % 2**32 - 2**31 for v in values]
    return values


def classify(numerator: int | float, denominator: int | float) -> str:
    """Five percent of baseline time is a descriptive margin, not a statistical test."""
    if numerator * 100 < denominator * 95:
        return "faster"
    if numerator * 100 > denominator * 105:
        return "slower"
    return "tie"


def audit_selection(data: dict, cases: list[list[int]]) -> dict:
    record = data["tuning"]
    witness = data["witness"]
    if set(map(tuple, cases)).intersection(map(tuple, witness["cases"])):
        raise ValueError("held-out input used during selection")
    if record["workload"] != TRAIN or witness["cases"][: len(TRAIN)] != TRAIN:
        raise ValueError("selection workload changed")
    expected = oracle(data["source"], witness["cases"])
    if witness["sourceValues"] != expected or witness["targetValues"] != expected:
        raise ValueError("selection witness disagrees with algebraic oracle")
    scores = record["candidates"]
    if set(scores) != set(LABELS):
        raise ValueError(f"unexpected candidate set: {list(scores)}")
    for name, metrics in scores.items():
        if "rejected" in metrics:
            raise ValueError(f"{name}: {metrics['rejected']}")
        if metrics["values"] != expected or metrics["verificationCases"] != len(expected):
            raise ValueError(f"{name} failed selection oracle")
        if not 0 < metrics["peakBytes"] <= LIMIT_MIB * 1024**2:
            raise ValueError(f"{name} outside RSS budget")
        if len(metrics["timesNs"]) != 5 or min(metrics["timesNs"]) <= 0:
            raise ValueError(f"{name} invalid selection samples")
        if median(metrics["timesNs"]) != metrics["medianNs"]:
            raise ValueError(f"{name} incorrect median")
    chosen = min(
        LABELS,
        key=lambda k: (scores[k]["medianNs"], scores[k]["peakBytes"], scores[k]["arithmeticOps"]),
    )
    if chosen != record["selected"]:
        raise ValueError("selection disagrees with the recorded criterion")
    return {
        "selected": chosen,
        "extraCases": witness["cases"][len(TRAIN) :],
        "callsPerSample": record["callsPerSample"],
        "verifiedCases": len(expected),
        "candidates": {
            k: {field: v[field] for field in ("arithmeticOps", "timesNs", "medianNs", "peakBytes")}
            for k, v in scores.items()
        },
    }


def fresh_trial(folder: Path, command: list[str], expected: list[int]) -> tuple[int, int]:
    # Each invocation uses a new supervisor so peak child RSS excludes compilers
    # and earlier trials. The driver's own timer covers only the repeated loop.
    raw = _command([sys.executable, "-I", "-c", _MEASURE, "30", *command], folder, 35)
    code, _, peak, stdout, err = json.loads(raw)
    if code:
        raise ValueError(f"held-out execution failed: {err}")
    *answers, duration = stdout.splitlines()
    if answers != list(map(str, expected)):
        raise ValueError(f"held-out mismatch: {answers}")
    if int(duration) <= 0 or not 0 < peak <= LIMIT_MIB * 1024**2:
        raise ValueError(f"invalid duration or RSS over budget: {duration}, {peak}")
    return int(duration), peak


def evaluate(
    root: Path, dest: Path, source: str, target: str, cases: list[list[int]], rng: random.Random
) -> dict:
    started = time.perf_counter_ns()
    tune(root, dest, source, target, "score", TRAIN, POLICY, memory_mib=LIMIT_MIB)
    tune_ns = time.perf_counter_ns() - started
    data = inspect_manifest(root, dest)
    check_tuning(root, data)
    selection = audit_selection(data, cases)
    selected = selection["selected"]
    expected = oracle(source, cases)
    observed = sample(root, data["inputs"], source, "score", cases, POLICY, generated=False)[
        "values"
    ]
    if observed != expected:
        raise ValueError("held-out source disagrees with algebraic oracle")

    model = analyse_project(root, source_language=source)
    shared, proof = _variant(model, "score")
    if proof != data["tuning"]["schedule"]:
        raise ValueError("shared schedule changed")
    drivers = {}
    measurements = {}
    for label, plan in zip(LABELS, (model, shared), strict=True):
        folder = dest.parent / label
        result = _generate(
            plan,
            folder,
            MigrationOptions(target=target, run_validation=False),
            time.monotonic(),
            datetime.now(UTC).isoformat(),
            None,
            None,
        )
        if result.report.errors or result.report.unsupported_total:
            raise ValueError(f"failed regeneration: {label}")
        files = inspect_manifest(root, folder)["outputs"]
        if label == selected and files != data["outputs"]:
            raise ValueError("selected files differ after regeneration")
        command = _driver(folder, list(files), target, "score", cases, True, 30, True, len(cases))
        drivers[label] = (folder, command)
        measurements[label] = {"timesNs": [], "peakSamplesBytes": []}

    order = list(LABELS) * (TRIALS // 2)
    rng.shuffle(order)
    for first in order:
        for label in LABELS if first == "baseline" else reversed(LABELS):
            duration, peak = fresh_trial(*drivers[label], expected)
            measurements[label]["timesNs"].append(duration)
            measurements[label]["peakSamplesBytes"].append(peak)
    for entry in measurements.values():
        entry["medianNs"] = median(entry["timesNs"])
        entry["peakBytes"] = max(entry["peakSamplesBytes"])
    baseline = measurements["baseline"]
    comparisons = {}
    for name in ("shared", "selected"):
        entry = measurements[selected if name == "selected" else name]
        comparisons[name] = {
            "timeRatio": entry["medianNs"] / baseline["medianNs"],
            "peakRatio": entry["peakBytes"] / baseline["peakBytes"],
            "outcome": classify(entry["medianNs"], baseline["medianNs"]),
        }
    return {
        "selection": selection,
        "tuneWallNs": tune_ns,
        "heldOut": measurements,
        "firstInPair": order,
        "vsBaseline": comparisons,
    }


def negative_control(folder: Path) -> dict:
    root = folder / "control"
    root.mkdir()
    expr = "(x*x+1)-x*x"
    (root / "lib.py").write_text(f"def score(x: int) -> int:\n    return {expr}\n")
    dest = folder / "corrected"
    record = tune(
        root, dest, "python", "typescript", "score", [[1], [2]], POLICY, memory_mib=LIMIT_MIB
    )
    data = inspect_manifest(root, dest)
    check_tuning(root, data)
    if record["selected"] != "exact" or any(
        record["candidates"][key].get("rejected") != "wrong result before timing"
        or "timesNs" in record["candidates"][key]
        for key in LABELS
    ):
        raise ValueError("inexact arithmetic reached timing or selection")
    cases = [[x] for x in (101, -123456789, 1000000000, 2147483646)]
    if any(row in data["witness"]["cases"] for row in cases):
        raise ValueError("control inputs overlap tuning inputs")
    returns = {}
    for lang, path, key in (("python", root, "inputs"), ("typescript", dest, "outputs")):
        result = sample(
            path, data[key], lang, "score", cases, POLICY, generated=lang == "typescript"
        )
        returns[lang] = result["values"]
        if result["values"] != [1] * len(cases):
            raise ValueError("incorrect held-out cancellation result")
    return {
        "pair": "python->typescript",
        "expression": expr,
        "selectionCases": data["witness"]["cases"],
        "heldOut": cases,
        "heldOutValues": returns,
        "selected": record["selected"],
        "candidates": record["candidates"],
    }


def main() -> None:
    rng = random.Random(SEED)
    pairs = [(source, target) for source in LIBRARIES for target in LIBRARIES if target != source]
    rng.shuffle(pairs)
    cases = held_out()
    report = {
        "command": "PYTHONPATH=src:. python3.13 research/optimization.py",
        "revision": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "startedUTC": datetime.now(UTC).isoformat(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "tools": {
            tool: detect_toolchain(tool).version
            for tool in ("cc", "c++", "javac", "java", "node", "tsc")
        },
        "expression": EXPRESSION,
        "oracle": "x*x + 3*y*y, signed int32 wrap for Java sources",
        "seed": SEED,
        "train": TRAIN,
        "heldOut": cases,
        "trials": TRIALS,
        "callsPerHeldOutSample": max(100, 100_000 // len(cases)) * len(cases),
        "limitMiB": LIMIT_MIB,
        "interpretation": "One polynomial. Per-direction ratio of median loop times and maximum process RSS. Ties within 5% of baseline median time. Fresh processes with balanced randomized order. Selection always measures baseline first.",
        "directions": {},
        "failures": {},
    }
    with TemporaryDirectory() as tmp:
        for source, target in pairs:
            pair = f"{source}->{target}"
            folder = Path(tmp) / pair
            root = folder / "src"
            fixture(root, source, LIBRARIES)
            try:
                row = evaluate(root, folder / "winner", source, target, cases, rng)
                report["directions"][pair] = row
                print(pair, row["selection"]["selected"], row["vsBaseline"]["selected"], flush=True)
            except Exception as exc:
                report["failures"][pair] = str(exc)
                print(pair, exc, flush=True)
        try:
            report["negativeControl"] = negative_control(Path(tmp))
        except Exception as exc:
            report["failures"]["negativeControl"] = str(exc)
    report["summary"] = {
        key: dict(Counter(r["vsBaseline"][key]["outcome"] for r in report["directions"].values()))
        for key in ("shared", "selected")
    }
    report["summary"]["choices"] = dict(
        Counter(row["selection"]["selected"] for row in report["directions"].values())
    )
    report["finishedUTC"] = datetime.now(UTC).isoformat()
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(json.dumps(report, separators=(",", ":"), allow_nan=False) + "\n")
    print(report["summary"])
    if report["failures"]:
        raise SystemExit(report["failures"])


if __name__ == "__main__":
    main()
