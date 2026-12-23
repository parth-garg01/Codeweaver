"""Reuse observations from trusted, deterministic integer functions by argument row."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import sys
from pathlib import Path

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


def _read(path: Path, key: str) -> int | None:
    if not path.exists():
        return None
    try:
        entry = json.loads(path.read_bytes())
        value = entry["value"]
        if type(value) is int and entry["checksum"] == _fingerprint([key, value]):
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
    cases: list[list[int]],
    policy: ExecutionPolicy,
    *,
    generated: bool,
) -> tuple[list[int], dict[str, int]]:
    from codeweaver import probes

    if not (policy.allow_tests and policy.allow_typecheck):
        raise CodeWeaverError("incremental verification requires --allow-tests")
    probes.check_cases(function, cases)
    identity = _fingerprint(
        [
            "observations-v1",
            digest(Path(probes.__file__)),
            _runtime(language),
            language,
            generated,
            files,
            function,
        ]
    )
    rows = [tuple(row) for row in cases]
    values: dict[tuple[int, ...], int] = {}
    missing = []
    for row in rows:
        key = _fingerprint([identity, row])
        path = safe_file(cache, key + ".json")
        value = _read(path, key)
        if value is None:
            missing.append((row, key, path))
        else:
            values[row] = value

    if missing:
        observed = probes.sample(
            folder,
            files,
            language,
            function,
            [list(row) for row, _, _ in missing],
            policy,
            generated=generated,
        )["values"]
        for (row, _, _), value in zip(missing, observed, strict=True):
            if values.setdefault(row, value) != value:
                raise CodeWeaverError("inconsistent returns for repeated inputs")
        for row, key, path in missing:
            value = values[row]
            entry = {"value": value, "checksum": _fingerprint([key, value])}
            atomic_write(path, json.dumps(entry).encode())
    return [values[row] for row in rows], {
        "hits": len(rows) - len(missing),
        "executed": len(missing),
    }
