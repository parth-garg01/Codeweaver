"""Cross-family transfer. Only calibration observations enter the learner."""

import json
from collections import Counter
from math import comb
from pathlib import Path
from tempfile import TemporaryDirectory

from research.external.__main__ import split
from research.external.corpus import GROUP, MANIFEST, same

from codeweaver.adaptive import select
from codeweaver.fault_models import learn, predictor


def valid(rows):
    return [(r, not same(a, b)) for r, a, b in rows if isinstance(a, str) and isinstance(b, str)]


def validate(data):
    if data["revision"] != MANIFEST["revision"]:
        raise ValueError("wrong archive")
    for record, item in zip(data["records"], MANIFEST["items"], strict=True):
        if (
            any(record[k] != v for k, v in item.items())
            or record["source"] != item["log"].split("-")[1]
        ):
            raise ValueError("witness identity mismatch")
        if record["status"] != "confirmed":
            continue
        a, b = record["observed"]
        if not same(a, record["expected"]) or not same(b, record["wrong"]) or same(a, b):
            raise ValueError("unconfirmed witness")
        if item["line"] in GROUP:
            actual = [[r for r, _, _ in record[k]] for k in ("calibration", "test")]
            if actual != split(item["line"], record["input"]):
                raise ValueError("invalid probe split")


def plan(rows, train, source, path):
    target = "python" if source == "java" else "java"
    route = path, source, target, "integer"
    fit = {"rules": []}
    for t in train:
        observations = valid(t["calibration"])
        if observations:
            fit = learn(*route, [r for r, _ in observations], [v for _, v in observations])
    predict = predictor(*route, len(rows[0]))
    proposed = select([(r, set()) for r in rows], set(), [], 4, predict)
    return {
        "trainedOn": [t["line"] for t in train],
        "fit": fit,
        "marked": [i for i, r in enumerate(rows) if predict(r)],
        "selected": [rows.index(r) for r in proposed["added"]],
    }


def evaluate(panel, folder):
    results = []
    for rec in panel:
        line = rec["line"]
        family = GROUP[line]
        test = valid(rec["test"])
        if len(test) < 4:
            raise ValueError("insufficient valid rows for a four-call suite")
        rows = [r for r, _ in test]
        other = [
            t
            for t in panel
            if GROUP[t["line"]] != family
            and t["source"] == rec["source"]
            and len(t["input"].split()) == len(rows[0])
        ]
        arms = {
            name: plan(rows, training, rec["source"], folder / f"{line}-{name}.json")
            for name, training in (("plain", []), ("transfer", other), ("local", [rec]))
        }
        failures = {i for i, (_, failed) in enumerate(test) if failed}
        n, k = len(rows), len(failures)
        for arm in arms.values():
            marked = set(arm["marked"])
            arm["counts"] = {
                "active": int(bool(arm["fit"]["rules"])),
                "tp": len(marked & failures),
                "fp": len(marked - failures),
                "fn": len(failures - marked),
                "first": int(arm["selected"][0] in failures),
                "four": int(bool(set(arm["selected"]) & failures)),
            }
        results.append(
            {
                "line": line,
                "family": family,
                "testRows": n,
                "failures": sorted(failures),
                "calibrationRows": len(valid(rec["calibration"])),
                "uniform": {"first": k / n, "four": 1 - comb(n - k, 4) / comb(n, 4)},
                "arms": arms,
            }
        )
    return results


def summarize(results):
    counts = {name: Counter() for name in ("plain", "transfer", "local", "uniform")}
    for result in results:
        for name, arm in result["arms"].items():
            counts[name].update(arm["counts"])
        counts["uniform"].update(result["uniform"])
    return {
        "tasks": len(results),
        "detectable": sum(bool(r["failures"]) for r in results),
        "differences": sum(len(r["failures"]) for r in results),
        "calibrationRows": sum(r["calibrationRows"] for r in results),
        "testRows": sum(r["testRows"] for r in results),
        **counts,
    }


def analyze(data):
    validate(data)
    confirmed = [r for r in data["records"] if r["status"] == "confirmed"]
    with TemporaryDirectory() as tmp:
        results = evaluate([r for r in confirmed if r["line"] in GROUP], Path(tmp))
    return {
        "confirmed": len(confirmed),
        "logs": Counter(r["log"] for r in confirmed),
        "total": summarize(results),
        "groups": {
            g: summarize([r for r in results if r["family"] == g])
            for g in sorted(set(GROUP.values()))
        },
        "results": results,
    }


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1] / "results"
    print(
        json.dumps(
            analyze(json.loads((root / "external.json").read_bytes())), separators=(",", ":")
        )
    )
