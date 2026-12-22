import json
import shutil
import tempfile
import unittest
from pathlib import Path

from codeweaver.errors import CodeWeaverError
from codeweaver.evidence import MANIFEST
from codeweaver.pipeline import MigrationOptions, run_batch
from codeweaver.probes import verify
from codeweaver.validation import ExecutionPolicy
from tests.integration.test_language_matrix import SOURCES, fixture

TRUSTED = ExecutionPolicy(allow_tests=True)


class EvidenceTests(unittest.TestCase):
    def test_tamper_detection_and_no_implicit_execution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root, out = Path(tmp) / "src", Path(tmp) / "out"
            fixture(root, "c")
            run_batch(root, out, ["python"], source_language="c")
            py = out / "python"
            self.assertEqual(verify(root, py, ExecutionPolicy())["behavior"], "unverified")
            with self.assertRaises(CodeWeaverError):
                verify(root, py, ExecutionPolicy(), "score", [[1, 2]])
            (py / "app/mathbox.py").write_text("raise RuntimeError()")
            with self.assertRaisesRegex(CodeWeaverError, "changed"):
                verify(root, py, TRUSTED, "score", [[1, 2]])

    def test_inexact_literal_identified_without_rejecting_exact_large_powers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root, out = Path(tmp) / "src", Path(tmp) / "out"
            root.mkdir()
            (root / "numbers.py").write_text("A = 9007199254740992\nB = 9007199254740993\n")
            run_batch(root, out, ["typescript"], MigrationOptions(run_validation=False))
            data = json.loads((out / "typescript" / MANIFEST).read_text())
            self.assertEqual([item["code"] for item in data["unpreserved"]], ["CW0678"])
            self.assertTrue(data["unpreserved"][0]["span"])

    def test_all_routes(self) -> None:
        for tool in ("cc", "c++", "node", "tsc", "javac", "java"):
            if not shutil.which(tool):
                self.skipTest(f"missing {tool}")
        with tempfile.TemporaryDirectory() as tmp:
            for source in SOURCES:
                root, out = Path(tmp) / source, Path(tmp) / (source + "-out")
                fixture(root, source)
                targets = [name for name in SOURCES if name != source]
                run_batch(
                    root,
                    out,
                    targets,
                    MigrationOptions(run_validation=False),
                    source_language=source,
                )
                for target in targets:
                    with self.subTest(source=source, target=target):
                        result = verify(
                            root, out / target, TRUSTED, "score", [[0, 0], [-3, 4], [5, 1]]
                        )
                        self.assertEqual(result["behavior"], "matched")
                        data = json.loads((out / target / MANIFEST).read_text())
                        self.assertEqual(len(data["witness"]["targetValues"]), 3)
                        if source == "c" and target == "python":
                            self.assertEqual(verify(root, out / target, TRUSTED), result)
