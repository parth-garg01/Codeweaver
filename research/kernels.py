"""Exercise five pinned FPBench arithmetic trees in a single dispatch function."""

import json
import math
import operator
import random
import re
import struct
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.integration.test_language_matrix import fixture

from codeweaver.evidence import MANIFEST
from codeweaver.pipeline import MigrationOptions, run_batch
from codeweaver.probes import verify
from codeweaver.validation import ExecutionPolicy

HERE = Path(__file__).resolve().parent
NAMES = ["selector", "x1", "x2", "x3", "x4", "x5", "x6"]
OPS = {"+": operator.add, "-": operator.sub, "*": operator.mul}


def parse():
    text = (HERE / "fpbench/kernels.fpcore").read_text()
    stack = [[]]
    for token in re.findall(r"\(|\)|[^\s()]+", re.sub(";[^\n]*", "", text)):
        if token == "(":
            stack.append([])
        elif token == ")":
            value = stack.pop()
            stack[-1].append(value)
        else:
            stack[-1].append(token)
    if len(stack) != 1 or len(stack[0]) != 5:
        raise ValueError("expected the five reviewed FPBench kernels")
    return stack[0]


def reference(node, inputs):
    if isinstance(node, str):
        return inputs[node] if node in inputs else float(node)
    op, *args = node
    if op == "-" and len(args) == 1:
        return -reference(args[0], inputs)
    a, b = args
    return OPS[op](reference(a, inputs), reference(b, inputs))


def render(node, names):
    if isinstance(node, str):
        return names[node] if node in names else repr(float(node))
    op, *args = node
    if op == "-" and len(args) == 1:
        return f"(-{render(args[0], names)})"
    if op not in OPS:
        raise ValueError("unsupported operation")
    a, b = args
    return f"({render(a, names)} {op} {render(b, names)})"


def rows(params, pre, rng):
    bounds = {}
    for op, lo, name, hi in pre[1:] if pre[0] == "and" else [pre]:
        a, b = float(lo), float(hi)
        if op == "<":
            a, b = math.nextafter(a, b), math.nextafter(b, a)
        elif op != "<=":
            raise ValueError("unsupported precondition")
        bounds[name] = (a, b)
    intervals = [bounds[x] for x in params]
    yield [a for a, b in intervals]
    yield [b for a, b in intervals]
    for _ in range(14):
        yield [rng.uniform(a, b) for a, b in intervals]


def study():
    cases, expected, exprs, kernels = [], [], [], []
    rng = random.Random(241226)
    for idx, (head, params, *metadata, expr) in enumerate(parse()):
        if head != "FPCore":
            raise ValueError("invalid input")
        props = dict(zip(metadata[::2], metadata[1::2], strict=True))
        kernels.append(json.loads(props[":name"]))
        exprs.append(render(expr, dict(zip(params, NAMES[1 : len(params) + 1], strict=True))))
        for args in rows(params, props[":pre"], rng):
            value = reference(expr, dict(zip(params, args, strict=True)))
            cases.append([float(idx), *args, *([0.0] * (6 - len(args)))])
            expected.append(["F" + struct.pack(">d", value).hex()])
    native, py = [], []
    for i, expr in enumerate(exprs[:-1]):
        native.append(f"if (selector == {i}.0) {{ return {expr}; }}")
        py.append(f"    if selector == {i}.0:\n        return {expr}")
    native.append(f"return {exprs[-1]};")
    py.append(f"    return {exprs[-1]}")
    args = ", ".join("double " + x for x in NAMES)
    body = "\n".join(native)
    fun = f"double score({args}) {{\n{body}\n}}"
    ts = ", ".join(x + ": number" for x in NAMES)
    python = ", ".join(x + ": float" for x in NAMES)
    return (
        kernels,
        cases,
        expected,
        {
            "c": fun,
            "cpp": fun,
            "java": "class Mathbox { public static " + fun + " }",
            "typescript": f"// codeweaver: binary64\nexport function score({ts}): number {{\n{body}\n}}",
            "python": f"def score({python}) -> float:\n" + "\n".join(py) + "\n",
        },
    )


def main():
    kernels, cases, expected, programs = study()
    results = {}
    with TemporaryDirectory() as tmp:
        for source in programs:
            root = Path(tmp) / source
            out = Path(tmp) / (source + "-out")
            fixture(root, source, programs)
            targets = [x for x in programs if x != source]
            runs = run_batch(
                root, out, targets, MigrationOptions(run_validation=False), source_language=source
            )
            for target in targets:
                report = runs[target].report
                pair = f"{source}->{target}"
                if report.errors or report.unsupported_total:
                    raise RuntimeError(f"unsupported {pair}")
                verify(
                    root,
                    out / target,
                    ExecutionPolicy(allow_tests=True),
                    "score",
                    cases,
                    observe_types=True,
                )
                record = json.loads((out / target / MANIFEST).read_bytes())["witness"]
                results[pair] = {
                    side: [
                        i
                        for i, (x, y) in enumerate(zip(record[side], expected, strict=True))
                        if x != y
                    ]
                    for side in ("sourceValues", "targetValues")
                }
                print(pair, results[pair], flush=True)
    (HERE / "results/kernels.json").write_text(
        json.dumps(
            {"order": kernels, "cases": cases, "expected": expected, "disagreements": results},
            indent=2,
        )
        + "\n"
    )
    if any(any(d.values()) for d in results.values()):
        raise SystemExit("kernel mismatches")


if __name__ == "__main__":
    main()
