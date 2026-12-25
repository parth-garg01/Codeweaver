"""Migrate whole upstream files, then compare the reviewed extracts and replay certificates."""

import argparse
import json
import platform
import shutil
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from research.oss.corpus import FILES, LANGUAGES, fetch, inputs, isolate

from codeweaver.certificate import check
from codeweaver.errors import CodeWeaverError
from codeweaver.evidence import MANIFEST
from codeweaver.pipeline import MigrationOptions, run_batch
from codeweaver.probes import verify
from codeweaver.validation import ExecutionPolicy, detect_toolchain


def evaluate(work, ordinal, content, item):
    lang = item["language"]
    targets = [t for t in LANGUAGES if t != lang]
    root = work / str(ordinal)
    src = root / "file"
    src.mkdir(parents=True)
    filename = Path(item["file"]).name
    (src / filename).write_bytes(content)
    runs = run_batch(src, root / "build", targets, MigrationOptions(), source_language=lang)
    records = []
    for target, run in runs.items():
        report = run.report
        records.append(
            {
                "file": ordinal,
                "target": target,
                "status": report.status.value,
                "translated": report.counts.translated,
                "errors": sorted({e.code for e in report.errors}),
                "unsupported": report.unsupported_total,
                "validation": report.validation.summary(),
            }
        )
    for lines in item["functions"]:
        name = lines[0]
        cases = inputs(name)
        src = root / name / "src"
        src.mkdir(parents=True)
        file = src / ("Subject" + Path(filename).suffix)
        file.write_text(isolate(content, lang, lines))
        out = root / name / "out"
        runs = run_batch(
            src, out, targets, MigrationOptions(run_validation=False), source_language=lang
        )
        for target, run in runs.items():
            record = {"file": ordinal, "target": target, "function": name, "planned": len(cases)}
            records.append(record)
            if (
                run.report.errors
                or run.report.unsupported_total
                or run.report.counts.translated != 1
            ):
                record.update(
                    status="rejected",
                    errors=sorted({e.code for e in run.report.errors}),
                    unsupported=run.report.unsupported_total,
                )
                continue
            try:
                outcome = verify(
                    src,
                    out / target,
                    ExecutionPolicy(allow_tests=True),
                    name,
                    cases,
                    observe_types=name != "getPointKey",
                )
            except (CodeWeaverError, ValueError, OSError) as exc:
                record.update(
                    status="executionFailed",
                    reason=str(exc).replace(str(work), "<tmp>").splitlines()[0][:160],
                )
                continue
            witness = json.loads((out / target / MANIFEST).read_bytes())["witness"]
            failures = [
                i
                for i, (a, b) in enumerate(
                    zip(witness["sourceValues"], witness["targetValues"], strict=True)
                )
                if a != b
            ]
            if outcome["cases"] != len(cases) or (not failures) != (
                outcome["behavior"] == "matched"
            ):
                raise RuntimeError("inconsistent observation result")
            if failures:
                record.update(
                    status="different",
                    failures=failures,
                    examples=[
                        [cases[i], witness["sourceValues"][i], witness["targetValues"][i]]
                        for i in failures
                    ],
                )
                if "certificate" in witness:
                    raise RuntimeError("incorrectly certified")
            else:
                actual = check(src, out / target, allow_tests=True)
                if actual["behavior"] != "matched" or actual["cases"] != len(cases):
                    raise RuntimeError(f"replay failed {name} to {target}")
                record.update(status="replayed", certificate=witness["certificate"]["sha256"])
    print(item["file"], [r["status"] for r in records], file=sys.stderr, flush=True)
    return records


def summary(records):
    whole = [r for r in records if "function" not in r]
    extracts = [r for r in records if "function" in r]
    return {
        "wholeFiles": dict(Counter(r["status"] for r in whole)),
        "extracts": dict(Counter(r["status"] for r in extracts)),
        "planned": sum(r["planned"] for r in extracts),
        "executed": sum(r["planned"] for r in extracts if r["status"] in ("replayed", "different")),
        "different": sum(len(r.get("failures", [])) for r in extracts),
        "replayed": sum(r["planned"] for r in extracts if r["status"] == "replayed"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--checkout", type=Path, help="parent directory of local repositories")
    parser.add_argument(
        "--additional", action="store_true", help="use the separate whole-file holdout"
    )
    args = parser.parse_args()
    if args.output.exists():
        parser.error("choose a new path for results")
    environment = {"python": platform.python_version(), "platform": platform.platform()}
    for tool in ("cc", "c++", "javac", "java", "node", "tsc"):
        if not shutil.which(tool):
            parser.error(f"missing {tool}")
        environment[tool] = detect_toolchain(tool).version
    files = (
        json.loads(Path(__file__).with_name("additional.json").read_bytes())
        if args.additional
        else FILES
    )
    with TemporaryDirectory() as tmp, ThreadPoolExecutor(max_workers=3) as pool:
        contents = list(pool.map(fetch, files, [args.checkout] * len(files)))
        groups = list(
            pool.map(evaluate, [Path(tmp)] * len(files), range(len(files)), contents, files)
        )
    records = [r for group in groups for r in group]
    result = {"environment": environment, "summary": summary(records), "records": records}
    with args.output.open("x") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")
    print(json.dumps(result["summary"], indent=2))


if __name__ == "__main__":
    main()
