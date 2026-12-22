import json
import tempfile
import unittest
from pathlib import Path

from codeweaver.errors import FrontendError
from codeweaver.frontends.spec import adapter_scope, derive_frontend
from codeweaver.language_registry import registry
from codeweaver.pipeline import MigrationOptions, run_migration

SPEC = Path(__file__).resolve().parents[2] / "examples/integer-dialect.json"


class AdapterTests(unittest.TestCase):
    def test_new_dialect(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, adapter_scope(SPEC):
            root = Path(tmp) / "in"
            root.mkdir()
            (root / "calc.idemo").write_text("fn twice(x: i32): i32 { give x times 2; }")
            result = run_migration(
                root,
                Path(tmp) / "out",
                MigrationOptions(target="python"),
                source_language="integer_demo",
            )
            self.assertEqual(result.report.status.value, "passed")
            self.assertIn("4294967295", (Path(tmp) / "out/calc.py").read_text())
            self.assertFalse(
                registry.frontends["integer_demo"]
                .parse_module("fn f(x: i32): i32 { return x; }", "m.idemo")
                .ok
            )
        self.assertNotIn("integer_demo", registry.frontends)

    def test_conflicting_spellings_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            spec = json.loads(SPEC.read_text())
            spec["grammar"]["tokens"]["return"] = "fn"
            path = Path(tmp) / "bad.json"
            path.write_text(json.dumps(spec))
            with self.assertRaises(FrontendError):
                derive_frontend(path)
