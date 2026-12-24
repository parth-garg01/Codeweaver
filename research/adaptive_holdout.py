"""Test the frozen selector on the next 1,000 expressions in the generator stream."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from research import adaptive_panel, probes
from research.sensitivity import extra_hits


def holdout(folder):
    programs = list(probes.corpus(2 * probes.N))[probes.N :]
    known = {
        json.loads(line)["expr"]
        for line in (probes.HERE / "results/programs.jsonl").read_text().splitlines()
    }
    if any(expr in known for expr, _ in programs):
        raise ValueError("holdout overlaps development expressions")
    old, new = folder / "original", folder / "adaptive"
    old.mkdir()
    new.mkdir()
    baseline = list(probes.evaluate(programs, old))
    result = adaptive_panel.evaluate(new, programs, baseline)
    changes = {name: [] for name in ("guided", "completed", "fixed", "diverse")}
    modeled = []
    for prior, adaptive, outcomes in zip(
        baseline, result["programs"], probes.score(programs, probes.pool(), folder), strict=True
    ):
        masks = [mask & probes.MASKS[-1] for _, mask, _ in outcomes]
        operator = {name: prior["hits"][name][-1] for name in ("guided", "fixed", "diverse")}
        operator["completed"] = operator["guided"] + float(
            extra_hits(masks, prior["selected"], probes.BUDGET)
        )
        for name, hits in operator.items():
            changes[name].append(adaptive["operator"] - hits)
        greedy = sum(prior["hits"]["guided"][:4])
        modeled.append(adaptive["modeled"] - greedy)
        adaptive.update(greedyModeled=greedy, operatorBaselines=operator)
    return {
        "greedyCalls": sum(len(row["selected"]) for row in baseline),
        "poolDetectable": [
            sum(column) for column in zip(*(row["reachable"] for row in baseline), strict=True)
        ],
        "modeledDelta": probes.compare(modeled),
        "operatorDelta": {name: probes.compare(delta) for name, delta in changes.items()},
        **result,
    }


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        print(json.dumps(holdout(Path(tmp)), separators=(",", ":")))
