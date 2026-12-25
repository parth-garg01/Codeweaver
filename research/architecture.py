"""Measure native C/C++ execution or pair arm64 and Rosetta on an Apple silicon Mac."""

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
#ifndef __APPLE__
#define _POSIX_C_SOURCE 200809L
#endif
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#ifdef __APPLE__
#include <sys/sysctl.h>
#endif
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

static unsigned long long now_ns(void) {
#ifdef __APPLE__
    return clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW);
#else
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) exit(4);
    return 1000000000ULL * t.tv_sec + t.tv_nsec;
#endif
}

int main(int argc, char **argv) {
    int translated = 0;
#ifdef __APPLE__
    size_t len = sizeof translated;
    if (sysctlbyname("sysctl.proc_translated", &translated, &len, NULL, 0) != 0
        && errno != ENOENT) return 2;
#endif
    int repeats = argc == 2 ? atoi(argv[1]) : 0;
    for (int i = 0; i < count; ++i) {
        if (score(rows[i][0], rows[i][1]) != rows[i][2]) {
            fprintf(stderr, "oracle mismatch at row %d\n", i);
            return 3;
        }
    }
    long long checksum = 0;
    unsigned long long start = now_ns();
    for (int r = 0; r < repeats; ++r)
        for (int i = 0; i < count; ++i)
            checksum += score(rows[i][0], rows[i][1]);
    unsigned long long elapsed = now_ns() - start;
    printf("%s %d %d %lld %llu\n", ISA, translated, count, checksum, elapsed);
    return 0;
}
"""


def command(*args, cwd=None):
    return subprocess.check_output(args, cwd=cwd, text=True, timeout=60).strip()


def compile_pair(folder, name, target, native=None):
    cpp = target == "cpp"
    lang = "cpp" if cpp else "c"
    driver = f"driver.{lang}"
    rows = ",".join(f"{{{x},{y},{reference(name, x, y)}}}" for x, y in cases(name))
    (folder / driver).write_text(DRIVER.replace("ROWS", rows))
    for arch in (native,) if native else ARCHES:
        command(
            "c++" if cpp else "cc",
            "-std=c++20" if cpp else "-std=c11",
            "-O2",
            *([] if native else ["-arch", arch]),
            "-Isrc",
            driver,
            f"src/app/mathbox.{lang}",
            "-o",
            arch,
            cwd=folder,
        )


def parse(raw, name, arch, repeats, *, native=False):
    isa, translated, count, checksum, elapsed = raw.split()
    if (isa, translated) != (arch, "1" if arch == "x86_64" and not native else "0"):
        raise ValueError(f"unexpected execution mode: {raw}")
    expected = sum(reference(name, x, y) for x, y in cases(name)) * repeats
    if int(count) != SIZE or int(checksum) != expected or (repeats and int(elapsed) <= 0):
        raise ValueError(f"invalid execution: {raw}")
    return int(elapsed)


def prepare(root, native=None):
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
                compile_pair(folder, name, target, native)
                for arch in (native,) if native else ARCHES:
                    parse(command(folder / arch), name, arch, 0, native=bool(native))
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


def measure_native(folder, record, arch):
    name = record["name"]
    repeats = REPEATS[name]
    times = [
        parse(command(folder / arch, str(repeats)), name, arch, repeats, native=True)
        for _ in range(TRIALS)
    ]
    return {**record, "calls": repeats * SIZE, "trialsNs": times, "medianNs": median(times)}


def audit(data):
    metadata = data["metadata"]
    single = metadata["execution"] in ({"arm64": "native"}, {"x86_64": "native"})
    if (
        metadata["rows"] != SIZE
        or metadata["seed"] != SEED
        or metadata["trials"] != TRIALS
        or (not single and metadata["execution"] != {"arm64": "native", "x86_64": "Rosetta"})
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
        if single:
            times = row["trialsNs"]
            if len(times) != TRIALS or any(type(t) is not int or t <= 0 for t in times):
                raise ValueError("invalid native trials")
            if row["medianNs"] != median(times):
                raise ValueError("invalid native median")
            continue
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
        if "medianNs" in subset[0]:
            print(name, "median route ns/call", median(r["medianNs"] / r["calls"] for r in subset))
            continue
        ratios = [row["medianPairedRatio"] for row in subset]
        print(name, "route median, min, max", median(ratios), min(ratios), max(ratios))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--record", type=Path, help="time the binaries and save to a new file")
    options.add_argument("--audit", type=Path, help="check saved measurements without compiling")
    parser.add_argument("--native", action="store_true", help="single host ISA on Linux or macOS")
    args = parser.parse_args()
    if args.audit:
        data = json.loads(args.audit.read_bytes())
        audit(data)
        summarize(data["measurements"])
        return
    if args.record and args.record.exists():
        parser.error("choose a new file")
    native = None
    if args.native:
        native = platform.machine().replace("aarch64", "arm64")
        if native not in ARCHES or platform.system() not in ("Linux", "Darwin"):
            parser.error("requires Linux or macOS on arm64 or x86_64")
    elif platform.system() != "Darwin" or platform.machine() != "arm64":
        parser.error("requires native arm64 Python on macOS with Rosetta")
    metadata = {
        "revision": command("git", "rev-parse", "HEAD"),
        "host": platform.platform(),
        "cpu": command("sysctl", "-n", "machdep.cpu.brand_string")
        if platform.system() == "Darwin"
        else next(
            (
                s.split(":", 1)[1].strip()
                for s in Path("/proc/cpuinfo").read_text().splitlines()
                if s.startswith("model name")
            ),
            platform.machine(),
        ),
        "compiler": command("cc", "--version").splitlines()[0],
        "cppCompiler": command("c++", "--version").splitlines()[0],
        "python": platform.python_version(),
        "seed": SEED,
        "rows": SIZE,
        "trials": TRIALS,
        "execution": {native: "native"} if native else {"arm64": "native", "x86_64": "Rosetta"},
    }
    with TemporaryDirectory() as tmp:
        plans = list(prepare(Path(tmp), native))
        print(
            f"{len(plans)} translations verified on {native or 'both architectures'}, {SIZE} inputs each",
            flush=True,
        )
        if args.record:
            rng = random.Random(SEED)
            rng.shuffle(plans)
            records = [
                measure_native(folder, plan, native) if native else measure(folder, plan, rng)
                for folder, plan in plans
            ]
            data = {"metadata": metadata, "measurements": records}
            audit(data)
            with args.record.open("x") as stream:
                json.dump(data, stream, indent=2)
                stream.write("\n")
            summarize(records)


if __name__ == "__main__":
    main()
