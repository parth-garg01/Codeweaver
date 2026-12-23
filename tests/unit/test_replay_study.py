"""RQ3 controls must distinguish an expected rejection from a broken toolchain."""

import copy
import json
import subprocess
import unittest
from itertools import permutations
from pathlib import Path

from research.replay import CASES, EXPECTED, ORACLES, classify, scenarios, summary

from codeweaver import certificate, observations


class ReplayStudyTests(unittest.TestCase):
    def test_integer_controls_are_defined_for_source_and_mutant(self):
        for a, b in CASES["integer"]:
            for value in (a + b, a - b):
                self.assertTrue(-(2**31) <= value < 2**31)

    def test_results_have_complete_coverage_and_reproducible_counts(self):
        path = Path(__file__).resolve().parents[2] / "research/results/replay.json"
        data = json.loads(path.read_bytes())
        expected = {
            f"{a}->{b}" for a, b in permutations(("python", "c", "cpp", "java", "typescript"), 2)
        }
        self.assertEqual(data["summary"], summary(data["rows"]))
        self.assertEqual(data["cases"], CASES)
        self.assertEqual(data["expectedObservations"], ORACLES)
        self.assertEqual(data["recordCounts"], {"integer": 20, "binary64": 20, "alias": 4})
        for program, count in data["recordCounts"].items():
            pairs = [row["pair"] for row in data["rows"] if row["program"] == program]
            required = (
                {p for p in expected if p.startswith("python->")}
                if program == "alias"
                else expected
            )
            self.assertEqual(set(pairs), required)
            self.assertEqual(len(pairs), count)

    def test_checksums_and_controls_are_independent(self):
        for program, oracle in ORACLES.items():
            with self.subTest(program=program):
                clean = {
                    "source": "python",
                    "target": "c",
                    "inputs": {"lib.py": "a" * 64},
                    "outputs": {"lib.c": "b" * 64},
                }
                seal = certificate.seal if program == "integer" else observations.seal
                witness = {
                    "function": "score",
                    "cases": CASES[program],
                    "sourceValues": copy.deepcopy(oracle),
                    "targetValues": copy.deepcopy(oracle),
                }
                if program == "binary64":
                    witness["contract"] = {
                        "arguments": ["float", "float"],
                        "returns": "float",
                        "async": False,
                    }
                elif program == "alias":
                    witness["contract"] = {
                        "arguments": ["list[int]", "list[int]"],
                        "returns": "int",
                        "async": False,
                    }
                witness["certificate"] = seal(clean, witness)
                clean["witness"] = witness
                original = copy.deepcopy(clean)
                alternate = {"lib.c": "c" * 64}
                controls = {
                    name: (src, dst, data)
                    for name, src, dst, data in scenarios(program, clean, alternate)
                }
                self.assertEqual(clean, original)
                self.assertEqual(set(controls), set(EXPECTED))
                self.assertEqual(controls["sourceEdit"], (True, False, clean))
                self.assertEqual(controls["targetEdit"], (False, True, clean))
                for name, (_, _, data) in controls.items():
                    obs = data["witness"]
                    self.assertEqual(obs["sourceValues"], obs["targetValues"])
                    self.assertEqual(obs["certificate"] == seal(data, obs), name != "evidenceEdit")
                    self.assertEqual(
                        obs["sourceValues"] != oracle,
                        name in {"evidenceEdit", "resealedObservation"},
                    )
                    self.assertEqual(data["outputs"] == alternate, name == "resealedTarget")

    def test_checker_failures_do_not_count_as_correct_rejections(self):
        proc = subprocess.CompletedProcess(
            ["checker"], 1, "", "certificate rejected: cc failed: expected expression"
        )
        self.assertEqual(classify(proc, 5), "error")
        proc.stderr = "certificate rejected: source replay disagrees with certificate\n"
        self.assertEqual(classify(proc, 5), "wrongSource")
        proc.returncode = 0
        proc.stdout = '{"integrity":"matched","behavior":"matched","cases":2}'
        self.assertEqual(classify(proc, 5), "error")

    def test_accounting_preserves_all_failure_modes(self):
        checks = {
            name: [[status, 0.5] for status in statuses] for name, statuses in EXPECTED.items()
        }
        checks["valid"][1][0] = "badSeal"
        checks["targetEdit"][1][0] = "timeout"
        checks["resealedObservation"][1][0] = "matched"
        checks["resealedTarget"][1][0] = "wrongSource"
        totals = summary([{"checks": checks}])
        self.assertEqual(totals["integrity"]["correct"], 6)
        self.assertEqual(
            totals["execution"],
            {
                "attempts": 6,
                "correct": 2,
                "falseAcceptance": 1,
                "falseRejection": 1,
                "wrongReason": 1,
                "error": 1,
                "totalMs": 3.0,
            },
        )
