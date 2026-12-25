import unittest

from codeweaver.cli.main import build_parser
from codeweaver.errors import CodeWeaverError
from codeweaver.frontends.python.frontend import parse_source
from codeweaver.guided import Program, Undefined, explore, shrink


class GuidedTests(unittest.TestCase):
    def test_nested_affine_boundary_and_feedback(self):
        program = Program(
            '''def score(x: int) -> int:
    """Nested threshold."""
    y: int = x * 3
    if x >= 40:
        if y + 2 == 287:
            return x + 2
    return 0
''',
            "score",
            "c",
        )
        called = []

        def observe(row):
            called.append(row)
            return (0, int(row == [95]))

        result = explore(program, [[0]], 8, observe)
        self.assertEqual(called, result["added"])
        self.assertIn([95], called)
        self.assertNotIn([0], called)
        self.assertEqual(len({tuple(r) for r in called}), 8)
        self.assertLessEqual(set(result["adaptive"]["greedyLabels"]), set(result["distinguished"]))

    def test_propagated_intermediate_precision(self):
        p = Program("def f(x: int) -> int:\n return x*x+1-x*x", "f", "typescript")
        result = explore(p, [], 4)
        self.assertTrue(any(label.endswith(":binary64") for label in result["distinguished"]))
        self.assertTrue(any((float(x * x) + 1) - float(x * x) != 1 for (x,) in result["added"]))

    def test_masked_fault_and_loop_limits(self):
        program = Program(
            """def f(x: int) -> int:
    y = x + 2
    y = 0
    for i in range(x):
        y += i
    while y > 5:
        y = y - 1
    return y
""",
            "f",
            "java",
        )
        self.assertEqual(program.trace([4])[0], 5)
        local, effects, _ = program.effects([4])
        self.assertIn("0:use-sub", local)
        self.assertNotIn("0:use-sub", effects)
        self.assertTrue(effects)
        for row in ([13], [65], [2147483647]):
            with self.assertRaises(Undefined):
                program.trace(row)

    def test_fail_closed(self):
        with self.assertRaises(CodeWeaverError):
            Program("def f(x: int) -> int:\n return print(x)", "f", "c")
        p = Program("def f(x: int) -> int:\n return x*x*x", "f", "c")
        with self.assertRaisesRegex(CodeWeaverError, "seed"):
            explore(p, [[2147483647]], 2)
        with self.assertRaisesRegex(CodeWeaverError, "arity"):
            explore(p, [[1, 2]], 2)

    def test_signed_reduction(self):
        result = shrink([-100, 44], lambda r: r[0] <= -7, 30)
        self.assertEqual(result["reduced"], [-7, 0])
        self.assertLessEqual(result["attempts"], 30)
        self.assertEqual(shrink([22], lambda r: False, 1)["reduced"], [22])

    def test_cli(self):
        args = build_parser().parse_args(
            [
                "verify",
                "foo",
                "--out",
                "bar",
                "--guided",
                "4",
                "--online",
                "--minimize",
                "10",
                "--allow-tests",
            ]
        )
        self.assertEqual((args.guided, args.online, args.minimize), (4, True, 10))

    def test_doctest_requires_literal_result(self):
        def codes(result):
            text = f'''def f(x: int) -> int:
    """
    >>> f(2)
    {result}
    """
    return x
if __name__ == "__main__":
    import doctest
    doctest.testmod()
'''
            return {d.code for d in parse_source(text, "demo.py").diagnostics}

        self.assertIn("CW0419", codes("2"))
        self.assertNotIn("CW0419", codes("f(2)"))
