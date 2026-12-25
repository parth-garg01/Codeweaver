"""Explore candidate rows without losing any labels from a greedy reference suite."""

import math
import sys
from collections.abc import Callable
from heapq import nlargest

Predictor = Callable[[list], set[str]]


def _category(value: int | float | str) -> str:
    if isinstance(value, str):
        if not value:
            return "empty"
        return "ascii" if value.isascii() else "unicode" if max(value) <= "\uffff" else "astral"
    sign = "-" if math.copysign(1, value) < 0 else "+"
    magnitude = abs(value)
    if not magnitude:
        return sign + "zero"
    if isinstance(value, int):
        return sign + ("wide" if magnitude >= 2**15 else "small")
    if magnitude < sys.float_info.min:
        return sign + "subnormal"
    if magnitude > 2**53:
        return sign + "large"
    return sign + ("whole" if value.is_integer() else "fraction")


def _features(row: list) -> set[tuple]:
    """Per-coordinate value classes and relations, independent of the return model."""
    features: set[tuple] = set()
    for i, value in enumerate(row):
        features.add((i, _category(value)))
        features.add((i, "value", repr(value)))
        for j, other in enumerate(row[:i]):
            if isinstance(value, str) == isinstance(other, str):
                features.add((i, j, (value > other) - (value < other)))
    return features


def response_score(row, history):
    """Seek the first observed failure or the gap between different responses."""
    if not history:
        return 0
    nearest = {}
    for previous, (source, target) in history:
        distance = sum(abs(x - y) for x, y in zip(previous, row, strict=True))
        if source != target:
            return 1 / (1 + distance)
        nearest[source] = min(distance, nearest.get(source, distance))
    distances = sorted(nearest.values())
    return -distances[1] if len(distances) > 1 else distances[0]


def _plan(
    rows: list[list],
    effects: list[set[str]],
    budget: int,
    seeds: list[list],
    predict: Predictor | None,
    observe: Callable | None = None,
) -> tuple[list[int], dict]:
    if len(rows) != len(effects) or type(budget) is not int or budget < 0:
        raise ValueError("expected one effect set per row and a nonnegative budget")
    k = min(budget, len(rows))
    # Compute an upper bound on the unknown optimum at every greedy prefix.
    covered: set[str] = set()
    upper = len(set().union(*effects))
    reference: list[int] = []
    for _ in range(k):
        gains = [len(hits - covered) for hits in effects]
        upper = min(upper, len(covered) + sum(nlargest(k, gains)))
        best = max(range(len(rows)), key=gains.__getitem__)
        if not gains[best]:
            break
        reference.append(best)
        covered.update(effects[best])

    features = [_features(row) for row in rows]
    learned = [predict(row) if predict else set() for row in rows]
    explored = set().union(*(_features(row) for row in seeds))
    tested = set().union(*(predict(row) for row in seeds)) if predict else set()
    chosen: list[int] = []
    reserved = set(reference)
    observed: set[str] = set()
    steps = []
    history: list = []
    for position in range(k):
        if position < len(reference):
            reserved.remove(reference[position])
        # The original slot is always feasible. Keep pending slots available.
        secured = observed.union(*(effects[i] for i in reserved))
        required = covered - secured

        def preference(i: int, secured: set[str] = secured) -> tuple:
            return (
                len(learned[i] - tested),
                len(effects[i] - secured),
                response_score(rows[i], history) if observe else 0,
                len(features[i] - explored),
            )

        eligible = (
            i
            for i, hits in enumerate(effects)
            if i not in reserved and i not in chosen and required <= hits
        )
        pick = max(eligible, key=preference)
        steps.append(
            {
                "required": sorted(required),
                "newRules": sorted(learned[pick] - tested),
                "newFeatures": len(features[pick] - explored),
            }
        )
        chosen.append(pick)
        if observe:
            history.append((rows[pick], observe(rows[pick])))
        tested.update(learned[pick])
        explored.update(features[pick])
        observed.update(effects[pick])

    return chosen, {
        "budget": budget,
        "candidates": len(rows),
        "greedyLabels": sorted(covered),
        "coveredCount": len(observed),
        "optimumUpperBound": upper,
        "steps": steps,
    }


def rank(rows: list[list], effects: list[set[str]], budget: int) -> list[int]:
    """Return indices into a distinct, valid candidate pool in probe order."""
    return _plan(rows, effects, budget, [], None)[0]


def around(rows: list[list[int]], witness: list[int], budget: int) -> list[int]:
    """Alternate nearest perturbations with farthest-point sampling, excluding the witness."""
    if type(budget) is not int or budget < 0 or any(len(r) != len(witness) for r in rows):
        raise ValueError("expected a nonnegative budget and equal arity")
    scales = [max(1, max(c) - min(c)) for c in zip(witness, *rows, strict=True)]

    def distance(a, b):
        return sum(((x - y) / scale) ** 2 for x, y, scale in zip(a, b, scales, strict=True))

    chosen: list[int] = []
    seen = {tuple(witness)}
    nearest: dict[int, float] = {}
    for i, row in enumerate(rows):
        if tuple(row) not in seen:
            seen.add(tuple(row))
            nearest[i] = distance(witness, row)
    origin = nearest.copy()
    while nearest and len(chosen) < budget:
        index = (
            min(nearest, key=origin.__getitem__)
            if len(chosen) % 2 == 0
            else max(nearest, key=nearest.__getitem__)
        )
        chosen.append(index)
        del nearest[index]
        for i in nearest:
            nearest[i] = min(nearest[i], distance(rows[index], rows[i]))
    return chosen


def select(
    candidates: list[tuple[list, set[str]]],
    covered: set[str],
    seeds: list,
    budget: int,
    predict: Predictor | None,
) -> dict:
    """Measure incremental coverage after removing seed effects and duplicate rows."""
    seen = {repr(row) for row in seeds}
    rows: list[list] = []
    effects: list[set[str]] = []
    for row, hits in candidates:
        key = repr(row)
        if key not in seen:
            seen.add(key)
            rows.append(row)
            effects.append(hits - covered)
    chosen, report = _plan(rows, effects, min(budget, 256 - len(seeds)), seeds, predict)
    reached = covered.union(*(effects[i] for i in chosen))
    return {
        "added": [rows[i] for i in chosen],
        "distinguished": sorted(reached),
        "uncovered": sorted(set().union(*effects) - reached),
        "adaptive": report,
    }
