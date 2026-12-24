"""Select binary64 inputs that expose a local arithmetic change at the return."""

import ast
import math
import operator
import struct
import sys
from pathlib import Path

from codeweaver import adaptive
from codeweaver.pipeline import analyse_project

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul}


def _single(x: float) -> float:
    try:
        return struct.unpack(">f", struct.pack(">f", x))[0]
    except OverflowError:
        return math.copysign(math.inf, x)


def _events(expr: ast.expr, args: dict[str, float]) -> set[str]:
    site = 0

    def visit(node: ast.expr) -> tuple[float, dict[str, float]]:
        nonlocal site
        if isinstance(node, ast.Name) and node.id in args:
            return args[node.id], {}
        if (
            isinstance(node, ast.Constant)
            and type(node.value) is float
            and math.isfinite(node.value)
        ):
            return node.value, {}
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            left, changes = visit(node.operand)
            result = -left
            variants = {k: -v for k, v in changes.items()}
        elif isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            left, changes = visit(node.left)
            right, others = visit(node.right)
            op = _OPS[type(node.op)]
            result = op(left, right)
            variants = {k: op(v, right) for k, v in changes.items()}
            variants.update({k: op(left, v) for k, v in others.items()})
        else:
            raise ValueError(
                "binary64 generation accepts only float arguments, constants and + - *"
            )
        # Each alternative alters only this operation. Parent operations can mask it.
        variants[f"{site}:round-to-binary32"] = _single(result)
        if result == 0.0:
            variants[f"{site}:lose-zero-sign"] = 0.0
        if 0.0 < abs(result) < sys.float_info.min:
            variants[f"{site}:flush-subnormal"] = math.copysign(0.0, result)
        if math.isinf(result):
            variants[f"{site}:saturate"] = math.copysign(sys.float_info.max, result)
        site += 1
        return result, variants

    expected, changed = visit(expr)
    return {label for label, v in changed.items() if v.hex() != expected.hex()}


def select(
    root: Path,
    lang: str,
    name: str,
    seeds: list,
    *,
    adaptive_budget: int | None = None,
    predict: adaptive.Predictor | None = None,
) -> dict:
    analysis = analyse_project(root, source_language=lang)
    if len(analysis.modules) != 1 or analysis.parse_failures or analysis.diagnostics.has_errors:
        raise ValueError("expected one supported binary64 library")
    module = analysis.modules[0]
    text = module.meta.get("portablePython") or (root / module.path).read_text()
    (fn,) = [f for f in ast.parse(text).body if isinstance(f, ast.FunctionDef) and f.name == name]
    args = [a.arg for a in fn.args.args]
    if (
        not args
        or len(fn.body) != 1
        or not isinstance(fn.body[0], ast.Return)
        or not fn.body[0].value
    ):
        raise ValueError("binary64 generation needs arguments and one return expression")
    expr = fn.body[0].value
    if sum(isinstance(n, ast.BinOp | ast.UnaryOp) for n in ast.walk(expr)) > 64:
        raise ValueError("binary64 generation supports up to 64 operations")

    def events(row: list) -> set[str]:
        return _events(expr, dict(zip(args, row, strict=True)))

    covered = set().union(*(events(row) for row in seeds))
    edges = (
        0.0,
        -0.0,
        1.0,
        -1.0,
        0.1,
        0.5,
        2.0,
        5e-324,
        -5e-324,
        sys.float_info.min,
        sys.float_info.max,
        -sys.float_info.max,
        math.nextafter(1.0, 2.0),
        2.0**-53,
    )
    candidates = []
    seen = {tuple(x.hex() for x in row) for row in seeds}
    for fill in (0.0, -0.0, 1.0, -1.0, 2.0, sys.float_info.max):
        for i in range(len(args)):
            for value in edges:
                row = [fill] * len(args)
                row[i] = value
                key = tuple(x.hex() for x in row)
                if key not in seen:
                    seen.add(key)
                    candidates.append((row, events(row)))
    if adaptive_budget is not None:
        return adaptive.select(candidates, covered, seeds, adaptive_budget, predict)
    added: list[list[float]] = []
    while candidates and len(added) < min(16, 256 - len(seeds)):
        row, hits = max(candidates, key=lambda pair: len(pair[1] - covered))
        if hits <= covered and (added or seeds):
            break
        added.append(row)
        covered.update(hits)
    remaining = set().union(*(hits for _, hits in candidates)) - covered
    return {"added": added, "distinguished": sorted(covered), "uncovered": sorted(remaining)}
