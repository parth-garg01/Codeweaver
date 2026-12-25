"""Post hoc check of parity direction and a distance-based baseline on real tasks."""

import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

from research import probes, specialists
from research.external.corpus import GROUP
from research.external.transfer import evaluate, summarize, valid, validate


def art(test, line):
    pairs = valid(test)
    rows = [row for row, _ in pairs]
    # Rank coordinates on their common integer alphabet, including unary tasks.
    ranks = {v: i for i, v in enumerate(sorted({x for row in rows for x in row}))}
    distances = [
        [sum((ranks[x] - ranks[y]) ** 2 for x, y in zip(a, b, strict=True)) for b in rows]
        for a in rows
    ]
    rng = Random(probes.SEED + line)
    suites = [specialists.fscs(distances, rng) for _ in range(specialists.TRIALS)]
    return {
        "first": sum(pairs[s[0]][1] for s in suites) / len(suites),
        "four": sum(any(pairs[i][1] for i in s) for s in suites) / len(suites),
    }


def analyze(data):
    validate(data)
    chosen = [r for r in data["records"] if r["status"] == "confirmed" and r["line"] in GROUP]
    reverse = [dict(r, test=r["calibration"], calibration=r["test"]) for r in chosen]
    result = {}
    for key, panel in (("original", chosen), ("reversed", reverse)):
        with TemporaryDirectory() as tmp:
            records = evaluate(panel, Path(tmp))
        totals = summarize(records)
        for rec, task in zip(records, panel, strict=True):
            rec["art"] = art(task["test"], task["line"])
        totals["art"] = {k: sum(r["art"][k] for r in records) for k in ("first", "four")}
        result[key] = {"total": totals, "results": records}
    return result


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1] / "results"
    print(
        json.dumps(
            analyze(json.loads((root / "external.json").read_bytes())), separators=(",", ":")
        )
    )
