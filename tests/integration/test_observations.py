import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from codeweaver import certificate
from codeweaver.evidence import MANIFEST, digest
from codeweaver.pipeline import MigrationOptions, run_batch
from codeweaver.probes import verify
from codeweaver.validation import ExecutionPolicy

TRUSTED = ExecutionPolicy(allow_tests=True)

PROGRAM = """def scale(x: float, flip: bool) -> float:
    if flip:
        return -x
    return x

def update(xs: list[int], ys: list[int]) -> bool:
    xs.append(7)
    return len(ys) == 2

def size(x: str) -> int:
    return len(x)

def echo(x: str) -> str:
    return x

def touch(xs: list[int]) -> None:
    xs.append(3)
"""


class ObservationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root, self.out = Path(tmp.name) / "src", Path(tmp.name) / "out"
        self.root.mkdir()
        (self.root / "lib.py").write_text(PROGRAM)

    def translate(self, targets):
        run_batch(self.root, self.out, targets, MigrationOptions(run_validation=False))

    def test_reject_wrong_types_and_aliases_without_execution(self):
        self.translate(["c"])
        for name, rows in (
            ("scale", [[1, True]]),
            ("scale", [[1.0, 1]]),
            ("update", [[[1], {"ref": 1}]]),
            ("echo", [["\0"]]),
        ):
            with self.assertRaises(ValueError):
                verify(self.root, self.out / "c", ExecutionPolicy(), name, rows, observe_types=True)

    def test_all_python_destinations(self):
        targets = {
            "c": ["cc"],
            "cpp": ["c++"],
            "java": ["java", "javac"],
            "typescript": ["node", "tsc"],
        }
        self.translate(list(targets))
        for target, tools in targets.items():
            with self.subTest(target=target):
                if any(not shutil.which(t) for t in tools):
                    self.skipTest("missing compiler")
                out = self.out / target
                for name, cases in [
                    ("scale", [[0.0, True], [-0.0, True], [0.1, False], [5e-324, True]]),
                    ("echo", [[""], ['é\n"λ']]),
                    ("size", [["é" * 63], ["🌎" * 63], ["e\u0301"]]),
                    ("touch", [[[]], [[1, -2]]]),
                    ("update", [[[1], [1]], [[1], {"ref": 0}]]),
                ]:
                    with self.subTest(function=name):
                        result = verify(self.root, out, TRUSTED, name, cases, observe_types=True)
                        self.assertEqual(result["behavior"], "matched", result)
                        if name == "scale":
                            self.assertEqual(
                                json.loads((out / MANIFEST).read_text())["witness"]["sourceValues"][
                                    0
                                ],
                                ["F8000000000000000"],
                            )
                self.assertEqual(
                    certificate.check(self.root, out, allow_tests=True)["behavior"], "matched"
                )

    @unittest.skipUnless(shutil.which("node") and shutil.which("tsc"), "needs TypeScript")
    def test_standalone_and_hidden_mutation(self):
        self.translate(["typescript"])
        out = self.out / "typescript"
        result = verify(self.root, out, TRUSTED, "touch", [[[42]]], observe_types=True)
        self.assertEqual(result["behavior"], "matched")
        cmd = [
            sys.executable,
            "-I",
            certificate.__file__,
            str(self.root),
            str(out),
            "--allow-tests",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=40)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lib = out / "lib.ts"
        lib.write_text(lib.read_text().replace("xs.push(3)", "[...xs].push(3)"))
        data = json.loads((out / MANIFEST).read_bytes())
        data.pop("witness")
        data["outputs"]["lib.ts"] = digest(lib)
        (out / MANIFEST).write_text(json.dumps(data))
        result = verify(self.root, out, TRUSTED, "touch", [[[42]]], observe_types=True)
        self.assertEqual(
            result["mismatches"],
            [{"case": 0, "field": "argument 0", "source": "L42,3", "target": "L42"}],
        )
        self.assertNotIn("certificate", json.loads((out / MANIFEST).read_text())["witness"])

    @unittest.skipUnless(shutil.which("node") and shutil.which("tsc"), "needs TypeScript")
    def test_python_literal_replacement(self):
        (self.root / "lib.py").write_text(
            "def rewrite(s: str, old: str, new: str) -> str:\n    return s.replace(old, new).replace('-', '_')\n"
        )
        self.translate(["typescript"])
        cases = [["a.a.b--", ".", "$&"], ["🌎a", "", "b"], ["", "", "-"]]
        result = verify(
            self.root, self.out / "typescript", TRUSTED, "rewrite", cases, observe_types=True
        )
        self.assertEqual(result["behavior"], "matched", result)
