import unittest
from functools import reduce
from itertools import combinations, product
from operator import or_
from random import Random

from research import probes, specialists


class SpecialistTests(unittest.TestCase):
    def test_exact_checker_matches_all_small_masks(self):
        for masks in product(range(8), repeat=4):
            for k in (1, 2, 3, 4):
                expected = max(reduce(or_, row).bit_count() for row in combinations(masks, k))
                self.assertEqual(specialists.optimum(masks, k), expected)

    def test_fscs_signed_zero_and_small_pool(self):
        small = [[-0.0, 0.0], [0.0, 0.0], [1.0, 1.0], [-1.0, 1.0]]
        matrix = specialists.distances(small)
        self.assertEqual(matrix[0][1], 1)
        self.assertEqual(matrix[0][2], 5)
        suite = specialists.fscs(matrix, Random(0))
        self.assertEqual(sorted(suite), list(range(4)))
        first, second = suite[:2]
        self.assertEqual(matrix[first][second], max(matrix[first]))

    def test_no_hidden_operator_bits_in_modeled_labels(self):
        self.assertEqual(sum(specialists.BITS.values()), probes.MODELED)
        self.assertFalse(probes.MODELED & probes.MASKS[-1])
        labels = specialists.modeled("x * y", probes.pool())
        self.assertEqual(set.union(*labels), {"0:" + name for name in specialists.LABELS})

    def test_counts_separate_families_and_ignore_repeated_hits(self):
        self.assertEqual(specialists.evaluate([0, 1, 2, 3], [1, 1, 16, 3]), (2, 1))
        for bad in ([0, 0, 1, 2], [0, 1], [0, 1, 2, -1], [0, True, 2, 3]):
            with self.assertRaises(ValueError):
                specialists.evaluate(bad, [0] * 4)
