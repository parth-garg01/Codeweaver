import unittest

from codeweaver.frontends.python import parse_source
from codeweaver.semantic_risks import differences


class RiskTests(unittest.TestCase):
    def test_concrete_sites_and_target_rules(self):
        module = parse_source(
            """async def f(x: float, xs: list[int]):
    alias = xs
    alias.append(1)
    try:
        await work()
        return round(x) + 1
    except Exception:
        raise
""",
            "m.py",
        ).module
        sites = {row["rule"]: row["lines"] for row in differences([module], "cpp")}
        self.assertEqual(sites["possible-reference-copy"], [2])
        self.assertEqual(sites["mutation-visibility"], [3])
        self.assertEqual(sites["scheduling-and-cancellation"], [5])
        self.assertEqual(sites["rounding-ties"], [6])
        self.assertIn("floating-point-precision", sites)
        self.assertIn("exception-identity", sites)
        self.assertIn("no-exception-handlers", {row["rule"] for row in differences([module], "c")})
