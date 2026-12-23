import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codeweaver import probes
from codeweaver.cli.main import build_parser
from codeweaver.errors import CodeWeaverError
from codeweaver.evidence import MANIFEST, digest
from codeweaver.pipeline import MigrationOptions, run_migration
from codeweaver.validation import ExecutionPolicy


class IncrementalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root, self.out, self.cache = (Path(tmp.name) / d for d in ("src", "out", "cache"))
        self.root.mkdir()
        (self.root / "lib.c").write_text("int score(int x) {return x+1;}")
        run_migration(
            self.root,
            self.out,
            MigrationOptions(target="python", run_validation=False),
            source_language="c",
        )
        self.trusted = ExecutionPolicy(allow_tests=True)

    def verify(self, cases):
        return probes.verify(
            self.root, self.out, self.trusted, "score", cases, incremental=self.cache
        )

    def test_opt_in_and_path_rules(self):
        args = build_parser().parse_args(
            ["verify", str(self.root), "--out", str(self.out), "--incremental", str(self.cache)]
        )
        self.assertEqual(args.incremental, self.cache)
        with self.assertRaisesRegex(CodeWeaverError, "allow-tests"):
            probes.verify(
                self.root, self.out, ExecutionPolicy(), "score", [[1]], incremental=self.cache
            )
        with self.assertRaisesRegex(CodeWeaverError, "outside"):
            probes.verify(
                self.root, self.out, self.trusted, "score", [[1]], incremental=self.out / "cache"
            )
        self.assertFalse(self.cache.exists())

    @unittest.skipUnless(shutil.which("cc"), "needs C compiler")
    def test_case_level_reuse_and_changed_target(self):
        cold = self.verify([[0], [3]])
        self.assertEqual(cold["incremental"]["source"], {"hits": 0, "executed": 2})
        with patch.object(probes, "sample", wraps=probes.sample) as runner:
            self.assertEqual(self.verify([[3], [0]])["behavior"], "matched")
            runner.assert_not_called()
            partial = self.verify([[0], [-5], [3]])
            self.assertEqual(partial["incremental"]["target"], {"hits": 2, "executed": 1})
            self.assertEqual([c.args[4] for c in runner.call_args_list], [[[-5]], [[-5]]])
            runner.reset_mock()
            self.assertNotIn("incremental", probes.verify(self.root, self.out, self.trusted))
            self.assertEqual(runner.call_count, 2)
        py = self.out / "lib.py"
        py.write_text("def score(x): return x-1\n")
        with self.assertRaisesRegex(CodeWeaverError, "changed"):
            self.verify([[0]])
        manifest = self.out / MANIFEST
        data = json.loads(manifest.read_text())
        data.pop("witness")
        data["outputs"]["lib.py"] = digest(py)
        manifest.write_text(json.dumps(data))
        changed = self.verify([[0]])
        self.assertEqual(
            changed["incremental"],
            {"source": {"hits": 1, "executed": 0}, "target": {"hits": 0, "executed": 1}},
        )
        self.assertEqual(changed["behavior"], "different")

    @unittest.skipUnless(shutil.which("cc"), "needs C compiler")
    def test_damage_and_runtime_changes(self):
        self.verify([[2]])
        for entry in self.cache.glob("*.json"):
            data = json.loads(entry.read_text())
            data["value"] += 10
            entry.write_text(json.dumps(data))
        retry = self.verify([[2]])
        self.assertEqual(retry["behavior"], "matched")
        self.assertTrue(all(v["hits"] == 0 for v in retry["incremental"].values()))
        with patch("codeweaver.incremental._runtime", return_value=["new toolchain"]):
            changed = self.verify([[2]])
            self.assertTrue(all(v["hits"] == 0 for v in changed["incremental"].values()))

    def test_non_integer_observations_never_enter_cache(self):
        from codeweaver.incremental import observe

        fixtures = {
            "python": ("lib.py", "def score(x): return '1'\n", ()),
            "typescript": (
                "lib.ts",
                "export function score(x:number):boolean {return true;}",
                ("tsc", "node"),
            ),
            "java": (
                "Lib.java",
                'class Lib {static String score(int x){return "1";}}',
                ("javac", "java"),
            ),
            "c": ("lib.c", "double score(int x) {return 1.9;}", ("cc",)),
            "cpp": ("lib.cpp", "double score(int x) {return 1.9;}", ("c++",)),
        }
        for language, (name, code, tools) in fixtures.items():
            with self.subTest(language=language):
                if not all(shutil.which(tool) for tool in tools):
                    self.skipTest(f"missing {language} toolchain")
                path = self.root / name
                path.write_text(code)
                with self.assertRaisesRegex(CodeWeaverError, "expected integer return"):
                    observe(
                        self.cache,
                        self.root,
                        {name: digest(path)},
                        language,
                        "score",
                        [[0]],
                        self.trusted,
                        generated=False,
                    )
                self.assertFalse(self.cache.exists())
