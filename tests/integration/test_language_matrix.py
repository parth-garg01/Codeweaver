"""Compare the actual source toolchain with every other target toolchain."""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from codeweaver.pipeline import MigrationOptions, run_migration

SUFFIX = {"c": "c", "cpp": "cpp", "java": "java", "typescript": "ts", "python": "py"}
BODY = """
int square(int x) { return x * x; }
int score(int x, int y) {
    int total = 0;
    if (x < 0) { x = -x; } else { total = y; }
    while (x > 0) {
        total += square(x) - y * 2;
        x -= 1;
    }
    return total;
}
"""
SOURCES = {
    "c": BODY,
    "cpp": BODY,
    "java": "class Mathbox {\n" + BODY.replace("\nint ", "\npublic static int ") + "}\n",
    "typescript": """
export function square(x: number): number { return x * x; }
export function score(x: number, y: number): number {
    let total: number = 0;
    if (x < 0) { x = -x; } else { total = y; }
    while (x > 0) {
        total += square(x) - y * 2;
        x -= 1;
    }
    return total;
}
""",
    "python": """
def square(x: int) -> int:
    return x * x

def score(x: int, y: int) -> int:
    total: int = 0
    if x < 0:
        x = -x
    else:
        total = y
    while x > 0:
        total += square(x) - y * 2
        x -= 1
    return total
""",
}


RECURSION = """int score(int x, int y) {
    if (x < 0) { return -score(-x, y); }
    if (x == 0) { return y; }
    y *= -1;
    return (x + 2) * (x - 2) + score(x - 1, y);
}"""

RECURSIVE_SOURCES = {
    "c": RECURSION,
    "cpp": RECURSION,
    "java": "class Mathbox { public static " + RECURSION + " }",
    "typescript": """
export function score(x: number, y: number): number {
    if (x < 0) { return 0 - score(-x, y); }
    if (x === 0) { return y + 0; }
    y *= -1;
    return (x + 2) * (x - 2) + score(x - 1, y);
}
""",
    "python": """
def score(x: int, y: int) -> int:
    if x < 0:
        return -score(-x, y)
    if x == 0:
        return y
    y *= -1
    return (x + 2) * (x - 2) + score(x - 1, y)
""",
}


def fixture(root: Path, language: str, sources: dict[str, str] = SOURCES) -> None:
    (root / "app").mkdir(parents=True)
    (root / "app" / ("mathbox." + SUFFIX[language])).write_text(sources[language])


def execute(root: Path, lang: str, generated: bool) -> str:
    def run(*args: str) -> str:
        if not shutil.which(args[0]):
            raise unittest.SkipTest(f"missing {args[0]}")
        result = subprocess.run(args, cwd=root, capture_output=True, text=True, timeout=40)
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)
        return result.stdout

    if lang == "python":
        return run(
            sys.executable,
            "-c",
            "from app.mathbox import score\nfor x in range(-16,17):\n for y in range(-3,4): print(score(x,y))",
        )
    loop = "for(int x=-16;x<=16;x++) for(int y=-3;y<=3;y++) "
    if lang == "java":
        package = "package app; " if generated else ""
        (root / "Driver.java").write_text(
            package
            + "class Driver { public static void main(String[] args) { "
            + loop
            + "System.out.println(Mathbox.score(x,y)); }}"
        )
        sources = [str(p.relative_to(root)) for p in root.rglob("*.java")]
        run("javac", "-d", "classes", *sources)
        return run("java", "-cp", "classes", "app.Driver" if generated else "Driver")
    if lang == "typescript":
        run(
            "tsc",
            "--target",
            "es2022",
            "--module",
            "es2022",
            "--strict",
            "--outDir",
            "js",
            "app/mathbox.ts",
        )
        (root / "js/mathbox.js").rename(root / "js/mathbox.mjs")
        return run(
            "node",
            "--input-type=module",
            "-e",
            "import {score} from './js/mathbox.mjs';"
            + loop.replace("int ", "let ")
            + "console.log(score(x,y));",
        )
    cpp = lang == "cpp"
    suffix = SUFFIX[lang]
    source = f"app/mathbox.{suffix}"
    if generated:
        source = "app/mathbox.hpp" if cpp else "app/mathbox.h"
    call = "app::mathbox::score" if generated and cpp else "score"
    driver = "driver." + suffix
    (root / driver).write_text(
        f'#include <stdio.h>\n#include "{source}"\nint main(void) {{ '
        + loop
        + f'printf("%lld\\n", (long long){call}(x,y)); return 0; }}'
    )
    extra = ["-Isrc", f"src/app/mathbox.{suffix}"] if generated else []
    run(
        "c++" if cpp else "cc",
        "-std=c++20" if cpp else "-std=c11",
        driver,
        *extra,
        "-o",
        "driver",
        "-lm",
    )
    return run(str(root / "driver"))


class LanguageMatrixTests(unittest.TestCase):
    def test_all_directions(self) -> None:
        self.check_matrix(SOURCES)

    def test_recursive_integer_returns(self) -> None:
        self.check_matrix(RECURSIVE_SOURCES)

    def check_matrix(self, sources: dict[str, str]) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for source in SOURCES:
                # Compile the driver away from the migration input.
                root = Path(tmp) / source
                fixture(root, source, sources)
                reference = root.parent / ("reference-" + source)
                fixture(reference, source, sources)
                with self.subTest(reference=source):
                    expected = execute(reference, source, False)
                    self.assertEqual(len(expected.splitlines()), 231)
                    for target in SOURCES:
                        if target == source:
                            continue
                        with self.subTest(source=source, target=target):
                            out = Path(tmp) / f"{source}-{target}"
                            result = run_migration(
                                root, out, MigrationOptions(target=target), source_language=source
                            )
                            if result.plan.missing_toolchains:
                                self.skipTest(str(result.plan.missing_toolchains))
                            self.assertEqual(
                                result.report.status.value, "passed", result.report.to_dict()
                            )
                            self.assertEqual(execute(out, target, True), expected)
