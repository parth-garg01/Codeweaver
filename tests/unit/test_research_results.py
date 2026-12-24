"""Offline checks must catch inconsistent measurements even when totals look plausible."""

import json
import unittest

from research import check_results as audit


class ResultChecks(unittest.TestCase):
    def test_saved_study(self):
        audit.main()

    def test_risk_pairing(self):
        regression = audit.load("stress-regression")
        regression["corpusSHA256"] = "changed"
        with self.assertRaisesRegex(ValueError, "pairing"):
            audit.risk_panel("challenge", audit.load("stress"), regression, audit.PYTHON)

    def test_missed_root_change_cannot_be_counted_as_detected(self):
        sample = audit.load("toolchains")
        missed = next(r for r in sample if not r["guidedDetected"])
        missed["guidedDetected"] = True
        rows = [
            json.loads(line) for line in (audit.RESULTS / "programs.jsonl").read_text().splitlines()
        ]
        with self.assertRaisesRegex(ValueError, "guidedDetected"):
            audit.arithmetic(rows, audit.load("probes"), sample)

    def test_duplicate_replay_route(self):
        replay = audit.load("replay")
        replay["rows"][1] = replay["rows"][0]
        with self.assertRaisesRegex(ValueError, "coverage"):
            audit.certificates(replay)

    def test_replay_preserves_signed_zero(self):
        replay = audit.load("replay")
        replay["cases"]["binary64"][0][0] = 0.0
        with self.assertRaisesRegex(ValueError, "replay cases"):
            audit.certificates(replay)

    def test_tuning_rechecks_raw_samples_and_disjoint_inputs(self):
        for kind in ("median", "overlap", "selection", "RSS"):
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, kind):
                data = audit.load("tuning")
                row = next(iter(data["directions"].values()))
                if kind == "median":
                    row["heldOut"]["shared"]["timesNs"] = [1] * data["trials"]
                elif kind == "RSS":
                    row["heldOut"]["shared"]["peakSamplesBytes"][0] = 0
                elif kind == "overlap":
                    row["selection"]["extraCases"].append(data["heldOut"][0])
                    row["selection"]["verifiedCases"] += 1
                else:
                    row["selection"]["selected"] = "incorrect"
                audit.schedules(data)
