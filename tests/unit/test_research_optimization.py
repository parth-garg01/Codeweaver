import json
import unittest
from unittest.mock import patch

from research.optimization import (
    LIMIT_MIB,
    TRAIN,
    audit_selection,
    classify,
    fresh_trial,
    held_out,
    oracle,
)


class OptimizationStudyTests(unittest.TestCase):
    def test_holdout_is_distinct_and_signed_int32_safe(self):
        cases = held_out()
        self.assertEqual(len(set(map(tuple, cases))), 32)
        self.assertFalse(set(map(tuple, cases)).intersection(map(tuple, TRAIN)))
        for (x, y), result in zip(cases, oracle("c", cases), strict=True):
            a, b = x - y, x + y
            for value in (a, b, a * a, b * b, a * b, a * a + b * b, result):
                self.assertLessEqual(-(2**31), value)
                self.assertLess(value, 2**31)
            self.assertEqual(result, a * a + b * b - a * b)
        self.assertEqual(oracle("java", [[2147483647, 1]]), [4])

    def test_tie_bounds(self):
        self.assertEqual(
            [classify(t, 100) for t in (94, 95, 100, 105, 106)],
            ["faster", "tie", "tie", "tie", "slower"],
        )

    def test_intersection_with_an_extra_probe_disqualifies_holdout(self):
        data = {"tuning": {}, "witness": {"cases": [*TRAIN, held_out()[0]]}}
        with self.assertRaisesRegex(ValueError, "held-out input"):
            audit_selection(data, held_out())

    def test_unexpected_result_or_over_budget_fails_trial(self):
        from pathlib import Path

        for value, peak in [(2, 1), (1, LIMIT_MIB * 1024**2 + 1)]:
            raw = json.dumps([0, 100, peak, f"{value}\n55\n", ""])
            with (
                patch("research.optimization._command", return_value=raw),
                self.assertRaises(ValueError),
            ):
                fresh_trial(Path(), [], [1])
