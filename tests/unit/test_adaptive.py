import unittest
from itertools import combinations, product

from codeweaver.adaptive import rank, select


class CoverageTests(unittest.TestCase):
    def test_exhaustive_bounds(self):
        # Every 3-row/3-label incidence matrix, every nonzero budget.
        subsets = [set(c) for k in range(4) for c in combinations("abc", k)]
        for sets in product(subsets, repeat=3):
            for k in (1, 2, 3):
                pool = [([i], s) for i, s in enumerate(sets)]
                plan = select(pool, set(), [], k, lambda row: {str(row)} if row[0] else set())
                exact = max(len(set.union(*c)) for c in combinations(sets, k))
                labels = set(plan["distinguished"])
                report = plan["adaptive"]
                greedy = set()
                for _ in range(k):
                    greedy.update(max(sets, key=lambda s: len(s - greedy)))
                self.assertEqual(set(report["greedyLabels"]), greedy)
                self.assertTrue(greedy <= labels)
                self.assertEqual(len(labels), report["coveredCount"])
                self.assertLessEqual(exact, report["optimumUpperBound"])
                self.assertLessEqual(len(labels), exact)
                self.assertGreaterEqual(len(labels) * k**k, exact * (k**k - (k - 1) ** k))
                self.assertEqual(len({x for (x,) in plan["added"]}), k)

    def test_spare_calls_and_feedback_respect_seeds(self):
        pool = [([0.0], {"s"}), ([-0.0], {"s"}), ([1.0], {"a"}), ([2.0], {"a"})]
        plan = select(pool, {"s"}, [[0.0]], 2, lambda row: {"new"} if row[0] == 2 else set())
        self.assertEqual(repr(plan["added"]), "[[2.0], [-0.0]]")
        self.assertEqual(plan["adaptive"]["steps"][0]["newRules"], ["new"])
        self.assertEqual(plan["adaptive"]["coveredCount"], 1)

    def test_no_model_and_empty_domains(self):
        self.assertEqual(rank([["x"], ["y"], ["😀"]], [set()] * 3, 2), [0, 2])
        self.assertEqual(rank([], [], 4), [])
        self.assertEqual(rank([[1]], [{"x"}], 0), [])
        with self.assertRaises(ValueError):
            rank([[2]], [], 3)
