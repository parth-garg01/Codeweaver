import json
import shutil
import tempfile
import unittest
from pathlib import Path

from codeweaver.boundaries import boundary_cases
from codeweaver.errors import CodeWeaverError
from codeweaver.evidence import MANIFEST
from codeweaver.probes import verify
from codeweaver.tuning import check_schedule, tune
from codeweaver.validation import ExecutionPolicy


class TuningTests(unittest.TestCase):
    def test_distinguish_masked_and_observable_overflow(self) -> None:
        masked = boundary_cases({"expression": "(x + 1) - 1", "arguments": ["x"]}, [[0]])
        self.assertEqual(masked["added"], [[2147483647]])
        self.assertEqual(masked["observed"], ["0:high", "1:low"])
        self.assertIn("return", masked["unobserved"])
        direct = {"expression": "z + 1", "arguments": ["z", "a"]}
        detected = boundary_cases(direct, [[0, 0]])
        self.assertEqual(detected["added"], [[2147483647, 0]])
        self.assertIn("return", detected["observed"])
        self.assertFalse(boundary_cases(direct, detected["added"])["added"])
        self.assertFalse(boundary_cases(direct, [[0, 0]] * 256)["added"])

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
            tune(Path(), Path("out"), "java", "python", "foo", [[1]], ExecutionPolicy())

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

            self.assertTrue(result["boundaryCases"]["added"])
            self.assertEqual(result["workload"], cases)
            self.assertEqual(result["callsPerSample"], 99999)
            path = out / MANIFEST
            evidence = json.loads(path.read_text())
            self.assertEqual(
                evidence["witness"]["cases"],
                cases + result["boundaryCases"]["added"] + result["probes"]["added"],
            )
            evidence["tuning"]["schedule"].update(
                expression="x - y", steps=[["part", "x - y"]], **{"return": "part"}
            )
            path.write_text(json.dumps(evidence))
            with self.assertRaisesRegex(CodeWeaverError, "match source"):
                verify(root, out, ExecutionPolicy())

    @unittest.skipUnless(shutil.which("node") and shutil.which("tsc"), "needs TypeScript")
    def test_inexact_candidates_never_reach_timing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, out = Path(tmp) / "src", Path(tmp) / "tuned"
            root.mkdir()
            (root / "lib.py").write_text("def score(x: int) -> int:\n    return (x*x+1)-x*x\n")
            policy = ExecutionPolicy(allow_tests=True)
            decision = tune(root, out, "python", "typescript", "score", [[1], [2]], policy)
            self.assertEqual(decision["selected"], "exact")
            self.assertIn("return:binary64", decision["probes"]["distinguished"])
            for key in ("baseline", "shared"):
                failed = decision["candidates"][key]
                self.assertIn("wrong result", failed["rejected"])
                self.assertNotIn("medianNs", failed)
            self.assertEqual(verify(root, out, policy)["behavior"], "matched")
            path = out / MANIFEST
            data = json.loads(path.read_text())
            data["tuning"]["selected"] = "baseline"
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(CodeWeaverError, "failed verification"):
                verify(root, out, ExecutionPolicy())

    @unittest.skipUnless(shutil.which("cc"), "needs C")
    def test_no_publication_on_replay_failure(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            root, out = Path(tmp) / "src", Path(tmp) / "tuned"
            root.mkdir()
            (root / "lib.c").write_text("int score(int x){return x+1;}")
            with (
                patch("codeweaver.tuning.check", side_effect=ValueError("independent failure")),
                self.assertRaisesRegex(ValueError, "independent failure"),
            ):
                tune(root, out, "c", "python", "score", [[0]], ExecutionPolicy(allow_tests=True))
            self.assertFalse(out.exists())

    def test_full_workload_cannot_hide_required_probes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, out = Path(tmp) / "src", Path(tmp) / "tuned"
            root.mkdir()
            (root / "lib.py").write_text("def score(x: int) -> int:\n    return (x*x+1)-x*x\n")
            with self.assertRaisesRegex(CodeWeaverError, "room for"):
                tune(
                    root,
                    out,
                    "python",
                    "typescript",
                    "score",
                    [[1]] * 256,
                    ExecutionPolicy(allow_tests=True),
                )
            self.assertFalse(out.exists())
