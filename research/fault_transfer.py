"""Cross-fit numeric hints on real historical observations, outside the timing panel."""

import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

from research.comparison.check import SEEDS, check
from research.comparison.corpus import DEFECTS

from codeweaver.fault_models import learn, predictor


def split(rows, differing, seed, route):
    indices = list(range(len(rows)))
    Random(seed).shuffle(indices)
    n = len(rows) // 2
    train, test = indices[:n], indices[n:]
    report = learn(*route, [rows[i] for i in train], [i in differing for i in train])
    predict = predictor(*route, len(rows[0]))
    marked = {i for i in test if predict(rows[i])}
    positives = set(test) & differing
    return {
        "seed": seed,
        "rules": [r["predicate"] for r in report["rules"]],
        "truePositives": len(marked & positives),
        "falsePositives": len(marked - positives),
        "misses": len(positives - marked),
    }


def analyze(data, folder):
    check(data)
    records = []
    for run in data["routes"]:
        name = run["function"]
        if name not in ("score", "rounded"):
            continue
        domain = "integer" if name == "score" else "binary64"
        rows = [list(r) for r in next(d for d in DEFECTS if d.function == name).rows]
        trials = []
        for seed in SEEDS:
            model = folder / f"{name}-{run['target']}-{seed}.json"
            route = model, run["source"], run["target"], domain
            trials.append(split(rows, set(run["differentRows"]), seed, route))
        records.append(
            {
                "function": name,
                "source": run["source"],
                "target": run["target"],
                "active": sum(bool(t["rules"]) for t in trials),
                "totals": {
                    k: sum(t[k] for t in trials)
                    for k in ("truePositives", "falsePositives", "misses")
                },
                "trials": trials,
            }
        )
    return records


if __name__ == "__main__":
    file = Path(__file__).with_name("results") / "comparison.json"
    with TemporaryDirectory() as tmp:
        print(json.dumps(analyze(json.loads(file.read_bytes()), Path(tmp)), separators=(",", ":")))
