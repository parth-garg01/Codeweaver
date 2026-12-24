"""Discriminating inputs for the pure arithmetic subset, without executing it."""

from __future__ import annotations

import ast
import operator
from typing import TYPE_CHECKING

from codeweaver import adaptive
from codeweaver.errors import CodeWeaverError

if TYPE_CHECKING:
    from pathlib import Path

    from codeweaver.pipeline import AnalysisResult


def extract(tree: ast.Module, name: str) -> tuple[ast.FunctionDef, ast.expr]:
    matches = [f for f in tree.body if isinstance(f, ast.FunctionDef) and f.name == name]
    if len(matches) != 1:
        raise CodeWeaverError("select one integer function")
    fn = matches[0]
    args = fn.args
    if (
        fn.decorator_list
        or args.defaults
        or args.vararg
        or args.kwarg
        or args.kwonlyargs
        or args.posonlyargs
        or len(fn.body) != 1
        or not isinstance(fn.body[0], ast.Return)
        or not fn.body[0].value
        or not isinstance(fn.returns, ast.Name)
        or fn.returns.id != "int"
        or any(
            not isinstance(a.annotation, ast.Name) or a.annotation.id != "int" for a in args.args
        )
    ):
        raise CodeWeaverError(
            "automatic probes require typed integer parameters and a single integer return"
        )
    expr = fn.body[0].value
    names = {a.arg for a in args.args}
    for node in ast.walk(expr):
        if isinstance(node, ast.Name) and node.id in names:
            continue
        if isinstance(node, ast.Constant) and type(node.value) is int and 0 <= node.value < 2**31:
            continue
        if not isinstance(
            node, (ast.Load, ast.UnaryOp, ast.USub, ast.BinOp, ast.Add, ast.Sub, ast.Mult)
        ):
            raise CodeWeaverError(
                "only pure arithmetic on arguments and int32 constants is eligible"
            )
    return fn, expr


def expression(analysis: AnalysisResult, name: str) -> tuple[list[str], ast.expr]:
    if len(analysis.modules) != 1 or analysis.parse_failures or analysis.diagnostics.has_errors:
        raise CodeWeaverError("automatic probes require a single library file")
    module = analysis.modules[0]
    text = module.meta.get("portablePython")
    if text is None:
        text = (analysis.root / module.path).read_text(encoding="utf-8")
    fn, expr = extract(ast.parse(text), name)
    names = [a.arg for a in fn.args.args]
    if len(names) > 12 or sum(isinstance(n, ast.BinOp | ast.UnaryOp) for n in ast.walk(expr)) > 64:
        raise CodeWeaverError("automatic probes support at most 12 arguments and 64 operations")
    return names, expr


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul}
_MIN, _MAX = -(2**31), 2**31 - 1


def _observe(expr: ast.expr, env: dict[str, int], source: str, target: str) -> set[str] | None:
    """Propagate each single-site alternative all the way to the return."""
    index = 0
    events = {f"argument:{key}:nonzero" for key, value in env.items() if value}
    portable = source in ("c", "cpp", "typescript")

    def adjust(n: int) -> int:
        return (n - _MIN) % 2**32 + _MIN if source == "java" else n

    def visit(node: ast.expr) -> tuple[int, float, dict[str, int]]:
        nonlocal index
        if isinstance(node, ast.Name | ast.Constant):
            val = env[node.id] if isinstance(node, ast.Name) else node.value
            assert isinstance(val, int)
            return val, float(val), {}
        if isinstance(node, ast.UnaryOp):
            a, af, left = visit(node.operand)
            value, approximation = -a, -af
            variants = {k: -v for k, v in left.items()}
            variants[f"{index}:drop-negation"] = a
        else:
            assert isinstance(node, ast.BinOp)
            a, af, left = visit(node.left)
            b, bf, right = visit(node.right)
            op = _OPS[type(node.op)]
            value, approximation = op(a, b), op(af, bf)
            variants = {k: op(v, b) for k, v in left.items()}
            variants.update({k: op(a, v) for k, v in right.items()})
            for alt in _OPS.values():
                if alt is not op:
                    variants[f"{index}:use-{alt.__name__}"] = alt(a, b)
            if isinstance(node.op, ast.Sub):
                variants[f"{index}:reverse"] = b - a
        if not _MIN <= value <= _MAX:
            if portable:
                raise OverflowError
            events.add(f"{index}:int32-boundary")
        if source == "python" and target != "typescript" and not -(2**63) <= value < 2**63:
            raise OverflowError
        if source == "python" and target == "typescript" and approximation != value:
            events.add(f"{index}:precision-loss")
        index += 1
        return adjust(value), approximation, {k: adjust(v) for k, v in variants.items()}

    try:
        result, approx, alternatives = visit(expr)
    except OverflowError:
        return None
    if target == "typescript" and abs(result) >= 2**53:
        return None
    if approx != result and target == "typescript":
        events.add("return:binary64")
    if result != 0:
        events.add("return:nonzero")
    events.update(k for k, v in alternatives.items() if v != result)
    return events


def generate(
    analysis: AnalysisResult,
    name: str,
    target: str,
    seeds: list[list[int]],
    *,
    adaptive_budget: int | None = None,
    fault_model: Path | None = None,
) -> dict:
    from codeweaver.probes import check_cases

    names, expr = expression(analysis, name)
    source = analysis.source_language
    if seeds:
        check_cases(name, seeds)
    covered: set[str] = set()
    for seed in seeds:
        if len(seed) != len(names):
            raise CodeWeaverError("case arity does not match function")
        observed = _observe(expr, dict(zip(names, seed, strict=True)), source, target)
        if observed is None:
            raise CodeWeaverError(f"case outside automatic arithmetic domain: {seed}")
        covered.update(observed)
    edges = (0, 1, -1, 2, -2, 46340, -46341, 94906267, _MAX, _MIN)
    pool = {tuple([0] * len(names)): None}
    for fill in (0, 1, -1, _MAX, _MIN):
        for i in range(len(names)):
            for edge in edges:
                row = [fill] * len(names)
                row[i] = edge
                pool[tuple(row)] = None
    candidates = []
    excluded = 0
    for row_key in pool:
        hits = _observe(expr, dict(zip(names, row_key, strict=True)), source, target)
        if hits is None:
            excluded += 1
        else:
            candidates.append((list(row_key), hits))
    if adaptive_budget is not None:
        from codeweaver.fault_models import predictor

        predict = (
            predictor(fault_model, source, target, "integer", len(names)) if fault_model else None
        )
        if not (candidates or seeds):
            raise CodeWeaverError("no defined probe found within the arithmetic domain")
        return {
            **adaptive.select(candidates, covered, seeds, adaptive_budget, predict),
            "excludedOutOfDomain": excluded,
        }
    added: list[list[int]] = []
    while candidates and len(added) < min(16, 256 - len(seeds)):
        row, hits = max(candidates, key=lambda pair: len(pair[1] - covered))
        if hits <= covered and (seeds or added):
            break
        added.append(row)
        covered.update(hits)
    if not (added or seeds):
        raise CodeWeaverError("no defined probe found within the arithmetic domain")
    remaining = set().union(*(hits for _, hits in candidates)) - covered
    return {
        "added": added,
        "distinguished": sorted(covered),
        "excludedOutOfDomain": excluded,
        "uncovered": sorted(remaining),
    }
