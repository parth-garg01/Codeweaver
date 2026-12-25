"""Controlled integer branch faults. Run with the pinned research dependencies."""

import ast
import contextlib
import json
import platform
import random
import sys
from pathlib import Path
from time import perf_counter_ns

from research.discovery import paired

from codeweaver import adaptive
from codeweaver.guided import Program

CAPS = (1, 2, 4, 8, 16, 32, 64)
WIDTHS = (1, 6, 18, 64, 160)
SEED = 241226
METHODS = (
    "shuffle",
    "diversity",
    "local",
    "propagated",
    "adaptive",
    "online",
    "affine",
    "z3",
    "coverage",
    "search",
    "metamorphic",
    "hypothesis",
)
DEADLINE = 25_000_000


def fixtures():
    rng = random.Random(SEED)
    for width in WIDTHS:
        for _ in range(32):
            # One of four disjoint guards is faulty. Other guards are distractors.
            sizes = [width, *rng.sample(range(1, 24), 3)]
            names = list(range(4))
            rng.shuffle(names)
            cuts = sorted(rng.sample(range(257 - sum(sizes)), 4))
            offset = 0
            guards = []
            for start, index in zip(cuts, names, strict=True):
                lo = start + offset
                offset += sizes[index]
                guards.append((lo, lo + sizes[index], index == 0))
            rng.shuffle(guards)
            yield width, guards, rng.randrange(2**31)


def fixture(guards):
    source = "def f(x: int) -> int:\n"
    for a, b, _ in guards:
        source += f"    if x >= {a} and x < {b}:\n        return x + x + 1\n"
    source += "    return 2 * x + 1\n"
    ns = {}
    exec(source, ns)
    a, b = next((a, b) for a, b, broken in guards if broken)

    def target(x):
        return 2 * x + 1 + int(a <= x < b)

    return source, ns["f"], target


def solve(text):
    """One satisfiable path per disjoint conjunction in the fixture grammar."""
    import z3

    x = z3.Int("x")
    for guard in ast.parse(text).body[0].body[:-1]:
        lower, upper = guard.test.values
        solver = z3.Solver()
        solver.add(
            x >= 0, x <= 255, x >= lower.comparators[0].value, x < upper.comparators[0].value
        )
        if solver.check() == z3.sat:
            yield solver.model()[x].as_long()


def evolve(text, rng, order, search):
    """Mutate novel edge inputs or evolve an elite population by branch distance."""
    model = Program(text, "f", "python")
    corpus = []
    seen = set()
    edges = set()
    population = []
    for step in range(64):
        x = next(i for i in order if i not in seen)
        if step and step % 5:
            for _ in range(12):
                base = rng.choice(population)[1] if search else rng.choice(corpus)
                v = (base + rng.choice((-1, 1)) * 2 ** rng.randrange(8)) % 256
                if v not in seen:
                    x = v
                    break
        seen.add(x)
        yield x
        _, _, paths, margins = model.trace([x])
        covered = {p for p in paths if p.startswith("branch:")}
        if covered - edges:
            corpus.append(x)
            edges.update(covered)
        population.append((min(abs(v) for v in margins.values()), x))
        population = sorted(population)[:6]


def select(method, text, seed, test):
    rng = random.Random(seed)
    order = list(range(256))
    rng.shuffle(order)
    rows = [[x] for x in order]
    if method == "hypothesis":
        from hypothesis import Phase, given, settings, strategies
        from hypothesis import seed as fix

        @fix(seed)
        @settings(max_examples=64, database=None, deadline=None, phases=(Phase.generate,))
        @given(strategies.integers(0, 255))
        def run(x):
            test(x)

        run()
        return
    if method in ("coverage", "search"):
        choices = evolve(text, rng, order, method == "search")
    elif method in ("shuffle", "metamorphic"):
        choices = order
    elif method == "z3":
        choices = list(dict.fromkeys([*solve(text), *order]))
    else:
        labels = [set() for _ in rows]
        if method != "diversity":
            model = Program(text, "f", "python")
            if method == "affine":
                derived = [r[0] for r in model.candidates() if 0 <= r[0] < 256]
                rows = [[x] for x in dict.fromkeys([*derived, *order])][:64]
                labels = [set() for _ in rows]
            for i, row in enumerate(rows):
                if method == "local":
                    labels[i] = model.trace(row)[1]
                else:
                    _, effects, paths = model.effects(row)
                    labels[i] = effects if method == "propagated" else effects | paths
        if method == "online":
            adaptive._plan(rows, labels, 64, [], None, lambda r: test(r[0]))
            return
        choices = (rows[i][0] for i in adaptive.rank(rows, labels, 64))
    for i, x in enumerate(choices):
        if i == 64:
            break
        test(x)


class StopTrial(Exception):
    pass


def trial(method, fixture_data, seed, deadline=None):
    text, oracle, target = fixture_data
    queries = []
    first = None
    anchor = None
    start = perf_counter_ns()

    def test(x):
        nonlocal anchor, first
        if method == "hypothesis" and (
            first or (deadline and perf_counter_ns() - start >= deadline)
        ):
            return None
        if deadline and perf_counter_ns() - start >= deadline:
            if method == "hypothesis":
                return None
            raise StopTrial
        actual = target(x)
        if method == "metamorphic":
            if anchor is None:
                anchor = (x, actual)
            detected = actual - anchor[1] != 2 * (x - anchor[0])
            expected = None
        else:
            expected = oracle(x)
            detected = expected != actual
        queries.append(x)
        if detected and first is None and (not deadline or perf_counter_ns() - start <= deadline):
            first = len(queries)
        if method != "hypothesis" and first:
            raise StopTrial
        return expected, actual

    with contextlib.suppress(StopTrial):
        select(method, text, seed, test)
    elapsed = perf_counter_ns() - start
    if len(queries) > 64 or not all(0 <= x < 256 for x in queries):
        raise ValueError("invalid query")
    return first, queries, elapsed


def scaling():
    result = []
    for count in (1, 8, 24, 48):
        text = "def f(x: int) -> int:\n" + "    x += 1\n" * count + "    return x\n"
        for n in (16, 64, 256, 512):
            rows = [[i] for i in range(n)]
            samples = []
            for _ in range(5):
                t = perf_counter_ns()
                model = Program(text, "f", "c")
                labels = [model.effects(r)[1] for r in rows]
                split = perf_counter_ns()
                adaptive.rank(rows, labels, 16)
                samples.append([split - t, perf_counter_ns() - split])
            result.append({"sites": count, "pool": n, "timesNs": samples})
    return result


def run():
    import hypothesis
    import z3

    records = []
    rng = random.Random(SEED)
    for i, (width, guards, seed) in enumerate(fixtures()):
        data = fixture(guards)
        if sum(data[1](x) != data[2](x) for x in range(256)) != width:
            raise ValueError("prevalence mismatch")
        row = {
            "width": width,
            "guards": guards,
            "seed": seed,
            "first": {},
            "calls": {},
            "elapsedNs": {},
            "within25ms": {},
        }
        for method in rng.sample(METHODS, len(METHODS)):
            hit, calls, ns = trial(method, data, seed)
            row["first"][method] = hit
            row["calls"][method] = calls
            row["elapsedNs"][method] = ns
        for method in rng.sample(METHODS, len(METHODS)):
            hit, calls, ns = trial(method, data, seed, DEADLINE)
            row["within25ms"][method] = [hit, len(calls), ns]
        records.append(row)
        if (i + 1) % 32 == 0:
            print(i + 1, file=sys.stderr, flush=True)
    totals = {
        w: {
            m: [
                sum(0 < (r["first"][m] or 0) <= k for r in records if r["width"] == w) for k in CAPS
            ]
            for m in METHODS
        }
        for w in WIDTHS
    }
    return {
        "caps": CAPS,
        "versions": [
            platform.platform(),
            platform.python_version(),
            hypothesis.__version__,
            z3.get_version_string(),
        ],
        "totals": totals,
        "timed": {m: sum(r["within25ms"][m][0] is not None for r in records) for m in METHODS},
        "adaptiveMinus": {
            m: paired(records, "adaptive", m, CAPS) for m in METHODS if m != "adaptive"
        },
        "scaling": scaling(),
        "records": records,
    }


if __name__ == "__main__":
    path = Path(sys.argv[1])
    if path.exists():
        raise FileExistsError(path)
    data = run()
    with path.open("x") as stream:
        json.dump(data, stream, separators=(",", ":"))
        stream.write("\n")
