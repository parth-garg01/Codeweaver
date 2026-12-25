"""Restricted, non-executing reader for self-contained numeric C and C++ examples."""

import json
import re

from codeweaver.frontends.portable import _Parser

PRIORITY = {
    "||": 1,
    "&&": 2,
    "==": 3,
    "!=": 3,
    "<": 4,
    "<=": 4,
    ">": 4,
    ">=": 4,
    "+": 5,
    "-": 5,
    "*": 6,
    "/": 6,
}
NUMBER = r"(?:0|[1-9][0-9]*)(?:\.[0-9]+)?"
HEADERS = {"assert.h", "stdio.h", "math.h", "iostream"}


class NativeDriver(_Parser):
    def parse(self):
        self.defines = {}
        self.headers = set()
        self.procedures = set()
        while self.accept("#"):
            if self.accept("include"):
                self.expect("<")
                header = self.token
                self.expect(header)
                if self.accept("."):
                    self.expect("h")
                    header += ".h"
                self.expect(">")
                if header not in HEADERS or (header == "iostream" and self.language != "cpp"):
                    raise ValueError("unsupported header")
                self.headers.add(header)
            else:
                self.expect("define")
                key = self.name()
                value = self.token
                if not re.fullmatch(NUMBER, value) or not key.isupper() or key in self.defines:
                    raise ValueError("only literal numeric macros are supported")
                self.defines[key] = value
                self.expect(value)
        if not self.headers:
            raise ValueError("expected a standard header")
        self.binary64 = True
        self.main_seen = False
        normalized = super().parse()
        if not self.main_seen:
            raise ValueError("expected an int main entry point")
        return normalized

    def function(self):
        self.counters = set()
        self.pending = set()
        if self.token == "double":
            self.mode = "double"
            super().function()
            return
        if self.accept("static"):
            self.expect("void")
            name = self.name()
            if name in self.functions:
                raise ValueError("duplicate function")
            self.mode = "void"
            self.procedures.add(name)
            self.functions[name] = 0
            self.lines.append(f"def {name}() -> None:")
        else:
            if self.main_seen:
                raise ValueError("multiple entry points")
            self.expect("int")
            self.expect("main")
            self.main_seen = True
            self.mode = "main"
            self.lines.append("if __name__ == '__main__':")
        self.expect("(")
        self.accept("void")
        self.expect(")")
        self.locals = set()
        returned = self.block(1)
        if self.mode == "main" and (not returned or self.token):
            raise ValueError("main must be last and return zero")

    def block(self, depth):
        self.expect("{")
        indent = "    " * depth
        first = len(self.lines)
        returning = False
        scope = self.locals.copy()
        pending = self.pending.copy()
        while not self.accept("}"):
            if returning:
                raise ValueError("unreachable statement")
            if self.token in ("while", "if"):
                kind = self.token
                self.expect(kind)
                self.expect("(")
                test = self.expr(condition=True)
                self.expect(")")
                self.lines.append(f"{indent}{kind} {test}:")
                then = self.block(depth + 1)
                if kind == "if" and self.accept("else"):
                    self.lines.append(indent + "else:")
                    returning = self.block(depth + 1) and then
                continue
            if self.accept("return"):
                if self.mode == "main" and depth == 1:
                    self.expect("0")
                elif self.mode == "double":
                    self.lines.append(indent + "return " + self.expr())
                else:
                    raise ValueError("unexpected return")
                returning = True
            elif self.token in ("int", "double"):
                kind = self.token
                self.expect(kind)
                name = self.name()
                if name in self.locals or name in self.defines or name in self.pending:
                    raise ValueError("duplicate local")
                if self.accept("="):
                    if kind == "int":
                        if depth != 1 or not re.fullmatch(r"0|[1-9][0-9]{0,8}", self.token):
                            raise ValueError("expected integer counter initializer")
                        self.counters.add(name)
                        rhs = self.token
                        self.expect(rhs)
                    else:
                        rhs = self.expr()
                    self.lines.append(
                        f"{indent}{name}: {'int' if kind == 'int' else 'float'} = {rhs}"
                    )
                    self.locals.add(name)
                elif kind == "double":
                    self.pending.add(name)
                else:
                    raise ValueError("counter needs initialization")
            elif self.accept("assert"):
                if "assert.h" not in self.headers:
                    raise ValueError("expected assert.h")
                self.expect("(")
                self.lines.append(indent + "assert " + self.expr(condition=True))
                self.expect(")")
            elif self.accept("printf"):
                self.expect("(")
                label = self.string()
                self.expect(")")
                if "stdio.h" not in self.headers or "%" in label or not label.endswith("\n"):
                    raise ValueError("expected literal line output")
                self.lines.append(f"{indent}print({label[:-1]!r})")
            elif self.accept("std"):
                for token in ("::", "cout", "<<"):
                    self.expect(token)
                label = self.string()
                if "iostream" not in self.headers or not label.endswith(" "):
                    raise ValueError("expected space-delimited numeric line")
                self.expect("<<")
                value = self.expr()
                for token in ("<<", "std", "::", "endl"):
                    self.expect(token)
                self.lines.append(f"{indent}print({label[:-1]!r}, {value})")
            else:
                name = self.name()
                if name in self.procedures:
                    self.expect("(")
                    self.expect(")")
                    self.lines.append(f"{indent}{name}()")
                elif name in self.counters and self.accept("++"):
                    self.lines.append(f"{indent}{name} += 1")
                elif name in (self.locals | self.pending) - self.counters:
                    self.expect("=")
                    rhs = self.expr()
                    annotation = ": float" if name in self.pending else ""
                    self.lines.append(f"{indent}{name}{annotation} = {rhs}")
                    self.pending.discard(name)
                    self.locals.add(name)
                else:
                    raise ValueError("expected local assignment or procedure")
            self.expect(";")
        if first == len(self.lines):
            self.lines.append(indent + "pass")
        self.locals = scope
        self.pending = pending
        return returning

    def string(self):
        value = self.token
        if not re.fullmatch(r'"(?:[^"\\\r\n]|\\[nt])*"', value):
            raise ValueError("expected literal string")
        self.expect(value)
        return json.loads(value)

    @staticmethod
    def numeric(value, kind):
        return f"(1.0 if {value} else 0.0)" if kind == "bool" else value

    def expr(self, *, condition=False):
        value, kind = self.binary(1)
        if condition:
            if kind != "bool":
                raise ValueError("expected a comparison")
            return value
        return self.numeric(value, kind)

    def binary(self, level):
        left, kind = self.operand()
        while PRIORITY.get(self.token, 0) >= level:
            op = self.token
            self.expect(op)
            if op == "/" and (not re.fullmatch(NUMBER, self.token) or float(self.token) == 0):
                raise ValueError("division requires a nonzero literal")
            right, rkind = self.binary(PRIORITY[op] + 1)
            if op in ("&&", "||"):
                if kind != "bool" or rkind != "bool":
                    raise ValueError("logical operators require comparisons")
                left = f"({left} {'and' if op == '&&' else 'or'} {right})"
            else:
                if op == "/" and kind != "double" and rkind != "double":
                    raise ValueError("integer division is unsupported")
                left = f"({self.numeric(left, kind)} {op} {self.numeric(right, rkind)})"
                if PRIORITY[op] <= 4:
                    kind = "bool"
                elif rkind == "double" or kind == "double":
                    kind = "double"
                else:
                    kind = "int"
        return left, kind

    def operand(self):
        if self.accept("-"):
            value, kind = self.operand()
            return "-" + self.numeric(value, kind), kind if kind != "bool" else "int"
        if self.accept("("):
            value = self.binary(1)
            self.expect(")")
            # Parentheses keep their expression type for enclosing operators.
            return value
        if self.token in self.defines or re.fullmatch(NUMBER, self.token):
            token = self.token
            self.expect(token)
            number = self.defines.get(token, token)
            if float(number) > 2**53:
                raise ValueError("literal out of range")
            return (number, "double") if "." in number else (number + ".0", "int")
        name = self.name()
        if name in self.locals:
            return name, "int" if name in self.counters else "double"
        self.expect("(")
        args = []
        if self.token != ")":
            while True:
                args.append(self.expr())
                if not self.accept(","):
                    break
        self.expect(")")
        if name == "fabs" and len(args) == 1 and "math.h" in self.headers:
            return f"abs({args[0]})", "double"
        if name in self.procedures:
            raise ValueError("void call inside an expression")
        self.calls.append((name, len(args)))
        return f"{name}({', '.join(args)})", "double"
