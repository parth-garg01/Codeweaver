"""Fixed-budget evaluation. Run from the repository root with PYTHONPATH=src:."""

import json
import math
import random
import statistics
import struct
import subprocess
import sys
import tempfile
from functools import reduce
from itertools import product
from operator import or_
from pathlib import Path
from time import perf_counter_ns

from codeweaver.float_probes import select

HERE = Path(__file__).resolve().parent
SEED = 241226
N = 1000
BUDGET = 4
FAMILIES = ["binary32", "zeroSign", "subnormal", "saturation", "operator"]
MASKS = [sum(1 << (i * 5 + j) for i in range(5)) for j in range(5)]
MODELED = sum(MASKS[:4])
MAX = sys.float_info.max
FIXED = [(0.0, -0.0), (5e-324, 1.0), (MAX, 2.0), (1.0, 0.1)]


def corpus(count=N):
    rng = random.Random(SEED)
    seen = set()
    while len(seen) < count:

        def tree(n, instructions):
            if not n:
                i = rng.randrange(2)
                return "xy"[i], i
            split = rng.randrange(n)
            a, left = tree(split, instructions)
            b, right = tree(n - 1 - split, instructions)
            op = rng.choice("+-*")
            instructions.append(f"{op} {left} {right}")
            return f"({a} {op} {b})", 1 + len(instructions)

        instructions = []
        expr, _ = tree(5, instructions)
        if expr not in seen and "x" in expr and "y" in expr:
            seen.add(expr)
            yield expr, " ".join(instructions)


def bits(row):
    return int.from_bytes(struct.pack(">dd", *row))


def pool():
    # Match the frozen selector's two-input domain including both signs of zero.
    fills = (0.0, -0.0, 1.0, -1.0, 2.0, MAX)
    edges = (
        0.0,
        -0.0,
        1.0,
        -1.0,
        0.1,
        0.5,
        2.0,
        5e-324,
        -5e-324,
        sys.float_info.min,
        MAX,
        -MAX,
        math.nextafter(1.0, 2.0),
        2.0**-53,
    )
    rows = {}
    for fill, slot, v in product(fills, range(2), edges):
        pair = (v, fill) if slot == 0 else (fill, v)
        rows[bits(pair)] = pair
    return list(rows.values())


def score(programs, rows, folder):
    exe = folder / "score"
    subprocess.run(
        [
            "cc",
            "-std=c11",
            "-O2",
            "-ffp-contract=off",
            str(HERE / "mutants.c"),
            "-lm",
            "-o",
            str(exe),
        ],
        check=True,
    )
    data = [str(len(rows)), *(f"{x.hex()} {y.hex()}" for x, y in rows), *(p for _, p in programs)]
    raw = subprocess.run(
        [str(exe)], input="\n".join(data), capture_output=True, text=True, check=True
    )
    lines = raw.stdout.splitlines()
    if len(lines) != len(programs) * len(rows):
        raise RuntimeError("incomplete C evaluation")
    for i in range(0, len(lines), len(rows)):
        yield [
            (int(a, 16), int(b, 16), value)
            for a, b, value in (line.split() for line in lines[i : i + len(rows)])
        ]


def greedy(masks):
    chosen = []
    covered = 0
    for _ in range(BUDGET):
        i = max(range(len(masks)), key=lambda j: (masks[j] & ~covered).bit_count())
        if not masks[i] & ~covered:
            break
        covered |= masks[i]
        chosen.append(i)
    return chosen


def diverse(rows):
    keys = [bits(row) for row in rows]
    chosen = [keys.index(bits((1.0, 1.0)))]
    while len(chosen) < BUDGET:
        chosen.append(
            max(
                range(len(rows)), key=lambda j: min((keys[j] ^ keys[i]).bit_count() for i in chosen)
            )
        )
    return chosen


def expected(masks, bit):
    """Probability of including at least one killing input without replacement."""
    n = len(masks)
    misses = sum(not (m & bit) for m in masks)
    return 1 - math.comb(misses, BUDGET) / math.comb(n, BUDGET)


def counts(mask):
    return [(mask & family).bit_count() for family in MASKS]


def evaluate(programs, tmp):
    src = tmp / "src"
    src.mkdir()
    rows = pool()
    ids = {bits(row): i for i, row in enumerate(rows)}
    fixed = [ids[bits(r)] for r in FIXED]
    maximin = diverse(rows)
    for (expr, _), results in zip(programs, score(programs, rows, tmp), strict=True):
        (src / "lib.py").write_text(f"def score(x: float, y: float) -> float:\n    return {expr}\n")
        start = perf_counter_ns()
        selected = select(src, "python", "score", [])["added"][:BUDGET]
        ns = perf_counter_ns() - start
        local, exposed, _ = zip(*results, strict=True)
        chosen = [ids[bits(r)] for r in selected]
        # Confirm the C scorer independently reproduces the selection, including ties.
        oracle = greedy([mask & MODELED for mask in exposed]) or [0]
        if chosen != oracle:
            raise RuntimeError(
                f"selector disagrees with independent scorer on {expr}: {chosen} vs {oracle}"
            )
        suites = {
            "guided": chosen,
            "fixed": fixed,
            "diverse": maximin,
            "local": greedy([mask & MODELED for mask in local]),
        }
        # An equal cap applies to each method. Keep early stops visible.
        detected = {
            k: counts(reduce(or_, (exposed[i] for i in suite), 0)) for k, suite in suites.items()
        }
        detected["uniform"] = [
            sum(expected(exposed, 1 << (5 * i + j)) for i in range(5)) for j in range(5)
        ]
        yield {
            "expr": expr,
            "ns": ns,
            "selected": chosen,
            "local": suites["local"],
            "reachable": counts(reduce(or_, exposed)),
            "hits": detected,
        }


def compare(deltas):
    """Paired percentile bootstrap on programs, with an exact two-sided sign test."""
    rng = random.Random(SEED)
    samples = sorted(sum(rng.choices(deltas, k=len(deltas))) / len(deltas) for _ in range(5000))
    wins, losses = sum(x > 1e-10 for x in deltas), sum(x < -1e-10 for x in deltas)
    n = wins + losses
    p = min(1.0, 2 * sum(math.comb(n, j) for j in range(min(wins, losses) + 1)) / (2**n))
    return {
        "meanDelta": statistics.mean(deltas),
        "ci95": [samples[125], samples[4874]],
        "wins": wins,
        "losses": losses,
        "ties": len(deltas) - n,
        "signP": p,
    }


def summarize(records):
    def totals(arrays):
        return [sum(col) for col in zip(*arrays, strict=True)]

    methods = list(records[0]["hits"])
    diffs = {
        method: compare(
            [sum(row["hits"]["guided"][:4]) - sum(row["hits"][method][:4]) for row in records]
        )
        for method in methods
        if method != "guided"
    }
    return {
        "programs": len(records),
        "pool": len(pool()),
        "budget": BUDGET,
        "seed": SEED,
        "families": FAMILIES,
        "faultsPerFamily": len(records) * 5,
        "reachable": totals(r["reachable"] for r in records),
        "detected": {m: totals(r["hits"][m] for r in records) for m in methods},
        "guidedCalls": sum(len(r["selected"]) for r in records),
        "localCalls": sum(len(r["local"]) for r in records),
        "medianGuidedNs": statistics.median(r["ns"] for r in records),
        "modeledDifferencesPerProgram": diffs,
    }


def main():
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        rows = list(evaluate(list(corpus()), Path(tmp)))
    summary = summarize(rows)
    (out / "programs.jsonl").write_text(
        "".join(json.dumps(row, separators=(",", ":")) + "\n" for row in rows)
    )
    (out / "probes.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
