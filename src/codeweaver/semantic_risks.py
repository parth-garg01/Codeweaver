"""Locate potential semantic differences without executing project code."""

from codeweaver.ir.base import walk
from codeweaver.ir.declarations import IRModule
from codeweaver.ir.expressions import (
    IRAttribute,
    IRAwait,
    IRBinary,
    IRCall,
    IRIndex,
    IRLiteral,
    IRName,
    IRParam,
    IRUnary,
)
from codeweaver.ir.operators import BinaryOp, UnaryOp
from codeweaver.ir.statements import IRAssign, IRAugAssign, IRThrow, IRTry, IRVarDecl


def differences(modules: list[IRModule], target: str) -> list[dict]:
    """Group review sites by source file and rule. These are risks, not failures."""
    results: list[dict] = []
    for module in modules:
        groups: dict[str, dict] = {}
        wrapped = module.meta.get("integerSemantics") == "wrap32"
        for item in walk(module):
            rule = ""
            if (
                isinstance(item, IRBinary | IRAugAssign)
                and item.op in (BinaryOp.ADD, BinaryOp.SUB, BinaryOp.MUL)
            ) or (isinstance(item, IRUnary) and item.op == UnaryOp.NEG):
                if module.meta.get("numericDomain") == "binary64":
                    rule = "floating-point-precision"
                elif wrapped:
                    rule = "wrap32-emulation"
                elif module.source_language != "python":
                    rule = "requires-bounded-int32"
                elif target == "typescript":
                    rule = "possible-binary64-integer-loss"
                else:
                    rule = "possible-int64-overflow"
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
            elif isinstance(item, IRTry | IRThrow):
                rule = "no-exception-handlers" if target == "c" else "exception-identity"
            elif isinstance(item, IRAwait):
                rule = "scheduling-and-cancellation"
            elif isinstance(item, IRAssign | IRVarDecl) and isinstance(item.value, IRName):
                rule = "possible-reference-copy" if target == "cpp" else "possible-alias"
            elif (
                isinstance(item, IRAssign | IRAugAssign)
                and isinstance(item.target, IRIndex | IRAttribute)
            ) or (
                isinstance(item, IRCall)
                and isinstance(item.callee, IRAttribute)
                and item.callee.name
                in {"append", "extend", "add", "update", "pop", "clear", "remove"}
            ):
                rule = "mutation-visibility"
            if rule:
                group = groups.setdefault(
                    rule,
                    {
                        "file": module.path,
                        "rule": rule,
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
