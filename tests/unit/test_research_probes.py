"""Tests of the independent mutation scorer and the paired analysis."""

import itertools
import math
import shutil
import tempfile
import unittest
from pathlib import Path

from research import probes


class StudyTests(unittest.TestCase):
    def test_domain_and_programs(self):
        rows = probes.pool()
        self.assertEqual(len(rows), 132)
        self.assertEqual(len({probes.bits(row) for row in rows}), 132)
        self.assertNotEqual(probes.bits([0.0, 1.0]), probes.bits([-0.0, 1.0]))
        programs = list(probes.corpus())
        self.assertEqual(len({p for p, _ in programs}), 1000)
        self.assertEqual(programs[:3], list(probes.corpus(3)))

    def test_uniform_expectation_against_enumeration(self):
        masks = [1, 2, 3, 4, 5, 0, 0, 0]
        for bit in [1, 2, 4, 8]:
            hits = [any(m & bit for m in s) for s in itertools.combinations(masks, 4)]
            self.assertAlmostEqual(probes.expected(masks, bit), sum(hits) / len(hits))

    def test_program_level_uncertainty_and_ties(self):
        self.assertEqual(probes.compare([0] * 20)["signP"], 1.0)
        result = probes.compare([2] * 5)
        self.assertEqual(result["ci95"], [2, 2])
        self.assertEqual(result["signP"], 1 / 16)

    @unittest.skipUnless(shutil.which("cc"), "needs C compiler")
    def test_sign_loss_at_first_site_can_be_masked(self):
        # x*y = -0. The first addition of +0 erases its sign.
        programs = [("masked", "* 0 1 + 2 1 + 3 1 + 4 1 + 5 1")]
        with tempfile.TemporaryDirectory() as folder:
            (results,) = probes.score(programs, [(-1.0, 0.0)], Path(folder))
            ((local, exposed, clean),) = results
            self.assertEqual(clean, "0000000000000000")
            self.assertTrue(local & 2)
            self.assertFalse(exposed & 2)

    @unittest.skipUnless(shutil.which("cc"), "needs C compiler")
    def test_independent_selection_matches_frozen_implementation(self):
        with tempfile.TemporaryDirectory() as folder:
            rows = list(probes.evaluate(list(probes.corpus(8)), Path(folder)))
        for row in rows:
            for values in row["hits"].values():
                self.assertTrue(
                    all(
                        math.isfinite(v) and 0 <= v <= m + 1e-9
                        for v, m in zip(values, row["reachable"], strict=True)
                    )
                )
