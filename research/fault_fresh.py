"""Score learned hints against rebuilt historical translators on disjoint inputs."""

import json
from dataclasses import replace
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

from research.comparison.build import build
from research.comparison.check import check
from research.comparison.corpus import DEFECTS
from research.comparison.drivers import execute

from codeweaver.fault_models import learn, predictor

VALUES = (-2147483647, -2000000000, -512, -13, 9, 400, 1500000000, 2147483646)
FRESH = {
    "score": tuple(product(VALUES, repeat=2)),
    "rounded": tuple((i / 4,) for i in range(32, 96)),
}


def evaluate(data, folder):
    check(data)
    for sample in DEFECTS:
        if sample.function not in FRESH:
            continue
        fresh = replace(sample, rows=FRESH[sample.function])
        if set(fresh.rows) & set(sample.rows) or len(set(fresh.rows)) != 64:
            raise ValueError("invalid holdout")
        base = folder / sample.function
        parent = build(base, fresh)
        indices = range(len(fresh.rows))
        with execute(base / "source", fresh, fresh.source) as original:
            expected = [original(i) for i in indices]
        for target in sample.targets:
            prior = next(
                r
                for r in data["routes"]
                if r["function"] == sample.function and r["target"] == target
            )
            if prior["parent"] != parent:
                raise ValueError("changed revision")
            domain = "integer" if sample.function == "score" else "binary64"
            route = base / f"{target}.json", sample.source, target, domain
            rows = [list(r) for r in sample.rows]
            report = learn(*route, rows, [i in prior["differentRows"] for i in range(len(rows))])
            predict = predictor(*route, len(rows[0]))
            marked = [i for i, row in enumerate(fresh.rows) if predict(list(row))]
            with execute(base / "before" / target, fresh, target) as buggy:
                failed = [i for i in indices if expected[i] != buggy(i)]
            with execute(base / "after" / target, fresh, target) as fixed:
                if [fixed(i) for i in indices] != expected:
                    raise ValueError(f"fix failed for {sample.function} to {target}")
            yield {
                "function": sample.function,
                "target": target,
                "rules": report["rules"],
                "predicted": marked,
                "failed": failed,
                "truePositives": len(set(marked) & set(failed)),
                "falsePositives": len(set(marked) - set(failed)),
                "misses": len(set(failed) - set(marked)),
                "fixedMatches": len(expected),
            }


if __name__ == "__main__":
    file = Path(__file__).with_name("results") / "comparison.json"
    with TemporaryDirectory() as tmp:
        print(json.dumps(list(evaluate(json.loads(file.read_bytes()), Path(tmp))), indent=2))
