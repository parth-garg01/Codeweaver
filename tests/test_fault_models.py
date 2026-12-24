import json
import math
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from codeweaver.errors import CodeWeaverError
from codeweaver.fault_models import learn, predictor


class FaultModelTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "models.json"
        self.route = self.path, "java", "python", "integer"

    def test_infers_joint_threshold_and_generalizes_to_fresh_rows(self):
        cases = [[x, y] for x in range(-6, 6) for y in range(-6, 6)]
        labels = [x >= 0 and y < 0 for x, y in cases]
        report = learn(*self.route, cases, labels)
        self.assertEqual(report["trainingRows"], 96)
        self.assertEqual(report["validationRows"], 48)
        self.assertEqual(len(report["rules"]), 1)
        rule = report["rules"][0]
        self.assertEqual(rule["trainingHits"], 24)
        self.assertEqual(rule["validationHits"], 12)
        predict = predictor(*self.route, 2)
        self.assertEqual(predict([10, -7]), {rule["predicate"]})
        self.assertFalse(predict([-10, -7]))
        self.assertFalse(predict([10, 7]))
        self.assertEqual(report, learn(*self.route, cases[::-1], labels[::-1]))

    def test_binary64_split_distinguishes_both_zeros(self):
        route = self.path, "cpp", "typescript", "binary64"
        cases = [[x, float(i)] for i in range(12) for x in [-0.0, 0.0]]
        report = learn(*route, cases, [True, False] * 12)
        self.assertEqual(report["conflicts"], 0)
        predict = predictor(*route, 2)
        self.assertEqual(predict([-0.0, 99.0]), {"arg[0] <= -0.0"})
        self.assertFalse(predict([0.0, 99.0]))

    def test_replay_cannot_create_independent_evidence(self):
        cases = [[x, y] for x in (-2, 4) for y in range(2)]
        report = learn(*self.route, cases * 5, [False, False, True, True] * 5)
        self.assertEqual(report["trainingRows"], 4)
        self.assertFalse(report["rules"])
        report = learn(*self.route, [[-2, 2], [4, 2]], [False, True])
        self.assertEqual(len(report["rules"]), 1)
        frozen = predictor(*self.route, 2)
        conflicting = learn(*self.route, [[4, 2]], [False])
        self.assertEqual(conflicting["conflicts"], 1)
        self.assertFalse(predictor(*self.route, 2)([4, 9]))
        self.assertTrue(frozen([4, 9]))

    def test_validation_false_positive_vetoes_training_rule(self):
        cases = [[x] for x in range(20)]
        labels = [x >= 10 for x in range(20)]
        self.assertTrue(learn(*self.route, cases, labels)["rules"])
        # Under the deterministic split [64] is held out among passing rows.
        report = learn(*self.route, [[64]], [False])
        self.assertFalse(report["rules"])
        self.assertEqual(report["validationRows"], 6)

    def test_no_leakage_between_directions_domains_or_arities(self):
        self.assertFalse(predictor(*self.route, 1)([99]))
        self.assertFalse(self.path.exists())
        cases = [[x] for x in range(20)]
        learn(*self.route, cases, [x >= 10 for x in range(20)])
        learn(self.path, "python", "java", "integer", cases, [False] * 20)
        self.assertTrue(predictor(*self.route, 1)([99]))
        self.assertFalse(predictor(self.path, "python", "java", "integer", 1)([99]))
        self.assertFalse(predictor(self.path, "java", "python", "binary64", 1)([99.0]))
        self.assertFalse(predictor(*self.route, 2)([99, 99]))

    def test_infers_width_and_operation_from_labels(self):
        cases = [[x, y] for x in range(-8, 8) for y in range(-8, 8)]
        labels = [not -8 <= x - y < 8 for x, y in cases]
        report = learn(*self.route, cases, labels)
        self.assertEqual(
            report["rules"][0]["predicate"], "arg[0] - arg[1] outside signed 4-bit range"
        )
        predict = predictor(*self.route, 2)
        self.assertTrue(predict([31, 23]))
        self.assertFalse(predict([23, 31]))

    def test_learns_residue_without_assuming_rounding_period(self):
        route = self.path, "python", "typescript", "binary64"
        cases = [[i / 4] for i in range(-64, 64)]
        learn(*route, cases, [x % 4 == 1.25 for (x,) in cases])
        predict = predictor(*route, 1)
        self.assertEqual(predict([-18.75]), {"arg[0] % 4 == 1.25"})
        self.assertFalse(predict([19.25]))

    def test_keeps_recent_distinct_rows(self):
        for start in range(0, 768, 256):
            learn(*self.route, [[start + i] for i in range(256)], [False] * 256)
        rows = json.loads(self.path.read_text())["groups"]["java:python:integer:1"]
        self.assertEqual(len(rows), 512)
        self.assertEqual(rows[0], [[256], False])
        self.assertEqual(rows[-1], [[767], False])

    def test_invalid_numeric_rows_cannot_corrupt_model(self):
        learn(*self.route, [[0]], [True])
        saved = self.path.read_bytes()
        for cases, flags in [
            ([[True]], [False]),
            ([[2**31]], [False]),
            ([[1]], [0]),
            ([[1], [2, 3]], [False, True]),
            ([[1]], []),
        ]:
            with self.subTest(cases=cases), self.assertRaises(CodeWeaverError):
                learn(*self.route, cases, flags)
        with self.assertRaises(CodeWeaverError):
            learn(self.path, "python", "c", "binary64", [[math.nan]], [False])
        self.assertEqual(self.path.read_bytes(), saved)

    def test_refuses_damaged_or_unrelated_files(self):
        for bad in ("{}", "{", "[]", '{"format":"codeweaver-faults-v1","groups":{"a":[]}}'):
            self.path.write_text(bad)
            with self.subTest(bad=bad), self.assertRaises(CodeWeaverError):
                learn(*self.route, [[0]], [False])
            self.assertEqual(self.path.read_text(), bad)
        self.path.unlink()
        self.path.symlink_to("missing")
        with self.assertRaises(CodeWeaverError):
            predictor(*self.route, 1)
