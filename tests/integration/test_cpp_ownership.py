"""Compare ownership and alias behavior on compiled C++ and Python."""

import tempfile
import unittest
from pathlib import Path

from codeweaver.pipeline import run_batch
from tests.integration.test_language_matrix import execute, fixture
from tests.native_support import translate


class OwnershipTests(unittest.TestCase):
    def compare(self, code: str) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root, out = Path(tmp) / "src", Path(tmp) / "out"
            fixture(root, "python", {"python": code})
            result = run_batch(root, out, ["cpp"])["cpp"]
            if result.plan.missing_toolchains:
                self.skipTest("C++ unavailable")
            self.assertEqual(result.report.status.value, "passed", result.report.to_dict())
            self.assertEqual(execute(out / "cpp", "cpp", True), execute(root, "python", False))

    def test_alias_survives_owner_and_alias_rebinding(self):
        self.compare("""def push(a: list[int], y: int) -> None:
    a.append(y)

def update(xs: list[int], y: int) -> int:
    old = xs
    xs = [y]
    push(old, y)
    old = xs
    old.append(5)
    return sum(xs)

def score(x: int, y: int) -> int:
    xs = [x]
    z = update(xs, y)
    return 10 * sum(xs) + z
""")

    def test_identity_and_equality_after_rebinding(self):
        self.compare("""def score(x: int, y: int) -> int:
    xs = [x]
    old = xs
    xs = [x]
    if old is xs:
        return -11
    if old != xs:
        return -12
    xs = old
    if old is not xs:
        return -13
    xs.append(y)
    return sum(old)
""")

    def test_mutation_via_alias_keeps_bounds_checks(self):
        files, _ = translate(
            {
                "m.py": """def score(xs: list[int]) -> int:
    alias = xs
    total = 0
    for i in range(len(xs)):
        alias.pop()
        total += xs[i]
    return total
"""
            },
            "cpp",
        )
        self.assertIn("cw::at(xs, i)", files["src/m.cpp"])

    def test_sets_and_dicts_preserve_aliases_and_fresh_names(self):
        self.compare("""def score(x: int, y: int) -> int:
    xs = {x}
    old = xs
    xs = {y}
    cw_binding_2 = x
    old.add(y)
    counts = {x: y}
    seen = counts
    counts = {x: x}
    seen[x] = 3
    return len(xs) + 10 * len(old) + counts[x] + 100 * seen[x] + cw_binding_2
""")

    def test_in_place_extension_mutates_owner_even_when_self_aliased(self):
        self.compare("""def update(values: list[int], y: int) -> int:
    alias = values
    alias += [y]
    values.extend(alias)
    values += values
    return len(alias)

def score(x: int, y: int) -> int:
    xs = [x]
    size = update(xs, y)
    return sum(xs) + size * 1000
""")
