"""Risk rules distinguish values, aliases, and overlapping effects."""

import unittest

from codeweaver.frontends.python import parse_source
from codeweaver.semantic_risks import differences


class RiskClassificationTests(unittest.TestCase):
    def rules(self, source, target="cpp"):
        module = parse_source(source, "m.py").module
        self.assertIsNotNone(module)
        before = module.to_dict()
        risks = differences([module], target)
        self.assertEqual(module.to_dict(), before)
        return {row["rule"]: row["lines"] for row in risks}

    def test_names_in_separate_function_scopes_and_nested_values(self):
        code = """def first(x: str) -> str:
    y = x
    return y + x * 2

def second(x: float) -> float:
    y = x
    return -(y + x)

def third(x: int) -> int:
    y = x
    return y << 2
"""
        self.assertEqual(
            self.rules(code),
            {
                "floating-point-precision": [5, 7],
                "possible-int64-overflow": [11],
            },
        )

    def test_inplace_mutation_does_not_hide_element_arithmetic(self):
        code = """def update(xs: list[int]) -> None:
    alias = xs
    alias += [1]
    alias[0] *= 2
    alias.reverse()
    del alias[0]
"""
        self.assertEqual(
            self.rules(code, "typescript"),
            {
                "possible-alias": [2],
                "mutation-visibility": [3, 4, 5, 6],
                "possible-binary64-integer-loss": [4],
            },
        )

    def test_division_and_nested_integer_power(self):
        self.assertEqual(
            self.rules("def f(x: int) -> float:\n    return (x ** 2) / x\n"),
            {
                "floating-point-precision": [2],
                "possible-int64-overflow": [2],
            },
        )

    def test_aliases_with_indirection_exclude_fresh_and_scalar_values(self):
        code = """def f(xs: list[list[int]], flag: bool) -> int:
    a = xs[0]
    b = a if flag else xs[1]
    c = a[:] if flag else []
    d = b[0]
    return d
"""
        self.assertEqual(self.rules(code), {"possible-reference-copy": [2, 3]})

    def test_builtin_range_and_accumulation_depend_on_result_type(self):
        code = """def f(x: int, xs: list[int], ys: list[float]) -> int:
    a = sum(xs)
    b = sum(ys)
    return abs(x)
"""
        self.assertEqual(
            self.rules(code),
            {
                "possible-int64-overflow": [2, 4],
                "floating-point-precision": [3],
            },
        )
