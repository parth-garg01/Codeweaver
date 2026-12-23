"""Exercise reviewed function bodies from an installed CPython and pip distribution."""

import argparse
import ast
import hashlib
import importlib.metadata
import json
import sys
import sysconfig
from pathlib import Path
from tempfile import TemporaryDirectory

from codeweaver.certificate import check
from codeweaver.pipeline import MigrationOptions, run_batch
from codeweaver.probes import verify
from codeweaver.validation import ExecutionPolicy

FIXTURES = [
    ("calendar", "isleap", ["int"], "bool", [[x] for x in (0, 1, 1900, 2000, 2024, 2100)]),
    ("difflib", "_calculate_ratio", ["int", "int"], "float", [[0, 0], [1, 3], [11, 25], [63, 127]]),
    (
        "_pydatetime",
        "_days_before_year",
        ["int"],
        "int",
        [[x] for x in (1, 4, 401, 1901, 2024, 9999)],
    ),
    (
        "idna/core",
        "valid_label_length",
        ["str"],
        "bool",
        [[s] for s in ("", "a" * 63, "a" * 64, "é" * 63, "🌎" * 63)],
    ),
    (
        "tomli/_parser",
        "is_unicode_scalar_value",
        ["int"],
        "bool",
        [[x] for x in (-1, 0, 55295, 55296, 57343, 57344, 1114111, 1114112)],
    ),
    (
        "packaging/tags",
        "_normalize_string",
        ["str"],
        "str",
        [[s] for s in ("", "py3-none-any", "a.b-c d", "a..b--c  d")],
    ),
]


def source_path(module: str) -> Path:
    stdlib = Path(sysconfig.get_path("stdlib"))
    vendor = Path(importlib.metadata.distribution("pip").locate_file("pip/_vendor"))
    return (vendor if "/" in module else stdlib) / (module + ".py")


def extract(module: str, name: str, args: list[str], result: str) -> tuple[str, str]:
    path = source_path(module)
    (fn,) = [
        node
        for node in ast.parse(path.read_bytes()).body
        if isinstance(node, ast.FunctionDef) and node.name == name
    ]
    if ast.get_docstring(fn) is not None:
        fn.body = fn.body[1:]
    digest = hashlib.sha256(
        ast.dump(ast.Module(body=fn.body, type_ignores=[])).encode()
    ).hexdigest()
    if (
        fn.decorator_list
        or fn.args.defaults
        or fn.args.kwonlyargs
        or fn.args.vararg
        or fn.args.kwarg
        or fn.args.posonlyargs
        or getattr(fn, "type_params", [])
    ):
        raise ValueError("unexpected function signature")
    fn.name = "subject"
    for arg, kind in zip(fn.args.args, args, strict=True):
        arg.annotation = ast.Name(id=kind, ctx=ast.Load())
    fn.returns = ast.Name(id=result, ctx=ast.Load())
    return ast.unparse(fn) + "\n", digest


def audit_modules():
    """Report compile and unsupported-feature gaps without running any library."""
    with TemporaryDirectory() as tmp:
        for module, *_ in FIXTURES:
            root = Path(tmp) / module
            src = root / "src"
            src.mkdir(parents=True)
            path = source_path(module)
            (src / path.name).write_bytes(path.read_bytes())
            for target in ("c", "cpp", "java", "typescript"):
                outcome = run_batch(src, root / ("out-" + target), [target], MigrationOptions())[
                    target
                ]
                report = outcome.report
                print(
                    json.dumps(
                        {
                            "module": module,
                            "target": target,
                            "status": report.status.value,
                            "gaps": report.unsupported_total,
                            "errors": len(report.errors),
                            "checks": report.validation.summary(),
                        }
                    ),
                    flush=True,
                )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--modules", action="store_true", help="audit whole files with compiler checks only"
    )
    if parser.parse_args().modules:
        audit_modules()
        return
    failures = 0
    policy = ExecutionPolicy(allow_tests=True)
    print(json.dumps({"python": sys.version.split()[0], "pip": importlib.metadata.version("pip")}))
    with TemporaryDirectory() as tmp:
        for module, name, args, result, cases in FIXTURES:
            text, digest = extract(module, name, args, result)
            if digest != REVIEWED[name]:
                raise ValueError(f"review changed source before running {module}.{name}")
            root = Path(tmp) / name
            src, out = root / "src", root / "out"
            src.mkdir(parents=True)
            (src / "subject.py").write_text(text)
            runs = run_batch(
                src, out, ["c", "cpp", "java", "typescript"], MigrationOptions(run_validation=False)
            )
            for target, run in runs.items():
                row = {"function": module + "." + name, "target": target, "cases": len(cases)}
                try:
                    if run.report.errors or run.report.unsupported_total:
                        raise ValueError("unsupported translation")
                    report = verify(src, out / target, policy, "subject", cases, observe_types=True)
                    if report["behavior"] != "matched":
                        raise ValueError(str(report["mismatches"])[:300])
                    check(src, out / target, allow_tests=True)
                except (ValueError, OSError) as exc:
                    row["error"] = str(exc)[:300]
                    failures += 1
                print(json.dumps(row), flush=True)
    if failures:
        raise SystemExit(f"{failures} failed translations")


REVIEWED = {
    "isleap": "274ef83952942ce6a08c6be293eabda58200780b9e9b40bc37742932023424c0",
    "_calculate_ratio": "c013d25fb253d5ed5ddc633b44c92914d93de2e7f9f746ce890c0c3a5ba93a92",
    "_days_before_year": "7986ff215abfbd90261fb493bb8d78d52f2051c2659e6ee83776b560f543469e",
    "valid_label_length": "e4d52a6c612d77b11529bae1a03c4c2f3de45299fbb52b36d05d6969dc2501ec",
    "is_unicode_scalar_value": "20621535daeaf5ea79f0a481e9e429d18eea8da8db11078d6e5e33526649ef8d",
    "_normalize_string": "9444f8e09db05dd6bb7016947165f65b6579db586493519783457a879d6e80f5",
}

if __name__ == "__main__":
    main()
