"""Check the post hoc uniform completion calculation against exhaustive enumeration."""

import unittest
from fractions import Fraction
from functools import reduce
from itertools import combinations
from operator import or_

from research.sensitivity import extra_hits


class CompletionTests(unittest.TestCase):
    def test_overlap_and_repeated_masks(self):
        masks = [1, 3, 3, 4, 5, 0]
        for prefix in ([], [0], [1, 3], [0, 2, 4, 5]):
            covered = reduce(or_, (masks[i] for i in prefix), 0)
            rest = set(range(len(masks))) - set(prefix)
            gains = [
                (reduce(or_, (masks[i] for i in fill), 0) & ~covered).bit_count()
                for fill in combinations(rest, 4 - len(prefix))
            ]
            self.assertEqual(extra_hits(masks, prefix, 4), Fraction(sum(gains), len(gains)))

    def test_invalid_prefix_or_budget(self):
        for prefix, budget in (([0, 0], 2), ([-1], 2), ([2], 1), ([0, 1], 1), ([], 3)):
            with self.assertRaises(ValueError):
                extra_hits([1, 2], prefix, budget)
