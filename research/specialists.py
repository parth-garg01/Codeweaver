"""Fixed-budget specialist comparison on the previously scored arithmetic holdout."""

import ast
import json
import math
from functools import reduce
from itertools import combinations
from operator import or_
from pathlib import Path
from random import Random
from statistics import mean
from tempfile import TemporaryDirectory

from research import probes

from codeweaver.adaptive import rank
from codeweaver.float_probes import _events

TRIALS = 32
CANDIDATES = 10
LABELS = ("round-to-binary32", "lose-zero-sign", "flush-subnormal", "saturate")
BITS = {
    f"{site}:{label}": 1 << (5 * site + i) for site in range(5) for i, label in enumerate(LABELS)
}


def distances(rows):
    # Keys retain signed zero. Coordinates share the same discrete alphabet.
    values = {x.hex(): x for row in rows for x in row}
    order = sorted(values, key=lambda key: (values[key], math.copysign(1, values[key])))
    indices = {key: i for i, key in enumerate(order)}
    points = [(indices[x.hex()], indices[y.hex()]) for x, y in rows]
    return [[(x - a) ** 2 + (y - b) ** 2 for a, b in points] for x, y in points]


def fscs(matrix, rng):
    """Choose rows by a random start followed by ten-candidate maximin steps."""
    remaining = list(range(len(matrix)))
    chosen = [remaining.pop(rng.randrange(len(remaining)))]
    while len(chosen) < probes.BUDGET:
        candidates = rng.sample(remaining, min(len(remaining), CANDIDATES))
        pick = max(candidates, key=lambda i: min(matrix[i][j] for j in chosen))
        chosen.append(pick)
        remaining.remove(pick)
    return chosen


def optimum(masks, budget):
    """For checking only. A subset mask may always be replaced by a superset."""
    unique = set(masks)
    maximal = [m for m in unique if not any(m != n and m | n == n for n in unique)]
    # If fewer than budget maximal masks remain, extra calls cannot improve the union.
    size = min(len(maximal), budget)
    return max(reduce(or_, suite, 0).bit_count() for suite in combinations(maximal, size))


def exact(masks, budget):
    """Maximum modeled mutation coverage. Solver dependencies stay research-only."""
    import numpy as np
    from scipy.optimize import Bounds, LinearConstraint, milp

    universe = reduce(or_, masks, 0)
    bits = [1 << i for i in range(universe.bit_length()) if universe & (1 << i)]
    n, m = len(masks), len(bits)
    constraints = np.zeros((1 + m, n + m))
    constraints[0, :n] = 1
    for j, bit in enumerate(bits):
        constraints[1 + j, :n] = [-int(bool(mask & bit)) for mask in masks]
        constraints[1 + j, n + j] = 1
    result = milp(
        [0] * n + [-1] * m,
        integrality=1,
        bounds=Bounds(0, 1),
        constraints=LinearConstraint(constraints, [budget] + [-np.inf] * m, [budget] + [0] * m),
        options={"mip_rel_gap": 0},
    )
    if result.status != 0:
        raise ValueError(f"MILP failed to prove optimality: {result.message}")
    chosen = [i for i, x in enumerate(result.x[:n]) if x > 0.5]
    hits = reduce(or_, (masks[i] for i in chosen), 0).bit_count()
    if len(chosen) != budget or hits != optimum(masks, budget) or abs(hits + result.fun) > 1e-6:
        raise ValueError("incorrect maximum-coverage solution")
    return chosen


def modeled(expr, rows):
    node = ast.parse(expr, mode="eval").body
    return [_events(node, {"x": x, "y": y}) for x, y in rows]


def select(programs, rows):
    rng = Random(probes.SEED)
    matrix = distances(rows)
    for expr, _ in programs:
        labels = modeled(expr, rows)
        masks = [sum(BITS[k] for k in row) for row in labels]
        yield (
            {
                "adaptive": rank(rows, labels, probes.BUDGET),
                "milp": exact(masks, probes.BUDGET),
                "art": [fscs(matrix, rng) for _ in range(TRIALS)],
            },
            masks,
        )


def evaluate(suite, outcomes):
    if (
        len(suite) != probes.BUDGET
        or len(set(suite)) != probes.BUDGET
        or any(type(i) is not int or not 0 <= i < len(outcomes) for i in suite)
    ):
        raise ValueError("invalid four-call suite")
    hit = reduce(or_, (outcomes[i] for i in suite))
    return (hit & probes.MODELED).bit_count(), (hit & probes.MASKS[-1]).bit_count()


def score(choices, masks, results, previous):
    outcomes = [exposed for _, exposed, _ in results]
    if masks != [m & probes.MODELED for m in outcomes]:
        raise ValueError("modeled outcomes disagree with C")
    if choices["adaptive"] != previous["selected"]:
        raise ValueError("adaptive selection changed")
    adaptive = evaluate(choices["adaptive"], outcomes)
    if adaptive != (previous["modeled"], previous["operator"]):
        raise ValueError("adaptive detections changed")
    solved = evaluate(choices["milp"], outcomes)
    if adaptive[0] > solved[0] or solved[0] > previous["upper"]:
        raise ValueError("inconsistent coverage bounds")
    if len(choices["art"]) != TRIALS:
        raise ValueError("missing ART suites")
    art = [evaluate(s, outcomes) for s in choices["art"]]
    return {"adaptive": adaptive, "milp": solved, "art": [mean(x) for x in zip(*art, strict=True)]}


def summarize(records):
    summary = {}
    for i, name in enumerate(("modeled", "operator")):
        summary[name] = {
            "totals": {k: sum(r[k][i] for r in records) for k in ("adaptive", "milp", "art")},
            "pairedDelta": {
                k: probes.compare([r["adaptive"][i] - r[k][i] for r in records])
                for k in ("milp", "art")
            },
        }
    return summary


def run(folder):
    import numpy
    import scipy

    programs = list(probes.corpus(2 * probes.N))[probes.N :]
    rows = [list(r) for r in probes.pool()]
    # Finish selection before either the historical results or C outcomes are read.
    selections = list(select(programs, rows))
    previous = json.loads((probes.HERE / "results/adaptive-holdout.json").read_bytes())
    records = [
        score(choices, masks, results, prior)
        for (choices, masks), results, prior in zip(
            selections, probes.score(programs, rows, folder), previous["programs"], strict=True
        )
    ]
    return {
        "numpy": numpy.__version__,
        "scipy": scipy.__version__,
        "seed": probes.SEED,
        "trials": TRIALS,
        "candidates": CANDIDATES,
        "budget": probes.BUDGET,
        "pool": len(rows),
        "summary": summarize(records),
        "programs": [
            {"exactRows": choices["milp"], "hits": record}
            for (choices, _), record in zip(selections, records, strict=True)
        ],
    }


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        print(json.dumps(run(Path(tmp)), separators=(",", ":")))
