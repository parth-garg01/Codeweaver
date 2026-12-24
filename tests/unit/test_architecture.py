import random
import unittest
from pathlib import Path
from unittest.mock import patch

from research import architecture as arch


class ArchitectureTests(unittest.TestCase):
    def test_oracles_against_trusted_source_fixtures(self):
        for name, programs in arch.PROGRAMS.items():
            env = {}
            exec(programs["python"], env)
            rows = arch.cases(name)
            self.assertEqual(len(set(rows)), arch.SIZE)
            for x, y in rows:
                self.assertEqual(arch.reference(name, x, y), env["score"](x, y))

    def test_misidentified_or_incomplete_execution_is_rejected(self):
        self.assertEqual(arch.parse("x86_64 1 256 0 2", "loop", "x86_64", 0), 2)
        for raw in ("arm64 0 256 0 2", "x86_64 0 256 0 2", "x86_64 1 255 0 2", "x86_64 1 256 1 2"):
            with self.assertRaises(ValueError):
                arch.parse(raw, "loop", "x86_64", 0)

    def test_paired_schedule_and_recomputed_medians(self):
        plans = [
            {"name": name, "source": src, "target": dst}
            for name, programs in arch.PROGRAMS.items()
            for src in programs
            for dst in ("c", "cpp")
            if src != dst
        ]
        rng = random.Random(arch.SEED)
        rng.shuffle(plans)
        # Simulate a constant clock ratio to check reporting independently of hardware.
        with (
            patch.object(arch, "command", return_value=""),
            patch.object(
                arch, "parse", side_effect=lambda raw, name, isa, n: 1 if isa == "arm64" else 2
            ),
        ):
            records = [arch.measure(Path("."), plan, rng) for plan in plans]
        report = {
            "metadata": {
                "seed": arch.SEED,
                "rows": arch.SIZE,
                "trials": arch.TRIALS,
                "execution": {"arm64": "native", "x86_64": "Rosetta"},
            },
            "measurements": records,
        }
        arch.audit(report)
        self.assertEqual(len(records), 24)
        self.assertTrue(all(row["medianPairedRatio"] == 2 for row in records))
        records[0]["medianPairedRatio"] = 1
        with self.assertRaisesRegex(ValueError, "median"):
            arch.audit(report)
        records[0]["trialsNs"].pop()
        with self.assertRaises(ValueError):
            arch.audit(report)
