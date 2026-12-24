"""Audit the saved journal results offline. Run PYTHONPATH=src:. python3 -m research.check_results.

Checks internal consistency, without re-running translations or measuring new timings.
"""

import json
import math
from collections import Counter
from itertools import permutations
from pathlib import Path
from statistics import median

from benchmarks.binary64_matrix import libraries
from research import kernels, optimization, probes, replay, risks

RESULTS = Path(__file__).resolve().parent / "results"
PAIRS = [f"{a}->{b}" for a, b in permutations(libraries("*"), 2)]
PYTHON = [p for p in PAIRS if p.startswith("python->")]


def load(name):
    return json.loads((RESULTS / f"{name}.json").read_bytes())


def check(key, actual, expected):
    """Pin counts exactly, allowing for float summation differences across Python versions."""
    if isinstance(expected, dict) and isinstance(actual, dict) and actual.keys() == expected.keys():
        for k, v in expected.items():
            check(f"{key}.{k}", actual[k], v)
    elif isinstance(expected, list) and isinstance(actual, list) and len(actual) == len(expected):
        for i, value in enumerate(expected):
            check(f"{key}[{i}]", actual[i], value)
    elif isinstance(expected, float) and math.isclose(actual, expected, rel_tol=1e-12):
        return
    elif actual != expected:
        raise ValueError(f"{key}: got {str(actual)[:150]}, expected {str(expected)[:150]}")


def risk_panel(name, before, after, pairs):
    for field in ("corpusSHA256", "sourcePrograms", "excluded"):
        check(f"{name} pairing.{field}", before[field], after[field])
    for panel in (before, after):
        routes, rules, counts = panel["perPair"], panel["perRule"], panel["counts"]
        check(f"{name} routes", set(routes), set(pairs))
        check(f"{name} rules", set(rules), set(risks.RULES))
        for field, total in counts.items():
            check(f"{name} routes.{field}", sum(r[field] for r in routes.values()), total)
            if field in ("tp", "fp", "fn", "tn"):
                check(f"{name} rules.{field}", sum(r[field] for r in rules.values()), total)
        for pair, route in routes.items():
            judgments = sum(route[k] for k in ("tp", "fp", "tn", "fn"))
            check(f"{name} {pair} judgments", judgments, route["scored"] * len(rules))
        for rule, values in rules.items():
            check(f"{name} {rule}", sum(values.values()), counts["scored"])
        attempts = counts["scored"]
        for status in ("unsupported", "rejected"):
            check(f"{name} {status}", len(set(panel["excluded"][status])), counts[status])
            attempts += counts[status]
        check(f"{name} attempts", attempts, panel["sourcePrograms"] * (len(risks.SUFFIX) - 1))
        errors = panel["disagreements"]
        check(f"{name} exact", panel["exactLabelSets"], counts["scored"] - len(errors))
        for kind in ("fp", "fn"):
            tally = Counter(rule for case in errors.values() for rule in case[kind])
            for rule, values in rules.items():
                check(f"{name} {rule}.{kind}", tally[rule], values[kind])


def root_changes(code, pool):
    """Re-evaluate the sampled root replacements on the generator's register program."""
    tokens = iter(code.split())
    instructions = list(zip(tokens, tokens, tokens, strict=True))
    changed = set()
    for i, row in enumerate(pool):
        values = list(row)
        for op, left, right in instructions:
            a, b = values[int(left)], values[int(right)]
            values.append(kernels.OPS[op](a, b))
        alternate = a - b if op == "+" else a + b
        if values[-1].hex() != alternate.hex():
            changed.add(i)
    return changed


def arithmetic(rows, summary, sample):
    pool = probes.pool()
    ids = set(range(len(pool)))
    programs = list(probes.corpus())
    check("programs", len(rows), len(programs))
    for i, (row, (expr, _)) in enumerate(zip(rows, programs, strict=True)):
        check(f"program {i}", row["expr"], expr)
        check(
            f"program {i} methods",
            set(row["hits"]),
            {"guided", "fixed", "diverse", "local", "uniform"},
        )
        check(f"program {i} families", len(row["reachable"]), len(probes.FAMILIES))
        if row["ns"] <= 0:
            raise ValueError(f"invalid selection time for program {i}")
        for key in ("selected", "local"):
            suite = row[key]
            if not 1 <= len(suite) <= probes.BUDGET or len(set(suite) & ids) != len(suite):
                raise ValueError(f"invalid {key} suite for program {i}")
        for method, hits in row["hits"].items():
            for hit, possible in zip(hits, row["reachable"], strict=True):
                if not 0 <= hit <= possible <= 5:
                    raise ValueError(f"invalid {method} coverage for program {i}")
    stride = probes.N // len(PAIRS)
    for n, (pair, record) in enumerate(zip(PAIRS, sample, strict=True)):
        i = n * stride
        changes = root_changes(programs[i][1], pool)
        check(
            f"toolchains {pair}",
            record,
            {
                "program": i,
                "pair": pair,
                "cleanFailures": [],
                "disagreements": [],
                "predictedChanges": len(changes),
                "observedChanges": len(changes),
                "guidedDetected": bool(changes.intersection(rows[i]["selected"])),
            },
        )
    check("probes", summary, probes.summarize(rows))


def certificates(data):
    rows = data["rows"]
    expected = [(k, p) for k in replay.CASES for p in (PYTHON if k == "alias" else PAIRS)]
    check("replay coverage", sorted((r["program"], r["pair"]) for r in rows), sorted(expected))
    check("replay counts", data["recordCounts"], Counter(k for k, _ in expected))
    check("replay directions", data["directions"], len(PAIRS))
    check(
        "replay cases",
        json.dumps(data["cases"], sort_keys=True),
        json.dumps(replay.CASES, sort_keys=True),
    )
    check("replay observations", data["expectedObservations"], replay.ORACLES)
    check("replay modes", data["modes"], list(replay.MODES))
    check("replay controls", data["expected"], {k: list(v) for k, v in replay.EXPECTED.items()})
    for row in rows:
        check("record controls", set(row["checks"]), set(replay.EXPECTED))
        for name, outcomes in replay.EXPECTED.items():
            statuses = [status for status, _ in row["checks"][name]]
            check(f"{row['program']} {row['pair']} {name}", statuses, list(outcomes))
    check("replay summary", data["summary"], replay.summary(rows))


def schedules(data):
    check("tuning failures", data["failures"], {})
    check("tuning routes", set(data["directions"]), set(PAIRS))
    check("training", data["train"], optimization.TRAIN)
    check("holdout", data["heldOut"], optimization.held_out())
    check("trials", data["trials"], optimization.TRIALS)
    check("memory limit", data["limitMiB"], optimization.LIMIT_MIB)
    labels = optimization.LABELS
    totals = {key: Counter() for key in ("choices", "shared", "selected")}
    for pair, row in data["directions"].items():
        selection, fresh = row["selection"], row["heldOut"]
        candidates = selection["candidates"]
        training = data["train"] + selection["extraCases"]
        check(f"{pair} verified", selection["verifiedCases"], len(training))
        if any(case in training for case in data["heldOut"]):
            raise ValueError(f"{pair} holdout overlaps selection")
        check(f"{pair} order", Counter(row["firstInPair"]), Counter(labels * (data["trials"] // 2)))
        for label in labels:
            for entry, n in ((candidates[label], 5), (fresh[label], data["trials"])):
                check(f"{pair} samples", len(entry["timesNs"]), n)
                check(f"{pair} median", entry["medianNs"], median(entry["timesNs"]))
                if (
                    min(entry["timesNs"]) <= 0
                    or not 0 < entry["peakBytes"] <= data["limitMiB"] * 2**20
                ):
                    raise ValueError(f"{pair} invalid time or RSS")
            peaks = fresh[label]["peakSamplesBytes"]
            check(f"{pair} peak samples", len(peaks), data["trials"])
            if min(peaks) <= 0:
                raise ValueError(f"{pair} invalid RSS sample")
            check(f"{pair} peak", fresh[label]["peakBytes"], max(peaks))
        keys = ("medianNs", "peakBytes", "arithmeticOps")
        chosen = min(labels, key=lambda k: tuple(candidates[k][key] for key in keys))
        check(f"{pair} selection", selection["selected"], chosen)
        totals["choices"][chosen] += 1
        base = fresh["baseline"]
        for name, entry in (("shared", fresh["shared"]), ("selected", fresh[chosen])):
            outcome = optimization.classify(entry["medianNs"], base["medianNs"])
            totals[name][outcome] += 1
            check(
                f"{pair} {name}",
                row["vsBaseline"][name],
                {
                    "timeRatio": entry["medianNs"] / base["medianNs"],
                    "peakRatio": entry["peakBytes"] / base["peakBytes"],
                    "outcome": outcome,
                },
            )
    check("tuning summary", data["summary"], totals)
    control = data["negativeControl"]
    check("control selection", control["selected"], "exact")
    for label in labels:
        record = control["candidates"][label]
        check(f"control {label}", record["rejected"], "wrong result before timing")
        check(f"control {label} timed", "timesNs" in record, False)
    check(
        "control results", control["heldOutValues"], {k: [1] * 4 for k in ("python", "typescript")}
    )


def main():
    dev, challenge = load("risks"), load("stress")
    check("detector", dev["after"]["detectorSHA256"], challenge["detectorSHA256"])
    risk_panel("development", dev["before"], dev["after"], PAIRS)
    risk_panel("challenge", challenge, load("stress-regression"), PYTHON)
    rows = [json.loads(line) for line in (RESULTS / "programs.jsonl").read_text().splitlines()]
    arithmetic(rows, load("probes"), load("toolchains"))
    names, cases, expected, _ = kernels.study()
    check(
        "kernels",
        load("kernels"),
        {
            "order": names,
            "cases": cases,
            "expected": expected,
            "disagreements": {p: {"sourceValues": [], "targetValues": []} for p in PAIRS},
        },
    )
    certificates(load("replay"))
    schedules(load("tuning"))


if __name__ == "__main__":
    main()
    print("RQ1–RQ4 saved results are consistent. No toolchains or benchmarks were run.")
