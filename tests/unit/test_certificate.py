import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from codeweaver.certificate import check, seal


class CertificateTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.source = Path(directory.name) / "src"
        self.output = Path(directory.name) / "out"
        self.source.mkdir()
        self.output.mkdir()
        self.manifest = self.output / "codeweaver.verify.json"

    def write_claim(self, lang, filename, program):
        (self.source / filename).write_text(program)
        target = "def score(x: int) -> int:\n    return x\n"
        (self.output / "target.py").write_text(target)
        witness = {"function": "score", "cases": [[1]], "sourceValues": [1], "targetValues": [1]}
        data = {
            "version": 1,
            "source": lang,
            "target": "python",
            "inputs": {filename: hashlib.sha256(program.encode()).hexdigest()},
            "outputs": {"target.py": hashlib.sha256(target.encode()).hexdigest()},
            "witness": witness,
        }
        witness["certificate"] = seal(data, witness)
        self.manifest.write_text(json.dumps(data))
        return data

    def test_printable_and_coercible_values_are_not_integer_returns(self):
        libraries = [
            ("python", "lib.py", "def score(x: int) -> str:\n    return '1'\n", ()),
            (
                "typescript",
                "lib.ts",
                "export function score(x:number):boolean {return true;}",
                ("node", "tsc"),
            ),
            ("c", "lib.c", "double score(int x){return 1.9;}", ("cc",)),
            ("cpp", "lib.cpp", "double score(int x){return 1.9;}", ("c++",)),
            (
                "java",
                "Lib.java",
                'class Lib {static String score(int x){return "1";}}',
                ("javac", "java"),
            ),
        ]
        for lang, filename, source, tools in libraries:
            with self.subTest(lang=lang):
                if not all(shutil.which(tool) for tool in tools):
                    self.skipTest(f"needs {tools}")
                self.write_claim(lang, filename, source)
                self.assertEqual(check(self.source, self.output)["behavior"], "unverified")
                with self.assertRaisesRegex(ValueError, "expected integer return"):
                    check(self.source, self.output, allow_tests=True)

    @unittest.skipUnless(shutil.which("java") and shutil.which("javac"), "requires JDK")
    def test_replay_accepts_java_library_named_integer(self):
        self.write_claim(
            "java", "Integer.java", "class Integer {static int score(int x){return x;}}"
        )
        self.assertEqual(check(self.source, self.output, allow_tests=True)["behavior"], "matched")

    def test_integrity_rejects_boolean_version(self):
        data = self.write_claim("c", "lib.c", "int score(int x){return x;}")
        data["version"] = True
        self.manifest.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "invalid or missing"):
            check(self.source, self.output)

    def test_cannot_certify_different_or_boolean_observations(self):
        data = self.write_claim("c", "lib.c", "int score(int x){return x;}")
        for invalid in ([True], [1.0], [2], []):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                seal(data, {**data["witness"], "targetValues": invalid})
