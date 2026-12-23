"""Separate straight-line container bindings before C++ alias analysis."""

from __future__ import annotations

from dataclasses import replace
from typing import cast

from codeweaver.backends.common.analysis import local_names
from codeweaver.backends.cpp.naming import safe_identifier
from codeweaver.ir.base import IRNode, walk
from codeweaver.ir.declarations import IRFunction, IRModule
from codeweaver.ir.expressions import IRComprehension, IRLambda, IRName
from codeweaver.ir.statements import (
    IRAssign,
    IRCatch,
    IRForEach,
    IRForRange,
    IRStatement,
    IRVarDecl,
)
from codeweaver.transforms.rewrite import rewrite


def _version(function: IRFunction) -> IRFunction:
    # A later assignment must leave any aliases of the old binding alive.
    # Only split names with a single unambiguous binding at each program point.
    body = function.body.statements
    names = {
        s.target.name
        for s in body
        if isinstance(s, IRAssign)
        and isinstance(s.target, IRName)
        and s.target.value_type.name in ("list", "dict", "set")
    }
    if not names:
        return function
    bindings = {p.name for p in function.params}
    bindings.update(s.name for s in body if isinstance(s, IRVarDecl) and s.value is not None)
    names &= bindings
    top = {id(s) for s in body}
    reserved = {safe_identifier(n) for n in local_names(function)}
    for node in walk(function.body):
        if isinstance(node, IRName):
            reserved.add(safe_identifier(node.name))
        elif isinstance(node, IRAssign | IRForEach) and isinstance(node.target, IRName):
            if id(node) not in top or isinstance(node, IRForEach):
                names.discard(node.target.name)
        elif isinstance(node, IRForRange):
            names.discard(node.variable)
        elif isinstance(node, IRComprehension):
            names.discard(node.target)
        elif isinstance(node, IRCatch):
            names.discard(node.name)
        elif isinstance(node, IRLambda):
            # A lambda can observe a future reassignment through a closure.
            return function
    if not names:
        return function

    current: dict[str, str] = {}

    def rename(node: IRNode) -> IRNode | None:
        if isinstance(node, IRName) and node.name in current:
            return replace(node, name=current[node.name])
        return None

    statements: list[IRStatement] = []
    for statement in body:
        updated = rewrite(statement, rename) if current else statement
        if (
            isinstance(statement, IRAssign)
            and isinstance(statement.target, IRName)
            and statement.target.name in names
        ):
            assert isinstance(updated, IRAssign)
            name = f"cw_binding_{len(statements)}"
            while name in reserved:
                name += "_"
            reserved.add(name)
            current[statement.target.name] = name
            updated = IRVarDecl(
                name, statement.target.value_type, updated.value, span=statement.span
            )
        statements.append(cast(IRStatement, updated))
    return replace(function, body=replace(function.body, statements=statements))


def version_bindings(module: IRModule) -> IRModule:
    """Leave the shared input IR untouched when generating multiple targets."""
    functions = [_version(f) for f in module.functions]
    classes = []
    changed = any(a is not b for a, b in zip(functions, module.functions, strict=True))
    for klass in module.classes:
        methods = [_version(f) for f in klass.methods]
        if any(a is not b for a, b in zip(methods, klass.methods, strict=True)):
            klass = replace(klass, methods=methods)
            changed = True
        classes.append(klass)
    return replace(module, functions=functions, classes=classes) if changed else module
