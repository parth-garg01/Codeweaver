"""A batch must produce the same files and diagnostics as independent runs."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codeweaver import pipeline
from codeweaver.pipeline import MigrationOptions, OutputDirectoryError, run_batch, run_migration
from tests.integration.test_language_matrix import SOURCES, fixture

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


class BatchTests(unittest.TestCase):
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
