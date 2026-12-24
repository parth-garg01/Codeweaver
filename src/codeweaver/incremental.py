"""Reuse observations from trusted, deterministic functions by argument row."""

from __future__ import annotations

import ast
import hashlib
import json
import operator
import os
import platform
import sys
from pathlib import Path
from typing import Any, cast

from codeweaver.errors import CodeWeaverError
from codeweaver.evidence import digest
from codeweaver.sync import atomic_write, safe_file
from codeweaver.validation import ExecutionPolicy, detect_toolchain

_TOOLS = {
    "python": (),
    "c": ("cc",),
    "cpp": ("c++",),
    "typescript": ("tsc", "node"),
    "java": ("javac", "java"),
}


def _fingerprint(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


_COMPARE = {
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.GtE: operator.ge,
    ast.Gt: operator.gt,
}


def _plain_function(fn: ast.FunctionDef) -> bool:
    """Exclude executable code at definition time, even on unrelated functions."""
    args = fn.args
    annotations = [fn.returns, *(a.annotation for a in args.args)]
    return (
        not fn.decorator_list
        and not getattr(fn, "type_params", ())
        and not (args.posonlyargs or args.kwonlyargs or args.vararg or args.kwarg or args.defaults)
        and all(
            a is None or (isinstance(a, ast.Name) and a.id in {"int", "float"}) for a in annotations
        )
    )


def _return_hash(body: list[ast.stmt], parameters: list[str]) -> str | None:
    if len(body) != 1 or not isinstance(body[0], ast.Return) or body[0].value is None:
        return None
    expr = body[0].value
    for node in ast.walk(expr):
        if isinstance(node, ast.Name) and node.id in parameters:
            continue
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            continue
        if not isinstance(
            node,
            ast.Load | ast.BinOp | ast.UnaryOp | ast.Add | ast.Sub | ast.Mult | ast.USub | ast.UAdd,
        ):
            return None
    return _fingerprint(ast.dump(expr))


def _python_paths(source: bytes, function: str, cases: list) -> list[str] | None:
    """Hash only the observable branch for a closed arithmetic function.

    Revalidate the entire module on each lookup. Reject both branches if
    either can bind names, invoke a helper or depend on anything but arguments.
    """
    try:
        tree = ast.parse(source)
        # Parsing alone accepts some invalid modules, e.g. duplicate arguments.
        compile(tree, "<library>", "exec", dont_inherit=True)
    except (SyntaxError, ValueError, RecursionError):
        return None
    functions = {}
    for fn in tree.body:
        if not isinstance(fn, ast.FunctionDef) or fn.name in functions or not _plain_function(fn):
            return None
        functions[fn.name] = fn
    if function not in functions:
        return None
    selected = functions[function]
    params = [arg.arg for arg in selected.args.args]
    if len(params) != len(cases[0]) or any(type(v) not in (int, float) for v in cases[0]):
        return None
    signature = [ast.dump(selected.args), ast.dump(selected.returns) if selected.returns else None]
    first, *rest = selected.body
    if not isinstance(first, ast.If):
        direct = _return_hash(selected.body, params)
        return [_fingerprint([signature, direct])] * len(cases) if direct else None
    test = first.test
    if (
        (rest and first.orelse)
        or not isinstance(test, ast.Compare)
        or len(test.ops) != 1
        or type(test.ops[0]) not in _COMPARE
        or not isinstance(test.left, ast.Name)
        or test.left.id not in params
        or not isinstance(test.comparators[0], ast.Constant)
        or type(test.comparators[0].value) not in (int, float)
    ):
        return None
    yes, no = _return_hash(first.body, params), _return_hash(first.orelse or rest, params)
    if not yes or not no:
        return None
    index = params.index(test.left.id)
    limit = cast(int | float, test.comparators[0].value)
    compare = _COMPARE[type(test.ops[0])]
    branches = [_fingerprint([signature, ast.dump(test), expr]) for expr in (no, yes)]
    return [branches[compare(row[index], limit)] for row in cases]


def _runtime(language: str) -> list:
    if language not in _TOOLS:
        raise CodeWeaverError(f"no execution driver for {language}")
    tools = [detect_toolchain(name) for name in _TOOLS[language]]
    if any(not tool.available or not tool.version for tool in tools):
        raise CodeWeaverError(f"cannot identify {language} tools for incremental verification")
    # Never write environment values. Include tool options that can affect an execution.
    settings = {
        k: os.environ.get(k)
        for k in (
            "CPATH",
            "C_INCLUDE_PATH",
            "CPLUS_INCLUDE_PATH",
            "LIBRARY_PATH",
            "SDKROOT",
            "JAVA_HOME",
            "JAVA_TOOL_OPTIONS",
            "JDK_JAVA_OPTIONS",
            "_JAVA_OPTIONS",
            "CLASSPATH",
            "NODE_OPTIONS",
            "NODE_PATH",
            "LD_LIBRARY_PATH",
            "DYLD_LIBRARY_PATH",
        )
    }
    return [
        sys.executable,
        sys.version,
        platform.system(),
        platform.release(),
        platform.machine(),
        settings,
        [tool.to_dict() for tool in tools],
    ]


def _read(path: Path, key: str, width: int) -> int | list[str] | None:
    if not path.exists():
        return None
    try:
        entry = json.loads(path.read_bytes())
        value = entry["value"]
        if entry["checksum"] == _fingerprint([key, value]):
            if not width and type(value) is int:
                return value
            if (
                width
                and isinstance(value, list)
                and len(value) == width
                and all(isinstance(token, str) for token in value)
            ):
                return value
    except (ValueError, RecursionError, TypeError, KeyError):
        pass
    # Treat damage or an entry copied from another location as a cache miss.
    return None


def observe(
    cache: Path,
    folder: Path,
    files: dict[str, str],
    language: str,
    function: str,
    cases: list,
    policy: ExecutionPolicy,
    *,
    generated: bool,
    spec: dict | None = None,
    details: dict | None = None,
) -> tuple[list, dict[str, int]]:
    """For typed requests the caller supplies a staged, disposable folder."""
    from codeweaver import observations, probes

    if not (policy.allow_tests and policy.allow_typecheck):
        raise CodeWeaverError("incremental verification requires --allow-tests")
    if spec is None:
        probes.check_cases(function, cases)
        width = 0
    else:
        observations.validate(spec, cases)
        width = 1 + spec["arguments"].count(observations.LIST)
    paths = None
    for name, expected in files.items():
        source = safe_file(folder, name).read_bytes()
        if hashlib.sha256(source).hexdigest() != expected:
            raise CodeWeaverError(f"input changed: {name}")
        if language == "python" and len(files) == 1 and name.endswith(".py"):
            paths = _python_paths(source, function, cases)
    identity = _fingerprint(
        [
            "observations-v2",
            digest(Path(__file__)),
            digest(Path(observations.__file__ if spec is not None else probes.__file__)),
            spec,
            _runtime(language),
            language,
            generated,
            files if paths is None else ["python-path", *files],
            function,
        ]
    )
    # Fingerprinting the JSON row preserves -0.0 and list alias references.
    keys = [
        _fingerprint([identity, row, paths[i] if paths else None]) for i, row in enumerate(cases)
    ]
    values: dict[str, Any] = {}
    missing, reused = [], []
    for index, key in enumerate(keys):
        path = safe_file(cache, key + ".json")
        value = _read(path, key, width)
        if value is None:
            missing.append(index)
        else:
            values[key] = value
            reused.append(index)

    if missing:
        pending = [cases[i] for i in missing]
        if spec is None:
            observed = probes.sample(
                folder, files, language, function, pending, policy, generated=generated
            )["values"]
        else:
            observed = observations.execute(
                folder, files, language, function, spec, pending, original=not generated
            )
        for index, value in zip(missing, observed, strict=True):
            if values.setdefault(keys[index], value) != value:
                raise CodeWeaverError("inconsistent returns for repeated inputs")
        for index in missing:
            key = keys[index]
            path = safe_file(cache, key + ".json")
            value = values[key]
            entry = {"value": value, "checksum": _fingerprint([key, value])}
            atomic_write(path, json.dumps(entry).encode())
    if details is not None:
        details.update(scope="python-path" if paths else "files", reused=reused, executed=missing)
    return [values[key] for key in keys], {
        "hits": len(reused),
        "executed": len(missing),
    }
