import math
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from codeweaver.errors import CodeWeaverError
from codeweaver.evidence import inspect_manifest
from codeweaver.frontends.ts_numeric import normalize
from codeweaver.pipeline import MigrationOptions, run_migration

TEXT = """import { scale } from "../const.ts";
export function duration(x: number): number {
   const seconds = x / scale;
   return Math.trunc(seconds);
}"""


class NumericEntries(unittest.TestCase):
    def test_signed_zero_and_dependency_integrity(self):
        with TemporaryDirectory() as root:
            src = Path(root) / "in"
            out = Path(root) / "out"
            (src / "units").mkdir(parents=True)
            (src / "units/index.ts").write_text(TEXT)
            const = src / "const.ts"
            const.write_text("export const scale=1000;")
            result = run_migration(
                src,
                out,
                MigrationOptions(target="python", ts_entries=("units/index.ts",)),
                source_language="typescript",
            )
            self.assertEqual(result.report.counts.translated, 1)
            ns = {}
            exec((out / "units/index.py").read_text(), ns)
            f = ns["duration"]
            self.assertEqual(f(-1999), -1)
            self.assertEqual(math.copysign(1, f(-1)), -1)
            self.assertEqual(f(1e100), 1e100 / 1000)
            self.assertEqual(len(inspect_manifest(src, out)["inputs"]), 2)
            const.write_text("export const scale=1;")
            with self.assertRaises(CodeWeaverError):
                inspect_manifest(src, out)

    def test_reject_dynamic_dependencies_and_escapes(self):
        for source, decl in (
            (TEXT, "export const scale=run();"),
            (TEXT, "export const scale=0;"),
            (TEXT.replace("../", "../../"), "export const scale=2;"),
            (TEXT.replace("return Math", "return\nMath"), "export const scale=1;"),
        ):
            with self.assertRaises(ValueError):
                normalize(source, "units/index.ts", lambda _, value=decl: value)
