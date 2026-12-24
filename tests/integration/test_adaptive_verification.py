import json
import shutil
import tempfile
import unittest
from pathlib import Path

from codeweaver.cli.main import build_parser
from codeweaver.errors import CodeWeaverError
from codeweaver.evidence import MANIFEST, digest, encode
from codeweaver.pipeline import MigrationOptions, run_migration
from codeweaver.probes import verify
from codeweaver.validation import ExecutionPolicy


class AdaptiveVerification(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root, self.out, self.model = (Path(tmp.name) / p for p in ("src", "out", "model.json"))
        self.root.mkdir()
        self.trusted = ExecutionPolicy(allow_tests=True)

    def migrate(self, language, target):
        run_migration(
            self.root,
            self.out,
            MigrationOptions(target=target, run_validation=False),
            source_language=language,
        )

    def test_options(self):
        args = build_parser().parse_args(
            [
                "verify",
                "src",
                "--out",
                "out",
                "--generate",
                "--adaptive",
                "4",
                "--fault-model",
                "model.json",
            ]
        )
        self.assertEqual(args.adaptive, 4)
        self.assertEqual(args.fault_model, Path("model.json"))
        for budget in (0, 17, True):
            with self.assertRaisesRegex(CodeWeaverError, "budget"):
                verify(
                    self.root,
                    self.out,
                    self.trusted,
                    "score",
                    generate_cases=True,
                    adaptive_budget=budget,
                )
        with self.assertRaisesRegex(CodeWeaverError, "outside"):
            verify(self.root, self.out, self.trusted, "score", [[1]], fault_model=self.out / "log")
        with self.assertRaisesRegex(CodeWeaverError, "adaptive"):
            verify(
                self.root,
                self.out,
                self.trusted,
                "score",
                generate_cases=True,
                fault_model=self.model,
            )

    @unittest.skipUnless(shutil.which("node") and shutil.which("tsc"), "needs TypeScript")
    def test_precision_failure_generalizes_to_an_unseen_row(self):
        (self.root / "lib.py").write_text("def score(x: int) -> int:\n    return (x*x+1)-x*x\n")
        self.migrate("python", "typescript")
        cases = [[x] for x in (*range(10, 18), *range(100000000, 100000008))]
        first = verify(self.root, self.out, self.trusted, "score", cases, fault_model=self.model)
        self.assertEqual(first["mismatches"], list(range(8, 16)))
        self.assertTrue(first["faultModel"]["rules"])
        frozen = self.model.read_bytes()
        options = {"generate_cases": True, "adaptive_budget": 1, "fault_model": self.model}
        preview = verify(self.root, self.out, ExecutionPolicy(), "score", **options)
        self.assertEqual(preview["behavior"], "unverified")
        self.assertEqual(self.model.read_bytes(), frozen)
        self.assertTrue(preview["selection"]["adaptive"]["steps"][0]["newRules"])
        self.assertNotIn(preview["inputs"][0], cases)
        second = verify(self.root, self.out, self.trusted, "score", **options)
        self.assertEqual(second["mismatches"], [0])
        self.assertNotIn("certificate", json.loads((self.out / MANIFEST).read_bytes())["witness"])

    @unittest.skipUnless(shutil.which("cc"), "needs C")
    def test_unknown_float_threshold_changes_selection(self):
        (self.root / "lib.c").write_text("double score(double x) {return x;}")
        self.migrate("c", "python")
        # Inject an unmodeled threshold error into a disposable backend fixture.
        py = self.out / "lib.py"
        py.write_text("def score(x): return -x if x >= 3 else x\n")
        path = self.out / MANIFEST
        data = json.loads(path.read_bytes())
        data["outputs"]["lib.py"] = digest(py)
        path.write_text(encode(data))
        cases = [[float(x)] for x in range(-4, 10)]
        result = verify(
            self.root,
            self.out,
            self.trusted,
            "score",
            cases,
            observe_types=True,
            fault_model=self.model,
        )
        self.assertTrue(result["faultModel"]["rules"])
        options = {"observe_types": True, "generate_cases": True, "adaptive_budget": 1}
        cold = verify(self.root, self.out, self.trusted, "score", **options)
        warm = verify(self.root, self.out, self.trusted, "score", fault_model=self.model, **options)
        self.assertEqual(cold["behavior"], "matched")
        self.assertEqual(warm["behavior"], "different")
        self.assertNotIn(warm["selection"]["added"][0], cases)
