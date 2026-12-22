"""Select small sets of Java int counterexamples to unbounded arithmetic."""

from __future__ import annotations

import ast
import operator

_LOW, _HIGH = -(2**31), 2**31 - 1
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul}


def boundary_cases(proof: dict, cases: list[list[int]]) -> dict:
    """Track intermediate overflows even when the final return masks them.

    The caller checks the arithmetic subset and parameter order first.
    Each operation occurrence has its own index in evaluation order.
    """
    expr = ast.parse(proof["expression"], mode="eval").body
    arguments = proof["arguments"]
    operations = sum(isinstance(n, ast.UnaryOp | ast.BinOp) for n in ast.walk(expr))

    def observe(row: list[int]) -> set[str]:
        values = dict(zip(arguments, row, strict=True))
        hits: set[str] = set()
        index = 0

        def evaluate(node: ast.expr) -> tuple[int, int]:
            nonlocal index
            if isinstance(node, ast.Name):
                return values[node.id], values[node.id]
            if isinstance(node, ast.Constant):
                assert isinstance(node.value, int)
                return node.value, node.value
            if isinstance(node, ast.UnaryOp):
                a, b = evaluate(node.operand)
                raw, exact = -a, -b
            else:
                assert isinstance(node, ast.BinOp)
                op = _OPS[type(node.op)]
                a, b = evaluate(node.left)
                c, d = evaluate(node.right)
                raw, exact = op(a, c), op(b, d)
            if raw < _LOW or raw > _HIGH:
                hits.add(f"{index}:low" if raw < _LOW else f"{index}:high")
            index += 1
            return (raw - _LOW) % 2**32 + _LOW, exact

        wrapped, exact = evaluate(expr)
        if wrapped != exact:
            hits.add("return")
        return hits

    covered = set().union(*(observe(row) for row in cases))
    pool: dict[tuple[int, ...], None] = {}
    # Linear in arity, including pairs of unlike operands and square-root thresholds.
    for fill in (0, 1, -1, _LOW, _HIGH):
        for i in range(len(arguments)):
            for edge in (_LOW, _HIGH, -46341, 46341, -1, 0, 1):
                row = [fill] * len(arguments)
                row[i] = edge
                pool.setdefault(tuple(row), None)
    probes = [(list(row), observe(list(row))) for row in pool]
    extra: list[list[int]] = []
    while probes and len(extra) < min(16, 256 - len(cases)):
        row, hits = max(probes, key=lambda item: len(item[1] - covered))
        if hits <= covered:
            break
        extra.append(row)
        covered.update(hits)
    return {
        "added": extra,
        "observed": sorted(covered),
        "unobserved": sorted(
            {f"{i}:{side}" for i in range(operations) for side in ("low", "high")}.union(
                {"return"}
            ).difference(covered)
        ),
    }
