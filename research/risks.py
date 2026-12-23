"""RQ1 development evaluation. Run PYTHONPATH=src:. python3 research/risks.py.

The same generator drives both the pinned baseline and the working checkout.
The labels below specify review obligations, never observed behavioral defects.
"""

import argparse
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from codeweaver import semantic_risks
from codeweaver.evidence import MANIFEST
from codeweaver.pipeline import MigrationOptions, run_batch

BASELINE = "f8637e9068b8fbaccddc927f9dd4c5347f83b5f1"
SUFFIX = {"c": "c", "cpp": "cpp", "java": "java", "typescript": "ts", "python": "py"}
# Each example is one logical program, even where it has five source renderings.
# An empty label list is a negative for every rule. The final row is a syntax control.
COMMON = {
    "pass": ("int", ["return x"], ""),
    "copy": ("int", ["z = x", "return z"], ""),
    "subtract": ("int", ["return x - y"], "integer"),
    "negate": ("int", ["return -x"], "integer"),
    "product": ("int", ["return (x + y) * y"], "integer"),
    "update": ("int", ["x += y", "return x"], "integer"),
    "fp_product": ("float", ["return x * y"], "float"),
    "fp_offset": ("float", ["return x + 1.25"], "float"),
    "fp_copy": ("float", ["z = x", "return z"], "float"),
    "fp_negate": ("float", ["return -x"], "float"),
    "fp_update": ("float", ["x *= y", "return x"], "float"),
    "malformed": ("int", ["return x +"], "reject"),
}
# Additional examples exercise Python input constructs beyond the portable subset.
PYTHON = {
    "round": ("x: float", "return round(x)", "float rounding-ties"),
    "no_round": ("x: float", "return int(x)", "float"),
    "division": ("x: int, y: int", "return x / y", "float"),
    "mixed": ("x: float, y: int", "return x + y * y", "integer float"),
    "power": ("x: int", "return x ** 3", "integer"),
    "text": ("x: str", "return x + x", ""),
    "text_copy": ("x: str", "y = x\nreturn y", ""),
    "repeat": ("x: str", "return x * 2", ""),
    "list_alias": ("xs: list[int]", "ys = xs\nreturn len(ys)", "alias"),
    "slice_copy": ("xs: list[int]", "ys = xs[:]\nreturn len(ys)", ""),
    "list_read": ("xs: list[int]", "return xs[0]", ""),
    "list_append": ("xs: list[int]", "xs.append(1)\nreturn len(xs)", "mutation-visibility"),
    "list_sort": ("xs: list[int]", "xs.sort()\nreturn xs[0]", "mutation-visibility"),
    "list_inplace": ("xs: list[int]", "xs += [1]\nreturn len(xs)", "mutation-visibility"),
    "list_update": ("xs: list[int]", "xs[0] += 1\nreturn xs[0]", "integer mutation-visibility"),
    "list_store": ("xs: list[int]", "xs[0] = 1\nreturn xs[0]", "mutation-visibility"),
    "dict_change": (
        "d: dict[int, int]",
        "a = d\na[1] = 2\nreturn len(d)",
        "alias mutation-visibility",
    ),
    "set_change": ("s: set[int]", "s.discard(1)\nreturn len(s)", "mutation-visibility"),
    "raise": ("x: int", "if x:\n    raise ValueError('x')\nreturn x", "exception"),
    "recover": (
        "xs: list[int]",
        "try:\n    return xs[0]\nexcept IndexError:\n    return 0",
        "exception",
    ),
    "await": ("x: int", "return await identity(x)", "scheduling-and-cancellation"),
}
RULES = (
    "wrap32-emulation",
    "requires-bounded-int32",
    "possible-binary64-integer-loss",
    "possible-int64-overflow",
    "floating-point-precision",
    "rounding-ties",
    "no-exception-handlers",
    "exception-identity",
    "scheduling-and-cancellation",
    "possible-reference-copy",
    "possible-alias",
    "mutation-visibility",
)


def labels(tags: str, source: str, target: str) -> set[str]:
    integer = {
        "java": "wrap32-emulation",
        "python": "possible-binary64-integer-loss"
        if target == "typescript"
        else "possible-int64-overflow",
    }.get(source, "requires-bounded-int32")
    rules = {
        "integer": integer,
        "float": "floating-point-precision",
        "alias": "possible-reference-copy" if target == "cpp" else "possible-alias",
        "exception": "no-exception-handlers" if target == "c" else "exception-identity",
    }
    return {rules.get(tag, tag) for tag in tags.split()}


def programs(source: str):
    for name, (kind, lines, tags) in COMMON.items():
        fp = kind == "float"
        if source == "python":
            code = f"def score(x: {kind}, y: {kind}) -> {kind}:\n    " + "\n    ".join(lines)
        elif source == "typescript":
            code = "// codeweaver: binary64\n" if fp else ""
            body = "; ".join(lines).replace("z =", "let z: number =")
            code += f"export function score(x: number, y: number): number {{ {body}; }}"
        else:
            t = "double" if fp else "int"
            body = "; ".join(lines).replace("z =", f"{t} z =")
            code = f"{t} score({t} x, {t} y) {{ {body}; }}"
            if source == "java":
                code = "class Calc { public static " + code + " }"
        yield name, code + "\n", tags
    if source == "python":
        for name, (args, body, tags) in PYTHON.items():
            prelude = (
                "async def identity(x: int) -> int:\n    return x\nasync "
                if name == "await"
                else ""
            )
            ret = "float" if name in ("division", "mixed") else "str" if args == "x: str" else "int"
            yield (
                name,
                prelude
                + f"def score({args}) -> {ret}:\n    "
                + body.replace("\n", "\n    ")
                + "\n",
                tags,
            )


def measure(program_source=programs) -> dict:
    per_rule = {rule: Counter({"tp": 0, "fp": 0, "fn": 0, "tn": 0}) for rule in RULES}
    pairs: dict[str, Counter] = {}
    statuses: dict[str, list[str]] = {"rejected": [], "unsupported": []}
    errors = {}
    fixtures = hashlib.sha256()
    source_programs = 0
    with TemporaryDirectory() as tmp:
        for source, suffix in SUFFIX.items():
            targets = [t for t in SUFFIX if t != source]
            for name, code, tags in program_source(source):
                source_programs += 1
                folder = Path(tmp) / source / name
                root, out = folder / "src", folder / "out"
                root.mkdir(parents=True)
                (root / f"Calc.{suffix}").write_text(code)
                runs = run_batch(
                    root,
                    out,
                    targets,
                    MigrationOptions(run_validation=False),
                    source_language=source,
                )
                for target, run in runs.items():
                    pair = f"{source}->{target}"
                    case = f"{pair}/{name}"
                    count = pairs.setdefault(
                        pair,
                        Counter(
                            dict.fromkeys(
                                ("tp", "fp", "tn", "fn", "scored", "unsupported", "rejected"), 0
                            )
                        ),
                    )
                    expected = labels(tags, source, target)
                    fixtures.update(json.dumps([case, code, sorted(expected)]).encode())
                    data = json.loads((out / target / MANIFEST).read_bytes())
                    if data["failedInputs"] or run.report.errors:
                        statuses["rejected"].append(case)
                        count["rejected"] += 1
                        continue
                    if data["unsupported"]:
                        statuses["unsupported"].append(case)
                        count["unsupported"] += 1
                        continue
                    actual = {risk["rule"] for risk in data["semanticRisks"]}
                    if tags == "reject" or (expected | actual) - set(RULES):
                        raise RuntimeError(f"unexpected grammar acceptance or rule at {case}")
                    count["scored"] += 1
                    if actual != expected:
                        errors[case] = {
                            "fp": sorted(actual - expected),
                            "fn": sorted(expected - actual),
                        }
                    for rule in RULES:
                        result = ("t" if (rule in expected) == (rule in actual) else "f") + (
                            "p" if rule in actual else "n"
                        )
                        count[result] += 1
                        per_rule[rule][result] += 1
    totals = Counter()
    for pair_counts in pairs.values():
        totals.update(pair_counts)
    return {
        "detectorSHA256": hashlib.sha256(Path(semantic_risks.__file__).read_bytes()).hexdigest(),
        "corpusSHA256": fixtures.hexdigest(),
        "sourcePrograms": source_programs,
        "counts": dict(totals),
        "exactLabelSets": totals["scored"] - len(errors),
        "perRule": per_rule,
        "perPair": pairs,
        "excluded": statuses,
        "disagreements": errors,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--single", action="store_true", help="only measure the current PYTHONPATH")
    parser.add_argument("--output", type=Path, default=Path(__file__).parent / "results/risks.json")
    args = parser.parse_args()
    if args.single:
        print(json.dumps(measure(), sort_keys=True))
        return
    with TemporaryDirectory() as tmp:
        archive = subprocess.check_output(
            ["git", "archive", BASELINE, "src"], cwd=Path(__file__).resolve().parents[1]
        )
        with tarfile.open(fileobj=io.BytesIO(archive)) as tree:
            tree.extractall(tmp, filter="data")
        before = json.loads(
            subprocess.check_output(
                [sys.executable, str(Path(__file__).resolve()), "--single"],
                env={**os.environ, "PYTHONPATH": str(Path(tmp) / "src")},
                cwd=tmp,
            )
        )
    after = measure()
    for key in ("corpusSHA256", "sourcePrograms", "excluded"):
        if before[key] != after[key]:
            raise RuntimeError(f"unpaired observations: {key}")
    study = {
        "study": "RQ1 development evaluation",
        "baseline": BASELINE,
        "python": sys.version.split()[0],
        "command": "PYTHONPATH=src:. python3.13 research/risks.py",
        "design": "One binary judgment per rule per accepted program and target. All 12 rules, including absent rules. Compiler checks and library execution disabled. Exclude rejected inputs and unsupported translations.",
        "limitations": "Hand-labeled examples used in development. Source renderings and target directions repeat programs. Flags are review hints, not confirmed execution differences.",
        "logicalPrograms": len(COMMON) + len(PYTHON),
        "sharedLabels": {k: v[-1].split() for k, v in COMMON.items()},
        "pythonOnlyLabels": {k: v[-1].split() for k, v in PYTHON.items()},
        "labelKey": {
            "integer": "Java wrap32-emulation. Other portable sources require bounded int32. Python risks binary64 integer loss in TypeScript or int64 overflow in native outputs.",
            "float": "Floating-point precision, including binary64 parameter representation.",
            "alias": "Possible reference copy for C++, possible alias elsewhere.",
            "exception": "No exception handlers in C, exception identity elsewhere.",
            "reject": "Syntax rejection control.",
        },
        "before": before,
        "after": after,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(study, sort_keys=True, indent=2) + "\n")
    for point in ("before", "after"):
        print(point, study[point]["counts"])


if __name__ == "__main__":
    main()
