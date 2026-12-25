"""Parse the shared numeric-function subset of C, C++, Java and TypeScript.

Normalize the checked grammar to typed Python and reuse the existing IR builder.
Never evaluate source expressions or copy arbitrary source text into the output.
"""

from __future__ import annotations

import builtins
import keyword
import math
import re
from dataclasses import dataclass

from codeweaver.diagnostics import DiagnosticBag, SourceSpan
from codeweaver.frontends.python import ParseResult, parse_source
from codeweaver.ir.base import walk
from codeweaver.ir.expressions import IRBinary, IRUnary

EXTENSIONS = {
    "c": (".c",),
    "cpp": (".cpp", ".cc", ".cxx"),
    "java": (".java",),
    "typescript": (".ts",),
}
_TOKEN = re.compile(
    r"\s+|//[^\n]*|/\*.*?\*/|[a-zA-Z_][a-zA-Z_0-9]*|[0-9]+(?:\.[0-9]+)?|"
    r'"(?:[^"\\\r\n]|\\.)*"|&&|\|\||::|<<|'
    r"===|!==|==|!=|<=|>=|\+\+|--|\+=|-=|\*=|.",
    re.S,
)
_IDENT = re.compile("[a-zA-Z_][a-zA-Z_0-9]*")
_RESERVED = {
    "int",
    "main",
    "print",
    "True",
    "False",
    "None",
    "return",
    "while",
    "if",
    "else",
    "class",
    "static",
    "public",
    "number",
    "function",
    "let",
    "const",
    "export",
    "long",
    "true",
    "false",
    "null",
    "this",
    "undefined",
    "arguments",
    "eval",
}


class _Parser:
    def __init__(
        self,
        source: str,
        language: str,
        tokens: dict[str, str] | None,
        wrap: bool,
        *,
        allow_binary64: bool,
    ):
        self.spellings = tokens or {}
        self.wrap = wrap
        self.source = source
        self.language = language
        self.ts = language == "typescript"
        self.allow_binary64 = allow_binary64
        self.binary64 = (
            allow_binary64
            and self.ts
            and source.partition("\n")[0].strip() == "// codeweaver: binary64"
        )
        self.tokens = (
            m
            for m in _TOKEN.finditer(source)
            if not m[0].isspace() and not m[0].startswith(("//", "/*"))
        )
        self.current = next(self.tokens, None)
        self.lines: list[str] = []
        self.functions: dict[str, int] = {}
        self.calls: list[tuple[str, int]] = []

    @property
    def native_type(self) -> str:
        return "double" if self.binary64 else "int"

    @property
    def python_type(self) -> str:
        return "float" if self.binary64 else "int"

    @property
    def token(self) -> str:
        if self.current is None:
            return ""
        raw = self.current[0]
        return self.spellings.get(raw, raw)

    def accept(self, token: str) -> bool:
        if self.token != token:
            return False
        self.current = next(self.tokens, None)
        return True

    def expect(self, token: str) -> None:
        if not self.accept(token):
            raise ValueError(f"expected {token!r}, found {self.token or 'end of input'!r}")

    def name(self) -> str:
        name = self.token
        if (
            not _IDENT.fullmatch(name)
            or keyword.iskeyword(name)
            or name in _RESERVED
            or (self.binary64 and not self.ts and name == "double")
            or hasattr(builtins, name)
        ):
            raise ValueError(f"unsupported identifier {name!r}")
        self.expect(name)
        return name

    def parse(self) -> str:
        java = self.language == "java"
        if java:
            self.accept("public")
            self.accept("final")
            self.expect("class")
            self.name()
            self.expect("{")
        while self.token and not (java and self.token == "}"):
            self.function()
        if java:
            self.expect("}")
        if self.token or not self.functions:
            raise ValueError("expected a file of numeric functions")
        for name, count in self.calls:
            if self.functions.get(name) != count:
                raise ValueError(f"unknown function or wrong argument count for {name}")
        return "\n".join(self.lines) + "\n"

    def binding(self) -> str:
        if not self.ts:
            self.expect(self.native_type)
        name = self.name()
        if name in self.locals:
            raise ValueError(f"duplicate binding {name}")
        if self.ts:
            self.expect(":")
            self.expect("number")
        return name

    def function(self) -> None:
        if self.ts:
            self.accept("export")
            self.expect("function")
        else:
            if self.language == "java":
                self.accept("public")
                self.expect("static")
            # The first signature fixes every local, argument and return in this file.
            if not self.functions and self.allow_binary64 and self.token == "double":
                self.binary64 = True
                self.wrap = False
            self.expect(self.native_type)
        name = self.name()
        if name in self.functions:
            raise ValueError(f"duplicate function {name}")
        self.expect("(")
        params = []
        self.locals: set[str] = set()
        if self.token != ")" and not (self.language == "c" and self.accept("void")):
            while True:
                param = self.binding()
                params.append(f"{param}: {self.python_type}")
                self.locals.add(param)
                if not self.accept(","):
                    break
        self.expect(")")
        if self.ts:
            self.expect(":")
            self.expect("number")
        self.functions[name] = len(params)
        self.lines.append(f"def {name}({', '.join(params)}) -> {self.python_type}:")
        if not self.block(1):
            raise ValueError("missing return on a possible path")

    def block(self, depth: int) -> bool:
        self.expect("{")
        indent = "    " * depth
        returns = False
        if self.token == "}":
            self.lines.append(indent + "pass")
        while not self.accept("}"):
            if returns:
                raise ValueError("unreachable statement")
            if self.token in ("if", "while"):
                kind = self.token
                self.expect(kind)
                self.expect("(")
                left = self.expression()
                op = self.token
                if op not in ("<", ">", "<=", ">=", "==", "!=") and not (
                    self.ts and op in ("===", "!==")
                ):
                    raise ValueError("expected a numeric comparison")
                self.expect(op)
                right = self.expression()
                self.expect(")")
                self.lines.append(f"{indent}{kind} {left} {op[:2]} {right}:")
                then_returns = self.block(depth + 1)
                if kind == "if" and self.accept("else"):
                    self.lines.append(indent + "else:")
                    returns = self.block(depth + 1) and then_returns
                continue
            if self.token == "return" and self.current:
                end = self.current.end()
                self.expect("return")
                if (
                    self.ts
                    and self.current
                    and re.search(r"[\r\n\u2028\u2029]", self.source[end : self.current.start()])
                ):
                    raise ValueError("line break after TypeScript return")
                self.lines.append(indent + "return " + self.expression())
                returns = True
            elif self.token == ("let" if self.ts else self.native_type) and depth == 1:
                if self.ts:
                    self.expect("let")
                name = self.binding()
                self.expect("=")
                self.lines.append(f"{indent}{name}: {self.python_type} = {self.expression()}")
                self.locals.add(name)
            else:
                name = self.name()
                if name not in self.locals or self.token not in ("=", "+=", "-=", "*="):
                    raise ValueError("expected assignment to a numeric local")
                op = self.token
                self.expect(op)
                rhs = self.expression()
                if self.wrap and op != "=":
                    # Lower compound updates before attaching arithmetic semantics.
                    rhs = f"{name} {op[0]} ({rhs})"
                    op = "="
                self.lines.append(f"{indent}{name} {op} {rhs}")
            self.expect(";")
        return returns

    def expression(self) -> str:
        # These operators have identical precedence and associativity in all five languages.
        parts = [self.atom()]
        while self.token in ("+", "-", "*"):
            parts.append(self.token)
            self.expect(self.token)
            parts.append(self.atom())
        return " ".join(parts)

    def atom(self) -> str:
        if self.accept("-"):
            return "-" + self.atom()
        if self.accept("("):
            expr = self.expression()
            self.expect(")")
            return f"({expr})"
        if self.binary64 and self.token and self.token[0].isdigit():
            value = self.token
            if not re.fullmatch(r"(?:0|[1-9][0-9]*)\.[0-9]+", value):
                raise ValueError("binary64 requires decimal literals with a fractional part")
            number = float(value)
            if not math.isfinite(number) or (number == 0 and value.strip("0.")):
                raise ValueError("literal outside the finite binary64 range")
            self.expect(value)
            return value
        if re.fullmatch("0|[1-9][0-9]{0,9}", self.token) and int(self.token) <= 2147483647:
            value = self.token
            self.expect(value)
            return value
        name = self.name()
        if name in self.locals:
            return name
        self.expect("(")
        args = []
        if self.token != ")":
            while True:
                args.append(self.expression())
                if not self.accept(","):
                    break
        self.expect(")")
        self.calls.append((name, len(args)))
        return f"{name}({', '.join(args)})"


@dataclass
class PortableFrontend:
    language: str
    display_name: str
    file_extensions: tuple[str, ...]
    grammar: str = ""
    tokens: dict[str, str] | None = None
    wrap32: bool = False
    supported_constructs: tuple[str, ...] = (
        "numeric functions, local assignments, calls, if/else, while, + - *",
    )
    known_limitations: tuple[str, ...] = (
        "Use one numeric domain per file. Built-in readers accept double functions or "
        "TypeScript with // codeweaver: binary64 on the first line. Otherwise use signed "
        "32-bit integers. Standard-header numeric C/C++ drivers support a restricted main and literal divisors.",
    )

    def parse_module(self, source: str, path: str) -> ParseResult:
        wrap = self.language == "java" or self.wrap32
        parser_class: type[_Parser] = _Parser
        if (
            self.language in ("c", "cpp")
            and not self.grammar
            and self.tokens is None
            and re.search(r"(?m)^\s*#\s*include\b", source)
        ):
            from codeweaver.frontends.native_driver import NativeDriver

            parser_class = NativeDriver
        parser = parser_class(
            source,
            self.grammar or self.language,
            self.tokens,
            wrap,
            allow_binary64=self.language in EXTENSIONS and not self.grammar and self.tokens is None,
        )
        try:
            if parser.language in ("c", "cpp") and re.search(r"\\[\r\n]", source):
                raise ValueError("line splicing is unsupported")
            normalized = parser.parse()
            result = parse_source(normalized, path)
            if parser_class is not _Parser:
                result.diagnostics.warning(
                    "CW0422",
                    "bounded numeric driver. Check counter ranges, assert settings and target output formatting",
                    stage=f"frontend/{self.language}",
                )
        except (ValueError, RecursionError) as exc:
            offset = parser.current.start() if parser.current else len(source)
            diagnostics = DiagnosticBag()
            diagnostics.error(
                "CW0420",
                f"unsupported {self.language} input: {exc}",
                stage=f"frontend/{self.language}",
                span=SourceSpan(path, source.count("\n", 0, offset) + 1, 0),
            )
            return ParseResult(None, diagnostics)
        if result.module:
            result.module.source_language = self.language
            result.module.meta["portablePython"] = normalized
            if parser.binary64:
                result.module.meta["numericDomain"] = "binary64"
            elif parser.wrap:
                result.module.meta["integerSemantics"] = "wrap32"
                for node in walk(result.module):
                    if isinstance(node, IRBinary | IRUnary):
                        node.meta["wrap32"] = True
        return result
