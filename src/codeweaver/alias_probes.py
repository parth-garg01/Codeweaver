"""Select equal-value input pairs that change only one alias relationship."""

from __future__ import annotations

import ast
from itertools import combinations
from pathlib import Path

from codeweaver.observations import LIST, validate

_MUTATORS = {"append", "extend", "insert", "reverse", "pop", "sort", "remove", "clear"}


def _slot(node: ast.Subscript) -> str:
    index = node.slice
    if isinstance(index, ast.Constant) and type(index.value) is int:
        return f"index {index.value}"
    return "elements"


def _effects(
    fn: ast.FunctionDef | ast.AsyncFunctionDef, spec: dict
) -> tuple[dict[int, int], dict[int, int], dict[tuple[int, int], set[str]]]:
    """Earliest write and latest read per parameter, a conservative lexical heuristic."""
    bindings = {arg.arg: i for i, arg in enumerate(fn.args.args) if spec["arguments"][i] == LIST}
    writes: dict[int, int] = {}
    reads: dict[int, int] = {}
    updates: list[tuple[int, int, str]] = []
    consumers: list[tuple[int, int, str]] = []
    for statement in fn.body:
        for node in ast.walk(statement):
            owner = None
            effect = "all"
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "len"
                and len(node.args) == 1
            ):
                arg = node.args[0]
                if isinstance(arg, ast.Name) and arg.id in bindings:
                    consumers.append((bindings[arg.id], node.lineno, "length"))
            if (
                isinstance(node, ast.Subscript)
                and isinstance(node.ctx, ast.Load)
                and isinstance(node.value, ast.Name)
                and node.value.id in bindings
            ):
                consumers.append((bindings[node.value.id], node.lineno, _slot(node)))
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in _MUTATORS
            ):
                owner = node.func.value
                if node.func.attr in {"append", "extend"}:
                    effect = "length"
                elif node.func.attr in {"sort", "reverse"}:
                    effect = "elements"
            elif isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store | ast.Del):
                owner = node.value
                if isinstance(node.ctx, ast.Store):
                    effect = _slot(node)
            elif isinstance(node, ast.AugAssign):
                owner = node.target
            if isinstance(owner, ast.Name) and owner.id in bindings:
                i = bindings[owner.id]
                updates.append((i, owner.lineno, effect))
                writes[i] = min(writes.get(i, owner.lineno), owner.lineno)
            if (
                isinstance(node, ast.Name)
                and isinstance(node.ctx, ast.Load)
                and node.id in bindings
            ):
                i = bindings[node.id]
                reads[i] = max(reads.get(i, 0), node.lineno)
        if isinstance(statement, ast.Assign | ast.AnnAssign):
            targets = statement.targets if isinstance(statement, ast.Assign) else [statement.target]
            for target in targets:
                if isinstance(target, ast.Name):
                    if isinstance(statement.value, ast.Name) and statement.value.id in bindings:
                        bindings[target.id] = bindings[statement.value.id]
                    else:
                        bindings.pop(target.id, None)
    interactions: dict[tuple[int, int], set[str]] = {}
    for i, start, change in updates:
        for j, end, read in consumers:
            if i == j or end <= start:
                continue
            if change in ("all", read) or (
                "elements" in (change, read) and "length" not in (change, read)
            ):
                interactions.setdefault((min(i, j), max(i, j)), set()).add(read)
    return writes, reads, interactions


def select(
    source: Path,
    name: str,
    spec: dict,
    seeds: list,
    budget: int = 16,
    *,
    match_effects: bool = True,
) -> dict:
    """Rank post-write reads, then other writes. Never change a seed's value."""
    validate(spec, seeds)
    indices = [i for i, t in enumerate(spec["arguments"]) if t == LIST]
    if len(indices) < 2 or any(isinstance(row[i], dict) for row in seeds for i in indices):
        raise ValueError("alias generation needs at least two separate list arguments")
    (fn,) = [
        node
        for node in ast.parse(source.read_bytes()).body
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name == name
    ]
    writes, reads, interactions = _effects(fn, spec)
    candidates = []
    for a, b in combinations(indices, 2):
        exposure = sum(i in writes and reads.get(j, 0) > writes[i] for i, j in ((a, b), (b, a)))
        weight = 4 * exposure + int(a in writes) + int(b in writes)
        # A compatible effect outranks even two generic post-write reads.
        if match_effects:
            weight += 11 * len(interactions.get((a, b), set()))
        for k, row in enumerate(seeds):
            if row[a] == row[b]:
                candidates.append((-weight, k, a, b))
    if not candidates:
        raise ValueError("provide two list arguments of equal content in a control case")
    added: list[list] = []
    contrasts = []
    for neg, k, a, b in sorted(candidates)[: min(budget, 256 - len(seeds))]:
        variant = seeds[k].copy()
        variant[b] = {"ref": a}
        contrasts.append(
            {
                "control": k,
                "variant": len(seeds) + len(added),
                "shared": [a, b],
                "priority": -neg,
                "observables": sorted(interactions.get((a, b), set())),
            }
        )
        added.append(variant)
    if not added:
        raise ValueError("leave space for at least one alias variant")
    return {"added": added, "contrasts": contrasts, "omitted": len(candidates) - len(added)}


def diagnose(selection: dict, expected: list, actual: list, fields: list[str]) -> list[dict]:
    """Locate divergence introduced by sharing, excluding already-broken controls."""
    results = []
    for pair in selection["contrasts"]:
        control, variant = pair["control"], pair["variant"]
        if expected[control] != actual[control]:
            continue
        changed = [
            field
            for field, x, y in zip(fields, expected[variant], actual[variant], strict=True)
            if x != y
        ]
        if changed:
            results.append({**pair, "different": changed})
    return results
