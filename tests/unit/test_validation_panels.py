import json
import unittest
from itertools import combinations
from pathlib import Path

from research import architecture, probes, specialist_ties, unseen
from research.external import corpus, sensitivity, transfer
from research.oss.__main__ import summary
from research.oss.corpus import FILES, LANGUAGES, inputs

RESULTS = Path(__file__).resolve().parents[2] / "research/results"


def saved(name):
    return json.loads((RESULTS / f"{name}.json").read_bytes())


class ValidationPanels(unittest.TestCase):
    def test_terminal_dedents_and_literal_spaces(self):
        raw = "if True : NEW_LINE INDENT print ( ' a ▁ b ' ) NEW_LINE DEDENT"
        self.assertEqual(corpus.restore(raw, "python"), "if True :\n    print ( 'a b' )\n")
        with self.assertRaises(ValueError):
            corpus.restore("DEDENT", "python")

    def test_token_comparison(self):
        self.assertTrue(corpus.same(" A  10.0\n", "a 1e1"))
        self.assertFalse(corpus.same("3 5", "35"))
        self.assertFalse(corpus.same("9007199254740992", "9007199254740993"))

    def test_external_panel_recomputes_and_holds_out_entire_groups(self):
        data = saved("external")
        result = transfer.analyze(data)
        self.assertEqual(result, saved("transfer"))
        self.assertEqual(result["confirmed"], 50)
        self.assertEqual({r["line"] for r in result["results"]}, set(corpus.GROUP))
        for r in result["results"]:
            for other in r["arms"]["transfer"]["trainedOn"]:
                self.assertNotEqual(corpus.GROUP[other], r["family"])
            for arm in r["arms"].values():
                self.assertEqual(len(set(arm["selected"])), 4)
        data["records"][0]["observed"][1] = data["records"][0]["expected"]
        with self.assertRaisesRegex(ValueError, "unconfirmed"):
            transfer.validate(data)

    def test_sensitivity_reverses_prior_split_without_changing_panel(self):
        result = sensitivity.analyze(saved("external"))
        self.assertEqual(result, saved("transfer-sensitivity"))
        observed = result["original"]["total"].copy()
        observed.pop("art")
        self.assertEqual(observed, saved("transfer")["total"])
        for a, b in zip(result["original"]["results"], result["reversed"]["results"], strict=True):
            self.assertEqual(a["line"], b["line"])
            self.assertEqual(a["calibrationRows"], b["testRows"])

    def test_test_labels_cannot_change_selection(self):
        data = saved("external")
        for r in data["records"]:
            for row in r.get("test", []):
                row[2] = row[1]
        altered = transfer.analyze(data)
        self.assertEqual(altered["total"]["differences"], 0)
        for a, b in zip(altered["results"], saved("transfer")["results"], strict=True):
            for key, arm in a["arms"].items():
                self.assertEqual(arm["selected"], b["arms"][key]["selected"])
                self.assertEqual(arm["marked"], b["arms"][key]["marked"])

    def test_cannot_substitute_calibration_row_for_test(self):
        data = saved("external")
        r = data["records"][0]
        r["test"][0] = r["calibration"][0]
        with self.assertRaisesRegex(ValueError, "split"):
            transfer.validate(data)

    def test_whole_files_extractions_and_discrepancies(self):
        data = saved("oss")
        records = data["records"]
        self.assertEqual(data["summary"], summary(records))
        expected = [
            (i, name, target)
            for i, item in enumerate(FILES)
            for name in (None, *(fn[0] for fn in item["functions"]))
            for target in LANGUAGES
            if target != item["language"]
        ]
        actual = [(r["file"], r.get("function"), r["target"]) for r in records]
        self.assertCountEqual(actual, expected)
        for r in records:
            if "function" not in r:
                continue
            cases = inputs(r["function"])
            self.assertEqual(r["planned"], len(cases))
            for i, (row, a, b) in zip(r.get("failures", []), r.get("examples", []), strict=True):
                self.assertEqual(cases[i], row)
                self.assertNotEqual(a, b)

    def test_ties_respect_distinct_rows(self):
        masks = [1, 1, 17, 2, 32, 48, 1024]
        for k in range(1, 6):
            scores = []
            for subset in combinations(masks, k):
                covered = 0
                for m in subset:
                    covered |= m
                scores.append(
                    (
                        (covered & probes.MODELED).bit_count(),
                        (covered & probes.MASKS[-1]).bit_count(),
                    )
                )
            best = max(scores)[0]
            values = [v for n, v in scores if n == best]
            self.assertEqual(specialist_ties.bounds(masks, k), (best, min(values), max(values)))

    def test_structural_faults_are_single_site(self):
        code = unseen.program("- 0 1 * 2 0")
        self.assertEqual(unseen.execute(code, [5.0, 2.0]), (15.0).hex())
        for family, expected in enumerate((-15.0, 25.0, 0.0)):
            self.assertEqual(unseen.execute(code, [5.0, 2.0], (0, family)), expected.hex())
        self.assertNotEqual(unseen.execute(code[:1], [-0.0, 0.0]), (0.0).hex())

    def test_structural_totals(self):
        panel = saved("unseen")
        self.assertEqual(len(panel["programs"]), 1000)
        for f in unseen.FAMILIES:
            rows = [r[f] for r in panel["programs"]]
            for k in rows[0]:
                self.assertEqual(sum(r[k] for r in rows), panel["totals"][f][k])
            for r in rows:
                self.assertLessEqual(r["detectable"], r["sites"])
                for key in ("adaptive", "diverse", "fixed", "art", "uniform"):
                    self.assertLessEqual(r[key], r["detectable"])

    def test_architecture_records_share_the_same_generated_outputs(self):
        panels = [saved(k) for k in ("architecture", "architecture-repeat", "native-arm64")]
        for data in panels:
            architecture.audit(data)
            self.assertEqual(
                [r["outputs"] for r in panels[0]["measurements"]],
                [r["outputs"] for r in data["measurements"]],
            )
        panels[-1]["measurements"][0]["trialsNs"].pop()
        with self.assertRaisesRegex(ValueError, "native trials"):
            architecture.audit(panels[-1])
        with self.assertRaisesRegex(ValueError, "execution mode"):
            architecture.parse("x86_64 1 256 0 0", "loop", "x86_64", 0, native=True)
