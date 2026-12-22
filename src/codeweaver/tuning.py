"""Autotune straight-line integer functions on the host that will run them."""

from __future__ import annotations

import ast
import platform
import tempfile
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from codeweaver.boundaries import boundary_cases
from codeweaver.errors import CodeWeaverError
from codeweaver.evidence import MANIFEST, encode, inspect_manifest
from codeweaver.frontends.python import parse_source
from codeweaver.graph import build_dependency_graph, build_symbol_index
from codeweaver.ir.base import walk
from codeweaver.ir.expressions import IRBinary, IRUnary
from codeweaver.ir.schema import assert_valid
from codeweaver.pipeline import AnalysisResult, MigrationOptions, _generate, analyse_project
from codeweaver.probes import check_cases, sample
from codeweaver.validation import ExecutionPolicy


def _extract(tree: ast.Module, name: str) -> tuple[ast.FunctionDef, ast.expr]:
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
            "tuning requires typed integer parameters and a single integer return"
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


def _variant(analysis: AnalysisResult, name: str) -> tuple[AnalysisResult, dict]:
    original = analysis.modules[0]
    text = original.meta.get("portablePython")
    if text is None:
        text = (analysis.root / original.path).read_text(encoding="utf-8")
    tree = ast.parse(text)
    fn, expr = _extract(tree, name)
    bindings: dict[str, str] = {}
    known: dict[str, str] = {}
    names = {a.arg for a in fn.args.args}

    def emit(node: ast.expr) -> str:
        key = ast.dump(node)
        if key in known:
            return known[key]
        if isinstance(node, ast.BinOp):
            op = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*"}[type(node.op)]
            rhs = f"{emit(node.left)} {op} {emit(node.right)}"
        elif isinstance(node, ast.UnaryOp):
            rhs = f"-{emit(node.operand)}"
        else:
            return ast.unparse(node)
        variable = f"cw_part_{len(bindings)}"
        while variable in names:
            variable += "_"
        bindings[variable] = rhs
        known[key] = variable
        return variable

    final = emit(expr)
    if not bindings:
        raise CodeWeaverError("no arithmetic operations to tune")
    proof = {
        "expression": ast.unparse(expr),
        "steps": [[k, v] for k, v in bindings.items()],
        "return": final,
        "arguments": [a.arg for a in fn.args.args],
        "function": name,
    }
    check_schedule(proof)
    lines = [f"{var}: int = {rhs}" for var, rhs in bindings.items()]
    fn.body = ast.parse("\n".join([*lines, f"return {final}"])).body
    normalized = ast.unparse(tree) + "\n"
    parsed = parse_source(normalized, original.path)
    if parsed.module is None or parsed.diagnostics.has_errors:
        raise CodeWeaverError("cannot build alternate implementation")
    module = parsed.module
    module.source_language = original.source_language
    module.meta.update(original.meta)
    module.meta["portablePython"] = normalized
    if original.meta.get("integerSemantics") == "wrap32":
        for item in walk(module):
            if isinstance(item, IRBinary | IRUnary):
                item.meta["wrap32"] = True
    assert_valid(module)
    modules = [module]
    graph = build_dependency_graph(modules, symbols=build_symbol_index(modules))
    return replace(analysis, modules=modules, graph=graph), proof


def check_schedule(proof: dict) -> None:
    """Independently check operation order and operands by structural interning."""
    ids: dict[tuple, int] = {}

    def intern(node: ast.expr, env: dict[str, int]) -> int:
        if isinstance(node, ast.Name):
            return env[node.id]
        key: tuple
        if isinstance(node, ast.Constant) and type(node.value) is int:
            key = ("literal", node.value)
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            key = ("neg", intern(node.operand, env))
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add | ast.Sub | ast.Mult):
            key = (type(node.op).__name__, intern(node.left, env), intern(node.right, env))
        else:
            raise CodeWeaverError("unsupported expression in schedule")
        return ids.setdefault(key, len(ids))

    try:
        env = {name: -(i + 1) for i, name in enumerate(proof["arguments"])}
        original = intern(ast.parse(proof["expression"], mode="eval").body, env)
        size = len(ids)
        for name, rhs in proof["steps"]:
            if name in env:
                raise CodeWeaverError("schedule redefines a binding")
            env[name] = intern(ast.parse(rhs, mode="eval").body, env)
        if original != env[proof["return"]] or len(ids) != size:
            raise CodeWeaverError("schedule changes expression structure")
    except (KeyError, TypeError, SyntaxError, ValueError, RecursionError) as exc:
        raise CodeWeaverError("malformed arithmetic schedule") from exc


def check_tuning(root: Path, data: dict) -> None:
    """Reconstruct the schedule and probe selection from the fingerprinted source."""
    record = data["tuning"]
    proof = record["schedule"]
    analysis = analyse_project(root, source_language=data["source"])
    if len(analysis.modules) != 1:
        raise CodeWeaverError("expected a single library")
    _, derived = _variant(analysis, proof["function"])
    if derived != proof:
        raise CodeWeaverError("schedule does not match source")
    workload = record["workload"]
    check_cases(proof["function"], workload)
    if len(workload[0]) != len(proof["arguments"]):
        raise CodeWeaverError("incorrect workload arity")
    coverage = boundary_cases(proof, workload) if data["source"] == "java" else None
    if record["boundaryCases"] != coverage:
        raise CodeWeaverError("boundary selection does not match source")


def tune(
    root: Path,
    output: Path,
    source: str,
    target: str,
    function: str,
    cases: list[list[int]],
    policy: ExecutionPolicy,
    memory_mib: int | None = None,
) -> dict:
    if not policy.allow_tests or not policy.allow_typecheck:
        raise CodeWeaverError("tuning runs trusted source and candidates, supply --allow-tests")
    check_cases(function, cases)
    output = output.expanduser().resolve()
    if output.exists() or output.is_relative_to(root.resolve()):
        raise CodeWeaverError("tuned output must be a fresh path outside the source")
    analysis = analyse_project(root, source_language=source)
    if len(analysis.modules) != 1 or analysis.parse_failures or analysis.diagnostics.has_errors:
        raise CodeWeaverError("tuning requires a single library file")
    alternate, proof = _variant(analysis, function)
    if len(proof["arguments"]) != len(cases[0]):
        raise CodeWeaverError("case arity does not match function")
    workload = cases
    coverage = boundary_cases(proof, workload) if source == "java" else None
    if coverage:
        cases = [*workload, *coverage["added"]]
    inputs = {item.path: item.sha256 for item in analysis.scan.files_for(source)}
    expected = sample(root, inputs, source, function, cases, policy, generated=False)["values"]
    original_ops = sum(
        isinstance(item, ast.BinOp | ast.UnaryOp)
        for item in ast.walk(ast.parse(proof["expression"]))
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        scores: dict[str, dict[str, Any]] = {}
        for label, model, operations in (
            ("baseline", analysis, original_ops),
            ("shared", alternate, len(proof["steps"])),
        ):
            path = Path(tmp) / label
            result = _generate(
                model,
                path,
                MigrationOptions(target=target, policy=policy),
                time.monotonic(),
                datetime.now(UTC).isoformat(),
                None,
                None,
            )
            if result.report.status.exit_code:
                scores[label] = {"rejected": result.report.status_reason}
                continue
            data = inspect_manifest(root, path)
            try:
                metrics = sample(
                    path,
                    data["outputs"],
                    target,
                    function,
                    cases,
                    policy,
                    generated=True,
                    repeats=5,
                    timed_count=len(workload),
                )
            except CodeWeaverError as exc:
                scores[label] = {"rejected": str(exc)}
                continue
            scores[label] = metrics
            metrics["arithmeticOps"] = operations
            if metrics["values"] != expected:
                metrics["rejected"] = "wrong result"
            elif memory_mib is not None and metrics["peakBytes"] > memory_mib * 1024**2:
                metrics["rejected"] = "memory budget exceeded"
            elif operations > original_ops:
                metrics["rejected"] = "more arithmetic operations"
        eligible = [k for k, v in scores.items() if "rejected" not in v]
        if not eligible:
            raise CodeWeaverError(f"no valid candidate: {scores}")
        winner = min(
            eligible,
            key=lambda k: (
                scores[k]["medianNs"],
                scores[k]["peakBytes"],
                scores[k]["arithmeticOps"],
            ),
        )
        chosen = Path(tmp) / winner
        data = inspect_manifest(root, chosen)
        data["witness"] = {
            "function": function,
            "cases": cases,
            "sourceValues": expected,
            "targetValues": scores[winner]["values"],
        }
        data["preserved"] = ["integer return values on recorded cases"]
        data["tuning"] = {
            "machine": platform.machine(),
            "system": platform.system(),
            "selected": winner,
            "memoryMiB": memory_mib,
            "candidates": scores,
            "schedule": proof,
            "workload": workload,
            "boundaryCases": coverage,
            "callsPerSample": max(100, 100_000 // len(workload)) * len(workload),
        }
        (chosen / MANIFEST).write_text(encode(data))
        chosen.rename(output)
        return data["tuning"]
