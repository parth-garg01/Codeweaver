import tempfile
import unittest
from pathlib import Path

from codeweaver.adapters import register_all
from codeweaver.language_registry import LanguageRegistry
from codeweaver.validation import ExecutionPolicy, validate_project


class PortableTests(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = register_all(LanguageRegistry())

    def test_rejects_ambiguous_or_unsupported_code(self) -> None:
        for lang, source in [
            ("c", "int f(int x) { return x / 2; }"),
            ("c", "int f(int x) { return x % 3; }"),
            ("cpp", "int f(int x) { return g(x); }"),
            ("cpp", "int f(int x) { if (x > 0) { return x; } }"),
            ("java", "class A { static int f(int x) { return 2147483648; } }"),
            ("java", "class A { int f(int x) { return x; } }"),
            ("typescript", "function f(x: number): number { return\nx; }"),
            ("typescript", "function f(x: number): number { return x; } alert(1);"),
        ]:
            with self.subTest(source=source):
                result = self.registry.frontends[lang].parse_module(source, "sample")
                self.assertIsNone(result.module)
                self.assertTrue(result.diagnostics.has_errors)

    def test_comments_and_grouping(self) -> None:
        source = "/* fn */ int twice(int x) { // comment\n return (x + 1) * 2; }"
        module = self.registry.frontends["cpp"].parse_module(source, "test.cpp").module
        self.assertEqual(module.source_language, "cpp")
        generated = self.registry.backends["python"].generate_module(module)
        self.assertIn("return (x + 1) * 2", generated.contents)

    def test_python_validation_does_not_execute_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.py"
            path.write_text("raise RuntimeError()")
            self.assertTrue(validate_project(tmp, target="python").passed)
            path.write_text("def (")
            self.assertTrue(validate_project(tmp, target="python").failed)
            result = validate_project(tmp, target="python", policy=ExecutionPolicy.read_only())
            self.assertFalse(result.ran_any_check)
