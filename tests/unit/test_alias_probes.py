import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from codeweaver.alias_probes import diagnose, select
from codeweaver.observations import signature


class AliasProbeTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "subject.py"
        self.path.write_text(
            "def subject(a: list[int], b: list[int], c: list[int], d: list[int]) -> int:\n"
            "    a.append(1)\n    alias = d\n    alias[0] = 9\n    return c[0]\n"
        )
        self.spec = signature(self.path, "subject")
        self.control = [[4], [4], [4], [4]]

    def test_read_kind_beats_an_earlier_unrelated_write(self):
        args = self.path, "subject", self.spec, [self.control]
        lexical = select(*args, budget=1, match_effects=False)
        self.assertEqual(lexical["contrasts"][0]["shared"], [0, 3])
        ranked = select(*args, budget=1)
        self.assertEqual(ranked["added"], [[[4], [4], [4], {"ref": 2}]])
        self.assertEqual(ranked["contrasts"][0]["observables"], ["index 0"])
        self.assertEqual(ranked["omitted"], 5)
        self.assertEqual(self.control, [[4], [4], [4], [4]])

    def test_diagnose_requires_matching_control(self):
        choice = select(self.path, "subject", self.spec, [self.control], budget=1)
        expected = [["4", "4"], ["9", "9"]]
        actual = [["4", "4"], ["4", "9"]]
        fields = ["result", "arg2"]
        self.assertEqual(diagnose(choice, expected, actual, fields)[0]["different"], ["result"])
        actual[0][0] = "3"
        self.assertEqual(diagnose(choice, expected, actual, fields), [])

    def test_only_separate_equal_values_can_be_controls(self):
        for row in ([[1], [2], [3], [4]], [[1], {"ref": 0}, [3], [4]], [{"ref": 1}, [1], [1], [1]]):
            with self.subTest(row=row), self.assertRaises(ValueError):
                select(self.path, "subject", self.spec, [row])
        with self.assertRaisesRegex(ValueError, "leave space"):
            select(self.path, "subject", self.spec, [self.control] * 256)
