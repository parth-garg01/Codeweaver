"""Development replay and separate signed affine guard panel."""

import ast
import json
import operator
import random
import statistics
import sys
from pathlib import Path
from time import perf_counter_ns

from research import branches
from research.discovery import holm
from research.probes import compare

from codeweaver import adaptive
from codeweaver.guided import Program, guards_first

SEED = 251226
METHODS = ("guards", "effects", "z3", "diversity", "shuffle")


def fresh():
    rng = random.Random(SEED)
    for n in range(2, 7):
        for _ in range(40):
            widths = [rng.choice((1, 3, 9, 32, 96)) for _ in range(n)]
            starts = sorted(rng.sample(range(-1024, 1025 - sum(widths)), n))
            intervals = []
            for start, width in zip(starts, widths, strict=True):
                intervals.append([start, start + width])
            # Reserve the width of each earlier interval before the next.
            offset = 0
            for interval, width in zip(intervals, widths, strict=True):
                interval[0] += offset
                interval[1] += offset
                offset += width
            rng.shuffle(intervals)
            source = "def f(x: int) -> int:\n"
            for lo, hi in intervals:
                k = rng.randint(1, 7)
                b = rng.randint(-70, 70)
                y = f"({k} * x + ({b}))"
                a, c = k * lo + b, k * hi + b
                guard = rng.choice(
                    [
                        f"{y} >= {a} and {y} < {c}",
                        f"{c} > {y} and {a} <= {y}",
                        f"{a - 1} < {y} and {y} <= {c - 1}",
                    ]
                )
                source += f"    if {guard}:\n        return x+x+1\n"
            source += "    return 2*x+1\n"
            yield source, intervals, rng.randrange(n), rng.randrange(2**31)


def solve(text):
    import z3

    x = z3.Int("x")
    ops = {
        ast.Add: operator.add,
        ast.Mult: operator.mul,
        ast.Gt: operator.gt,
        ast.Lt: operator.lt,
        ast.GtE: operator.ge,
        ast.LtE: operator.le,
    }

    def expr(n):
        if isinstance(n, ast.Name) and n.id == "x":
            return x
        if isinstance(n, ast.Constant):
            return n.value
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -expr(n.operand)
        if isinstance(n, ast.BinOp):
            return ops[type(n.op)](expr(n.left), expr(n.right))
        if isinstance(n, ast.Compare):
            return ops[type(n.ops[0])](expr(n.left), expr(n.comparators[0]))
        raise ValueError("unsupported guard")

    for node in ast.parse(text).body[0].body[:-1]:
        solver = z3.Solver()
        solver.add(x >= -1024, x < 1024, *(expr(v) for v in node.test.values))
        if solver.check() != z3.sat:
            raise ValueError("unreachable guard")
        yield solver.model()[x].as_long()


def select(method, source, seed):
    if method in ("guards", "effects"):
        model = Program(source, "f", "python")
        rows = [r for r in model.candidates() if -1024 <= r[0] < 1024]
        if method == "guards":
            return [r[0] for r in guards_first(model, [], 4, candidates=rows)["added"]]
        effects = []
        for r in rows:
            _, e, p = model.effects(r)
            effects.append(e | p)
        return [rows[i][0] for i in adaptive.rank(rows, effects, 4)]
    order = list(range(-1024, 1024))
    random.Random(seed).shuffle(order)
    if method == "z3":
        return list(dict.fromkeys([*solve(source), *order]))[:4]
    if method == "diversity":
        return [order[i] for i in adaptive.rank([[x] for x in order], [set() for _ in order], 4)]
    if method != "shuffle":
        raise ValueError(method)
    return order[:4]


def development():
    records = []
    for _, guards, seed in branches.fixtures():
        source, oracle, target = branches.fixture(guards)
        order = list(range(256))
        random.Random(seed).shuffle(order)
        chosen = guards_first(
            Program(source, "f", "python"), [], 4, candidates=[[x] for x in order]
        )
        records.append([r[0] for r in chosen["added"] if oracle(*r) != target(*r)])
    return {"detected": sum(bool(r) for r in records), "witnesses": records}


def summarize(records):
    totals = {m: sum(r["first"][m] is not None for r in records) for m in METHODS}
    diffs = {
        m: compare([int(bool(r["first"]["guards"])) - int(bool(r["first"][m])) for r in records])
        for m in ("effects", "z3")
    }
    for m, p in holm({m: v["signP"] for m, v in diffs.items()}).items():
        diffs[m]["holmP"] = p
    return {
        "totals": totals,
        "guardsMinus": diffs,
        "medianPlanNs": {m: statistics.median(r["planNs"][m] for r in records) for m in METHODS},
    }


def run():
    import z3

    rng = random.Random(SEED)
    records = []
    for source, intervals, broken, seed in fresh():
        namespace = {}
        exec(source, namespace)
        oracle = namespace["f"]
        row = {
            "intervals": intervals,
            "broken": broken,
            "seed": seed,
            "calls": {},
            "first": {},
            "planNs": {},
        }
        for method in rng.sample(METHODS, len(METHODS)):
            start = perf_counter_ns()
            calls = select(method, source, seed)
            row["planNs"][method] = perf_counter_ns() - start
            if len(set(calls)) != 4 or any(x < -1024 or x >= 1024 for x in calls):
                raise ValueError("invalid suite")
            row["calls"][method] = calls
        lo, hi = intervals[broken]
        for method, calls in row["calls"].items():
            row["first"][method] = next(
                (i + 1 for i, x in enumerate(calls) if oracle(x) != 2 * x + 1 + int(lo <= x < hi)),
                None,
            )
        records.append(row)
    return {
        "development": development(),
        "seed": SEED,
        "z3": z3.get_version_string(),
        **summarize(records),
        "records": records,
    }


if __name__ == "__main__":
    output = Path(sys.argv[1])
    data = run()
    with output.open("x") as stream:
        json.dump(data, stream, separators=(",", ":"))
        stream.write("\n")
    print(data["development"]["detected"], summarize(data["records"]))
