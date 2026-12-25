"""Opt-in bundling for unary TypeScript arithmetic with a local numeric constant."""

import keyword
import math
import posixpath
import re

from codeweaver.frontends.python import parse_source

NAME = r"[A-Za-z_][A-Za-z_0-9]*"
NUMBER = r"(?:0|[1-9]\d*)(?:\.\d+)?"
HEADER = re.compile(
    rf'import\s+{{\s*({NAME})\s*}}\s+from\s+["\']([.][./\w-]*\.ts)["\']\s*;\s*'
    rf"export\s+function\s+({NAME})\s*\(\s*({NAME})\s*:\s*number\s*\)\s*:\s*number\s*{{(.*)}}",
    re.S,
)


def clean(source):
    source = re.sub(r"/\*.*?\*/|//[^\r\n]*", " ", source, flags=re.S).strip()
    if "\\" in source or "\u2028" in source or "\u2029" in source:
        raise ValueError("unsupported escape or line separator")
    return source


def literal(module, name):
    """Require a declaration-only dependency. Never run an initializer."""
    constants = {}
    for stmt in clean(module).split(";"):
        if not stmt.strip():
            continue
        m = re.fullmatch(rf"\s*export\s+const\s+({NAME})\s*=\s*(.*?)\s*", stmt, re.S)
        if not m or m[1] in constants:
            raise ValueError("expected distinct exported constants")
        expr = m[2]
        # Unused computed exports are allowed only in this restricted grammar.
        atom = rf"(?:{NUMBER}|{NAME}|Math\.pow\({NUMBER},\s*{NUMBER}\))"
        if not re.fullmatch(rf'-?{atom}(?:\s*[*/]\s*{atom})*|Symbol\.for\("[\w-]+"\)', expr):
            raise ValueError("unsupported constant initializer")
        constants[m[1]] = expr
    value = constants.get(name, "")
    if not re.fullmatch(rf"-?{NUMBER}", value) or not math.isfinite(float(value)):
        raise ValueError(f"{name} must be an exported finite decimal literal")
    return float(value)


def normalize(text, path, read):
    match = HEADER.fullmatch(clean(text))
    if not match:
        raise ValueError("expected one local numeric import and an exported unary function")
    const, ref, name, arg, body = match.groups()
    if not ref.startswith(("./", "../")):
        raise ValueError("expected relative import")
    dependency = posixpath.normpath(posixpath.join(posixpath.dirname(path), ref))
    if dependency.startswith("../") or dependency == path:
        raise ValueError("import outside project or self import")
    value = literal(read(dependency), const)
    names = {const, name, arg}
    if len(names) != 3 or any(
        keyword.iskeyword(n)
        or n in {"int", "float", "Math", "cw_value", "True", "False", "None", "__debug__"}
        for n in names
    ):
        raise ValueError("invalid or conflicting bindings")
    body = body.strip()
    local = re.fullmatch(rf"const\s+({NAME})\s*=\s*([^;]+);\s*return[ \t]+([^;]+);", body)
    clear_zero = False
    if local:
        var, expr, ret = local.groups()
        if var in names or var == "Math":
            raise ValueError("shadowed binding")
        if re.fullmatch(rf"Math\.trunc\(\s*{var}\s*\)", ret):
            expr = f"Math.trunc({expr})"
        elif re.fullmatch(rf"{var}\s*===\s*0\s*\?\s*0\s*:\s*{var}", ret):
            clear_zero = True
        elif ret != var:
            raise ValueError("unsupported use of numeric local")
    else:
        result = re.fullmatch(r"return[ \t]+([^;]+);", body)
        if not result:
            raise ValueError("expected a single arithmetic return")
        expr = result[1]
    trunc = re.fullmatch(r"Math\.trunc\(\s*(.*?)\s*\)", expr, re.S)
    op = re.fullmatch(rf"{arg}\s*([*/+-])\s*{const}", trunc[1] if trunc else expr)
    if not op or (op[1] == "/" and value == 0):
        raise ValueError("expected parameter arithmetic with nonzero divisor")
    lines = [
        f"def {name}({arg}: float) -> float:",
        f"    cw_value: float = {arg} {op[1]} {value!r}",
    ]
    if trunc:
        # Avoid an out-of-range integer conversion. Above 2**52 every
        # representable finite binary64 number already has no fractional part.
        lines.extend(
            [
                "    if cw_value != cw_value or cw_value >= 4503599627370496.0 or cw_value <= -4503599627370496.0:",
                "        return cw_value",
                "    if cw_value > -1.0 and cw_value < 1.0:",
                "        return 0.0" if clear_zero else "        return cw_value * 0.0",
                "    return float(int(cw_value))",
            ]
        )
    else:
        if clear_zero:
            lines.extend(["    if cw_value == 0.0:", "        return 0.0"])
        lines.append("    return cw_value")
    return "\n".join(lines) + "\n", dependency


def parse_entry(text, path, read):
    normalized, dependency = normalize(text, path, read)
    parsed = parse_source(normalized, path)
    if parsed.module:
        parsed.module.source_language = "typescript"
        parsed.module.meta.update(
            portablePython=normalized, numericDomain="binary64", constantSource=dependency
        )
        parsed.diagnostics.warning(
            "CW0421",
            f"bundled numeric entry with literal from {dependency}. Other exports are excluded",
            stage="frontend/typescript",
        )
    return parsed
