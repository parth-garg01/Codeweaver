"""Build and execute complete upstream entry points in isolated temporary directories."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from research.oss.corpus import FILES, LANGUAGES, fetch

from codeweaver.pipeline import MigrationOptions, run_batch


def command(root, *args):
    return subprocess.check_output(args, cwd=root, timeout=60, text=True, stderr=subprocess.STDOUT)


def execute(root, lang):
    if lang == "python":
        return command(root, sys.executable, "-I", next(root.glob("*.py")))
    if lang == "typescript":
        path = next(root.glob("*.ts"))
        command(
            root,
            "tsc",
            "--target",
            "es2022",
            "--module",
            "es2022",
            "--lib",
            "es2022",
            "--strict",
            path,
        )
        path.with_suffix(".js").rename(root / "main.mjs")
        if (
            command(
                root, "node", "--input-type=module", "-e", "console.log(import.meta.main)"
            ).strip()
            != "true"
        ):
            raise ValueError("need Node with import.meta.main")
        return command(root, "node", "main.mjs")
    if lang == "java":
        entry = next((root / "src/main/java").glob("*.java"))
        command(root, "javac", "-proc:none", "-d", "classes", *root.glob("src/**/*.java"))
        return command(root, "java", "-ea", "-cp", "classes", entry.stem)
    files = sorted(root.glob(f"src/*.{lang}")) or sorted(root.glob(f"*.{lang}"))
    cpp = lang == "cpp"
    command(
        root,
        "c++" if cpp else "cc",
        "-std=c++20" if cpp else "-std=c11",
        "-Isrc",
        *files,
        "-lm",
        "-o",
        "demo",
    )
    return command(root, "./demo")


def run(folder, checkout):
    result = []
    for i in (0, 2, 10):
        item = FILES[i]
        root = folder / str(i)
        src = root / "source"
        src.mkdir(parents=True)
        (src / Path(item["file"]).name).write_bytes(fetch(item, checkout))
        lang = item["language"]
        original = execute(src, lang)
        if lang == "python" and original:
            raise ValueError("upstream doctest failure")
        targets = [t for t in LANGUAGES if t != lang]
        runs = run_batch(
            src, root / "out", targets, MigrationOptions(run_validation=False), source_language=lang
        )
        entry = {"file": i, "source": lang, "stdout": original, "targets": {}}
        for target, migration in runs.items():
            if migration.report.errors or migration.report.unsupported_total:
                entry["targets"][target] = {"status": "unsupported"}
                continue
            try:
                stdout = execute(root / "out" / target, target)
                entry["targets"][target] = {
                    "status": "matched" if stdout == original else "different",
                    "stdout": stdout,
                }
            except subprocess.CalledProcessError as exc:
                print(exc.output[:350], file=sys.stderr)
                entry["targets"][target] = {"status": "failed", "exit": exc.returncode}
        result.append(entry)
    return result


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        data = run(Path(tmp), Path(sys.argv[1]))
    print(json.dumps(data, indent=2))
