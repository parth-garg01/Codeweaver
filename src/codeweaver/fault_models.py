"""Learn small empirical failure predicates to prioritize numeric probes.

Persist only the labeled inputs. Refit on load so no executable rule language
or stored inference result is trusted. These hints never decide correctness.
"""

from __future__ import annotations

import hashlib
import json
import math
import operator
from collections.abc import Callable
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path

from codeweaver.errors import CodeWeaverError
from codeweaver.sync import atomic_write

_FORMAT = "codeweaver-faults-v1"
_MAX_BYTES = 8 * 1024 * 1024
_CAPACITY = 512
_LANGUAGES = ("python", "typescript", "c", "cpp", "java")
_Observation = tuple[list, bool | None]


def _scope(source: str, target: str, domain: str, arity: int) -> str:
    if (
        source not in _LANGUAGES
        or target not in _LANGUAGES
        or domain not in ("integer", "binary64")
        or type(arity) is not int
        or not 1 <= arity <= 12
    ):
        raise CodeWeaverError("invalid fault model scope")
    return f"{source}:{target}:{domain}:{arity}"


def _check(row: list, domain: str, arity: int) -> None:
    if (
        not isinstance(row, list)
        or len(row) != arity
        or not all(
            (type(x) is int and -(2**31) <= x < 2**31)
            if domain == "integer"
            else (type(x) is float and math.isfinite(x))
            for x in row
        )
    ):
        raise CodeWeaverError("invalid numeric fault model input")


def _key(row: list) -> str:
    # Unlike tuple equality, JSON distinguishes both signs of zero.
    return json.dumps(row, separators=(",", ":"))


def _load(path: Path) -> dict[str, dict[str, _Observation]]:
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise CodeWeaverError("expected a regular fault model file")
    if not path.exists():
        return {}
    with path.open("rb") as stream:
        raw = stream.read(_MAX_BYTES + 1)
    if len(raw) > _MAX_BYTES:
        raise CodeWeaverError("fault model exceeds size limit")
    try:
        data = json.loads(raw)
        if set(data) != {"format", "groups"} or data["format"] != _FORMAT:
            raise ValueError
        groups: dict[str, dict[str, _Observation]] = {}
        for scope, observations in data["groups"].items():
            source, target, domain, n = scope.split(":")
            arity = int(n)
            if (
                _scope(source, target, domain, arity) != scope
                or not isinstance(observations, list)
                or not 1 <= len(observations) <= _CAPACITY
            ):
                raise ValueError
            group = groups[scope] = {}
            for row, label in observations:
                _check(row, domain, arity)
                key = _key(row)
                if key in group or (type(label) is not bool and label is not None):
                    raise ValueError
                group[key] = (row, label)
        return groups
    except (AttributeError, ValueError, TypeError, RecursionError) as exc:
        raise CodeWeaverError("invalid fault model file") from exc


def _order(x: float) -> tuple[float, bool]:
    return x, math.copysign(1.0, x) > 0


@dataclass(frozen=True)
class _Test:
    index: int
    bound: float
    lower: bool

    def matches(self, row: list) -> bool:
        value, bound = _order(row[self.index]), _order(self.bound)
        return value >= bound if self.lower else value <= bound

    def __str__(self) -> str:
        return f"arg[{self.index}] {'>=' if self.lower else '<='} {self.bound}"


@dataclass(frozen=True)
class _Residue:
    index: int
    period: int
    residue: float

    def matches(self, row: list) -> bool:
        return row[self.index] % self.period == self.residue

    def __str__(self) -> str:
        return f"arg[{self.index}] % {self.period} == {self.residue}"


_OPS = {"+": operator.add, "-": operator.sub, "*": operator.mul}


@dataclass(frozen=True)
class _Width:
    left: int
    right: int
    op: str
    bits: int

    def matches(self, row: list) -> bool:
        value = _OPS[self.op](row[self.left], row[self.right])
        limit = 1 << (self.bits - 1)
        return not -limit <= value < limit

    def __str__(self) -> str:
        return f"arg[{self.left}] {self.op} arg[{self.right}] outside signed {self.bits}-bit range"


_Rule = tuple[_Test | _Residue | _Width, ...]


def _separator(rows: list[_Observation]) -> _Rule | None:
    """Synthesize one exact training separator before trying a partial tree."""
    failures = [row for row, failed in rows if failed]
    if len(failures) < 2:
        return None
    arity = len(failures[0])
    if type(failures[0][0]) is int:
        for i, j in combinations(range(arity), 2):
            for op, fn in _OPS.items():
                # Infer the narrowest signed range containing every control.
                controls = (fn(r[i], r[j]) for r, failed in rows if not failed)
                bits = 1 + max((v if v >= 0 else ~v).bit_length() for v in controls)
                width = _Width(i, j, op, bits)
                if all(width.matches(row) for row in failures):
                    return (width,)
    for i in range(arity):
        if len({row[i] for row in failures}) < 2:
            continue
        for period in (1, 2, 4, 8, 16, 32):
            residue = _Residue(i, period, failures[0][i] % period)
            if all(residue.matches(row) == failed for row, failed in rows):
                return (residue,)
    return None


def _grow(rows: list[_Observation], path: _Rule = ()) -> list[_Rule]:
    """Split on the largest gap between the two empirical cumulative distributions."""
    failures = sum(label is True for _, label in rows)
    if failures < 2:
        return []
    if failures == len(rows):
        return [path]
    if len(path) == 2:
        return []
    best_gap = 0
    for i in range(len(rows[0][0])):
        ordered = sorted(rows, key=lambda pair: _order(pair[0][i]))
        hits = 0
        for j in range(1, len(rows)):
            hits += ordered[j - 1][1] is True
            # Scale by the product of class sizes to compare with integer arithmetic.
            gap = abs(hits * len(rows) - j * failures)
            if gap > best_gap and _order(ordered[j - 1][0][i]) != _order(ordered[j][0][i]):
                best_gap = gap
                split = ordered, i, j
    if not best_gap:
        return []
    ordered, i, j = split
    # Leave the unsampled interval between adjacent values unclassified.
    left = _Test(i, ordered[j - 1][0][i], False)
    right = _Test(i, ordered[j][0][i], True)
    return _grow(ordered[:j], (*path, left)) + _grow(ordered[j:], (*path, right))


def _fires(rule: _Rule, row: list) -> bool:
    return all(test.matches(row) for test in rule)


def _name(rule: _Rule) -> str:
    return " and ".join(map(str, rule))


def _fit(group: dict[str, _Observation]) -> tuple[list[_Rule], dict]:
    train: list[_Observation] = []
    validation: list[_Observation] = []
    for label in (False, True):
        keys = [k for k, (_, failed) in group.items() if failed is label]
        keys.sort(key=lambda k: hashlib.sha256(k.encode()).digest())
        count = len(keys) // 3
        validation.extend(group[k] for k in keys[:count])
        train.extend(group[k] for k in keys[count:])
    conflicts = [row for row, failed in group.values() if failed is None]
    rules: list[_Rule] = []
    report: dict = {
        "trainingRows": len(train),
        "validationRows": len(validation),
        "conflicts": len(conflicts),
        "rules": [],
    }
    if not any(failed is False for _, failed in validation):
        return rules, report
    separator = _separator(train)
    for rule in [separator] if separator else _grow(train):
        matched = [failed for row, failed in validation if _fires(rule, row)]
        if matched and all(matched) and not any(_fires(rule, row) for row in conflicts):
            rules.append(rule)
            report["rules"].append(
                {
                    "predicate": _name(rule),
                    "trainingHits": sum(_fires(rule, row) for row, _ in train),
                    "validationHits": len(matched),
                }
            )
    return rules, report


def learn(
    path: Path, source: str, target: str, domain: str, cases: list, failed: list[bool]
) -> dict:
    """Merge a verified batch, withholding a third of each class for screening."""
    if (
        not isinstance(cases, list)
        or not 1 <= len(cases) <= 256
        or not isinstance(cases[0], list)
        or len(cases) != len(failed)
        or any(type(v) is not bool for v in failed)
    ):
        raise CodeWeaverError("invalid fault model observations")
    arity = len(cases[0])
    scope = _scope(source, target, domain, arity)
    groups = _load(path)
    group = groups.setdefault(scope, {})
    for row, label in zip(cases, failed, strict=True):
        _check(row, domain, arity)
        key = _key(row)
        previous = group.pop(key, None)
        group[key] = (row, None if previous and previous[1] != label else label)
    if len(group) > _CAPACITY:
        groups[scope] = group = dict(list(group.items())[-_CAPACITY:])
    data = {"format": _FORMAT, "groups": {k: list(v.values()) for k, v in groups.items()}}
    raw = json.dumps(data, separators=(",", ":"), allow_nan=False).encode()
    if len(raw) > _MAX_BYTES:
        raise CodeWeaverError("fault model exceeds size limit")
    _, report = _fit(group)
    atomic_write(path, raw)
    return report


def predictor(
    path: Path, source: str, target: str, domain: str, arity: int
) -> Callable[[list], set[str]]:
    """Build a frozen set of selection hints for this route, domain and arity."""
    scope = _scope(source, target, domain, arity)
    rules, _ = _fit(_load(path).get(scope, {}))

    def predict(row: list) -> set[str]:
        _check(row, domain, arity)
        return {_name(rule) for rule in rules if _fires(rule, row)}

    return predict
