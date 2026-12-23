import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from codeweaver.backends.typescript.module import generate_module
from codeweaver.frontends.python import parse_source
from codeweaver.pipeline import run_batch

PROGRAM = """def add(xs: list[int], y: int) -> None:
    alias = xs
    alias.append(y)

def score(xs: list[int], y: int) -> bool:
    local: list[int] = [1]
    local.append(y)
    add(xs, local[1])
    return xs.append(y + 1) is None
"""


class AppendTests(unittest.TestCase):
    def test_only_stable_lists_are_lowered(self):
        source = """def typed(xs: list[int]) -> None:
    xs.append(3)

def user_defined(xs: Box) -> None:
    xs.append(3)

def reassigned(xs: list[int], box: Box) -> None:
    xs = box
    xs.append(3)
"""
        output = generate_module(parse_source(source, "lib.py").module).contents
        self.assertEqual(output.count("xs.push(3)"), 1)
        self.assertEqual(output.count("xs.append(3)"), 2)

    @unittest.skipUnless(shutil.which("tsc") and shutil.which("node"), "needs TypeScript")
    def test_alias_mutation_and_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp) / "src", Path(tmp) / "out"
            src.mkdir()
            (src / "lib.py").write_text(PROGRAM)
            report = run_batch(src, out, ["typescript"])["typescript"].report
            self.assertFalse(report.validation.has_failures, report.to_dict())
            python = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    "import lib,json; xs=[5]; print(json.dumps([lib.score(xs,-3),xs]))",
                ],
                cwd=src,
                capture_output=True,
                text=True,
                check=True,
                timeout=10,
            )
            ts = out / "typescript"
            subprocess.run(["tsc", "--noEmit", "false"], cwd=ts, timeout=30, check=True)
            node = subprocess.run(
                [
                    "node",
                    "--input-type=module",
                    "-e",
                    "import {score} from './lib.js'; const xs=[5]; console.log(JSON.stringify([score(xs,-3),xs]));",
                ],
                cwd=ts,
                capture_output=True,
                text=True,
                check=True,
                timeout=10,
            )
            self.assertEqual(json.loads(python.stdout), [True, [5, -3, -2]])
            self.assertEqual(json.loads(node.stdout), json.loads(python.stdout))
