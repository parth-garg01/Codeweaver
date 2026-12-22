import json
import tempfile
import unittest
from pathlib import Path

from codeweaver.evidence import MANIFEST, inspect_manifest
from codeweaver.pipeline import MigrationOptions
from codeweaver.sync import sync_once


class SyncTests(unittest.TestCase):
    def test_java_to_four_targets_preserving_independent_edits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root, out = Path(tmp) / "src", Path(tmp) / "dest"
            root.mkdir()
            src = root / "Example.java"
            code = (
                "class Example { static int first() {return 10;} static int second() {return 20;} }"
            )
            src.write_text(code)
            targets = ["python", "typescript", "cpp", "c"]

            def sync():
                return sync_once(root, out, "java", targets, MigrationOptions(run_validation=False))

            sync()
            py = out / "python/Example.py"
            py.write_text(py.read_text().replace("return 20", "return 42"))
            src.write_text(code.replace("10", "11"))
            result = sync()
            self.assertEqual({Path(p).parts[0] for p in result["updated"]}, set(targets))
            self.assertFalse(result["retired"])
            self.assertIn("return 42", py.read_text())
            self.assertIn("return 11", py.read_text())
            self.assertFalse(sync()["updated"])
            src.write_text(code.replace("20", "33"))
            before = py.read_bytes()
            self.assertIn("python/Example.py", sync()["conflicts"])
            self.assertEqual(py.read_bytes(), before)

    def test_sync_preserves_witness_only_for_unchanged_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root, out = Path(tmp) / "src", Path(tmp) / "dest"
            root.mkdir()
            src = root / "Example.java"
            src.write_text("class Example { static int f() {return 10;} }")

            def sync():
                return sync_once(root, out, "java", ["python"], MigrationOptions())

            sync()
            path = out / "python" / MANIFEST
            data = inspect_manifest(root, out / "python")
            self.assertTrue(data["checks"])
            data["witness"] = {
                "function": "f",
                "cases": [[]],
                "sourceValues": [10],
                "targetValues": [10],
            }
            path.write_text(json.dumps(data))
            self.assertFalse(sync()["conflicts"])
            self.assertEqual(json.loads(path.read_text()), data)
            src.write_text(src.read_text().replace("10", "11"))
            self.assertFalse(sync()["conflicts"])
            self.assertNotIn("witness", json.loads(path.read_text()))
            path.write_text("independent edit")
            self.assertIn(f"python/{MANIFEST}", sync()["conflicts"])
            self.assertEqual(path.read_text(), "independent edit")
