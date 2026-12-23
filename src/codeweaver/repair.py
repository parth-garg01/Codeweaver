"""Build a fresh arithmetic repair, publishing only after independent replay."""

from __future__ import annotations

import ast
import re
import tempfile
from pathlib import Path

from codeweaver.certificate import check
from codeweaver.counterexamples import expression
from codeweaver.errors import CodeWeaverError
from codeweaver.evidence import MANIFEST, encode, inspect_manifest, manifest
from codeweaver.pipeline import MigrationOptions, MigrationOutcome, run_migration
from codeweaver.validation import ExecutionPolicy, validate_project


def exact_typescript(
    run: MigrationOutcome, stage: Path, function: str, policy: ExecutionPolicy
) -> None:
    """Use exact intermediates, retaining the existing safe integer number API."""
    names, expr = expression(run.analysis, function)
    if run.analysis.source_language != "python" or run.report.target_language != "typescript":
        raise CodeWeaverError("exact TypeScript requires Python arithmetic")
    if "globalThis" in [function, *names]:
        raise CodeWeaverError("globalThis is shadowed")

    def emit(node: ast.expr) -> str:
        if isinstance(node, ast.Name):
            return f"globalThis.BigInt({node.id})"
        if isinstance(node, ast.Constant):
            assert isinstance(node.value, int)
            return f"{node.value}n"
        if isinstance(node, ast.UnaryOp):
            return f"(-{emit(node.operand)})"
        assert isinstance(node, ast.BinOp)
        op = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*"}[type(node.op)]
        return f"({emit(node.left)} {op} {emit(node.right)})"

    paths = [stage / name for name in run.written_files if name.endswith(".ts")]
    if len(paths) != 1:
        raise CodeWeaverError("expected one generated TypeScript module")
    text = paths[0].read_text()
    args = ", ".join(f"{name}: number" for name in names)
    signature = f"export function {function}({args}): number {{"
    pattern = re.compile("^" + re.escape(signature) + r"\n  return [^\n]+;\n\}", re.M)
    if len(pattern.findall(text)) != 1:
        raise CodeWeaverError("unrecognized generated TypeScript function")
    temp = "$cwExact"
    replacement = "\n".join(
        [
            signature,
            f"  const {temp} = globalThis.Number({emit(expr)});",
            f'  if (!globalThis.Number.isSafeInteger({temp})) throw new RangeError("unsafe integer result");',
            f"  return {temp};",
            "}",
        ]
    )
    paths[0].write_text(pattern.sub(lambda _: replacement, text))
    run.report.validation = validate_project(stage, target="typescript", policy=policy)
    if run.report.status.exit_code:
        raise CodeWeaverError("exact arithmetic candidate failed validation")
    data = manifest(run.analysis, run.report, stage, MigrationOptions().scan)
    data["policies"]["integer"] = "BigInt intermediates; return requires a safe integer number"
    (stage / MANIFEST).write_text(encode(data))


def repair(
    root: Path, original: Path, destination: Path, policy: ExecutionPolicy, failed: dict
) -> dict:
    from codeweaver.probes import verify

    dest = destination.expanduser().resolve()
    if (
        dest.exists()
        or dest.is_relative_to(root.resolve())
        or dest.is_relative_to(original.resolve())
    ):
        raise CodeWeaverError("repair requires a fresh destination outside both projects")
    witness = failed["witness"]
    name = witness["function"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / "candidate"
        run = run_migration(
            root,
            stage,
            MigrationOptions(target=failed["target"], policy=policy),
            source_language=failed["source"],
        )
        expression(run.analysis, name)
        if run.report.status.exit_code:
            raise CodeWeaverError("regeneration failed validation")
        method = "regenerate"
        if failed["source"] == "python" and failed["target"] == "typescript":
            exact_typescript(run, stage, name, policy)
            method = "exact-intermediates"
        data = inspect_manifest(root, stage)
        if data["inputs"] != failed["inputs"]:
            raise CodeWeaverError("source changed before repair")
        result = verify(root, stage, policy, name, witness["cases"], generate_cases=True)
        fixed = inspect_manifest(root, stage)
        if (
            result["behavior"] != "matched"
            or fixed["witness"]["sourceValues"][: len(witness["cases"])] != witness["sourceValues"]
        ):
            raise CodeWeaverError("repair did not reproduce original source observations")
        fixed["repair"] = {
            "method": method,
            "originalOutputs": failed["outputs"],
            "failedCases": [
                row
                for row, a, b in zip(
                    witness["cases"], witness["sourceValues"], witness["targetValues"], strict=True
                )
                if a != b
            ],
        }
        (stage / MANIFEST).write_text(encode(fixed))
        check(root, stage, allow_tests=True)
        if inspect_manifest(root, original) != failed or dest.exists():
            raise CodeWeaverError("project changed during repair")
        stage.rename(dest)
        return {
            "method": method,
            "output": str(dest),
            "behavior": "matched",
            "cases": result["cases"],
        }
