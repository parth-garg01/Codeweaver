import tempfile
import unittest
from pathlib import Path

from codeweaver.pipeline import run_batch
from tests.integration.test_language_matrix import execute, fixture


class SemanticTests(unittest.TestCase):
    def test_java_overflow_including_intermediate_values(self) -> None:
        code = """class Mathbox {
            static int score(int x, int y) {
                int z = 2147483647 + x;
                z *= (2147483647 - y);
                if (z < 0) { return -z; }
                return z + 2147483647;
            }
        }"""
        with tempfile.TemporaryDirectory() as tmp:
            root, ref, out = (Path(tmp) / name for name in ("input", "ref", "output"))
            for folder in (root, ref):
                fixture(folder, "java", {"java": code})
            expected = execute(ref, "java", False)
            targets = ["python", "typescript", "cpp", "c"]
            results = run_batch(root, out, targets, source_language="java")
            for target, result in results.items():
                with self.subTest(target=target):
                    if result.plan.missing_toolchains:
                        self.skipTest(str(result.plan.missing_toolchains))
                    self.assertEqual(result.report.status.value, "passed")
                    self.assertEqual(execute(out / target, target, True), expected)

    def test_typescript_gather_round_and_else_exception(self) -> None:
        import shutil
        import subprocess

        if not all(shutil.which(tool) for tool in ("tsc", "node")):
            self.skipTest("requires Node and TypeScript")
        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp) / "source", Path(tmp) / "out"
            src.mkdir()
            (src / "lib.py").write_text("""import asyncio

async def rounded(x: float) -> int:
    return round(x)

async def group() -> list[int]:
    return await asyncio.gather(rounded(2.5), rounded(-1.5), rounded(-0.5), rounded(3.5))

def branch() -> None:
    try:
        pass
    except ValueError:
        return
    else:
        raise ValueError("outside")
    finally:
        print(7)
""")
            result = run_batch(src, out, ["typescript"])["typescript"]
            self.assertFalse(result.report.validation.has_failures, result.report.to_dict())
            cwd = out / "typescript"
            subprocess.run(["tsc", "--noEmit", "false"], cwd=cwd, check=True, timeout=30)
            run = subprocess.run(
                [
                    "node",
                    "--input-type=module",
                    "-e",
                    """import {group,branch} from './lib.js';
                console.log(JSON.stringify(await group()));
                try {branch()} catch(e) {console.log(e.message)}""",
                ],
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=10,
                check=True,
            )
            self.assertEqual(run.stdout, "[2,-2,0,4]\n7\noutside\n")

    def test_cpp_stable_alias_mutates_owner_through_call(self) -> None:
        code = """def add(xs: list[int], x: int) -> None:
    xs.append(x)

def update(xs: list[int], y: int) -> None:
    alias = xs
    add(alias, y)

def score(x: int, y: int) -> int:
    values = [x]
    update(values, y)
    return sum(values)
"""
        with tempfile.TemporaryDirectory() as tmp:
            root, out = Path(tmp) / "src", Path(tmp) / "out"
            fixture(root, "python", {"python": code})
            result = run_batch(root, out, ["cpp"])["cpp"]
            if result.plan.missing_toolchains:
                self.skipTest("C++ compiler unavailable")
            self.assertEqual(result.report.status.value, "passed", result.report.to_dict())
            self.assertEqual(execute(out / "cpp", "cpp", True), execute(root, "python", False))
