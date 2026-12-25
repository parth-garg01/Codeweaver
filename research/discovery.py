"""Score locked CoTran probes and paired repository outcomes without executing code."""

import argparse
import json
import math
import random
import statistics
from pathlib import Path

from research.external.corpus import same
from research.external.expand import pool
from research.oss.corpus import FILES
from research.probes import compare

from codeweaver.adaptive import _plan

RESULTS = Path(__file__).with_name("results")
CAPS = (1, 2, 4, 8, 16)


def load(name):
    return json.loads((RESULTS / f"{name}.json").read_bytes())["records"]


def holm(ps):
    adjusted = {}
    previous = 0
    for i, key in enumerate(sorted(ps, key=ps.get)):
        previous = min(1, max(previous, (len(ps) - i) * ps[key]))
        adjusted[key] = previous
    return adjusted


def power(n, discordance=0.30, win_share=0.75):
    """Unconditional power of two-sided exact sign test, binomial discordances."""
    total = 0
    for d in range(1, n + 1):
        probability = math.comb(n, d) * discordance**d * (1 - discordance) ** (n - d)
        tail = 0
        for j in range((d // 2) + 1):
            tail += math.comb(d, j) / 2**d
            if 2 * tail > 0.05:
                break
            total += (
                probability
                * math.comb(d, j)
                * (
                    win_share**j * (1 - win_share) ** (d - j)
                    + (1 - win_share) ** j * win_share ** (d - j)
                )
            )
    return total


def fscs(rows, seed):
    rng = random.Random(seed)
    rest = list(range(len(rows)))
    order = [rest.pop(rng.randrange(len(rest)))]

    def distance(i):
        return min(math.dist(rows[i], rows[j]) for j in order)

    while rest:
        pick = max(rng.sample(rest, min(10, len(rest))), key=distance)
        order.append(pick)
        rest.remove(pick)
    return order


def score(r):
    a, b = r["observed"]
    if not (same(a, r["expected"]) and same(b, r["wrong"]) and not same(a, b)):
        raise ValueError("unconfirmed witness")
    texts, a, b = zip(*r["probes"], strict=True)
    if list(texts) != pool(r["input"], r["line"]):
        raise ValueError("pool changed")
    rows = [list(map(int, t.split())) for t in texts]
    pairs = {}
    hits = []
    errors = []
    for i, (x, y) in enumerate(zip(a, b, strict=True)):
        if not isinstance(x, str) or not isinstance(y, str):
            errors.append(i)
            pairs[tuple(rows[i])] = (None, None)
        else:
            equal = same(x, y)
            if not equal:
                hits.append(i)
            pairs[tuple(rows[i])] = (x, x if equal else y)
    if len(pairs) != 16:
        raise ValueError("duplicate input")

    def plan(callback=None):
        return _plan(rows, [set() for _ in rows], 16, [], None, callback)[0]

    orders = {
        "online": plan(lambda row: pairs[tuple(row)]),
        "diversity": plan(),
        "fscs": fscs(rows, 241226 + r["line"]),
    }
    first = {
        k: next((i + 1 for i, pick in enumerate(seq) if pick in hits), None)
        for k, seq in orders.items()
    }
    return {"task": r["task"], "hits": hits, "errors": errors, "orders": orders, "first": first}


def paired(records, method, baseline, caps, primary=None):
    rows = {}
    for cap in caps:
        rows[cap] = compare(
            [
                int((r["first"][method] or math.inf) <= cap)
                - int((r["first"][baseline] or math.inf) <= cap)
                for r in records
            ]
        )
    for k, p in holm({k: r["signP"] for k, r in rows.items() if k != primary}).items():
        rows[k]["holmP"] = p
    return rows


def projects():
    def rates(name):
        counts = {}
        for row in load(name):
            if "function" in row:
                continue
            repo = FILES[row["file"]]["repo"]
            counts.setdefault(repo, []).append(row["status"] in ("passed", "passed with warnings"))
        return {k: statistics.mean(v) for k, v in counts.items()}

    a, b = rates("oss"), rates("oss-final")
    return {"before": a, "after": b, "equalProjectWeight": compare([b[k] - a[k] for k in a])}


def report(expanded=None):
    original = {r["task"] for r in load("external") if r["status"] == "confirmed"}
    data = load("expanded") if expanded is None else json.loads(expanded.read_bytes())["records"]
    frozen = json.loads(Path(__file__).with_name("external").joinpath("expanded.json").read_bytes())
    if (
        len(original) != 50
        or len({r["task"] for r in data} - original) != 110
        or [[r[k] for k in ("task", "log", "line")] for r in data]
        != [[r[k] for k in ("task", "log", "line")] for r in frozen]
    ):
        raise ValueError("panel identity changed")
    records = [score(r) for r in data if r["status"] == "confirmed"]
    totals = {
        name: [sum((r["first"][name] or math.inf) <= k for r in records) for k in CAPS]
        for name in records[0]["first"]
    }
    totals["uniformExpected"] = [
        sum(1 - math.comb(16 - len(r["hits"]), k) / math.comb(16, k) for r in records) for k in CAPS
    ]
    return {
        "caps": CAPS,
        "total": len(records),
        "detections": totals,
        "failedProbes": sum(len(r["errors"]) for r in records),
        "differentProbes": sum(len(r["hits"]) for r in records),
        "onlineMinusDiversity": paired(records, "online", "diversity", CAPS, 4),
        "powerAt30PctDiscordance15PointGain": power(len(records)),
        "wholeFileComparison": projects(),
        "records": records,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expanded", type=Path, help="replace just the additional panel")
    print(json.dumps(report(parser.parse_args().expanded), separators=(",", ":")))
