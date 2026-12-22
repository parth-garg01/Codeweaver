import shutil
import tempfile
import unittest
from pathlib import Path

from codeweaver.errors import CodeWeaverError
from codeweaver.probes import verify
from codeweaver.tuning import check_schedule, tune
from codeweaver.validation import ExecutionPolicy


class TuningTests(unittest.TestCase):
    def test_schedule_rejects_noncommuting_swap(self) -> None:
        with self.assertRaises(CodeWeaverError):
            check_schedule(
                {
                    "expression": "x - y",
                    "arguments": ["x", "y"],
                    "steps": [["tmp", "y - x"]],
                    "return": "tmp",
                }
            )

    def test_needs_execution_permission(self) -> None:
        with self.assertRaisesRegex(CodeWeaverError, "allow-tests"):
            tune(Path("."), Path("out"), "java", "python", "foo", [[1]], ExecutionPolicy())

    def test_real_candidates_and_replay(self) -> None:
        if not shutil.which("java") or not shutil.which("javac"):
            self.skipTest("needs JDK")
        with tempfile.TemporaryDirectory() as tmp:
            root, out = Path(tmp) / "source", Path(tmp) / "out"
            root.mkdir()
            (root / "Calc.java").write_text(
                "class Calc {static int score(int x, int y) {return (x+y)*(x+y)-(x+y);} }"
            )
            cases = [[1, 2], [-3, 2], [2147483647, 1]]
            policy = ExecutionPolicy(allow_tests=True)
            result = tune(root, out, "java", "python", "score", cases, policy)
            candidates = result["candidates"]
            self.assertEqual(candidates["shared"]["arithmeticOps"], 3)
            for row in candidates.values():
                self.assertNotIn("rejected", row)
                self.assertGreater(row["peakBytes"], 0)
                self.assertEqual(len(row["timesNs"]), 5)
            self.assertEqual(
                candidates[result["selected"]]["medianNs"],
                min(x["medianNs"] for x in candidates.values()),
            )
            self.assertEqual(verify(root, out, policy)["behavior"], "matched")
