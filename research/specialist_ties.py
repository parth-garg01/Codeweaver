"""Post hoc diagnostic only. Operator outcomes are deliberately visible here."""

import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from research import probes
from research.specialists import evaluate


def bounds(outcomes, budget):
    """Enumerate reachable unions for exactly budget distinct input rows."""
    unions = [{0}] + [set() for _ in range(budget)]
    for mask, repeats in Counter(outcomes).items():
        # Descend so no masks just added for this group can be used again.
        for size in reversed(range(budget)):
            extended = {prior | mask for prior in unions[size]}
            for count in range(1, min(budget - size, repeats) + 1):
                unions[size + count].update(extended)
    best = max((hit & probes.MODELED).bit_count() for hit in unions[budget])
    operators = [
        (hit & probes.MASKS[-1]).bit_count()
        for hit in unions[budget]
        if (hit & probes.MODELED).bit_count() == best
    ]
    return best, min(operators), max(operators)


def analyze(data, folder):
    programs = list(probes.corpus(2 * probes.N))[probes.N :]
    ranges = []
    for rec, results in zip(
        data["programs"], probes.score(programs, probes.pool(), folder), strict=True
    ):
        outcomes = [exposed for _, exposed, _ in results]
        optimum, low, high = bounds(outcomes, probes.BUDGET)
        coverage, actual = evaluate(rec["exactRows"], outcomes)
        if (
            coverage != optimum
            or not low <= actual <= high
            or rec["hits"]["milp"] != [coverage, actual]
        ):
            raise ValueError("optimality cross-check failed")
        ranges.append([low, high])
    return {
        "ambiguous": sum(a != b for a, b in ranges),
        "minimum": sum(a for a, _ in ranges),
        "maximum": sum(b for _, b in ranges),
        "ranges": ranges,
    }


if __name__ == "__main__":
    saved = json.loads((probes.HERE / "results/specialists.json").read_bytes())
    with TemporaryDirectory() as tmp:
        print(json.dumps(analyze(saved, Path(tmp)), separators=(",", ":")))
