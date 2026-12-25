"""Run the fixed witnesses and additional probes in isolated working directories."""

import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

from research.external.corpus import GROUP, MANIFEST, recover, same


def split(line, original):
    coords = list(map(int, original.split()))
    limit = 40 if len(coords) == 1 else 12
    candidates = [
        list(row)
        for row in product(range(2, limit + 1), repeat=len(coords))
        if list(row) != coords
        and (line not in (598, 1564) or row[0] < row[1])
        and (line != 138 or row[1] <= row[0] ** 2)
    ]
    candidates.sort(key=lambda row: hashlib.sha256(f"{line}/{row}".encode()).digest())
    parts = [[r for r in candidates if sum(r) % 2 == p][:16] for p in (0, 1)]
    if any(len(rows) != 16 for rows in parts):
        raise ValueError("insufficient probes")
    return parts


def invoke(cmd, folder, data):
    # Use fresh processes. Deny network and filesystem writes during program execution.
    profile = "(version 1)(allow default)(deny network*)(deny file-write*)"
    try:
        result = subprocess.run(
            ["/usr/bin/sandbox-exec", "-p", profile, *cmd],
            cwd=folder,
            input=data + "\n",
            text=True,
            timeout=4,
            env={"PATH": os.environ["PATH"], "LC_ALL": "C"},
            capture_output=True,
        )
    except subprocess.TimeoutExpired:
        return {"error": "timeout"}
    if result.returncode:
        return {"error": "execution", "diagnostic": result.stderr[:200]}
    return result.stdout.strip()


def evaluate(item, probes=None):
    item = item.copy()
    original, translated = item.pop("original"), item.pop("translation")
    java_first = item["source"] == "java"
    java, py = (original, translated) if java_first else (translated, original)
    main = re.search(r"\bclass\s+(\w+)", java)[1]
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / f"{main}.java").write_text(java)
        (folder / "subject.py").write_text(py)
        try:
            subprocess.run(
                ["javac", "-proc:none", f"{main}.java"],
                cwd=folder,
                check=True,
                timeout=15,
                capture_output=True,
            )
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            return dict(
                item,
                status="compileTimeout"
                if isinstance(exc, subprocess.TimeoutExpired)
                else "compileFailed",
                diagnostic=(exc.stderr or b"").decode()[:250],
            )
        commands = [
            ["java", "-Xmx128m", "-XX:-UsePerfData", "-cp", ".", main],
            [sys.executable, "-I", "-S", "subject.py"],
        ]
        if not java_first:
            commands.reverse()

        def run(data):
            return [invoke(cmd, folder, data) for cmd in commands]

        a, b = item["observed"] = run(item["input"])
        if not isinstance(a, str) or not isinstance(b, str):
            item["status"] = "executionFailed"
        elif not same(a, item["expected"]) or not same(b, item["wrong"]) or same(a, b):
            item["status"] = "inconsistent"
        else:
            item["status"] = "confirmed"
            if probes is not None:
                item["probes"] = [[text, *run(text)] for text in probes]
            elif item["line"] in GROUP:
                for key, rows in zip(
                    ("calibration", "test"), split(item["line"], item["input"]), strict=True
                ):
                    item[key] = [[r, *run(" ".join(map(str, r)))] for r in rows]
    return item


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--record", type=Path)
    args = parser.parse_args()
    if args.record and args.record.exists():
        parser.error("choose a new result path")
    if args.fetch:
        args.cache.mkdir(exist_ok=True)
    pairs = list(recover(args.cache, args.fetch))
    if not args.record:
        print(len(pairs), "pinned pairs recovered without execution")
        return
    if platform.system() != "Darwin":
        parser.error("execution requires the macOS sandbox profile")
    with ThreadPoolExecutor(max_workers=3) as pool:
        records = list(pool.map(evaluate, pairs))
    result = {
        "revision": MANIFEST["revision"],
        "python": platform.python_version(),
        "java": subprocess.check_output(["javac", "-version"], text=True).strip(),
        "platform": platform.platform(),
        "records": records,
    }
    print(Counter(x["status"] for x in records))
    with args.record.open("x") as stream:
        json.dump(result, stream, separators=(",", ":"))
        stream.write("\n")


if __name__ == "__main__":
    main()
