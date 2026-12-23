"""Exercise the portable declaration checker and signed-zero certificates."""

import json
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from codeweaver import certificate, observations
from codeweaver.errors import CodeWeaverError
from codeweaver.evidence import MANIFEST, digest
from codeweaver.pipeline import MigrationOptions, run_batch
from codeweaver.probes import verify
from codeweaver.validation import ExecutionPolicy


class PortableReplayTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.src = Path(temp.name) / "src"
        self.src.mkdir()
        self.out = Path(temp.name) / "out"
        self.target = self.out / "python"
        self.source = self.src / "lib.cc"
        self.source.write_text("double neg(double x) { return -x; }")
        run_batch(
            self.src,
            self.out,
            ["python"],
            MigrationOptions(run_validation=False),
            source_language="cpp",
        )

    def test_check_declaration_and_domain_before_execution(self):
        path = self.target / MANIFEST
        data = json.loads(path.read_bytes())
        self.assertEqual(data["numericDomain"], "binary64")
        self.assertEqual(
            {risk["rule"] for risk in data["semanticRisks"]}, {"floating-point-precision"}
        )
        with self.assertRaisesRegex(CodeWeaverError, "--observe"):
            verify(self.src, self.target, ExecutionPolicy(), "neg", [[0]])
        with self.assertRaisesRegex(ValueError, "float"):
            verify(self.src, self.target, ExecutionPolicy(), "neg", [[0]], observe_types=True)
        for text, lang in (
            ("// double neg(double x) {\n int neg(int x) {return x;}", "c"),
            ("double neg(int x) {return x;}", "cpp"),
            ("export function neg(x: number): number {return -x;}", "typescript"),
        ):
            with self.subTest(lang=lang), self.assertRaises(ValueError):
                self.source.write_text(text)
                observations.signature(self.source, "neg", lang)

    @unittest.skipUnless(shutil.which("c++"), "needs a C++ compiler")
    def test_standalone_replay_and_sign_loss(self):
        trusted = ExecutionPolicy(allow_tests=True)
        rows = [[0.0], [-0.0], [5e-324]]
        report = verify(self.src, self.target, trusted, "neg", rows, observe_types=True)
        self.assertEqual(report["behavior"], "matched")
        self.assertEqual(certificate.check(self.src, self.target, allow_tests=True)["cases"], 3)
        self.assertEqual(verify(self.src, self.target, trusted)["behavior"], "matched")
        path = self.target / MANIFEST
        data = json.loads(path.read_bytes())
        data.pop("witness")
        lib = self.target / "lib.py"
        lib.write_text("def neg(x): return -x + 0.0\n")
        data["outputs"]["lib.py"] = digest(lib)
        path.write_text(json.dumps(data))
        result = verify(self.src, self.target, trusted, "neg", rows, observe_types=True)
        self.assertEqual([diff["case"] for diff in result["mismatches"]], [0])
        self.assertNotIn("certificate", json.loads(path.read_bytes())["witness"])
        generated = verify(
            self.src, self.target, trusted, "neg", [[1.0]], observe_types=True, generate_cases=True
        )
        self.assertEqual(generated["behavior"], "different")
        self.assertIn("0:lose-zero-sign", generated["selection"]["distinguished"])
        self.assertTrue(all(x["case"] > 0 for x in generated["mismatches"]))

    def test_preview_generated_float_probes(self):
        self.source.write_text("double product(double a, double b) { return a * b; }")
        out = self.out / "product"
        run_batch(
            self.src, out, ["java"], MigrationOptions(run_validation=False), source_language="cpp"
        )
        preview = verify(
            self.src,
            out / "java",
            ExecutionPolicy(),
            "product",
            observe_types=True,
            generate_cases=True,
        )
        self.assertEqual(preview["behavior"], "unverified")
        choice = preview["selection"]
        self.assertEqual(
            set(choice["distinguished"]),
            {"0:flush-subnormal", "0:lose-zero-sign", "0:round-to-binary32", "0:saturate"},
        )
        self.assertLessEqual(len(choice["added"]), 4)
        self.assertEqual(choice["uncovered"], [])
        self.assertNotIn("witness", json.loads((out / "java" / MANIFEST).read_bytes()))
