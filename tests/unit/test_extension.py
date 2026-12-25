import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from research import branches, discovery, review
from research.oss.__main__ import summary
from research.oss.corpus import FILES


class ExtensionTests(unittest.TestCase):
    def test_recompute_held_out_orders(self):
        report = discovery.report()
        self.assertEqual(
            json.loads(json.dumps(report)),
            json.loads((discovery.RESULTS / "discovery.json").read_bytes()),
        )
        self.assertEqual(report["total"], 104)
        self.assertEqual(discovery.holm({1: 0.03, 2: 0.01, 3: 0.04}), {2: 0.03, 1: 0.06, 3: 0.06})
        for r in report["records"]:
            self.assertTrue(set(r["errors"]).isdisjoint(r["hits"]))
            for order in r["orders"].values():
                self.assertEqual(sorted(order), list(range(16)))

    def test_injected_fault_positions_and_first_hits(self):
        data = json.loads((discovery.RESULTS / "branches.json").read_bytes())
        self.assertEqual(len(data["records"]), 160)
        for r, (width, guards, seed) in zip(data["records"], branches.fixtures(), strict=True):
            self.assertEqual((width, seed), (r["width"], r["seed"]))
            self.assertEqual([list(g) for g in guards], r["guards"])
            _, oracle, target = branches.fixture(guards)
            self.assertEqual(sum(oracle(x) != target(x) for x in range(256)), width)
            for m in branches.METHODS:
                calls = r["calls"][m]
                self.assertTrue(1 <= len(calls) <= 64)
                first = next(
                    (
                        i
                        for i, x in enumerate(calls, 1)
                        if (
                            target(x) - target(calls[0]) != 2 * (x - calls[0])
                            if m == "metamorphic"
                            else target(x) != oracle(x)
                        )
                    ),
                    None,
                )
                self.assertEqual(r["first"][m], first)
        for width, values in data["totals"].items():
            for m, counts in values.items():
                self.assertEqual(
                    counts,
                    [
                        sum(
                            0 < (r["first"][m] or 0) <= cap
                            for r in data["records"]
                            if r["width"] == int(width)
                        )
                        for cap in data["caps"]
                    ],
                )

    def test_oss_denominators(self):
        extra = json.loads((discovery.RESULTS.parent / "oss/additional.json").read_bytes())
        self.assertEqual(len({r["repo"] for r in FILES + extra}), 15)
        for name, count in (("oss-final", 48), ("oss-additional", 28)):
            result = json.loads((discovery.RESULTS / f"{name}.json").read_bytes())
            self.assertEqual(result["summary"], summary(result["records"]))
            self.assertEqual(sum(result["summary"]["wholeFiles"].values()), count)

    def test_review_refuses_incomplete_votes(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "votes"
            review.prepare(root)
            ids = {row["id"] for row in review.panel()}
            self.assertEqual(len(ids), 154)
            with self.assertRaises(ValueError):
                review.labels(root / "reviewer1.csv", ids)
        votes = {"one": "A", "two": "B"}
        self.assertEqual(review.agreement(votes, votes)["kappa"], 1)
        self.assertIsNone(review.agreement({"x": "A"}, {"x": "A"})["kappa"])
