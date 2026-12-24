"""Post hoc RQ2 sensitivity to early stopping. Reuse the frozen scored prefixes."""

import json
import math
from fractions import Fraction
from functools import reduce
from operator import or_
from pathlib import Path
from tempfile import TemporaryDirectory

from research import probes


def extra_hits(masks, prefix, budget):
    """Expected new detections from uniform draws among the remaining distinct rows."""
    chosen = set(prefix)
    if len(chosen) != len(prefix) or not chosen <= set(range(len(masks))):
        raise ValueError("invalid row indices")
    if not len(prefix) <= budget <= len(masks):
        raise ValueError("invalid budget")
    draws = budget - len(prefix)
    covered = reduce(or_, (masks[i] for i in prefix), 0)
    unseen = reduce(or_, masks) & ~covered
    remaining = len(masks) - len(prefix)
    ways = math.comb(remaining, draws)
    hits = 0
    while unseen:
        bit = unseen & -unseen
        # A missed fault has no killing row in the prefix.
        kills = sum(bool(mask & bit) for mask in masks)
        hits += ways - math.comb(remaining - kills, draws)
        unseen ^= bit
    return Fraction(hits, ways)


def analyze(records, programs, scores):
    totals = {}
    for row, (expr, _), scored in zip(records, programs, scores, strict=True):
        masks = [exposed for _, exposed, _ in scored]
        if row["expr"] != expr or row["reachable"] != probes.counts(reduce(or_, masks)):
            raise ValueError(f"corpus or scorer mismatch for {expr}")
        for method, key in (("guided", "selected"), ("local", "local")):
            prefix = row[key]
            covered = reduce(or_, (masks[i] for i in prefix), 0)
            if probes.counts(covered) != row["hits"][method]:
                raise ValueError(f"incorrect {method} prefix coverage for {expr}")
            entry = totals.setdefault(
                method, {"earlyStops": 0, "unusedCalls": 0, "modeled": 0, "operator": 0}
            )
            entry["modeled"] += (covered & probes.MODELED).bit_count()
            entry["operator"] += (covered & probes.MASKS[-1]).bit_count()
            if len(prefix) < probes.BUDGET:
                entry["earlyStops"] += 1
                entry["unusedCalls"] += probes.BUDGET - len(prefix)
                for name, group in (("modeled", probes.MODELED), ("operator", probes.MASKS[-1])):
                    entry[name] += extra_hits([m & group for m in masks], prefix, probes.BUDGET)
    for entry in totals.values():
        entry["expectedModeled"] = float(entry.pop("modeled"))
        entry["expectedOperator"] = float(entry.pop("operator"))
    return totals


def main():
    rows = (probes.HERE / "results/programs.jsonl").read_text().splitlines()
    programs = list(probes.corpus())
    with TemporaryDirectory() as tmp:
        scores = probes.score(programs, probes.pool(), Path(tmp))
        totals = analyze(map(json.loads, rows), programs, scores)
    print(json.dumps(totals, indent=2))


if __name__ == "__main__":
    main()
