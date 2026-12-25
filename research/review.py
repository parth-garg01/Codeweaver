"""Prepare a blinded output review and measure agreement from two completed files."""

import argparse
import csv
import json
import random
from collections import Counter
from pathlib import Path

from research.discovery import load
from research.external.corpus import same

LABELS = ("A", "B", "both", "neither", "uncertain")


def panel():
    rows = [
        r for name in ("external", "expanded") for r in load(name) if r["status"] == "confirmed"
    ]
    rng = random.Random(241226)
    rng.shuffle(rows)
    result = []
    for i, row in enumerate(rows):
        a, b = row["observed"]
        if not (same(a, row["expected"]) and same(b, row["wrong"]) and not same(a, b)):
            raise ValueError("unconfirmed witness")
        if rng.getrandbits(1):
            a, b = b, a
        result.append(
            {
                "id": f"W{i + 1:03d}",
                "problem": row["task"],
                "input": row["input"],
                "reference": row["expected"],
                "A": a,
                "B": b,
            }
        )
    return result


def prepare(folder):
    rows = panel()
    folder.mkdir()
    (folder / "cases.json").write_text(json.dumps(rows, indent=2) + "\n")
    for i in (1, 2):
        with (folder / f"reviewer{i}.csv").open("x", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(["id", "label", "reason"])
            writer.writerows((r["id"], "", "") for r in rows)


def labels(path, ids):
    values = {}
    with path.open(newline="") as stream:
        for row in csv.DictReader(stream):
            k = row["id"]
            if k in values or row["label"] not in LABELS or not row["reason"].strip():
                raise ValueError(f"duplicate, incomplete or invalid label for {k}")
            values[k] = row["label"]
    if values.keys() != ids:
        raise ValueError("review panel changed")
    return values


def agreement(a, b):
    counts = Counter(a.values()), Counter(b.values())
    diff = sorted(k for k in a if a[k] != b[k])
    observed = 1 - len(diff) / len(a)
    chance = sum(counts[0][v] * counts[1][v] for v in LABELS) / len(a) ** 2
    return {
        "n": len(a),
        "counts": counts,
        "agreement": observed,
        "disputed": diff,
        "kappa": (observed - chance) / (1 - chance) if chance != 1 else None,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--score", action="store_true")
    args = parser.parse_args()
    if args.score:
        if json.loads((args.folder / "cases.json").read_text()) != panel():
            parser.error("changed review inputs")
        ids = {r["id"] for r in panel()}
        print(
            json.dumps(
                agreement(*(labels(args.folder / f"reviewer{i}.csv", ids) for i in (1, 2))),
                indent=2,
            )
        )
    else:
        prepare(args.folder)
