import unittest

from codeweaver.guided import Program, guards_first


class GuardTests(unittest.TestCase):
    def test_distinct_arms_and_excluded_seeds(self):
        p = Program(
            """def f(x: int) -> int:
    if 2*x>=200 and 2*x<202:
        return 4
    if -9>=x and -11<x:
        return 7
    return 8 if x==340 else 0
""",
            "f",
            "c",
        )
        calls = []

        def observe(row):
            calls.append(row)
            return 1, 1

        result = guards_first(p, [[100]], 2, observe)
        self.assertEqual(result["added"], calls)
        self.assertEqual({p.trace(row)[0] for row in calls}, {7, 8})
        self.assertEqual(len(result["distinguished"]), 3)

    def test_partial_match_gets_no_credit(self):
        p = Program("def f(x: int) -> int:\n if x>9 and x<12: return 1\n return 0", "f", "c")
        self.assertEqual(guards_first(p, [], 1, candidates=[[13], [0], [10]])["added"], [[10]])
