import tempfile
import unittest
from pathlib import Path

from codeweaver.pipeline import run_batch
from tests.integration.test_language_matrix import execute, fixture


class SemanticTests(unittest.TestCase):
    def test_java_overflow_including_intermediate_values(self) -> None:
        code = """class Mathbox {
            static int score(int x, int y) {
                int z = 2147483647 + x;
                z *= (2147483647 - y);
                if (z < 0) { return -z; }
                return z + 2147483647;
            }
        }"""
        with tempfile.TemporaryDirectory() as tmp:
            root, ref, out = (Path(tmp) / name for name in ("input", "ref", "output"))
            for folder in (root, ref):
                fixture(folder, "java", {"java": code})
            expected = execute(ref, "java", False)
            targets = ["python", "typescript", "cpp", "c"]
            results = run_batch(root, out, targets, source_language="java")
            for target, result in results.items():
                with self.subTest(target=target):
                    if result.plan.missing_toolchains:
                        self.skipTest(str(result.plan.missing_toolchains))
                    self.assertEqual(result.report.status.value, "passed")
                    self.assertEqual(execute(out / target, target, True), expected)
