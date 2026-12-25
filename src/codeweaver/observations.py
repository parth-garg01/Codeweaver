"""Typed observation of trusted functions and their generated counterparts.

No project imports. The standalone replay checker loads this sibling module
for typed certificates. All inputs and observation formats are checked before use.
"""

from __future__ import annotations

import ast
import hashlib
import json
import math
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

FORMAT = "typed-effects-v1"
LIST = "list[int]"
_TYPES = {"bool", "int", "float", "str", LIST}


def _uncomment(source: str) -> str:
    return re.sub(r"//[^\r\n]*|/\*.*?\*/", " ", source, flags=re.S)


def _portable_signature(source: str, name: str, lang: str) -> dict:
    """Check the selected binary64 declaration without importing the translator."""
    if lang == "typescript":
        if source.partition("\n")[0].strip() != "// codeweaver: binary64":
            raise ValueError("TypeScript observation needs a binary64 declaration")
        pattern = rf"\bexport\s+function\s+{name}\s*\(([^()]*)\)\s*:\s*number\s*\{{"
        parameter = r"[a-zA-Z_]\w*\s*:\s*number"
    elif lang in ("c", "cpp", "java"):
        pattern = rf"\bdouble\s+{name}\s*\(([^()]*)\)\s*\{{"
        parameter = r"double\s+[a-zA-Z_]\w*"
    else:
        raise ValueError("unsupported observation language")
    matches = re.findall(pattern, _uncomment(source))
    if len(matches) != 1:
        raise ValueError("expected one callable binary64 function")
    args = matches[0].strip()
    params = [] if not args or (lang == "c" and args == "void") else args.split(",")
    if len(params) > 12 or any(not re.fullmatch(parameter, p.strip()) for p in params):
        raise ValueError("expected up to 12 binary64 parameters")
    return {"arguments": ["float"] * len(params), "returns": "float", "async": False}


def signature(source: Path, name: str, lang: str = "python") -> dict:
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        raise ValueError("expected a simple function name")
    if lang != "python":
        return _portable_signature(source.read_text(encoding="utf-8"), name, lang)
    functions = [
        f
        for f in ast.parse(source.read_bytes()).body
        if isinstance(f, ast.FunctionDef | ast.AsyncFunctionDef) and f.name == name
    ]
    if len(functions) != 1:
        raise ValueError("expected one top-level function")
    fn = functions[0]
    args = fn.args
    if fn.decorator_list or args.kwonlyargs or args.kwarg or args.vararg or args.posonlyargs:
        raise ValueError("expected an undecorated positional function")
    types = [ast.unparse(a.annotation) if a.annotation else "" for a in args.args]
    result = ast.unparse(fn.returns) if fn.returns else ""
    if len(types) > 12 or set(types) - _TYPES or result not in _TYPES | {"None"}:
        raise ValueError(
            "annotate inputs and output with bool, int, float, str, list[int] or a None return"
        )
    return {"arguments": types, "returns": result, "async": isinstance(fn, ast.AsyncFunctionDef)}


def _integer(x: Any) -> bool:
    return type(x) is int and -(2**31) <= x < 2**31


def validate(spec: dict, rows: list) -> None:
    if not isinstance(rows, list) or not 1 <= len(rows) <= 256:
        raise ValueError("expected 1 to 256 typed cases")
    for row in rows:
        if not isinstance(row, list) or len(row) != len(spec["arguments"]):
            raise ValueError("argument count differs from annotations")
        for index, (kind, x) in enumerate(zip(spec["arguments"], row, strict=True)):
            if kind == "bool" and type(x) is bool:
                continue
            if kind == "int" and _integer(x):
                continue
            if kind == "float" and type(x) is float and math.isfinite(x):
                continue
            if kind == "str" and isinstance(x, str) and "\0" not in x and len(x.encode()) <= 4096:
                continue
            if kind == LIST:
                if isinstance(x, list) and len(x) <= 1024 and all(_integer(item) for item in x):
                    continue
                if (
                    isinstance(x, dict)
                    and set(x) == {"ref"}
                    and type(x["ref"]) is int
                    and 0 <= x["ref"] < index
                    and spec["arguments"][x["ref"]] == LIST
                ):
                    continue
            raise ValueError(f"argument {index} must match {kind} within the typed input limits")


def _run(folder: Path, *args: str) -> str:
    try:
        result = subprocess.run(args, cwd=folder, capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"{args[0]} timed out during typed replay") from exc
    if result.returncode:
        raise ValueError(f"{args[0]} failed: {(result.stderr or result.stdout)[:800]}")
    return result.stdout


# Tokens keep booleans distinct from integers, strings unambiguous and signed zeros exact.
_PY = """
import asyncio,json,math,runpy,struct
lib,name,spec,rows=json.load(open("request.json"))
fn=runpy.run_path(lib)[name]
def emit(t,v):
    if t=="None" and v is None: print("N")
    elif t=="bool" and type(v) is bool: print("B"+str(int(v)))
    elif t=="int" and type(v) is int: print("I"+str(v))
    elif t=="float" and type(v) is float: print("F"+("nan" if math.isnan(v) else struct.pack(">d",v).hex()))
    elif t=="str" and type(v) is str: print("S"+v.encode().hex())
    elif t=="list[int]" and type(v) is list and all(type(i) is int for i in v): print("L"+",".join(map(str,v)))
    else: raise TypeError("unexpected return or list element type")
for row in rows:
    for i,v in enumerate(row):
        if isinstance(v,dict): row[i]=row[v["ref"]]
    value=fn(*row)
    emit(spec["returns"], asyncio.run(value) if spec["async"] else value)
    for kind,arg in zip(spec["arguments"],row):
        if kind=="list[int]": emit(kind,arg)
"""
_JS = """
import * as subject from "./subject.mjs";
import {readFileSync} from "node:fs";
const [,name,spec,rows]=JSON.parse(readFileSync("request.json","utf8"));
function emit(t,v){
 if(t==="None" && (v===null || v===undefined)) console.log("N");
 else if(t==="bool" && typeof v==="boolean") console.log(v?"B1":"B0");
 else if(t==="int" && Number.isSafeInteger(v)) console.log("I"+v);
 else if(t==="float" && typeof v==="number"){
   const b=Buffer.alloc(8); b.writeDoubleBE(v); console.log("F"+(Number.isNaN(v)?"nan":b.toString("hex")));
 }else if(t==="str" && typeof v==="string") console.log("S"+Buffer.from(v).toString("hex"));
 else if(t==="list[int]" && Array.isArray(v) && Array.from(v).every(Number.isSafeInteger)) console.log("L"+v.join(","));
 else throw new TypeError("unexpected return or list element type");
}
for (const row of rows) {
 row.forEach((v,i)=>{if(v?.ref!==undefined) row[i]=row[v.ref];});
 const value=subject[name](...row);
 if(spec.async && !(value instanceof Promise)) throw new TypeError("expected Promise");
 emit(spec.returns,spec.async?await value:value);
 spec.arguments.forEach((t,i)=>{if(t==="list[int]")emit(t,row[i]);});
}
"""

_JAVA = """
static void emit(String t,Object v) {
 if(t.equals("bool") && v instanceof Boolean b) System.out.println(b?"B1":"B0");
 else if(t.equals("int") && v instanceof Long) System.out.println("I"+v);
 else if(t.equals("float") && v instanceof Double d)
    System.out.println("F"+(Double.isNaN(d)?"nan":String.format("%016x",Double.doubleToLongBits(d))));
 else if(t.equals("str") && v instanceof String s)
    System.out.println("S"+java.util.HexFormat.of().formatHex(s.getBytes(java.nio.charset.StandardCharsets.UTF_8)));
 else if(t.equals("list[int]") && v instanceof java.util.List<?> a) {
    java.util.StringJoiner j=new java.util.StringJoiner(",");
    for(Object x:a) { if(!(x instanceof Long))throw new IllegalArgumentException(); j.add(x.toString()); }
    System.out.println("L"+j);
 } else throw new IllegalArgumentException("unexpected observation type");
}
"""


def _literal(kind: str, value: Any, lang: str) -> str:
    if isinstance(value, dict):
        return f"a{value['ref']}"
    if kind == "str":
        raw = value.encode()
        if lang == "java":
            return f'new String(java.util.HexFormat.of().parseHex("{raw.hex()}"),java.nio.charset.StandardCharsets.UTF_8)'
        quoted = '"' + "".join(f"\\{x:03o}" for x in raw) + '"'
        return f"std::string({quoted})" if lang == "cpp" else quoted
    if kind == "bool":
        return str(value).lower()
    if kind == "float":
        return repr(value)
    suffix = "L" if lang == "java" else "LL"
    if kind == "int":
        return str(value) + suffix
    items = ",".join(str(x) + suffix for x in value)
    if lang == "java":
        return f"new java.util.ArrayList<Long>(java.util.List.of({items}))"
    if lang == "cpp":
        return "std::vector<std::int64_t>{" + items + "}"
    return f"cw_list_i64_of({len(value)},(int64_t[]){{{items or '0'}}})"


def _native_emit(kind: str, expr: str, lang: str) -> str:
    if kind == "None":
        # Validate the callable signature independently before discarding a result.
        if lang == "cpp":
            return f'static_assert(std::is_void_v<decltype({expr})>);{expr};puts("N");'
        if lang == "java":
            return f'{expr};System.out.println("N");'
        return f'{expr};puts("N");'
    if lang == "java":
        return f'emit("{kind}",{expr});'
    cpp = lang == "cpp"
    typ = {
        "int": "int64_t",
        "bool": "bool",
        "float": "double",
        "str": "std::string" if cpp else "cw_str",
        LIST: "std::vector<std::int64_t>" if cpp else "cw_list_i64*",
    }[kind]
    check = (
        f"static_assert(std::is_same_v<decltype({expr}),{typ}>);"
        if cpp
        else f'_Static_assert(_Generic(({expr}),{typ}:1,default:0),"unexpected return type");'
    )
    if kind == "int":
        body = r'printf("I%lld\n",(long long)v);'
    elif kind == "bool":
        body = 'puts(v?"B1":"B0");'
    elif kind == "float":
        body = r'uint64_t bits; memcpy(&bits,&v,8); if(isnan(v))puts("Fnan");else printf("F%016llx\n",(unsigned long long)bits);'
    elif kind == "str":
        text = "v.data()" if cpp else "v"
        size = "v.size()" if cpp else "strlen(v)"
        body = f'putchar(83); for(size_t i=0;i<{size};i++)printf("%02x",(unsigned char){text}[i]); putchar(10);'
    else:
        size = "v.size()" if cpp else "(size_t)v->len"
        item = "v[i]" if cpp else "v->items[i]"
        body = f'putchar(76);for(size_t i=0;i<{size};i++)printf("%s%lld",i?",":"",(long long){item});putchar(10);'
    return "{" + check + f"{typ} v={expr};" + body + "}"


def _compiled(
    folder: Path,
    lang: str,
    path: Path,
    name: str,
    spec: dict,
    rows: list,
    files: dict,
    original: bool,
) -> str:
    java, cpp = lang == "java", lang == "cpp"
    prefix = package = ""
    header = path.with_suffix(".hpp" if cpp else ".h")
    if java:
        content = (folder / path).read_text()
        match = re.search(r"^package ([\w.]+);", content, re.M)
        package = match[1] + "." if match else ""
        if original:
            classes = re.findall(r"\bclass\s+([a-zA-Z_]\w*)\s*\{", _uncomment(content))
            if len(classes) != 1:
                raise ValueError("expected one Java class")
            prefix = classes[0] + "."
        else:
            prefix = path.stem + "."
    elif original:
        header = path
    elif cpp:
        ns = re.search(r"^namespace ([\w:]+) \{", (folder / header).read_text(), re.M)
        if not ns:
            raise ValueError("missing C++ namespace")
        prefix = ns[1] + "::"
    chunks = []
    for row in rows:
        parts = []
        for i, (kind, value) in enumerate(zip(spec["arguments"], row, strict=True)):
            if java:
                # Keep Java overload resolution aligned with the declared list interface.
                decl = "java.util.List<Long>" if kind == LIST else "var"
            elif cpp:
                decl = "auto&" if isinstance(value, dict) else "auto"
            else:
                decl = {
                    "int": "int64_t",
                    "float": "double",
                    "str": "cw_str",
                    "bool": "bool",
                    LIST: "cw_list_i64*",
                }[kind]
            parts.append(f"{decl} a{i}={_literal(kind, value, lang)};")
        args = ",".join(f"a{i}" for i in range(len(row)))
        parts.append(_native_emit(spec["returns"], f"{prefix}{name}({args})", lang))
        for i, kind in enumerate(spec["arguments"]):
            if kind == LIST:
                # Aliases use references in C++, so observe the original variable.
                j = i
                while isinstance(row[j], dict):
                    j = row[j]["ref"]
                parts.append(_native_emit(kind, f"a{j}", lang))
        chunks.append("{" + "\n".join(parts) + "}")
    body = "\n".join(chunks)
    if spec["returns"] == "None":
        if java:
            param_types = {
                "int": "long",
                "bool": "boolean",
                "float": "double",
                "str": "String",
                LIST: "java.util.List",
            }
            params = "".join(f",{param_types[t]}.class" for t in spec["arguments"])
            body = (
                f'if({path.stem}.class.getDeclaredMethod("{name}"{params}).getReturnType()!=void.class) '
                'throw new IllegalArgumentException("expected void");' + body
            )
        elif lang == "c":
            args_c = (
                ",".join(
                    {
                        "int": "int64_t",
                        "float": "double",
                        "bool": "bool",
                        "str": "cw_str",
                        LIST: "cw_list_i64*",
                    }[kind]
                    for kind in spec["arguments"]
                )
                or "void"
            )
            body = (
                f'_Static_assert(_Generic(&{name},void (*)({args_c}):1,default:0),"expected void");'
                + body
            )
    if java:
        pkg = "package " + package[:-1] + ";" if package else ""
        with (folder / "CWObserve.java").open("x") as stream:
            stream.write(
                pkg
                + "class CWObserve {"
                + _JAVA
                + "public static void main(String[] args) throws ReflectiveOperationException{"
                + body
                + "}}"
            )
        _run(
            folder,
            "javac",
            "-d",
            "classes",
            "CWObserve.java",
            *[p for p in files if p.endswith(".java")],
        )
        return _run(folder, "java", "-cp", "classes", package + "CWObserve")
    driver = "cw_observe.cpp" if cpp else "cw_observe.c"
    with (folder / driver).open("x") as stream:
        stream.write(
            "#include <stdio.h>\n#include <stdint.h>\n#include <math.h>\n#include <string.h>\n"
        )
        if cpp:
            stream.write("#include <type_traits>\n")
        stream.write(f'#include "{header}"\nint main(void){{\n' + body + "return 0;}")
    _run(
        folder,
        "c++" if cpp else "cc",
        "-std=c++20" if cpp else "-std=c11",
        "-Isrc",
        driver,
        "-ffp-contract=off",
        *([] if original else [str(path)]),
        "-lm",
        "-o",
        "cw_observe",
    )
    return _run(folder, "./cw_observe")


def library(files: dict, lang: str) -> Path:
    suffix = {
        "python": ".py",
        "typescript": ".ts",
        "c": ".c",
        "cpp": (".cpp", ".cc", ".cxx"),
        "java": ".java",
    }[lang]
    paths = [p for p in files if p.endswith(suffix) and p != "src/main/java/cwrt/Py.java"]
    if len(paths) != 1 or not re.fullmatch(r"[A-Za-z_0-9/]+\.[a-z]+", paths[0]):
        raise ValueError("typed verification needs a single library with a simple filename")
    return Path(paths[0])


def execute(
    folder: Path,
    files: dict,
    lang: str,
    name: str,
    spec: dict,
    rows: list,
    *,
    original: bool = False,
) -> list[list[str]]:
    validate(spec, rows)
    path = library(files, lang)
    if spec["async"] and lang not in ("python", "typescript"):
        raise ValueError("async observation requires Python and TypeScript")
    if lang in ("python", "typescript"):
        with (folder / "request.json").open("x") as stream:
            json.dump([str(path), name, spec, rows], stream, allow_nan=False)
        if lang == "python":
            output = _run(folder, sys.executable, "-I", "-c", _PY)
        else:
            _run(
                folder,
                "tsc",
                str(path),
                "--strict",
                "--target",
                "es2022",
                "--module",
                "es2022",
                "--outDir",
                "compiled",
            )
            (folder / "compiled" / path.with_suffix(".js").name).rename(folder / "subject.mjs")
            # Python private functions stay private in shipped TypeScript.
            # Expose a requested binding only in the temporary observation driver.
            if not original and re.fullmatch(r"_[A-Za-z0-9_]+", name):
                subject = folder / "subject.mjs"
                if re.search(rf"^function {name}\(", subject.read_text(), re.M):
                    with subject.open("a") as module:
                        module.write(f"\nexport {{ {name} }};\n")
            output = _run(folder, "node", "--input-type=module", "-e", _JS)
    else:
        output = _compiled(folder, lang, path, name, spec, rows, files, original)
    tokens = output.splitlines()
    width = 1 + spec["arguments"].count(LIST)
    if len(tokens) != width * len(rows):
        raise ValueError("unexpected output during typed replay")
    return [tokens[i : i + width] for i in range(0, len(tokens), width)]


def seal(data: dict, witness: dict) -> dict:
    spec = witness["contract"]
    validate(spec, witness["cases"])
    for values in (witness["sourceValues"], witness["targetValues"]):
        if not isinstance(values, list) or any(
            not isinstance(row, list)
            or len(row) != 1 + spec["arguments"].count(LIST)
            or not all(isinstance(x, str) for x in row)
            for row in values
        ):
            raise ValueError("invalid typed observations")
    if witness["sourceValues"] != witness["targetValues"] or len(witness["cases"]) != len(
        witness["sourceValues"]
    ):
        raise ValueError("typed observations disagree")
    parts = [data[k] for k in ("source", "target", "inputs", "outputs")]
    parts.extend(witness[k] for k in ("contract", "function", "cases", "sourceValues"))
    raw = json.dumps([FORMAT, *parts], sort_keys=True, allow_nan=False).encode()
    return {"format": FORMAT, "sha256": hashlib.sha256(raw).hexdigest()}
