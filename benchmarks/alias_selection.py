"""Equal-budget comparison for sharing-dependent stale reads on four targets.

Each program gets one control plus one intervention per strategy. We execute
the union of the cases once, then score each strategy on just its own cases.
The uniform expectation enumerates all six choices, without random sampling.
"""

import json
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from codeweaver.alias_probes import select
from codeweaver.evidence import MANIFEST, encode
from codeweaver.observations import signature
from codeweaver.pipeline import MigrationOptions, run_batch
from codeweaver.probes import verify
from codeweaver.validation import ExecutionPolicy

TARGETS = ["c", "cpp", "java", "typescript"]
HEADER = "def subject(a: list[int], b: list[int], c: list[int], d: list[int]) -> int:\n"
# The altered implementation caches a read before a potentially aliasing write.
# Include masked differences and unrelated writes that compete for priority.
WORKLOADS = [
    ("a.append(1)", "len(b)"),
    ("d.append(1)", "len(c)"),
    ("b.append(1)", "len(c) - len(d)"),
    ("c.append(2)", "len(d) - len(a)"),
    ("d[0] = 9", "b[0]"),
    ("b[0] = 9", "c[0] - a[0]"),
    ("a.append(1)\n    d[0] = 9", "c[0]"),
    ("a[0] = 9\n    c.append(1)", "len(d)"),
]
PAIRS = list(combinations(range(4), 2))


def cases():
    control = [[4], [4], [4], [4]]
    rows = [control]
    for a, b in PAIRS:
        row = control.copy()
        row[b] = {"ref": a}
        rows.append(row)
    rows.append([[4], {"ref": 0}, {"ref": 0}, {"ref": 0}])
    rows.append([[3], [5], [7], [9]])
    return rows


def main():
    trusted = ExecutionPolicy(allow_tests=True)
    hits = {
        "ranked": 0.0,
        "orderOnly": 0.0,
        "firstPair": 0.0,
        "uniformPair": 0.0,
        "allShared": 0.0,
        "valuesOnly": 0.0,
    }
    elapsed = []
    with TemporaryDirectory() as tmp:
        for i, (writes, read) in enumerate(WORKLOADS):
            root = Path(tmp) / str(i)
            src, altered = root / "src", root / "altered"
            src.mkdir(parents=True)
            altered.mkdir()
            program = src / "lib.py"
            program.write_text(HEADER + f"    {writes}\n    return {read}\n")
            (altered / "lib.py").write_text(
                HEADER + f"    earlier = {read}\n    {writes}\n    return earlier\n"
            )
            spec = signature(program, "subject")
            rows = cases()
            start = perf_counter_ns()
            first = select(program, "subject", spec, rows[:1], budget=1)["added"][0]
            elapsed.append(perf_counter_ns() - start)
            selected = rows.index(first)
            lexical = rows.index(
                select(program, "subject", spec, rows[:1], budget=1, match_effects=False)["added"][
                    0
                ]
            )
            for folder, dest in ((src, "reference"), (altered, "mutant")):
                run_batch(folder, root / dest, TARGETS, MigrationOptions(run_validation=False))
            for target in TARGETS:
                reference = root / "reference" / target
                candidate = root / "mutant" / target
                good = verify(src, reference, trusted, "subject", rows, observe_types=True)
                if good["behavior"] != "matched":
                    raise ValueError(f"unmodified translation failed: {target} {i} {good}")
                path = candidate / MANIFEST
                data = json.loads(path.read_bytes())
                data["inputs"] = json.loads((reference / MANIFEST).read_bytes())["inputs"]
                path.write_text(encode(data))
                bad = verify(src, candidate, trusted, "subject", rows, observe_types=True)
                failed = {x["case"] for x in bad["mismatches"]}
                if 0 in failed or not failed:
                    raise ValueError(f"invalid fault fixture: {target} {i}")
                hits["ranked"] += selected in failed
                hits["orderOnly"] += lexical in failed
                hits["firstPair"] += 1 in failed
                hits["uniformPair"] += sum(j in failed for j in range(1, 7)) / 6
                hits["allShared"] += 7 in failed
                hits["valuesOnly"] += 8 in failed
                print(
                    json.dumps(
                        {
                            "program": i,
                            "target": target,
                            "selected": selected,
                            "failed": sorted(failed),
                        }
                    ),
                    flush=True,
                )
    print(
        json.dumps(
            {
                "programs": len(WORKLOADS),
                "targets": len(TARGETS),
                "hits": hits,
                "selectionNs": elapsed,
            }
        )
    )


if __name__ == "__main__":
    main()
