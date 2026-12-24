"""Reuse observations from trusted, deterministic functions by argument row."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import sys
from pathlib import Path
from typing import Any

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
    for name, expected in files.items():
        if digest(safe_file(folder, name)) != expected:
            raise CodeWeaverError(f"input changed: {name}")
    identity = _fingerprint(
        [
            "observations-v2",
            digest(Path(__file__)),
            digest(Path(observations.__file__ if spec is not None else probes.__file__)),
            spec,
            _runtime(language),
            language,
            generated,
            files,
            function,
        ]
    )
    # Fingerprinting the JSON row preserves -0.0 and list alias references.
    keys = [_fingerprint([identity, row]) for row in cases]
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
        details.update(scope="files", reused=reused, executed=missing)
    return [values[key] for key in keys], {
        "hits": len(reused),
        "executed": len(missing),
    }
