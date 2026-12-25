"""Run pinned date-fns entries and their four generated targets on literal upstream examples."""

import hashlib
import json
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from research.oss.corpus import fetch

from codeweaver.pipeline import MigrationOptions, run_batch

LOCK = json.loads(Path(__file__).with_suffix(".json").read_bytes())
BOUNDARIES = (-1e100, -(2.0**53), -1000.5, -1.0, -0.5, -0.0, 0.0, 0.5, 1.0, 1000.5, 2.0**53, 1e100)


def prepare(src, checkout):
    examples = {}
    for file, digest in LOCK["files"].items():
        data = fetch({**LOCK, "file": LOCK["root"] + "/" + file, "sha256": digest}, checkout)
        if file.endswith("test.ts"):
            name = file.split("/")[0]
            if not re.fullmatch("[A-Za-z]+", name):
                raise ValueError("bad entry")
            pairs = re.findall(rf"expect\({name}\((-?[\d.]+)\)\).toBe\((-?[\d.]+)\)", data.decode())
            if not pairs or len(pairs) != data.count(b"expect("):
                raise ValueError("missing expectation")
            examples[name] = [[float(x), float(y)] for x, y in pairs]
        else:
            (src / file).parent.mkdir(exist_ok=True, parents=True)
            (src / file).write_bytes(data)
    return examples


def run(folder, *args):
    return subprocess.check_output(args, cwd=folder, text=True, timeout=150).splitlines()


def source(src, rows):
    names = sorted({name for name, _ in rows})
    driver = "\n".join(f'import {{ {n} }} from "./{n}/index.ts";' for n in names)
    driver += "\nconst b=Buffer.alloc(8);\n"
    driver += "\n".join(
        f"b.writeDoubleBE({n}({x}));console.log(b.toString('hex'));" for n, x in rows
    )
    # Run beside the inputs without adding any files to the snapshotted tree.
    return run(src, "node", "--input-type=module", "-e", driver)


def execute(folder, lang, rows):
    names = sorted({n for n, _ in rows})
    if lang == "python":
        code = "import struct\n" + "\n".join(f"from {n}.index import {n}" for n in names)
        code += "\n" + "\n".join(f'print(struct.pack(">d",{n}({x})).hex())' for n, x in rows)
        return run(folder, sys.executable, "-B", "-c", code)
    if lang == "java":
        body = "\n".join(f"emit({n}.Index.{n}({x}));" for n, x in rows)
        (folder / "Driver.java").write_text(
            'public class Driver {static void emit(double v){System.out.printf("%016x%n",Double.doubleToRawLongBits(v));} public static void main(String[] args){'
            + body
            + "}}"
        )
        run(
            folder,
            "javac",
            "-proc:none",
            "-d",
            "classes",
            "Driver.java",
            *sorted(folder.glob("src/main/java/**/*.java")),
        )
        return run(folder, "java", "-cp", "classes", "Driver")
    cpp = lang == "cpp"
    ext = "hpp" if cpp else "h"
    includes = "\n".join(f'#include "{n}/index.{ext}"' for n in names)

    def prefix(n):
        return f"{n}::index_::" if cpp else ""

    body = "\n".join(f"emit({prefix(n)}{n}({x}));" for n, x in rows)
    driver = f"Driver.{lang}"
    (folder / driver).write_text(
        includes
        + '\n#include <stdio.h>\n#include <string.h>\nstatic void emit(double v){unsigned long long bits;memcpy(&bits,&v,8);printf("%016llx\\n",bits);}\nint main(void){'
        + body
        + "return 0;}"
    )
    run(
        folder,
        "c++" if cpp else "cc",
        "-std=c++20" if cpp else "-std=c11",
        "-Isrc",
        driver,
        *sorted(folder.glob(f"src/*/index.{lang}")),
        "-lm",
        "-o",
        "driver",
    )
    return run(folder, "./driver")


def evaluate(root, checkout):
    src = root / "source"
    examples = prepare(src, checkout)
    entries = tuple(f"{n}/index.ts" for n in examples)
    out = root / "out"
    runs = run_batch(
        src,
        out,
        ["python", "java", "c", "cpp"],
        MigrationOptions(ts_entries=entries),
        source_language="typescript",
    )
    expected = [struct.pack(">d", y).hex() for pairs in examples.values() for _, y in pairs]
    rows = [(n, x) for n, pairs in examples.items() for x, _ in pairs]
    rows.extend((n, x) for n in examples for x in BOUNDARIES)
    original = source(src, rows)
    if original[: len(expected)] != expected or len(original) != len(rows):
        raise ValueError("upstream disagreement")
    result = {
        "upstream": examples,
        "boundaryInputs": BOUNDARIES,
        "sourceBits": original,
        "targets": {},
    }
    for lang, migration in runs.items():
        report = migration.report
        rec = {
            "status": report.status.value,
            "translated": report.counts.translated,
            "unsupported": report.unsupported_total,
        }
        result["targets"][lang] = rec
        if (
            not rec["status"].startswith("passed")
            or rec["translated"] != len(entries)
            or rec["unsupported"]
        ):
            continue
        bits = execute(out / lang, lang, rows)
        rec["differences"] = [
            [i, v] for i, (u, v) in enumerate(zip(original, bits, strict=True)) if u != v
        ]
        rec["count"] = len(bits)
        rec["digest"] = hashlib.sha256("".join(bits).encode()).hexdigest()
    return result


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        data = evaluate(Path(tmp), Path(sys.argv[1]))
    print(data["targets"])
    with Path(sys.argv[2]).open("x") as stream:
        json.dump(data, stream, separators=(",", ":"))
        stream.write("\n")
