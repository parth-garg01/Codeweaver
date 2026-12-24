"""Rebuild each original and corrected translation from pinned local history."""

import io
import subprocess
import sys
import tarfile
from pathlib import Path

from .corpus import Defect

_TRANSLATE = """
from pathlib import Path
import sys
sys.path.insert(0, 'src')
from codeweaver.pipeline import run_batch, MigrationOptions
run_batch(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[4:],
          MigrationOptions(run_validation=False), source_language=sys.argv[3])
"""


def build(folder: Path, defect: Defect) -> str:
    source = folder / "source"
    source.mkdir(parents=True)
    filename = "Mathbox.java" if defect.source == "java" else "lib.py"
    (source / filename).write_text(defect.program, encoding="utf8")
    parent = subprocess.check_output(["git", "rev-parse", defect.fixed + "^"], text=True).strip()
    for name, revision in (("before", parent), ("after", defect.fixed)):
        archived = subprocess.check_output(["git", "archive", revision, "src"])
        root = folder / revision
        with tarfile.open(fileobj=io.BytesIO(archived)) as archive:
            archive.extractall(root, filter="data")
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                _TRANSLATE,
                str(source),
                str(folder / name),
                defect.source,
                *defect.targets,
            ],
            cwd=root,
            check=True,
            timeout=30,
        )
    return parent
