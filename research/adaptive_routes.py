"""Exercise adaptive generation, reuse and invalidation across all ordered pairs."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from research.replay import PROGRAMS, fixture

from codeweaver.evidence import MANIFEST, encode
from codeweaver.pipeline import MigrationOptions, run_batch
from codeweaver.probes import verify
from codeweaver.validation import ExecutionPolicy


def pair(root, out, altered, cache, domain):
    policy = ExecutionPolicy(allow_tests=True)
    typed = domain == "binary64"
    cold = verify(
        root,
        out,
        policy,
        "score",
        generate_cases=True,
        adaptive_budget=4,
        observe_types=typed,
        incremental=cache,
    )
    original = json.loads((out / MANIFEST).read_bytes())
    cases = original["witness"]["cases"]
    warm = verify(root, out, policy, incremental=cache)
    # Use a second translation of an edited function as a deliberately
    # incompatible candidate against the original source, in temporary trees.
    path = altered / MANIFEST
    data = json.loads(path.read_bytes())
    data["inputs"] = original["inputs"]
    path.write_text(encode(data))
    changed = verify(root, altered, policy, "score", cases, observe_types=typed, incremental=cache)
    results = (cold, warm, changed)
    outcomes = [r["behavior"] for r in results]
    reuse = [[r["incremental"][s]["hits"] for s in ("source", "target")] for r in results]
    if (
        len(cases) != 4
        or outcomes != ["matched", "matched", "different"]
        or reuse != [[0, 0], [4, 4], [4, 0]]
        or "certificate" not in original["witness"]
        or "certificate" in json.loads(path.read_bytes())["witness"]
    ):
        raise RuntimeError((domain, data["source"], data["target"], cases, outcomes, reuse))
    return {
        "domain": domain,
        "source": data["source"],
        "target": data["target"],
        "cases": cases,
        "outcomes": outcomes,
        "reusedBySide": reuse,
        "changedRows": len(changed["mismatches"]),
    }


def evaluate(folder):
    for domain in ("integer", "binary64"):
        original, edited = PROGRAMS[domain]
        for source in original:
            base = folder / domain / source
            targets = [t for t in original if t != source]
            for name, programs in (("original", original), ("changed", edited)):
                root = base / name / "lib"
                fixture(root, source, programs)
                run_batch(
                    root,
                    base / name / "out",
                    targets,
                    MigrationOptions(run_validation=False),
                    source_language=source,
                )
            for target in targets:
                yield pair(
                    base / "original/lib",
                    base / "original/out" / target,
                    base / "changed/out" / target,
                    base / "cache" / target,
                    domain,
                )


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        for record in evaluate(Path(tmp)):
            print(json.dumps(record, separators=(",", ":")), flush=True)
