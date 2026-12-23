"""IR node foundation.

Every IR node is a dataclass carrying an optional :class:`SourceSpan` and a
free-form ``meta`` dictionary.  Two rules keep the representation honest:

* ``kind`` is a stable string used in the serialised form, so a checkpoint
  written by one build can be validated by another.
* nothing is ever dropped.  A construct a frontend cannot map becomes an
  :class:`IRUnsupported` node that records what it was and why, which is what
  lets the migration report list unsupported constructs instead of silently
  producing an incomplete translation.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from typing import Any, ClassVar, TypeVar

from codeweaver.diagnostics import SourceSpan
from codeweaver.errors import IRSchemaError
from codeweaver.ir.types import IRType, t_unknown

__all__ = [
    "CONSTRUCTS_CLASS",
    "IRExpression",
    "IRNode",
    "IRStatement",
    "IRUnsupported",
    "decode_value",
    "encode_value",
    "ir_node",
    "is_registered_kind",
    "node_class",
    "node_from_dict",
    "registered_kinds",
    "walk",
]

#: Metadata key marking a call that constructs a class rather than invoking a
#: function.  A frontend cannot always tell the two apart, so the fact is
#: recorded by a transform with project-wide knowledge and read by backends
#: whose target spells construction differently (``new`` in TypeScript).
CONSTRUCTS_CLASS = "constructsClass"

#: kind -> node class.  Populated by the :func:`ir_node` decorator.
_NODE_TYPES: dict[str, type[IRNode]] = {}

#: node class -> its payload field names.  ``dataclasses.fields`` rebuilds its
#: answer on every call, and traversal asks once per node visited, so caching
#: per class is the single largest saving in a whole-project run.
_PAYLOAD_NAMES: dict[type, tuple[str, ...]] = {}
_REVERSE_FIELDS: dict[type, tuple[str, ...]] = {}
_SEQUENCES = (list, tuple)
_PAYLOAD_FIELDS: dict[type, tuple[dataclasses.Field[Any], ...]] = {}

T = TypeVar("T", bound="type[IRNode]")


@dataclass
class IRNode:
    """Base class for every IR node."""

    kind: ClassVar[str] = "node"

    span: SourceSpan | None = field(default=None, kw_only=True)
    meta: dict[str, Any] = field(default_factory=dict, kw_only=True)

    def payload_fields(self) -> list[dataclasses.Field[Any]]:
        """Declared fields other than ``span`` and ``meta``.

        Named ``payload_fields`` rather than ``fields`` so that a node is free
        to declare a data field called ``fields`` (as :class:`IRClass` does)
        without shadowing the traversal API.
        """
        cls = type(self)
        cached = _PAYLOAD_FIELDS.get(cls)
        if cached is None:
            cached = tuple(f for f in dataclasses.fields(self) if f.name not in ("span", "meta"))
            _PAYLOAD_FIELDS[cls] = cached
        return list(cached)

    @classmethod
    def payload_names(cls) -> tuple[str, ...]:
        """Names of :meth:`payload_fields`, cached per class."""
        cached = _PAYLOAD_NAMES.get(cls)
        if cached is None:
            cached = tuple(
                f.name for f in dataclasses.fields(cls) if f.name not in ("span", "meta")
            )
            _PAYLOAD_NAMES[cls] = cached
        return cached

    def children(self) -> list[IRNode]:
        """Direct child nodes, in declaration order."""
        found: list[IRNode] = []
        for name in self.payload_names():
            value = getattr(self, name)
            if isinstance(value, IRNode):
                found.append(value)
            elif isinstance(value, list | tuple):
                for item in value:
                    if isinstance(item, IRNode):
                        found.append(item)
        return found

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"kind": self.kind}
        for info in self.payload_fields():
            payload[info.name] = encode_value(getattr(self, info.name))
        if self.span is not None:
            payload["span"] = self.span.to_dict()
        if self.meta:
            payload["meta"] = dict(self.meta)
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> IRNode:
        kwargs: dict[str, Any] = {}
        for info in dataclasses.fields(cls):
            if info.name in ("span", "meta"):
                continue
            if info.name in data:
                kwargs[info.name] = decode_value(data[info.name])
        span = data.get("span")
        return cls(
            **kwargs,
            span=SourceSpan.from_dict(span) if span else None,
            meta=dict(data.get("meta") or {}),
        )


def ir_node(cls: T) -> T:
    """Register an IR node class under its ``kind``."""
    kind = cls.kind
    existing = _NODE_TYPES.get(kind)
    if existing is not None and existing is not cls:
        raise IRSchemaError(f"duplicate IR node kind {kind!r}: {existing!r} and {cls!r}")
    _NODE_TYPES[kind] = cls
    return cls


def node_class(kind: str) -> type[IRNode]:
    try:
        return _NODE_TYPES[kind]
    except KeyError:
        raise IRSchemaError(f"unknown IR node kind: {kind!r}") from None


def is_registered_kind(kind: str) -> bool:
    """Check membership without sorting the registry for each validated node."""
    return kind in _NODE_TYPES


def registered_kinds() -> list[str]:
    return sorted(_NODE_TYPES)


def encode_value(value: Any) -> Any:
    if isinstance(value, IRNode):
        return value.to_dict()
    if isinstance(value, IRType):
        return value.to_dict()
    if isinstance(value, SourceSpan):
        return value.to_dict()
    if isinstance(value, list | tuple):
        return [encode_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): encode_value(item) for key, item in value.items()}
    return value


def decode_value(value: Any) -> Any:
    if isinstance(value, dict):
        kind = value.get("kind")
        if kind == "type":
            return IRType.from_dict(value)
        if isinstance(kind, str):
            return node_from_dict(value)
        return {str(key): decode_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [decode_value(item) for item in value]
    return value


def node_from_dict(data: dict[str, Any]) -> IRNode:
    """Rebuild a node from its serialised form."""
    if not isinstance(data, dict) or "kind" not in data:
        raise IRSchemaError("IR node payload must be an object with a 'kind' field")
    return node_class(str(data["kind"])).from_dict(data)


def walk(node: IRNode):
    """Yield *node* and every descendant, depth first, parents before children.

    The traversal uses an explicit stack rather than recursive generators: a
    nested ``yield from`` costs one generator frame per level for every node
    yielded, which made deep trees quadratic in practice.
    """
    stack: list[IRNode] = [node]
    pop = stack.pop
    push = stack.append
    while stack:
        current = pop()
        yield current
        # Push in reverse field and element order to avoid allocating a
        # children list per visit. Cache field order only, never node values.
        cls = type(current)
        names = _REVERSE_FIELDS.get(cls)
        if names is None:
            if cls.children is not IRNode.children:
                stack.extend(reversed(current.children()))
                continue
            names = _REVERSE_FIELDS[cls] = cls.payload_names()[::-1]
        for name in names:
            value = getattr(current, name)
            if isinstance(value, IRNode):
                push(value)
            elif isinstance(value, _SEQUENCES):
                for child in reversed(value):
                    if isinstance(child, IRNode):
                        push(child)


@dataclass
class IRExpression(IRNode):
    """Base class for nodes that produce a value.

    ``value_type`` is the frontend's best observation.  It defaults to
    ``unknown`` rather than ``any``: a backend must be able to tell "no
    information" apart from "deliberately untyped".
    """

    kind: ClassVar[str] = "expression"

    value_type: IRType = field(default_factory=t_unknown, kw_only=True)


@dataclass
class IRStatement(IRNode):
    """Base class for nodes executed for effect."""

    kind: ClassVar[str] = "statement"


@ir_node
@dataclass
class IRUnsupported(IRExpression, IRStatement):
    """A construct that has no mapping in this build.

    The node is a real part of the tree: backends emit an explicit marker for
    it and the report counts it.  It is position-agnostic — it stands wherever
    the construct it replaced stood, so it is accepted in both statement and
    expression slots.  ``source_kind`` is the frontend's own name for
    the construct (for example ``"Yield"``), which keeps the diagnostic specific
    enough to act on.
    """

    kind: ClassVar[str] = "unsupported"

    source_kind: str
    reason: str
    source_text: str = ""
    hint: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Keep untyped markers compatible with existing checkpoints."""
        payload = super().to_dict()
        if self.value_type == t_unknown():
            del payload["value_type"]
        return payload
