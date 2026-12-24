"""An unchanged path may supply a row only when the entire module is safe to slice."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codeweaver import certificate, probes
from codeweaver.errors import CodeWeaverError
from codeweaver.evidence import MANIFEST, digest
from codeweaver.incremental import observe
from codeweaver.pipeline import MigrationOptions, run_migration
from codeweaver.validation import ExecutionPolicy

TRUSTED = ExecutionPolicy(allow_tests=True)
BRANCH = """def score(x: int) -> int:
    if x < 0:
        return -x
    return x + 3

def other(x):
    return x * 2
"""


class IncrementalPathTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root, self.out, self.cache = (Path(tmp.name) / d for d in ("src", "out", "cache"))
        self.root.mkdir()
        self.lib = self.root / "lib.py"

    def observe(self, text):
        self.lib.write_text(text)
        rows = {}
        values, _ = observe(
            self.cache,
            self.root,
            {"lib.py": digest(self.lib)},
            "python",
            "score",
            [[-3], [0], [5]],
            TRUSTED,
            generated=False,
            details=rows,
        )
        return values, rows

    def test_only_changed_return_path_runs_and_guard_changes_invalidate(self):
        self.assertEqual(self.observe(BRANCH)[0], [3, 3, 8])
        unrelated = BRANCH.replace("x * 2", "x - 4")
        with patch.object(probes, "sample", wraps=probes.sample) as run:
            values, rows = self.observe(unrelated)
            self.assertEqual(values, [3, 3, 8])
            self.assertEqual(rows, {"scope": "python-path", "reused": [0, 1, 2], "executed": []})
            run.assert_not_called()
            changed = unrelated.replace("-x", "-x + 1")
            values, rows = self.observe(changed)
            self.assertEqual(values, [4, 3, 8])
            self.assertEqual(rows["reused"], [1, 2])
            self.assertEqual(run.call_args.args[4], [[-3]])
            values, rows = self.observe(changed.replace("<", "<="))
            self.assertEqual(values, [4, 1, 8])
            self.assertEqual(rows["executed"], [0, 1, 2])

    def test_helper_and_dynamic_bindings_fall_back_to_all_files(self):
        self.observe(BRANCH)
        indirect = BRANCH.replace("-x", "other(x)")
        for text, first in (
            (indirect, -6),
            (indirect.replace("x * 2", "x + 1"), -2),
            (BRANCH + "score = other\n", -6),
            (BRANCH + "def score(x): return 42\n", 42),
            (BRANCH + "def extra(x=3): return x\n", 3),
            ("def adjust(fn): return lambda x: x - 1\n@adjust\n" + BRANCH, -4),
        ):
            with self.subTest(text=text):
                values, rows = self.observe(text)
                self.assertEqual(values[0], first)
                self.assertEqual(rows, {"scope": "files", "reused": [], "executed": [0, 1, 2]})

    def test_warm_hit_cannot_hide_stale_hash_or_invalid_library(self):
        self.observe(BRANCH)
        files = {"lib.py": digest(self.lib)}
        self.lib.write_text(BRANCH + "def other2(y, y): return y\n")
        with self.assertRaisesRegex(CodeWeaverError, "input changed"):
            observe(
                self.cache, self.root, files, "python", "score", [[0]], TRUSTED, generated=False
            )
        with self.assertRaisesRegex(CodeWeaverError, "duplicate argument"):
            self.observe(self.lib.read_text())

    @unittest.skipUnless(shutil.which("cc"), "needs C compiler")
    def test_typed_target_edit_rebinds_certificate_then_catches_changed_branch(self):
        (self.root / "lib.c").write_text("double score(double x) {return -x;}")
        run_migration(
            self.root,
            self.out,
            MigrationOptions(target="python", run_validation=False),
            source_language="c",
        )
        manifest = self.out / MANIFEST
        target = self.out / "lib.py"

        def update(body):
            target.write_text(body)
            data = json.loads(manifest.read_bytes())
            data.pop("witness", None)
            data["outputs"]["lib.py"] = digest(target)
            manifest.write_text(json.dumps(data))
            return probes.verify(
                self.root,
                self.out,
                TRUSTED,
                "score",
                [[-1.0], [0.0], [-0.0]],
                observe_types=True,
                incremental=self.cache,
            )

        library = "def score(x):\n    if x < 0:\n        return -x\n    else:\n        return -x\n"
        self.assertEqual(update(library)["behavior"], "matched")
        original = json.loads(manifest.read_bytes())["witness"]["certificate"]
        rows = update(library + "def extra(x): return x\n")["incrementalRows"]
        self.assertEqual(rows["target"]["reused"], [0, 1, 2])
        self.assertNotEqual(original, json.loads(manifest.read_bytes())["witness"]["certificate"])
        self.assertEqual(certificate.check(self.root, self.out, allow_tests=True)["cases"], 3)
        edited = update(library.replace("return -x", "return x", 1))
        self.assertEqual(edited["behavior"], "different")
        self.assertEqual(edited["incrementalRows"]["target"]["executed"], [0])
        self.assertEqual(edited["incrementalRows"]["source"]["executed"], [])
        self.assertNotIn("certificate", json.loads(manifest.read_bytes())["witness"])
