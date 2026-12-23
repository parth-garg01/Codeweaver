"""Check a finite return-value certificate with only the stdlib and language tools.

This file can run on its own with python -I. It imports neither the translator
nor its execution drivers. The certificate is a replay claim, not a signature.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

_FORMAT = "integer-returns-v1"
_SUFFIXES = {
    "c": (".c",),
    "cpp": (".cc", ".cpp", ".cxx"),
    "python": (".py",),
    "typescript": (".ts",),
    "java": (".java",),
}


def seal(data: dict, witness: dict) -> dict:
    """Bind both file sets and the exact observations. Only equal returns qualify."""
    fn = witness["function"]
    cases = witness["cases"]
    if not isinstance(fn, str) or not re.fullmatch("[a-zA-Z_][a-zA-Z_0-9]*", fn):
        raise ValueError("invalid function")
    if not isinstance(cases, list) or not 1 <= len(cases) <= 256:
        raise ValueError("invalid cases")
    for row in cases:
        if (
            not isinstance(row, list)
            or len(row) != len(cases[0])
            or len(row) > 12
            or any(type(x) is not int or not -(2**31) <= x < 2**31 for x in row)
        ):
            raise ValueError("invalid int32 arguments")
    for key in ("sourceValues", "targetValues"):
        values = witness[key]
        if (
            not isinstance(values, list)
            or len(values) != len(cases)
            or any(type(x) is not int for x in values)
        ):
            raise ValueError("invalid observations")
    if witness["sourceValues"] != witness["targetValues"]:
        raise ValueError("cannot certify different return values")
    binding = {key: data[key] for key in ("source", "target", "inputs", "outputs")}
    payload = [_FORMAT, binding, fn, cases, witness["sourceValues"]]
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return {"format": _FORMAT, "sha256": digest}


def _stage(root: Path, dest: Path, files: dict) -> None:
    if not isinstance(files, dict) or not files:
        raise ValueError("missing files")
    for name, expected in files.items():
        path = Path(name)
        if not path.parts or path.is_absolute() or ".." in path.parts or path.as_posix() != name:
            raise ValueError("invalid path")
        src = root
        for part in path.parts:
            src = src / part
            if src.is_symlink():
                raise ValueError("symlink in certificate")
        raw = src.read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError(f"changed file: {name}")
        (dest / path).parent.mkdir(parents=True, exist_ok=True)
        (dest / path).write_bytes(raw)


def _replay(cwd: Path, files: dict, lang: str, generated: bool, witness: dict) -> list[int]:
    def run(*args: str) -> str:
        try:
            result = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=30)
        except subprocess.TimeoutExpired as exc:
            raise ValueError(f"{args[0]} timed out during independent replay") from exc
        if result.returncode:
            raise ValueError(f"{args[0]} failed: {result.stderr[:500]}")
        return result.stdout

    paths = [
        name
        for name in files
        if name.endswith(_SUFFIXES[lang])
        and not (generated and name == "src/main/java/cwrt/Py.java")
    ]
    if len(paths) != 1 or not re.fullmatch(r"[A-Za-z_0-9/]+\.[a-z]+", paths[0]):
        raise ValueError("expected one library")
    lib = paths[0]
    fn, cases = witness["function"], witness["cases"]
    calls = [f"{fn}({','.join(map(str, row))})" for row in cases]
    if lang == "python":
        script = (
            f"import runpy\nf=runpy.run_path({lib!r})[{fn!r}]\nfor row in {cases!r}:\n"
            " value = f(*row)\n"
            " if type(value) is not int: raise TypeError('expected integer return')\n"
            " print(value)"
        )
        stdout = run(sys.executable, "-I", "-c", script)
    elif lang == "typescript":
        run(
            "tsc",
            lib,
            "--strict",
            "--target",
            "es2022",
            "--module",
            "es2022",
            "--outDir",
            "compiled",
        )
        (cwd / "compiled" / Path(lib).with_suffix(".js").name).rename(cwd / "subject.mjs")
        script = (
            f"import * as lib from './subject.mjs';for(const row of {cases}) {{"
            f"const value = lib.{fn}(...row);"
            "if (!Number.isInteger(value)) throw new TypeError('expected integer return');"
            "console.log(BigInt(value).toString());}"
        )
        stdout = run("node", "--input-type=module", "-e", script)
    elif lang == "java":
        text = (cwd / lib).read_text()
        package = re.search(r"^package ([\w.]+);", text, re.M)
        cls = re.search(r"\bclass\s+([a-zA-Z_]\w*)", text)
        if not cls:
            raise ValueError("no Java class")
        body = "".join(f"emit({cls[1]}.{call});\n" for call in calls)
        driver = (
            (package[0] if package else "")
            + "class CWReplay {static void emit(java.lang.Object value) {"
            "if (!(value instanceof java.lang.Integer || value instanceof java.lang.Long)) "
            'throw new java.lang.IllegalArgumentException("expected integer return");'
            "java.lang.System.out.println(value);} public static void main(java.lang.String[] args){"
            + body
            + "}}"
        )
        with (cwd / "CWReplay.java").open("x") as stream:
            stream.write(driver)
        run(
            "javac",
            "-d",
            "classes",
            "CWReplay.java",
            *[name for name in files if name.endswith(".java")],
        )
        stdout = run("java", "-cp", "classes", (package[1] + "." if package else "") + "CWReplay")
    else:
        cpp = lang == "cpp"
        prefix = ""
        include = Path(lib)
        if generated:
            include = include.with_suffix(".hpp" if cpp else ".h")
            if cpp:
                ns = re.search(r"^namespace ([\w:]+) \{", (cwd / include).read_text(), re.M)
                if not ns:
                    raise ValueError("missing namespace")
                prefix = ns[1] + "::"
        driver = "cw_replay.cpp" if cpp else "cw_replay.c"
        with (cwd / driver).open("x") as stream:
            if cpp:
                stream.write("#include <type_traits>\n")
            stream.write(f'#include <stdio.h>\n#include "{include}"\nint main(void){{\n')
            for call in calls:
                # Check before casting for printf, which would otherwise truncate a double.
                if cpp:
                    expected = "std::int64_t" if generated else "int"
                    stream.write(
                        f"static_assert(std::is_same_v<decltype({prefix}{call}), {expected}>, "
                        '"expected integer return");\n'
                    )
                else:
                    expected = "int64_t" if generated else "int"
                    stream.write(
                        f"_Static_assert(_Generic({call}, {expected}: 1, default: 0), "
                        '"expected integer return");\n'
                    )
                stream.write(f'printf("%lld\\n", (long long){prefix}{call});\n')
            stream.write("return 0;}\n")
        run(
            "c++" if cpp else "cc",
            "-std=c++20" if cpp else "-std=c11",
            driver,
            *(["-Isrc", lib] if generated else []),
            "-lm",
            "-o",
            "replay",
        )
        stdout = run("./replay")
    lines = stdout.splitlines()
    if len(lines) != len(cases) or not all(re.fullmatch("-?[0-9]+", s) for s in lines):
        raise ValueError("invalid return stream")
    return list(map(int, lines))


def _typed_checker():
    # Load only the sibling from the trusted checkout, never from a project.
    spec = importlib.util.spec_from_file_location(
        "cw_observations", Path(__file__).resolve().with_name("observations.py")
    )
    if spec is None or spec.loader is None:
        raise ValueError("missing typed checker")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check(root: Path, output: Path, *, allow_tests: bool = False) -> dict:
    manifest = output / "codeweaver.verify.json"
    if manifest.is_symlink():
        raise ValueError("manifest cannot be a symlink")
    data = json.loads(manifest.read_bytes())
    witness = data["witness"]
    typed = _typed_checker() if "contract" in witness else None
    if (
        type(data["version"]) is not int
        or data["version"] != 1
        or data["source"] not in _SUFFIXES
        or data["target"] not in _SUFFIXES
        or (typed.seal(data, witness) if typed else seal(data, witness))
        != witness.get("certificate")
    ):
        raise ValueError("invalid or missing return certificate")
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / "source", Path(tmp) / "target"
        _stage(root, src, data["inputs"])
        _stage(output, dst, data["outputs"])
        if typed:
            if (
                typed.signature(
                    src / typed.library(data["inputs"], data["source"]),
                    witness["function"],
                    data["source"],
                )
                != witness["contract"]
            ):
                raise ValueError("typed certificate differs from source signature")
        if not allow_tests:
            return {"integrity": "matched", "behavior": "unverified"}
        for folder, key, files in ((src, "source", "inputs"), (dst, "target", "outputs")):
            if typed:
                values = typed.execute(
                    folder,
                    data[files],
                    data[key],
                    witness["function"],
                    witness["contract"],
                    witness["cases"],
                    original=key == "source",
                )
            else:
                values = _replay(folder, data[files], data[key], key == "target", witness)
            if values != witness["sourceValues"]:
                raise ValueError(f"{key} replay disagrees with certificate")
    return {"integrity": "matched", "behavior": "matched", "cases": len(witness["cases"])}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--allow-tests", action="store_true", help="execute both trusted libraries")
    args = parser.parse_args()
    try:
        report = check(args.source, args.output, allow_tests=args.allow_tests)
    except (
        ValueError,
        OSError,
        TypeError,
        KeyError,
        subprocess.TimeoutExpired,
        RecursionError,
    ) as exc:
        parser.exit(1, f"certificate rejected: {exc}\n")
    print(json.dumps(report))
    sys.exit(0 if args.allow_tests else 3)
