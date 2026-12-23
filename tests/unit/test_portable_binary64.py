"""Parsing contracts for the four portable binary64 readers."""

import unittest

from codeweaver.adapters import register_all
from codeweaver.frontends.portable import PortableFrontend
from codeweaver.ir.base import walk
from codeweaver.language_registry import LanguageRegistry

DIRECTIVE = "// codeweaver: binary64\n"
C_BODY = """/* shared */ double twice(double x) { return x * 2.0; }
double score(double x, double y) {
    double v = twice(x);
    v -= 1.25;
    return -v + y;
}"""
TS_BODY = """export function twice(x: number): number { return x * 2.0; }
export function score(x: number, y: number): number {
    let v: number = twice(x);
    v -= 1.25;
    return -v + y;
}"""


class Binary64ParserTests(unittest.TestCase):
    def setUp(self):
        self.frontends = register_all(LanguageRegistry()).frontends

    def test_homogeneous_signatures_calls_and_compound_updates(self):
        for lang, code in (
            ("c", C_BODY),
            ("cpp", C_BODY),
            (
                "java",
                "class Calc { static "
                + C_BODY.replace("\ndouble score", "\npublic static double score")
                + " }",
            ),
            ("typescript", DIRECTIVE + TS_BODY),
        ):
            with self.subTest(language=lang):
                result = self.frontends[lang].parse_module(code, "calc")
                self.assertTrue(result.ok, [d.format() for d in result.diagnostics])
                module = result.module
                self.assertEqual(module.meta["numericDomain"], "binary64")
                self.assertNotIn("integerSemantics", module.meta)
                self.assertFalse(any(n.meta.get("wrap32") for n in walk(module)))
                self.assertEqual(module.functions[1].return_type.name, "float")
                self.assertTrue(
                    all(p.param_type.name == "float" for f in module.functions for p in f.params)
                )
                self.assertIn("v: float = twice(x)", module.meta["portablePython"])
                self.assertIn("v -= 1.25", module.meta["portablePython"])

    def test_mixed_and_unsupported_forms_rejected(self):
        for lang, code in (
            ("c", "double f(int x) {return x;}"),
            ("c", "double f(double x) {int y = 2; return x;}"),
            ("cpp", "double f() {return 1.0;} int g() {return 1;}"),
            ("cpp", "int f() {return 1;} double g() {return 1.0;}"),
            ("java", "class A {static double f(double x) {return x + 1;}}"),
            ("typescript", TS_BODY),
            ("typescript", "// ignored\n" + DIRECTIVE + TS_BODY),
            ("typescript", DIRECTIVE + TS_BODY.replace("2.0", "2")),
            ("c", "int f() {return 1.0;}"),
            ("c", "double f(double x) {return x / 1.25;}"),
        ):
            with self.subTest(language=lang, source=code):
                result = self.frontends[lang].parse_module(code, "calc")
                self.assertIsNone(result.module)
                self.assertTrue(result.diagnostics.has_errors)

    def test_decimal_grammar_and_range(self):
        for literal in (
            "0",
            ".5",
            "1.",
            "01.0",
            "1.0f",
            "1e5",
            "1.0e5",
            "9" * 309 + ".0",
            "0." + "0" * 330 + "1",
        ):
            with self.subTest(literal=literal):
                self.assertFalse(
                    self.frontends["c"]
                    .parse_module("double f(void) {return " + literal + ";}", "m.c")
                    .ok
                )
        self.assertTrue(self.frontends["c"].parse_module("double f(void) {return -0.0;}", "m.c").ok)

    def test_domain_resets_and_dialects_stay_integer_only(self):
        java = self.frontends["java"]
        self.assertTrue(java.parse_module("class A {static double f(){return 1.0;}}", "A.java").ok)
        result = java.parse_module("class A {static int f(int x){return x+1;}}", "A.java")
        self.assertEqual(result.module.meta["integerSemantics"], "wrap32")
        self.assertNotIn("numericDomain", result.module.meta)
        for grammar, code in [("c", C_BODY), ("typescript", DIRECTIVE + TS_BODY)]:
            frontend = PortableFrontend("custom", "custom", (".demo",), grammar=grammar)
            self.assertFalse(frontend.parse_module(code, "sample.demo").ok)
