import json
import shutil
import tempfile
import unittest
from pathlib import Path

from codeweaver.errors import CodeWeaverError
from codeweaver.evidence import MANIFEST, digest
from codeweaver.pipeline import MigrationOptions, run_migration
from codeweaver.probes import verify
from codeweaver.validation import ExecutionPolicy

TRUSTED = ExecutionPolicy(allow_tests=True)


class CounterexampleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root, self.out = Path(tmp.name) / "src", Path(tmp.name) / "out"
        self.root.mkdir()

    def translate(self, source, target):
        run_migration(
            self.root,
            self.out,
            MigrationOptions(target=target, run_validation=False),
            source_language=source,
        )

    @unittest.skipUnless(shutil.which("cc"), "needs C compiler")
    def test_generated_input_exposes_wrong_operator(self):
        (self.root / "lib.c").write_text("int score(int x,int y) {return x-y;}")
        self.translate("c", "python")
        py = self.out / "lib.py"
        py.write_text(py.read_text().replace("x - y", "x + y"))
        # Simulate a wrong backend before fingerprinting.
        path = self.out / MANIFEST
        data = json.loads(path.read_text())
        data["outputs"]["lib.py"] = digest(py)
        path.write_text(json.dumps(data))
        preview = verify(self.root, self.out, ExecutionPolicy(), "score", generate_cases=True)
        self.assertEqual(preview["behavior"], "unverified")
        self.assertIn("0:reverse", preview["selection"]["distinguished"])
        with self.assertRaisesRegex(CodeWeaverError, "domain"):
            verify(self.root, self.out, TRUSTED, "score", [[2147483647, -1]], generate_cases=True)
        self.assertEqual(
            verify(self.root, self.out, TRUSTED, "score", [[0, 0]])["behavior"], "matched"
        )
        dest = self.root.parent / "fixed"
        report = verify(
            self.root, self.out, TRUSTED, "score", [[0, 0]], generate_cases=True, repair_to=dest
        )
        self.assertEqual(report["repair"]["method"], "regenerate")
        self.assertIn("x + y", py.read_text())
        self.assertIn("x - y", (dest / "lib.py").read_text())
        self.assertEqual(report["behavior"], "different")
        row = report["counterexamples"][0]
        x, y = row["inputs"]
        self.assertEqual([row["source"], row["target"]], [x - y, x + y])

    @unittest.skipUnless(shutil.which("tsc") and shutil.which("node"), "needs TypeScript")
    def test_real_loss_in_intermediate_number(self):
        (self.root / "lib.py").write_text("def score(x: int) -> int:\n    return (x*x+1)-x*x\n")
        self.translate("python", "typescript")
        dest = self.root.parent / "fixed"
        report = verify(self.root, self.out, TRUSTED, "score", generate_cases=True, repair_to=dest)
        self.assertEqual(report["repair"]["method"], "exact-intermediates")
        self.assertIn("BigInt", (dest / "lib.ts").read_text())
        self.assertNotIn("BigInt", (self.out / "lib.ts").read_text())
        self.assertEqual(
            verify(self.root, dest, TRUSTED, "score", [[2147483647], [-2147483648], [0]])[
                "behavior"
            ],
            "matched",
        )
        self.assertIn("return:binary64", report["selection"]["distinguished"])
        self.assertEqual(report["behavior"], "different")
        self.assertEqual(report["counterexamples"][0]["source"], 1)
