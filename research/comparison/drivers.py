"""Persistent processes which execute one real call for each pool index."""

import json
import select
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

from .corpus import Defect

_PYTHON = """
import asyncio, inspect, json, runpy, sys
fn=runpy.run_path(sys.argv[1])[sys.argv[2]]
rows=json.loads(sys.argv[3])
for line in sys.stdin:
    value=fn(*rows[int(line)])
    if inspect.isawaitable(value):
        value=asyncio.run(value)
    print(json.dumps(value), flush=True)
"""
_TYPESCRIPT = """
import {createInterface} from 'node:readline';
const subject=await import('./'+process.argv[1]+'.js');
const rows=JSON.parse(process.argv[3]);
for await (const line of createInterface({input:process.stdin})) {
  console.log(JSON.stringify(await subject[process.argv[2]](...rows[Number(line)])));
}
"""


def compile_driver(folder: Path, defect: Defect, lang: str) -> list[str]:
    def compile_with(*args):
        subprocess.run(args, cwd=folder, timeout=30, check=True)

    stem = "Mathbox" if defect.source == "java" else "lib"
    name = defect.function
    rows = json.dumps(defect.rows)
    if lang == "python":
        return [sys.executable, "-I", "-c", _PYTHON, stem + ".py", name, rows]
    if lang == "typescript":
        compile_with("tsc", "--target", "es2022", "--module", "es2022", "--strict", stem + ".ts")
        return ["node", "--input-type=module", "-e", _TYPESCRIPT, stem, name, rows]
    # Only score and size use native or Java drivers. Their return is integral.
    if name not in ("score", "size"):
        raise ValueError(name)
    if lang == "java":
        cls = "Lib" if name == "size" else stem
        calls = "".join(
            f"case {i} -> {cls}.{name}({','.join(json.dumps(x, ensure_ascii=False) for x in row)});"
            for i, row in enumerate(defect.rows)
        )
        (folder / "Probe.java").write_text(
            "class Probe {public static void main(String[] args) throws Exception {"
            "var in = new java.io.BufferedReader(new java.io.InputStreamReader(System.in));"
            "String line; while((line=in.readLine())!=null){long v = switch(Integer.parseInt(line)){"
            + calls
            + "default -> throw new IllegalArgumentException();}; System.out.println(v);}}}",
            encoding="utf8",
        )
        compile_with(
            "javac",
            "-encoding",
            "UTF-8",
            "-d",
            "classes",
            *(str(p.relative_to(folder)) for p in folder.rglob("*.java")),
        )
        return ["java", "-cp", "classes", "Probe"]
    cpp = lang == "cpp"
    ext, header = ("cpp", "hpp") if cpp else ("c", "h")
    prefix = stem + "::" if cpp else ""
    cases = "".join(
        f"case {i}: v={prefix}{name}({','.join(json.dumps(x, ensure_ascii=False) for x in row)}); break;"
        for i, row in enumerate(defect.rows)
    )
    path = "probe." + ext
    (folder / path).write_text(
        f'#include <stdio.h>\n#include "{stem}.{header}"\n'
        'int main(void){int i;long long v;while(scanf("%d",&i)==1){switch(i){'
        + cases
        + 'default: return 1;}printf("%lld\\n",v);fflush(stdout);}return 0;}',
        encoding="utf8",
    )
    compile_with(
        "c++" if cpp else "cc",
        "-std=c++20" if cpp else "-std=c11",
        "-Isrc",
        path,
        f"src/{stem}.{ext}",
        "-o",
        "probe",
        "-lm",
    )
    return ["./probe"]


@contextmanager
def channel(command: list[str], cwd: Path | None = None):
    """Line protocol. Every request has exactly one response, including stop."""
    with subprocess.Popen(command, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:

        def request(value):
            child.stdin.write(json.dumps(value).encode() + b"\n")
            child.stdin.flush()
            if not select.select([child.stdout], [], [], 15)[0]:
                raise TimeoutError(f"Stalled comparison child {command[0]}")
            response = child.stdout.readline()
            if not response:
                raise RuntimeError(f"Comparison child exited {command[0]}")
            return json.loads(response)

        try:
            yield request
            child.stdin.close()
            if child.wait(timeout=10):
                raise RuntimeError(f"Comparison child failed {command[0]}")
        finally:
            if child.poll() is None:
                child.kill()


def execute(folder: Path, defect: Defect, lang: str):
    return channel(compile_driver(folder, defect, lang), folder)
