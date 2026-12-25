import json
import shutil
import tempfile
import unittest
from pathlib import Path

from codeweaver.errors import CodeWeaverError
from codeweaver.evidence import MANIFEST
from codeweaver.pipeline import MigrationOptions, run_migration
from codeweaver.probes import verify
from codeweaver.validation import ExecutionPolicy


class GuidedIntegration(unittest.TestCase):
    def test_typed_private_unicode_function(self):
        tools = {
            "typescript": ("tsc", "node"),
            "java": ("javac", "java"),
            "c": ("cc",),
            "cpp": ("c++",),
        }
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src"
            src.mkdir()
            (src / "lib.py").write_text(
                'def _slug(s: str) -> str:\n    return "-".join(s.split()).lower()\n'
            )
            for target, required in tools.items():
                with self.subTest(target=target):
                    if not all(shutil.which(t) for t in required):
                        self.skipTest(f"needs {required}")
                    out = Path(tmp) / target
                    run_migration(
                        src,
                        out,
                        MigrationOptions(target=target, run_validation=False),
                        source_language="python",
                    )
                    report = verify(
                        src,
                        out,
                        ExecutionPolicy(allow_tests=True),
                        "_slug",
                        [["Ω\nX"], ["A\u00a0B"], ["İ"], [" \u202f "]],
                        observe_types=True,
                    )
                    self.assertEqual(report["behavior"], "matched")

    @unittest.skipUnless(shutil.which("tsc") and shutil.which("node"), "needs TypeScript")
    def test_online_precision_loss_and_separate_reduction(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp) / "src", Path(tmp) / "out"
            src.mkdir()
            (src / "lib.py").write_text("""def score(x: int) -> int:
    if x >= 100000000:
        return (x*x+1)-x*x
    return 1
""")
            run_migration(
                src,
                out,
                MigrationOptions(target="typescript", run_validation=False),
                source_language="python",
            )
            args = (src, out, ExecutionPolicy(), "score")
            preview = verify(*args, guided_budget=4)
            self.assertIn([100000000], preview["inputs"])
            with self.assertRaisesRegex(CodeWeaverError, "allow-tests"):
                verify(*args, guided_budget=2, online=True)
            result = verify(
                src,
                out,
                ExecutionPolicy(allow_tests=True),
                "score",
                [[200000000]],
                guided_budget=2,
                online=True,
                minimize=2,
            )
            self.assertEqual(result["behavior"], "different")
            self.assertEqual(result["cases"], 3)
            self.assertEqual(result["minimization"]["reduced"], [100000000])
            witness = json.loads((out / MANIFEST).read_bytes())["witness"]
            self.assertEqual(witness["cases"], [[200000000], *result["selection"]["added"]])
            self.assertNotIn("certificate", witness)
