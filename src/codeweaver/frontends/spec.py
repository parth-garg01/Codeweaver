"""Build a portable source adapter from data. No plugins or expressions execute."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from codeweaver.errors import FrontendError
from codeweaver.frontends.portable import PortableFrontend
from codeweaver.language_registry import LanguagePair, SupportLevel, registry
from codeweaver.project_intake.scanner import SOURCE_EXTENSIONS

_WORD = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")
_COMMON = {"if", "else", "while", "return", "+", "-", "*", "==", "!=", "<", "<=", ">", ">="}


def derive_frontend(path: Path) -> PortableFrontend:
    try:
        spec = json.loads(path.read_text(encoding="utf-8"))
        if set(spec) != {"language", "extension", "grammar", "types", "semantics"}:
            raise ValueError("expected language, extension, grammar, types and semantics")
        name, ext = spec["language"], spec["extension"]
        if not re.fullmatch("[a-z][a-z0-9_]*", name) or not re.fullmatch(r"\.[a-z][a-z0-9]*", ext):
            raise ValueError("invalid language or extension")
        if name in registry.frontends or name in registry.backends or ext in SOURCE_EXTENSIONS:
            raise ValueError("language or extension already registered")
        grammar = spec["grammar"]
        if set(grammar) != {"style", "tokens"} or grammar["style"] not in ("prefix", "postfix"):
            raise ValueError("expected prefix or postfix grammar and tokens")
        postfix = grammar["style"] == "postfix"
        integer = spec["types"]["int32"]
        if set(spec["types"]) != {"int32"} or not _WORD.fullmatch(integer):
            raise ValueError("only a named int32 type is supported")
        semantics = spec["semantics"]
        if set(semantics) != {"overflow"} or semantics["overflow"] not in ("bounded", "wrap32"):
            raise ValueError("overflow must be bounded or wrap32")
        replacements = grammar["tokens"]
        allowed = _COMMON | ({"function", "let", "export"} if postfix else set())
        if not isinstance(replacements, dict) or not set(replacements) <= allowed:
            raise ValueError("unsupported grammar token")
        spellings = {integer: "number" if postfix else "int"}
        for canonical in sorted(allowed):
            word = replacements.get(canonical, canonical)
            if word in spellings or (word != canonical and not _WORD.fullmatch(word)):
                raise ValueError(f"invalid or ambiguous spelling for {canonical}")
            spellings[word] = canonical
        # Reject the original spellings where the grammar specifies replacements.
        for canonical in list(spellings.values()):
            if canonical not in spellings:
                spellings[canonical] = "<unrecognized token>"
        return PortableFrontend(
            name,
            name,
            (ext,),
            grammar="typescript" if postfix else "c",
            tokens=spellings,
            wrap32=semantics["overflow"] == "wrap32",
        )
    except (OSError, TypeError, KeyError, ValueError, RecursionError) as exc:
        raise FrontendError(f"invalid adapter {path}: {exc}") from exc


@contextmanager
def adapter_scope(path: Path | None) -> Iterator[None]:
    """Register a derived grammar only for the current CLI invocation."""
    if path is None:
        yield
        return
    frontend = derive_frontend(path)
    name = frontend.language
    ext = frontend.file_extensions[0]
    pairs = [
        LanguagePair(name, target, SupportLevel.PARTIAL, "Declared integer dialect")
        for target in registry.target_languages()
    ]
    try:
        registry.register_frontend(frontend)
        SOURCE_EXTENSIONS[ext] = name
        for pair in pairs:
            registry.declare_pair(pair)
        yield
    finally:
        registry.frontends.pop(name, None)
        SOURCE_EXTENSIONS.pop(ext, None)
        for pair in pairs:
            registry.pairs.pop(pair.key, None)
