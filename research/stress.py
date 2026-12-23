"""Supplementary detector evaluation fixed after the development set, before scoring.

The library bodies were used in prior translation work. They are separate
from the risk development set. Labels are internal review judgments.
"""

import json
from pathlib import Path

from benchmarks.real_libraries import FIXTURES, REVIEWED, extract
from research.risks import measure

# Positive means a review obligation even if a runtime compensates for it.
# Labels cover operations on values, not memory exhaustion or general code points.
LIBRARIES = {
    "isleap": "",  # remainders by small positive constants fit in range
    "_calculate_ratio": "float",
    "_days_before_year": "integer",
    "valid_label_length": "",
    "is_unicode_scalar_value": "",
    "_normalize_string": "",
}
# Exercise indirect operations beyond direct assignments and binary operators.
EXTRA = {
    "sum_int": ("xs: list[int]", "int", "return sum(xs)", "integer"),
    "sum_float": ("xs: list[float]", "float", "return sum(xs)", "float"),
    "magnitude": ("x: int", "int", "return abs(x)", "integer"),
    "shift": ("x: int", "int", "return x << 2", "integer"),
    "compare": ("x: int", "bool", "return x < 0", ""),
    "string_repeat": ("s: str", "str", "return (s + s) * 3", ""),
    "list_float": ("xs: list[float]", "float", "return xs[0] + xs[1]", "float"),
    "conditional_alias": (
        "xs: list[int], ys: list[int], c: bool",
        "int",
        "z = xs if c else ys\nz.append(3)\nreturn len(xs)",
        "alias mutation-visibility",
    ),
    "nested_alias": (
        "xs: list[list[int]]",
        "int",
        "ys = xs[0]\nys.append(2)\nreturn len(xs[0])",
        "alias mutation-visibility",
    ),
    "slice": (
        "xs: list[int]",
        "int",
        "ys = xs[1:]\nys.append(7)\nreturn len(ys)",
        "mutation-visibility",
    ),
    "alias_chain": (
        "xs: list[int]",
        "int",
        "y = xs\nz = y\nz.pop()\nreturn len(xs)",
        "alias mutation-visibility",
    ),
    "division": ("x: int, y: int", "float", "return (x - y) / 3", "integer float"),
}


def fixtures(source):
    if source != "python":
        return
    for module, name, args, result, _ in FIXTURES:
        body, digest = extract(module, name, args, result)
        if digest != REVIEWED[name]:
            raise ValueError(f"unreviewed source for {name}")
        yield name, body, LIBRARIES[name]
    for name, (args, ret, body, tags) in EXTRA.items():
        yield name, f"def score({args}) -> {ret}:\n    " + body.replace("\n", "\n    ") + "\n", tags


if __name__ == "__main__":
    result = measure(fixtures)
    result["labels"] = {name: tags.split() for name, _, tags in fixtures("python")}
    print(result["counts"], result["exactLabelSets"])
    (Path(__file__).parent / "results/stress-regression.json").write_text(
        json.dumps(result, sort_keys=True, indent=2) + "\n"
    )
