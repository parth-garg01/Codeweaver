"""A batch must produce the same files and diagnostics as independent runs."""

import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codeweaver import pipeline
from codeweaver.pipeline import MigrationOptions, OutputDirectoryError, run_batch, run_migration
from tests.integration.test_language_matrix import SOURCES, execute, fixture

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def arithmetic_programs(seed: int) -> dict[str, str]:
    """One expression per x in the driver, each evaluated with seven y values."""
    rng = random.Random(seed)
    atoms = ["x", "y", "0", "1", "3", "(-x)", "(-y)"]
    # Five factors of magnitude at most 16 keep intermediates in int32.
    expressions = ["-(-x) + y", "x - (y - x)", "x * (y - (x + 1))"]
    while len(expressions) < 33:
        value = rng.choice(atoms)
        for _ in range(4):
            left, right = value, rng.choice(atoms)
            if rng.randrange(2):
                left, right = right, left
            value = f"({left} {rng.choice('+-*')} {right})"
            if rng.randrange(3) == 0:
                value = f"(-{value})"
        expressions.append(value)

    braces = []
    python = ["def score(x: int, y: int) -> int:"]
    for x, expr in enumerate(expressions[:-1], start=-16):
        # Adding zero also canonicalizes JS negative zero in the source oracle.
        braces.append(f"if (x == {x}) {{ return {expr} + 0; }}")
        python.append(f"    if x == {x}:\n        return {expr} + 0")
    braces.append(f"return {expressions[-1]} + 0;")
    python.append(f"    return {expressions[-1]} + 0")
    body = "{\n" + "\n".join(braces) + "\n}"
    function = "int score(int x, int y) " + body
    return {
        "python": "\n".join(python),
        "c": function,
        "cpp": function,
        "java": "class Mathbox { public static " + function + " }",
        "typescript": "export function score(x: number, y: number): number " + body,
    }


class BatchTests(unittest.TestCase):
    def test_generated_arithmetic_matches_source_execution(self) -> None:
        programs = arithmetic_programs(1729)
        for source in SOURCES:
            with self.subTest(source=source), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp) / "input"
                reference = Path(tmp) / "reference"
                fixture(root, source, programs)
                fixture(reference, source, programs)
                expected = execute(reference, source, False)
                self.assertEqual(len(expected.splitlines()), 231)
                targets = [target for target in SOURCES if target != source]
                out = Path(tmp) / "out"
                results = run_batch(root, out, targets, source_language=source)
                for target in targets:
                    with self.subTest(target=target):
                        result = results[target]
                        if result.plan.missing_toolchains:
                            self.skipTest(str(result.plan.missing_toolchains))
                        self.assertEqual(
                            result.report.status.value, "passed", result.report.to_dict()
                        )
                        self.assertEqual(execute(out / target, target, True), expected)

    def compare(self, source: str, root: Path, base: Path) -> None:
        targets = [target for target in SOURCES if target != source]
        with patch.object(pipeline, "analyse_project", wraps=pipeline.analyse_project) as analyze:
            outcomes = run_batch(
                root,
                base / "batch",
                targets,
                MigrationOptions(run_validation=False),
                source_language=source,
            )
            self.assertEqual(analyze.call_count, 1)
        for target in targets:
            with self.subTest(source=source, target=target):
                single = run_migration(
                    root,
                    base / target,
                    MigrationOptions(target=target, run_validation=False),
                    source_language=source,
                )
                grouped = outcomes[target]
                self.assertEqual(grouped.plan.to_dict(), single.plan.to_dict())
                self.assertEqual(grouped.analysis.to_dict(), single.analysis.to_dict())
                self.assertEqual(grouped.report.unsupported, single.report.unsupported)
                self.assertEqual(grouped.report.applied_passes, single.report.applied_passes)
                self.assertEqual(grouped.written_files, single.written_files)
                for path in single.written_files:
                    self.assertEqual(
                        (base / "batch" / target / path).read_bytes(),
                        (base / target / path).read_bytes(),
                        path,
                    )

    def test_all_directions(self) -> None:
        for source in SOURCES:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp) / "input"
                fixture(root, source)
                self.compare(source, root, Path(tmp))

    def test_complex_projects_and_backend_diagnostics(self) -> None:
        for project in ("unsupported_project", "native_project", "sample_project"):
            with self.subTest(project=project), tempfile.TemporaryDirectory() as tmp:
                self.compare("python", FIXTURES / project, Path(tmp))

    def test_no_reuse_across_source_edits(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "input"
            root.mkdir()
            out = Path(tmp) / "out"
            options = MigrationOptions(overwrite=True, run_validation=False)
            for value in [11, 22]:
                (root / "f.c").write_text(f"int foo(void) {{ return {value}; }}")
                run_batch(root, out, ["python", "cpp"], options, source_language="c")
                self.assertIn(f"return {value}", (out / "python/f.py").read_text())

    def test_refuses_linked_target_before_generating(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "java").symlink_to(FIXTURES, target_is_directory=True)
            with self.assertRaises(OutputDirectoryError):
                run_batch(FIXTURES / "sample_project", out, ["c", "java"])
            self.assertFalse((out / "c/src").exists())
