"""Race input generators against the same warmed, real translation pairs."""

import argparse
import json
import platform
import subprocess
import sys
from contextlib import ExitStack
from importlib.metadata import version
from pathlib import Path
from random import Random
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from .build import build
from .corpus import DEFECTS
from .drivers import channel, execute

LIMIT_NS = 25_000_000
METHODS = ("codeweaver", "shuffled", "hypothesis", "fast-check")
SEEDS = range(241226, 241238)


def trial(worker, config, order, source, target, clock=perf_counter_ns):
    indices = []
    hit = False
    started = clock()
    index = worker(config)
    while index is not None:
        if type(index) is not int or not 0 <= index < len(order):
            raise ValueError("invalid generator index")
        elapsed = clock() - started
        if elapsed < LIMIT_NS:
            row = order[index]
            indices.append(row)
            mismatch = source(row) != target(row)
            elapsed = clock() - started
            hit = mismatch and elapsed <= LIMIT_NS
        if elapsed >= LIMIT_NS or hit:
            if worker(False) is not None:
                raise ValueError("generator failed to stop")
            break
        index = worker(True)
    else:
        elapsed = clock() - started
    return {"rows": indices, "hit": hit, "elapsedNs": elapsed, "overdue": elapsed > LIMIT_NS}


def generators(stack, package):
    workers = {}
    for name in METHODS:
        command = [sys.executable, "-m", "research.comparison.generator", name]
        if name == "fast-check":
            command = [
                "node",
                str(Path(__file__).with_name("generator.mjs")),
                str(package / "lib/fast-check.js"),
            ]
        worker = stack.enter_context(channel(command))
        # Start worker and exercise its proposal protocol on an unrelated input.
        if (
            worker({"seed": 0, "function": "warmup", "rows": [[0], [1]]}) not in (0, 1)
            or worker(False) is not None
        ):
            raise ValueError(f"{name} warmup failed")
        workers[name] = worker
    return workers


def compare(root, defect, workers):
    folder = root / defect.function
    parent = build(folder, defect)
    indices = range(len(defect.rows))
    with execute(folder / "source", defect, defect.source) as source:
        expected = [source(i) for i in indices]
        for target in defect.targets:
            with execute(folder / "after" / target, defect, target) as fixed:
                if [fixed(i) for i in indices] != expected:
                    raise ValueError(f"unresolved regression {target} {defect.function}")
            with execute(folder / "before" / target, defect, target) as original:
                differing = [i for i in indices if original(i) != expected[i]]
                if not differing:
                    raise ValueError(f"missing regression {target} {defect.function}")
                records = []
                for offset, seed in enumerate(SEEDS):
                    order = list(indices)
                    Random(seed).shuffle(order)
                    config = {
                        "seed": seed,
                        "rows": [defect.rows[i] for i in order],
                        "target": target,
                        "function": defect.function,
                    }
                    shift = offset % len(METHODS)
                    for method in METHODS[shift:] + METHODS[:shift]:
                        result = trial(workers[method], config, order, source, original)
                        records.append({"method": method, "seed": seed, **result})
            yield {
                "source": defect.source,
                "target": target,
                "function": defect.function,
                "parent": parent,
                "fix": defect.fixed,
                "differentRows": differing,
                "fixedMatches": len(expected),
                "trials": records,
            }


def summarize(routes):
    summary = {}
    for name in METHODS:
        records = [row for route in routes for row in route["trials"] if row["method"] == name]
        hits = [r for r in records if r["hit"]]
        summary[name] = {
            "detections": len(hits),
            "trials": len(records),
            "overdue": sum(r["overdue"] for r in records),
            "medianHitNs": median(r["elapsedNs"] for r in hits) if hits else None,
            "calls": sum(len(r["rows"]) for r in records),
        }
    return summary


def environment(package):
    def command(*args):
        return subprocess.check_output(args, text=True, stderr=subprocess.STDOUT).splitlines()[0]

    return {
        "revision": command("git", "rev-parse", "HEAD"),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "hypothesis": version("hypothesis"),
        "fast-check": json.loads((package / "package.json").read_text())["version"],
        "node": command("node", "--version"),
        "tsc": command("tsc", "--version"),
        "javac": command("javac", "-version"),
        "cc": command("cc", "--version"),
        "c++": command("c++", "--version"),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path, help="installed fast-check package directory")
    parser.add_argument("output", type=Path, help="new result file")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("choose a new output path")
    package = args.package.resolve()
    metadata = environment(package)
    with TemporaryDirectory() as tmp, ExitStack() as stack:
        workers = generators(stack, package)
        routes = [route for defect in DEFECTS for route in compare(Path(tmp), defect, workers)]
    summary = summarize(routes)
    record = {"environment": metadata, "limitNs": LIMIT_NS, "summary": summary, "routes": routes}
    with args.output.open("x") as out:
        json.dump(record, out, separators=(",", ":"))
        out.write("\n")
    print(json.dumps(summary, indent=2))
