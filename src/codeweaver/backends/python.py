"""Python output for the portable function grammar."""

import ast
from pathlib import PurePosixPath
from typing import Any

from codeweaver.backends.common.files import GeneratedFile
from codeweaver.ir.declarations import IRModule


class _Wrap32(ast.NodeTransformer):
    """Truncate after every Java arithmetic operation, including nested ones."""

    def _wrap(self, node: ast.expr) -> ast.expr:
        self.generic_visit(node)
        biased = ast.BinOp(node, ast.Add(), ast.Constant(1 << 31))
        low = ast.BinOp(biased, ast.BitAnd(), ast.Constant((1 << 32) - 1))
        return ast.BinOp(low, ast.Sub(), ast.Constant(1 << 31))

    visit_BinOp = _wrap
    visit_UnaryOp = _wrap


class PythonBackend:
    language = "python"
    display_name = "Python 3"
    file_extension = ".py"
    supported_constructs: tuple[str, ...] = ("typed integer functions",)
    known_limitations: tuple[str, ...] = ("Python integers do not wrap on overflow.",)
    required_toolchains: tuple[str, ...] = ()
    uses_type_inference = False

    def create_layout(self, modules: list[IRModule], index: Any = None) -> None:  # noqa: ARG002
        return None

    def generate_module(self, module: IRModule) -> GeneratedFile:
        text = module.meta["portablePython"]
        if module.meta.get("integerSemantics") == "wrap32":
            text = ast.unparse(_Wrap32().visit(ast.parse(text))) + "\n"
        return GeneratedFile(
            path=str(PurePosixPath(module.path).with_suffix(".py")),
            source_path=module.path,
            contents=text,
        )

    def generate_files(
        self,
        module: IRModule,
        layout: Any,  # noqa: ARG002
        *,
        diagnostics: Any = None,  # noqa: ARG002
    ) -> list[GeneratedFile]:
        return [self.generate_module(module)]

    def project_files(self, project_name: str, layout: Any) -> dict[str, str]:  # noqa: ARG002
        return {}
