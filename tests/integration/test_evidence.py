import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from codeweaver import certificate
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
            with self.assertRaisesRegex(CodeWeaverError, "1 to 256"):
                verify(root, py, ExecutionPolicy(), "score", [], generate_cases=True)
            manifest = py / MANIFEST
            data = json.loads(manifest.read_bytes())
            manifest.write_text(json.dumps({**data, "version": True}))
            with self.assertRaisesRegex(CodeWeaverError, "verification format"):
                verify(root, py, ExecutionPolicy())
            manifest.write_text(json.dumps(data))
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
                        self.assertEqual(
                            certificate.check(root, out / target, allow_tests=True)["behavior"],
                            "matched",
                        )
                        if source == "c" and target == "python":
                            self.assertEqual(verify(root, out / target, TRUSTED), result)

                            checker = Path(certificate.__file__)
                            command = [
                                sys.executable,
                                "-I",
                                str(checker),
                                str(root),
                                str(out / target),
                            ]
                            self.assertEqual(
                                subprocess.run(command, capture_output=True).returncode, 3
                            )
                            data["witness"]["sourceValues"][0] += 1
                            data["witness"]["targetValues"][0] += 1
                            manifest = out / target / MANIFEST
                            manifest.write_text(json.dumps(data))
                            with self.assertRaisesRegex(ValueError, "invalid or missing"):
                                certificate.check(root, out / target)
                            # Even a consistent re-hash cannot make fabricated observations replay.
                            data["witness"]["certificate"] = certificate.seal(data, data["witness"])
                            manifest.write_text(json.dumps(data))
                            proc = subprocess.run(
                                [*command, "--allow-tests"], capture_output=True, text=True
                            )
                            self.assertEqual(proc.returncode, 1)
                            self.assertIn("replay disagrees", proc.stderr)
