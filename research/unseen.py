"""Evaluate three unmodeled structural changes on the next 1,000 expressions."""

import json
import operator
from functools import reduce
from itertools import islice
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

from research import probes, specialists

from codeweaver.adaptive import rank

OPS = {"+": operator.add, "-": operator.sub, "*": operator.mul}
FAMILIES = ("reverseSubtraction", "omitRight", "repeatRight")


def program(text):
    tokens = iter(text.split())
    return [(op, int(a), int(b)) for op, a, b in zip(tokens, tokens, tokens, strict=True)]


def execute(code, row, fault=None):
    regs = list(row)
    for site, (symbol, a, b) in enumerate(code):
        left, right = regs[a], regs[b]
        if fault == (site, 0):
            value = right - left
        elif fault == (site, 1):
            value = left
        elif fault == (site, 2):
            value = OPS[symbol](right, right)
        else:
            value = OPS[symbol](left, right)
        regs.append(value)
    return regs[-1].hex()  # Preserve zero signs and collapse NaN payloads.


def scores(code, family, rows, clean, suites):
    sites = [i for i, (op, _, _) in enumerate(code) if family != 0 or op == "-"]
    bits = [1 << i for i in sites]
    masks = [
        sum(1 << i for i in sites if execute(code, row, (i, family)) != expected)
        for row, expected in zip(rows, clean, strict=True)
    ]

    def coverage(indices):
        return reduce(operator.or_, (masks[i] for i in indices), 0).bit_count()

    return {
        "sites": len(sites),
        "detectable": coverage(range(len(rows))),
        "adaptive": coverage(suites["adaptive"]),
        "fixed": coverage(suites["fixed"]),
        "diverse": coverage(suites["diverse"]),
        "art": sum(coverage(s) for s in suites["art"]) / specialists.TRIALS,
        "uniform": sum(probes.expected(masks, bit) for bit in bits),
    }


def run(folder):
    start = 2 * probes.N
    programs = list(islice(probes.corpus(start + probes.N), start, None))
    rows = [list(row) for row in probes.pool()]
    indices = {probes.bits(r): i for i, r in enumerate(rows)}
    fixed = [indices[probes.bits(r)] for r in probes.FIXED]
    diverse = probes.diverse(rows)
    matrix = specialists.distances(rows)
    rng = Random(probes.SEED)
    # Finish all decisions before evaluating any structural changes.
    choices = [
        {
            "adaptive": rank(rows, specialists.modeled(expr, rows), probes.BUDGET),
            "fixed": fixed,
            "diverse": diverse,
            "art": [specialists.fscs(matrix, rng) for _ in range(specialists.TRIALS)],
        }
        for expr, _ in programs
    ]
    records = []
    for (_, raw), suites, reference in zip(
        programs, choices, probes.score(programs, rows, folder), strict=True
    ):
        code = program(raw)
        clean = [execute(code, row) for row in rows]
        if clean != [float_from_bits(token).hex() for _, _, token in reference]:
            raise ValueError("clean result disagrees with C")
        records.append(
            {
                "adaptiveRows": suites["adaptive"],
                **{key: scores(code, i, rows, clean, suites) for i, key in enumerate(FAMILIES)},
            }
        )
    totals = {}
    for family in FAMILIES:
        values = [r[family] for r in records]
        totals[family] = {key: sum(r[key] for r in values) for key in values[0]}
        totals[family]["adaptiveMinusFixed"] = probes.compare(
            [r["adaptive"] - r["fixed"] for r in values]
        )
    return {"skip": start, "seed": probes.SEED, "totals": totals, "programs": records}


def float_from_bits(token):
    import struct

    return struct.unpack(">d", bytes.fromhex(token))[0]


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        print(json.dumps(run(Path(tmp)), separators=(",", ":")))
