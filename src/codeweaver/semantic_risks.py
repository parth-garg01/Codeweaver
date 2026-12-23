"""Locate potential semantic differences without executing project code."""

from codeweaver.backends.common.analysis import MUTATING_METHODS
from codeweaver.graph.project_index import ProjectIndex
from codeweaver.ir.base import IRNode, walk
from codeweaver.ir.declarations import IRModule
from codeweaver.ir.expressions import (
    IRAttribute,
    IRAwait,
    IRBinary,
    IRCall,
    IRConditional,
    IRIndex,
    IRLiteral,
    IRName,
    IRParam,
    IRUnary,
)
from codeweaver.ir.operators import BinaryOp, UnaryOp
from codeweaver.ir.statements import IRAssign, IRAugAssign, IRDelete, IRThrow, IRTry, IRVarDecl
from codeweaver.ir.types import TypeKind
from codeweaver.transforms.inference import infer_module_types

_ARITHMETIC = {
    BinaryOp.ADD,
    BinaryOp.SUB,
    BinaryOp.MUL,
    BinaryOp.POW,
    BinaryOp.DIV,
    BinaryOp.SHIFT_LEFT,
}


def _mutation(item: IRNode) -> bool:
    if isinstance(item, IRAssign | IRAugAssign) and isinstance(item.target, IRIndex | IRAttribute):
        return True
    if isinstance(item, IRAugAssign) and item.target.value_type.name in ("list", "dict", "set"):
        return True
    if isinstance(item, IRDelete):
        return any(isinstance(t, IRIndex | IRAttribute) for t in item.targets)
    return (
        isinstance(item, IRCall)
        and isinstance(item.callee, IRAttribute)
        and item.callee.name in MUTATING_METHODS
    )


def _alias_source(value: IRNode | None) -> bool:
    if isinstance(value, IRConditional):
        return _alias_source(value.then_value) or _alias_source(value.else_value)
    if isinstance(value, IRIndex):
        return value.value_type.kind in (TypeKind.COLLECTION, TypeKind.OBJECT)
    return isinstance(value, IRName) and value.value_type.kind not in (
        TypeKind.PRIMITIVE,
        TypeKind.NONE,
    )


def _integer_rule(target: str) -> str:
    return "possible-binary64-integer-loss" if target == "typescript" else "possible-int64-overflow"


def _arithmetic(item: IRBinary | IRAugAssign | IRUnary, module: IRModule, target: str) -> str:
    if module.meta.get("numericDomain") == "binary64":
        return "floating-point-precision"
    if module.meta.get("integerSemantics") == "wrap32":
        return "wrap32-emulation"
    if module.source_language != "python":
        return "requires-bounded-int32"

    names: tuple[str, ...]
    if isinstance(item, IRAugAssign):
        names = (item.target.value_type.name, item.value.value_type.name)
    elif isinstance(item, IRBinary):
        names = (item.left.value_type.name, item.right.value_type.name)
    else:
        names = (item.operand.value_type.name,)
    # Python overloads + and * for concatenation and repetition.
    if any(n in ("str", "bytes", "list", "tuple", "set", "dict") for n in names):
        return ""
    if item.op == BinaryOp.DIV or "float" in names:
        return "floating-point-precision"
    return _integer_rule(target)


def differences(modules: list[IRModule], target: str) -> list[dict]:
    """Group review sites by source file and rule. These are risks, not failures."""
    results: list[dict] = []
    # The manifest sees source IR before target transforms. Resolve Python operand
    # types so scalar copies and overloaded sequence operations keep their meaning.
    index = None
    for module in modules:
        if module.source_language == "python":
            if index is None:
                index = ProjectIndex.build(modules)
            module = infer_module_types(module, index)
        groups: dict[str, dict] = {}
        for item in walk(module):
            rule = ""
            if (isinstance(item, IRBinary | IRAugAssign) and item.op in _ARITHMETIC) or (
                isinstance(item, IRUnary) and item.op == UnaryOp.NEG
            ):
                rule = _arithmetic(item, module, target)
            elif (isinstance(item, IRParam) and item.param_type.name == "float") or (
                isinstance(item, IRLiteral) and isinstance(item.value, float)
            ):
                rule = "floating-point-precision"
            elif (
                isinstance(item, IRCall)
                and isinstance(item.callee, IRName)
                and item.callee.name == "round"
            ):
                rule = "rounding-ties"
            elif (
                module.source_language == "python"
                and isinstance(item, IRCall)
                and isinstance(item.callee, IRName)
                and item.callee.name in ("sum", "abs")
                and item.args
            ):
                if item.value_type.name == "float":
                    rule = "floating-point-precision"
                elif item.value_type.name == "int":
                    rule = _integer_rule(target)
            elif isinstance(item, IRTry | IRThrow):
                rule = "no-exception-handlers" if target == "c" else "exception-identity"
            elif isinstance(item, IRAwait):
                rule = "scheduling-and-cancellation"
            elif (
                module.source_language == "python"
                and isinstance(item, IRAssign | IRVarDecl)
                and _alias_source(item.value)
            ):
                rule = "possible-reference-copy" if target == "cpp" else "possible-alias"
            # Indexed += can both change visible state and overflow.
            rules = [rule] if rule else []
            if module.source_language == "python" and _mutation(item):
                rules.append("mutation-visibility")
            for site in rules:
                group = groups.setdefault(
                    site,
                    {
                        "file": module.path,
                        "rule": site,
                        "count": 0,
                        "lines": [],
                        "coordinates": "normalized"
                        if "portablePython" in module.meta
                        else "source",
                    },
                )
                group["count"] += 1
                if (
                    item.span
                    and len(group["lines"]) < 16
                    and item.span.start_line not in group["lines"]
                ):
                    group["lines"].append(item.span.start_line)
        results.extend(groups.values())
    return results
