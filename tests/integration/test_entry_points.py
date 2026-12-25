import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from codeweaver.pipeline import MigrationOptions, run_migration


class EntryTests(unittest.TestCase):
    @unittest.skipUnless(
        all(shutil.which(t) for t in ("c++", "tsc", "node")), "needs C++, TypeScript and Node"
    )
    def test_literal_examples_with_module_name_collision(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src"
            src.mkdir()
            (src / "example.py").write_text('''def example(x: int) -> int:
    """
    >>> example(-12)
    -11
    """
    return x+1

if __name__ == "__main__":
    import doctest
    doctest.testmod()
''')
            for name in ("typescript", "cpp"):
                out = Path(tmp) / name
                result = run_migration(
                    src,
                    out,
                    MigrationOptions(target=name, run_validation=False),
                    source_language="python",
                )
                self.assertFalse(result.report.errors)
                if name == "cpp":
                    subprocess.run(
                        [
                            "c++",
                            "-std=c++20",
                            "-Isrc",
                            "src/example.cpp",
                            "src/example.main.cpp",
                            "-o",
                            "example",
                        ],
                        cwd=out,
                        check=True,
                    )
                    subprocess.run(["./example"], cwd=out, check=True)
                else:
                    self.assertIn("example(-12) === -11", (out / "example.ts").read_text())
                    subprocess.run(
                        [
                            "tsc",
                            "--strict",
                            "--module",
                            "es2022",
                            "--target",
                            "es2022",
                            "example.ts",
                        ],
                        cwd=out,
                        check=True,
                    )
                    (out / "example.js").rename(out / "example.mjs")
                    subprocess.run(["node", "example.mjs"], cwd=out, check=True)
