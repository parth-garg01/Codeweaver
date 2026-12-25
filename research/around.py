"""Recompute witness-neighborhood comparisons on the third frozen CoTran block."""

import json
import math
from collections import Counter
from pathlib import Path

from research.discovery import CAPS, load, paired, score

from codeweaver.adaptive import around


def analyze():
    previous = {r["task"] for name in ("external", "expanded") for r in load(name)}
    block = load("remaining")
    frozen = json.loads((Path(__file__).parent / "external/remaining.json").read_bytes())
    for row, pin in zip(block, frozen, strict=True):
        if row["task"] in previous or any(row[k] != pin[k] for k in ("task", "line", "log")):
            raise ValueError("overlapping or substituted task")
        previous.add(row["task"])
    records = []
    for row in block:
        if row["status"] != "confirmed":
            continue
        base = score(row)
        anchor = list(map(int, row["input"].split()))
        rows = [list(map(int, p[0].split())) for p in row["probes"]]
        scales = [max(1, max(c) - min(c)) for c in zip(anchor, *rows, strict=True)]

        def distances(r, anchor=anchor, scales=scales):
            return sum(
                ((x - y) / scale) ** 2 for x, y, scale in zip(anchor, r, scales, strict=True)
            )

        base["orders"]["nearest"] = sorted(
            range(16), key=lambda i, rows=rows, distance=distances: distance(rows[i])
        )
        base["orders"]["around"] = around(rows, anchor, 16)
        for name in ("nearest", "around"):
            base["first"][name] = next(
                (j for j, i in enumerate(base["orders"][name], 1) if i in base["hits"]), None
            )
        records.append(base)
    totals = {
        m: [sum((r["first"][m] or math.inf) <= k for r in records) for k in CAPS]
        for m in records[0]["first"]
    }
    totals["uniformExpected"] = [
        sum(1 - math.comb(16 - len(r["hits"]), k) / math.comb(16, k) for r in records) for k in CAPS
    ]
    return {
        "status": Counter(r["status"] for r in block),
        "caps": CAPS,
        "totals": totals,
        "errors": sum(len(r["errors"]) for r in records),
        "hits": sum(len(r["hits"]) for r in records),
        "hitHistogram": Counter(len(r["hits"]) for r in records),
        "primary": paired(records, "around", "diversity", CAPS, 4),
        "records": records,
    }


if __name__ == "__main__":
    print(json.dumps(analyze(), separators=(",", ":")))
