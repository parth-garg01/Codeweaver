"""Measure native arm64 and Rosetta x86_64 execution on the same Apple silicon Mac."""

import argparse
import json
import platform
import random
import subprocess
from functools import cache
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from research.optimization import LIBRARIES
from tests.integration.test_language_matrix import RECURSIVE_SOURCES, SOURCES, fixture

from codeweaver.evidence import inspect_manifest
from codeweaver.pipeline import MigrationOptions, run_batch

ARCHES = ("arm64", "x86_64")
PROGRAMS = {"polynomial": LIBRARIES, "loop": SOURCES, "recursive": RECURSIVE_SOURCES}
REPEATS = {"polynomial": 16384, "loop": 512, "recursive": 512}
TRIALS = 8
SIZE = 256
SEED = 241226


@cache
def cases(name):
    # Bound all intermediates to signed int32, including the sum of both squares.
    rng = random.Random(SEED)
    limit = 20_000 if name == "polynomial" else 127
    rows = [(0, 0), (0, -3), (-limit, limit), (limit, -limit)]
    while len(rows) < SIZE:
        row = rng.randint(-limit, limit), rng.randint(-limit, limit)
        if row not in rows:
            rows.append(row)
    return tuple(rows)


def reference(name, x, y):
    """Independent closed forms for these trusted source fixtures."""
    n = abs(x)
    squares = n * (n + 1) * (2 * n + 1) // 6
    if name == "loop":
        return (y if x >= 0 else 0) + squares - 2 * n * y
    if name == "recursive":
        return (-1 if x < 0 else 1) * (squares - 4 * n + (-1) ** n * y)
    if name == "polynomial":
        return x * x + 3 * y * y
    raise ValueError(name)


DRIVER = r"""
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/sysctl.h>
#include <time.h>
#if defined(__aarch64__)
#define ISA "arm64"
#elif defined(__x86_64__)
#define ISA "x86_64"
#else
#error unexpected architecture
#endif
#ifdef __cplusplus
#include "app/mathbox.hpp"
using app::mathbox::score;
#else
#include "app/mathbox.h"
#endif
static const long long rows[][3] = {ROWS};
static const int count = sizeof(rows) / sizeof(rows[0]);

int main(int argc, char **argv) {
    int translated = 0;
    size_t len = sizeof translated;
    if (sysctlbyname("sysctl.proc_translated", &translated, &len, NULL, 0) != 0
        && errno != ENOENT) return 2;
    int repeats = argc == 2 ? atoi(argv[1]) : 0;
    for (int i = 0; i < count; ++i) {
        if (score(rows[i][0], rows[i][1]) != rows[i][2]) {
            fprintf(stderr, "oracle mismatch at row %d\n", i);
            return 3;
        }
    }
    long long checksum = 0;
    unsigned long long start = clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW);
    for (int r = 0; r < repeats; ++r)
        for (int i = 0; i < count; ++i)
            checksum += score(rows[i][0], rows[i][1]);
    unsigned long long elapsed = clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW) - start;
    printf("%s %d %d %lld %llu\n", ISA, translated, count, checksum, elapsed);
    return 0;
}
"""


def command(*args, cwd=None):
    return subprocess.check_output(args, cwd=cwd, text=True, timeout=60).strip()


def compile_pair(folder, name, target):
    cpp = target == "cpp"
    lang = "cpp" if cpp else "c"
    driver = f"driver.{lang}"
    rows = ",".join(f"{{{x},{y},{reference(name, x, y)}}}" for x, y in cases(name))
    (folder / driver).write_text(DRIVER.replace("ROWS", rows))
    for arch in ARCHES:
        command(
            "c++" if cpp else "cc",
            "-std=c++20" if cpp else "-std=c11",
            "-O2",
            "-arch",
            arch,
            "-Isrc",
            driver,
            f"src/app/mathbox.{lang}",
            "-o",
            arch,
            cwd=folder,
        )


def parse(raw, name, arch, repeats):
    isa, translated, count, checksum, elapsed = raw.split()
    if (isa, translated) != (arch, "1" if arch == "x86_64" else "0"):
        raise ValueError(f"unexpected execution mode: {raw}")
    expected = sum(reference(name, x, y) for x, y in cases(name)) * repeats
    if int(count) != SIZE or int(checksum) != expected or (repeats and int(elapsed) <= 0):
        raise ValueError(f"invalid execution: {raw}")
    return int(elapsed)


def prepare(root):
    for name, programs in PROGRAMS.items():
        for source in programs:
            base = root / name / source
            src, dst = base / "src", base / "dst"
            fixture(src, source, programs)
            targets = [t for t in ("c", "cpp") if t != source]
            runs = run_batch(
                src, dst, targets, MigrationOptions(run_validation=False), source_language=source
            )
            for target in targets:
                folder = dst / target
                report = runs[target].report
                if report.errors or report.unsupported_total or report.counts.translated != 1:
                    raise ValueError(f"failed translation: {name} {source} to {target}")
                files = inspect_manifest(src, folder)["outputs"]
                compile_pair(folder, name, target)
                for arch in ARCHES:
                    parse(command(folder / arch), name, arch, 0)
                yield folder, {"name": name, "source": source, "target": target, "outputs": files}


def measure(folder, record, rng):
    order = list(ARCHES) * (TRIALS // 2)
    rng.shuffle(order)
    name = record["name"]
    repeats = REPEATS[name]
    trials = []
    for first in order:
        trial = {"first": first}
        for arch in ARCHES if first == ARCHES[0] else reversed(ARCHES):
            raw = command(folder / arch, str(repeats))
            trial[arch] = parse(raw, name, arch, repeats)
        trials.append(trial)
    return {
        **record,
        "calls": repeats * SIZE,
        "trialsNs": trials,
        "medianPairedRatio": median(t["x86_64"] / t["arm64"] for t in trials),
    }


def audit(data):
    metadata = data["metadata"]
    if (
        metadata["rows"] != SIZE
        or metadata["seed"] != SEED
        or metadata["trials"] != TRIALS
        or metadata["execution"] != {"arm64": "native", "x86_64": "Rosetta"}
    ):
        raise ValueError("wrong architecture protocol")
    expected = [
        (name, source, target)
        for name, programs in PROGRAMS.items()
        for source in programs
        for target in ("c", "cpp")
        if source != target
    ]
    rng = random.Random(SEED)
    rng.shuffle(expected)
    for row, key in zip(data["measurements"], expected, strict=True):
        if (row["name"], row["source"], row["target"]) != key or row["calls"] != SIZE * REPEATS[
            key[0]
        ]:
            raise ValueError("invalid workload or route")
        order = list(ARCHES) * (TRIALS // 2)
        rng.shuffle(order)
        ratios = []
        for trial, first in zip(row["trialsNs"], order, strict=True):
            if trial["first"] != first or any(
                type(trial[a]) is not int or trial[a] <= 0 for a in ARCHES
            ):
                raise ValueError("invalid trial order or time")
            ratios.append(trial["x86_64"] / trial["arm64"])
        if row["medianPairedRatio"] != median(ratios):
            raise ValueError("invalid paired median")


def summarize(records):
    for name in PROGRAMS:
        subset = [row for row in records if row["name"] == name]
        ratios = [row["medianPairedRatio"] for row in subset]
        print(name, "route median, min, max", median(ratios), min(ratios), max(ratios))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--record", type=Path, help="time the binaries and save to a new file")
    options.add_argument("--audit", type=Path, help="check saved measurements without compiling")
    args = parser.parse_args()
    if args.audit:
        data = json.loads(args.audit.read_bytes())
        audit(data)
        summarize(data["measurements"])
        return
    if args.record and args.record.exists():
        parser.error("choose a new file")
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        parser.error("requires native arm64 Python on macOS with Rosetta")
    metadata = {
        "revision": command("git", "rev-parse", "HEAD"),
        "host": platform.platform(),
        "cpu": command("sysctl", "-n", "machdep.cpu.brand_string"),
        "compiler": command("cc", "--version").splitlines()[0],
        "cppCompiler": command("c++", "--version").splitlines()[0],
        "python": platform.python_version(),
        "seed": SEED,
        "rows": SIZE,
        "trials": TRIALS,
        "execution": {"arm64": "native", "x86_64": "Rosetta"},
    }
    with TemporaryDirectory() as tmp:
        plans = list(prepare(Path(tmp)))
        print(
            f"{len(plans)} translations verified on both architectures, {SIZE} inputs each",
            flush=True,
        )
        if args.record:
            rng = random.Random(SEED)
            rng.shuffle(plans)
            records = [measure(folder, plan, rng) for folder, plan in plans]
            data = {"metadata": metadata, "measurements": records}
            audit(data)
            with args.record.open("x") as stream:
                json.dump(data, stream, indent=2)
                stream.write("\n")
            summarize(records)


if __name__ == "__main__":
    main()
