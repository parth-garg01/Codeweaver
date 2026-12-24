import unittest
from unittest.mock import Mock

from research.comparison.__main__ import DEFECTS, LIMIT_NS, trial


class ComparisonTests(unittest.TestCase):
    def test_frozen_design(self):
        self.assertEqual(len({d.fixed for d in DEFECTS}), 4)
        self.assertEqual(sum(len(d.targets) for d in DEFECTS), 10)
        for d in DEFECTS:
            self.assertEqual(len(d.rows), 64)
            self.assertEqual(len(set(d.rows)), 64)

    def test_charge_ranking_and_generator_time(self):
        worker = Mock(side_effect=[1, None])
        source = Mock()
        result = trial(worker, {}, [2, 3], source, source, Mock(side_effect=[0, LIMIT_NS + 100]))
        self.assertTrue(result["overdue"])
        self.assertFalse(result["hit"])
        source.assert_not_called()
        worker.assert_called_with(False)

    def test_late_differing_call_is_miss(self):
        worker = Mock(side_effect=[0, None])
        result = trial(
            worker, {}, [5], int, lambda x: x + 1, Mock(side_effect=[0, 1, LIMIT_NS + 1])
        )
        self.assertEqual(result["rows"], [5])
        self.assertTrue(result["overdue"])
        self.assertFalse(result["hit"])

    def test_stops_after_first_difference_inside_deadline(self):
        worker = Mock(side_effect=[1, 0, None])
        result = trial(
            worker, {}, [7, 2], int, lambda x: min(x, 5), Mock(side_effect=[0, 1, 2, 3, LIMIT_NS])
        )
        self.assertEqual(result["rows"], [2, 7])
        self.assertTrue(result["hit"])
        self.assertFalse(result["overdue"])
        worker.assert_called_with(False)

    def test_invalid_index_rejected(self):
        with self.assertRaises(ValueError):
            trial(lambda config: -1, {}, [1, 2], int, int)

    def test_pinned_regression_predictions(self):
        from research.comparison.check import different

        counts = [
            sum(different(d.function, t, row) for row in d.rows) for d in DEFECTS for t in d.targets
        ]
        self.assertEqual(counts, [12, 12, 12, 12, 15, 39, 39, 15, 28, 8])

    def test_audit_rejects_late_credit_and_continued_trials(self):
        from research.comparison.check import check_trial

        record = {
            "rows": [0, 1],
            "hit": True,
            "overdue": True,
            "elapsedNs": LIMIT_NS + 1,
            "method": "codeweaver",
        }
        with self.assertRaisesRegex(ValueError, "deadline"):
            check_trial(record, [1])
        with self.assertRaisesRegex(ValueError, "continued"):
            check_trial(record, [0])
