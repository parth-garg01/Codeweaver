"""RQ2 cross-check. Compile one systematically sampled expression per direction."""

import ast
import json
from itertools import permutations
from pathlib import Path
from tempfile import TemporaryDirectory

from benchmarks.binary64_matrix import fixture, libraries
from research.probes import HERE, N, corpus, pool, score

from codeweaver.evidence import MANIFEST, encode
from codeweaver.pipeline import MigrationOptions, run_batch
from codeweaver.probes import verify
from codeweaver.validation import ExecutionPolicy


def replace_root(expr):
    node = ast.parse(expr, mode="eval").body
    if not isinstance(node, ast.BinOp):
        raise ValueError("missing binary operator")
    node.op = ast.Sub() if isinstance(node.op, ast.Add) else ast.Add()
    return ast.unparse(node)


def translate(folder, source, target, expr):
    root, out = folder / "lib", folder / "out"
    programs = {k: p.replace("x * y", expr) for k, p in libraries("*").items()}
    fixture(root, source, programs)
    report = run_batch(
        root, out, [target], MigrationOptions(run_validation=False), source_language=source
    )[target].report
    if report.errors or report.unsupported_total or report.counts.translated != 1:
        raise RuntimeError(f"translation failed for {source}->{target}: {expr}")
    return root, out / target


def check_pair(folder, source, target, expr, expected, selected):
    root, clean = translate(folder / "original", source, target, expr)
    _, mutant = translate(folder / "altered", source, target, replace_root(expr))
    clean_data = json.loads((clean / MANIFEST).read_bytes())
    path = mutant / MANIFEST
    data = json.loads(path.read_bytes())
    # Compare the altered output against the unchanged input in this temporary fixture.
    data["inputs"] = clean_data["inputs"]
    path.write_text(encode(data))
    policy = ExecutionPolicy(allow_tests=True)
    cases = [list(row) for row in pool()]
    for out in (clean, mutant):
        verify(root, out, policy, "score", cases, observe_types=True)
    good, bad = (json.loads((out / MANIFEST).read_bytes())["witness"] for out in (clean, mutant))
    clean_values = [["Fnan" if v == "7ff8000000000000" else "F" + v] for _, _, v in expected]
    if good["sourceValues"] != clean_values or bad["sourceValues"] != clean_values:
        raise RuntimeError("source disagreed with C evaluator")
    changed = [i for i, (_, mask, _) in enumerate(expected) if mask & (1 << 24)]

    def failed(witness):
        return [i for i, v in enumerate(witness["targetValues"]) if v != clean_values[i]]

    return {
        "pair": source + "->" + target,
        "cleanFailures": failed(good),
        "predictedChanges": len(changed),
        "observedChanges": len(failed(bad)),
        "disagreements": sorted(set(changed) ^ set(failed(bad))),
        "guidedDetected": bool(set(selected) & set(failed(bad))),
    }


def main():
    rows = [json.loads(line) for line in (HERE / "results/programs.jsonl").read_text().splitlines()]
    pairs = list(permutations(libraries("*"), 2))
    indexes = list(range(0, N, N // len(pairs)))
    programs = list(corpus())[:: N // len(pairs)]
    records = []
    with TemporaryDirectory() as tmp:
        for i, (src, dst), (expr, _), expected in zip(
            indexes, pairs, programs, score(programs, pool(), Path(tmp)), strict=True
        ):
            if rows[i]["expr"] != expr:
                raise ValueError("regenerate the study data first")
            result = check_pair(Path(tmp) / str(i), src, dst, expr, expected, rows[i]["selected"])
            records.append({"program": i, **result})
            print(records[-1], flush=True)
    (HERE / "results/toolchains.json").write_text(json.dumps(records, indent=2) + "\n")
    if any(r["cleanFailures"] or r["disagreements"] for r in records):
        raise SystemExit("inspect translation or prediction discrepancies")


if __name__ == "__main__":
    main()
