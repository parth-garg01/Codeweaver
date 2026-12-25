import unittest
from pathlib import Path
from unittest.mock import patch

from codeweaver.adaptive import around
from codeweaver.errors import CodeWeaverError
from codeweaver.probes import verify
from codeweaver.validation import ExecutionPolicy


class AroundTests(unittest.TestCase):
    def test_excludes_witness_and_duplicates(self):
        self.assertEqual(around([[0], [3], [1], [1], [10], [2]], [0], 4), [2, 4, 5, 1])
        self.assertEqual(around([[1, 0], [0, 2], [0, 1000]], [0, 0], 1), [1])
        with self.assertRaises(ValueError):
            around([[1, 2]], [2], 3)

    @patch("codeweaver.probes.inspect_manifest", return_value={})
    def test_preview(self, manifest):
        args = Path("src"), Path("out"), ExecutionPolicy(), "f"
        report = verify(*args, [[0], [8], [1], [2]], around_budget=2)
        self.assertEqual(report["inputs"], [[1], [8]])
        self.assertEqual(report["selection"]["caseIndices"], [2, 1])
        with self.assertRaises(CodeWeaverError):
            verify(*args, [[1], [1]], around_budget=1)
