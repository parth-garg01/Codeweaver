import hashlib
import json
import struct
import unittest

from research import around, guard_trials
from research.discovery import RESULTS
from research.oss.__main__ import summary


def saved(name):
    return json.loads((RESULTS / f"{name}.json").read_bytes())


class ApplicabilityTests(unittest.TestCase):
    def test_disjoint_heldout(self):
        data = around.analyze()
        self.assertEqual(json.loads(json.dumps(data)), saved("around"))
        self.assertEqual(len(data["records"]), 123)
        for row in data["records"]:
            for order in row["orders"].values():
                self.assertEqual(sorted(order), list(range(16)))

    def test_signed_fixtures(self):
        data = saved("guard-trials")
        for r, (source, intervals, b, seed) in zip(
            data["records"], guard_trials.fresh(), strict=True
        ):
            self.assertEqual((r["intervals"], r["broken"], r["seed"]), (intervals, b, seed))
            ordered = sorted(intervals)
            self.assertTrue(
                all(hi <= lo for (_, hi), (lo, _) in zip(ordered[:-1], ordered[1:], strict=True))
            )
            lo, hi = intervals[b]
            for method in guard_trials.METHODS:
                calls = r["calls"][method]
                self.assertEqual(len(set(calls)), 4)
                self.assertTrue(all(-1024 <= x < 1024 for x in calls))
                self.assertEqual(
                    r["first"][method],
                    next((i for i, x in enumerate(calls, 1) if lo <= x < hi), None),
                )
            self.assertEqual(guard_trials.select("guards", source, seed), r["calls"]["guards"])
        for k, v in guard_trials.summarize(data["records"]).items():
            self.assertEqual(data[k], v)

    def test_upstream_results(self):
        data = saved("conversions")
        expectations = [
            struct.pack(">d", y).hex() for pairs in data["upstream"].values() for _, y in pairs
        ]
        self.assertEqual(len(expectations), 171)
        self.assertEqual(data["sourceBits"][: len(expectations)], expectations)
        digest = hashlib.sha256("".join(data["sourceBits"]).encode()).hexdigest()
        self.assertEqual(len(data["targets"]), 4)
        for record in data["targets"].values():
            self.assertEqual(
                (record["count"], record["differences"], record["digest"]), (423, [], digest)
            )
        for old, new in (
            ("oss-final", "oss-drivers"),
            ("oss-additional", "oss-drivers-additional"),
        ):

            def keys(panel):
                return [
                    (r["file"], r.get("function"), r["target"]) for r in saved(panel)["records"]
                ]

            self.assertEqual(keys(old), keys(new))
            self.assertEqual(summary(saved(new)["records"]), saved(new)["summary"])
        for row in saved("driver-execution"):
            self.assertEqual(len(row["targets"]), 4)
            for target in row["targets"].values():
                self.assertEqual(target, {"status": "matched", "stdout": row["stdout"]})
