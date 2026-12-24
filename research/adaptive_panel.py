"""Check preservation against the frozen program rows with a separate C scorer."""

import json
from functools import reduce
from operator import or_
from pathlib import Path
from tempfile import TemporaryDirectory

from research.probes import BUDGET, HERE, MODELED, bits, corpus, counts, pool, score

from codeweaver.float_probes import select


def panel(folder):
    saved = (HERE / "results/programs.jsonl").read_text().splitlines()
    return evaluate(folder, list(corpus()), map(json.loads, saved))


def evaluate(folder, programs, baseline):
    rows = pool()
    ids = {bits(row): i for i, row in enumerate(rows)}
    root = folder / "src"
    root.mkdir()
    records = []
    for prior, (expr, _), results in zip(
        baseline, programs, score(programs, rows, folder), strict=True
    ):
        if prior["expr"] != expr:
            raise ValueError("frozen corpus changed")
        (root / "lib.py").write_text(
            f"def score(x: float, y: float) -> float:\n    return {expr}\n"
        )
        plan = select(root, "python", "score", [], adaptive_budget=BUDGET)
        picks = [ids[bits(r)] for r in plan["added"]]
        if len(set(picks)) != BUDGET:
            raise ValueError("unexpected budget")
        old = reduce(or_, (results[i][1] for i in prior["selected"]), 0)
        new = reduce(or_, (results[i][1] for i in picks), 0)
        detail = plan["adaptive"]
        if (
            counts(old) != prior["hits"]["guided"]
            or old & MODELED & ~new
            or (new & MODELED).bit_count() != detail["coveredCount"]
            or detail["coveredCount"] > detail["optimumUpperBound"]
        ):
            raise ValueError(f"inconsistent coverage on {expr}")
        records.append(
            {
                "selected": picks,
                "modeled": (new & MODELED).bit_count(),
                "upper": detail["optimumUpperBound"],
                "operator": counts(new)[-1],
                "operatorGained": (new & ~old & ~MODELED).bit_count(),
                "operatorLost": (old & ~new & ~MODELED).bit_count(),
            }
        )
    return {
        "totals": {key: sum(r[key] for r in records) for key in records[0] if key != "selected"},
        "optimalModeledSuites": sum(r["modeled"] == r["upper"] for r in records),
        "programs": records,
    }


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        print(json.dumps(panel(Path(tmp)), separators=(",", ":")))
