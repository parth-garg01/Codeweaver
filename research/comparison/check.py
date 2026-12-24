"""Offline consistency checks. Never execute recorded inputs or translated code."""

import argparse
import json
import math
from pathlib import Path
from random import Random

from .__main__ import LIMIT_NS, METHODS, SEEDS, summarize
from .corpus import DEFECTS

PARENTS = {
    "score": "d0bef2a7fec7c3473a0406e367125e31d4292c33",
    "size": "aee2dcd96172a6ca6f960b8d951c10f819b34ba2",
    "rewrite": "263213d6ecc158a80eefbf8f8a84565c3d829474",
    "rounded": "214c05fb024eb3ac9ff44f439106040c83480a76",
}


def different(function, target, row):
    """Predict results from the pre-fix rules only on the frozen pool."""
    if function == "score":
        return not -(2**31) <= sum(row) < 2**31
    if function == "size":
        x = row[0]
        length = len(x.encode()) if target in ("c", "cpp") else len(x.encode("utf-16-le")) // 2
        return length != len(x)
    if function == "rounded":
        return round(row[0]) != math.floor(row[0] + 0.5)
    if function == "rewrite":
        text, old, new = row
        # JavaScript $& interpolates the match. Only the first occurrence changes.
        before = text.replace(old, old if new == "$&" else new, 1).replace("-", "_", 1)
        return before != text.replace(old, new).replace("-", "_")
    raise ValueError("unknown fixture")


def check_trial(trial, differing):
    rows = trial["rows"]
    elapsed = trial["elapsedNs"]
    if (
        type(elapsed) is not int
        or elapsed <= 0
        or any(type(i) is not int or not 0 <= i < 64 for i in rows)
    ):
        raise ValueError("invalid trial")
    if any(i in differing for i in rows[:-1]):
        raise ValueError("continued after first failure")
    if trial["method"] == "shuffled":
        order = list(range(64))
        Random(trial["seed"]).shuffle(order)
        if rows != order[: len(rows)]:
            raise ValueError("incorrectly shuffled control")
    overdue = elapsed > LIMIT_NS
    hit = bool(rows and rows[-1] in differing and not overdue)
    if trial["overdue"] is not overdue or trial["hit"] is not hit:
        raise ValueError("deadline or detection mismatch")


def check(data):
    if data["limitNs"] != LIMIT_NS:
        raise ValueError("different budget")
    expected = [(d, t) for d in DEFECTS for t in d.targets]
    for route, (d, target) in zip(data["routes"], expected, strict=True):
        differing = [i for i, row in enumerate(d.rows) if different(d.function, target, row)]
        if (
            (route["source"], route["target"], route["function"]) != (d.source, target, d.function)
            or route["parent"] != PARENTS[d.function]
            or route["fix"] != d.fixed
            or route["differentRows"] != differing
            or route["fixedMatches"] != len(d.rows)
        ):
            raise ValueError("historical route mismatch")
        schedule = [
            (seed, METHODS[(i + j) % len(METHODS)])
            for i, seed in enumerate(SEEDS)
            for j in range(len(METHODS))
        ]
        for trial, pair in zip(route["trials"], schedule, strict=True):
            if (trial["seed"], trial["method"]) != pair:
                raise ValueError("missing or unordered trial")
            check_trial(trial, differing)
    if data["summary"] != summarize(data["routes"]):
        raise ValueError("inconsistent summary")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    args = parser.parse_args()
    check(json.loads(args.record.read_text()))
    print("Historical routes, paired trials, detection decisions and totals agree.")
