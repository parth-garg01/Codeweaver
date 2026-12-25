"""Freeze additional CoTran pairs before running the discovery study on macOS."""

import argparse
import ast
import hashlib
import json
import platform
import re
import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from random import Random

from research.external.__main__ import evaluate
from research.external.corpus import MANIFEST, archive, restore, same

LOCK = Path(__file__).with_name("expanded.json")
SEED = 241226


def pool(text, line):
    prefix, _, tail = text.rpartition("\n")
    nums = [int(x) for x in tail.split()]
    rng = Random(SEED + line)
    rows = []
    for _ in range(256):
        row = nums.copy()
        row[rng.randrange(len(row))] = rng.randint(1, 32)
        if row != nums and row not in rows:
            rows.append(row)
        if len(rows) == 16:
            break
    if len(rows) != 16:
        raise ValueError("short pool")
    return [(prefix + "\n" if prefix else "") + " ".join(map(str, row)) for row in rows]


def eligible(py, java):
    if re.search(
        r"File|Runtime|Thread|Process|Socket|java\.net|\\u|reflect|\.exit|loadLibrary",
        "".join(java.split()),
    ):
        return False
    if not re.search(r"\bclass\s+\w+", java) or " main " not in java:
        return False
    try:
        tree = ast.parse(py)
    except SyntaxError:
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import | ast.ImportFrom):
            allowed = {"math", "sys", "collections", "itertools", "functools", "bisect", "heapq"}
            if isinstance(node, ast.ImportFrom):
                if node.module not in allowed:
                    return False
            elif any(n.name not in allowed for n in node.names):
                return False
        if isinstance(node, ast.Name) and node.id in {
            "exec",
            "eval",
            "open",
            "globals",
            "vars",
            "__import__",
            "getattr",
            "compile",
            "breakpoint",
        }:
            return False
        if isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            return False
    return True


def choose(root, *, remaining=False):
    files = dict(archive(root, False))
    ids = files["test.java-python.id"].splitlines()
    prior = {r["task"] for r in MANIFEST["items"]}
    options = []
    for log, text in files.items():
        if not log.endswith(".results"):
            continue
        source = log.split("-")[1]
        sources = files[f"test.java-python.{source}"].splitlines()
        for entry in text.split("---> lineNum: ")[1:]:
            if "DIDN'T MATCH" not in entry:
                continue
            line = int(entry.splitlines()[0])
            task = entry.splitlines()[1].split()[-1]
            if (
                task in prior
                or task != ids[line - 1].strip()
                or not task.startswith(("codeforces_", "atcoder_", "aizu_"))
            ):
                continue
            header, _, body = entry.partition("---> outputs:\n")
            text_input = header.partition("---> inputs:\n")[2].strip()
            if (
                not re.fullmatch(r"\d+(?:[ \n]+\d+){0,11}", text_input)
                or max(map(int, text_input.split())) > 1000
            ):
                continue
            raw, _, console = body.partition("---> console_out:\n")
            answer, _, target = raw.partition("\n\n")
            bad = console.partition("DIDN'T MATCH")[0].strip()
            target = target.strip()
            if (
                not bad
                or not answer
                or not target
                or max(len(answer), len(bad)) > 55
                or same(answer, bad)
            ):
                continue
            if re.search("ENCOUNTERED|EXCEPTION|TIMEOUT|ERROR|SYNTACTIC|COMPILATION", bad):
                continue
            try:
                src = restore(sources[line - 1], source)
            except ValueError:
                continue
            if len(src) + len(target) > 2200 or not eligible(
                *((src, target) if source == "python" else (target, src))
            ):
                continue
            options.append(
                {
                    "task": task,
                    "line": line,
                    "log": log,
                    "source": source,
                    "input": text_input,
                    "expected": answer.strip(),
                    "wrong": bad,
                    "original": src,
                    "translation": target,
                }
            )
    chosen = {}
    for item in sorted(
        options, key=lambda x: (len(x["original"]) + len(x["translation"]), x["line"], x["log"])
    ):
        chosen.setdefault(item["task"], item)
    if len(chosen) < 110:
        raise ValueError(f"only {len(chosen)} eligible problems")
    ordered = list(chosen.values())
    return ordered[110:] if remaining else ordered[:110]


def lock(pairs):
    return [
        {
            "line": r["line"],
            "task": r["task"],
            "log": r["log"],
            "digest": hashlib.sha256(
                json.dumps([r, pool(r["input"], r["line"])], sort_keys=True).encode()
            ).hexdigest(),
        }
        for r in pairs
    ]


def trial(r):
    result = evaluate(r, pool(r["input"], r["line"]))
    for pair in [result.get("observed", []), *(p[1:] for p in result.get("probes", []))]:
        for side in pair:
            if isinstance(side, dict):
                side.pop("diagnostic", None)
    result.pop("diagnostic", None)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--record", type=Path)
    parser.add_argument("--remaining", action="store_true", help="use the disjoint follow-up panel")
    args = parser.parse_args()
    pairs = choose(args.cache, remaining=args.remaining)
    manifest = LOCK.with_name("remaining.json") if args.remaining else LOCK
    identities = lock(pairs)
    if not args.record:
        print(json.dumps(identities, indent=2))
        return
    if (
        identities != json.loads(manifest.read_bytes())
        or args.record.exists()
        or platform.system() != "Darwin"
    ):
        parser.error("require exact frozen inputs, macOS isolation and a new result path")
    with ThreadPoolExecutor(max_workers=3) as pool_exec:
        records = list(pool_exec.map(trial, pairs))
    print(Counter(r["status"] for r in records))
    with args.record.open("x") as stream:
        json.dump(
            {
                "revision": MANIFEST["revision"],
                "python": platform.python_version(),
                "java": subprocess.check_output(["javac", "-version"], text=True).strip(),
                "records": records,
            },
            stream,
            separators=(",", ":"),
        )
        stream.write("\n")


if __name__ == "__main__":
    main()
