"""Opt-in execution of trusted single-file libraries, in temporary copies."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from statistics import median

from codeweaver.certificate import _stage, seal
from codeweaver.errors import CodeWeaverError
from codeweaver.evidence import MANIFEST, digest, encode, inspect_manifest
from codeweaver.sync import atomic_write, safe_file
from codeweaver.validation import ExecutionPolicy

# A fresh parent for each measurement isolates the child peak from earlier compilers.
_MEASURE = """
import json, resource, subprocess, sys, time
start = time.perf_counter_ns()
p = subprocess.run(sys.argv[2:], timeout=float(sys.argv[1]), stdout=subprocess.PIPE,
                   stderr=subprocess.PIPE, check=False)
elapsed = time.perf_counter_ns() - start
peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
print(json.dumps([p.returncode, elapsed, peak if sys.platform == 'darwin' else peak * 1024,
                  p.stdout[:65536].decode(), p.stderr[:2048].decode(errors='replace')]))
"""


def check_cases(function: str, cases: list[list[int]]) -> None:
    if not isinstance(function, str) or not re.fullmatch("[a-zA-Z_][a-zA-Z_0-9]*", function):
        raise CodeWeaverError("provide a simple function name")
    if not isinstance(cases, list) or not 1 <= len(cases) <= 256:
        raise CodeWeaverError("provide 1 to 256 argument lists")
    for row in cases:
        if (
            not isinstance(row, list)
            or len(row) > 12
            or len(row) != len(cases[0])
            or any(type(v) is not int or not -(2**31) <= v < 2**31 for v in row)
        ):
            raise CodeWeaverError(
                "cases require equal-length arrays of up to 12 signed int32 values"
            )


def _command(args: list[str], cwd: Path, timeout: float) -> str:
    try:
        proc = subprocess.run(args, cwd=cwd, timeout=timeout, capture_output=True, text=True)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise CodeWeaverError(f"cannot run {args[0]}: {exc}") from exc
    if proc.returncode:
        raise CodeWeaverError(f"{args[0]} failed: {(proc.stderr or proc.stdout)[:1500]}")
    return proc.stdout


def _driver(
    folder: Path,
    files: list[str],
    language: str,
    function: str,
    cases: list[list[int]],
    generated: bool,
    timeout: float,
    benchmark: bool,
    timed_count: int | None,
) -> list[str]:
    suffixes = {
        "python": (".py",),
        "c": (".c",),
        "cpp": (".cc", ".cpp", ".cxx"),
        "typescript": (".ts",),
        "java": (".java",),
    }
    if language not in suffixes:
        raise CodeWeaverError(f"no execution driver for {language}")
    paths = [
        p
        for p in files
        if p.endswith(suffixes[language]) and not (generated and p == "src/main/java/cwrt/Py.java")
    ]
    if len(paths) != 1 or not re.fullmatch(r"[a-zA-Z_0-9/]+\.[a-z]+", paths[0]):
        raise CodeWeaverError("execution requires one library with a simple filename")
    path = Path(paths[0])
    rows = [",".join(map(str, row)) for row in cases]
    timed = rows[:timed_count]
    iterations = max(100, 100_000 // len(timed))
    if language == "python":
        driver = (
            f"import runpy,time\nf=runpy.run_path({str(path)!r})[{function!r}]\ncases={cases!r}\n"
            "for args in cases:\n value = f(*args)\n"
            " if type(value) is not int: raise TypeError('expected integer return')\n"
            " print(value)\n"
        )
        if benchmark:
            driver += f"cases=cases[:{len(timed)}]\nstart=time.perf_counter_ns()\nfor _ in range({iterations}):\n for args in cases: f(*args)\nprint(time.perf_counter_ns()-start)"
        return [sys.executable, "-I", "-c", driver]
    if language == "typescript":
        _command(
            [
                "tsc",
                "--target",
                "es2022",
                "--module",
                "es2022",
                "--strict",
                "--outDir",
                "compiled",
                str(path),
            ],
            folder,
            timeout,
        )
        js = folder / "compiled" / path.with_suffix(".js").name
        js.rename(folder / "library.mjs")
        driver = (
            f"import {{{function} as fn}} from './library.mjs';"
            + f"const cases={json.dumps(cases)};"
            + "for (const args of cases) {const value=fn(...args);"
            + "if(!Number.isInteger(value)) throw new TypeError('expected integer return');"
            + "console.log(BigInt(value).toString());}"
        )
        if benchmark:
            driver += (
                f"cases.length={len(timed)};let sink=0;const start=process.hrtime.bigint();"
                + f"for(let i=0;i<{iterations};i++) for(const args of cases) sink ^= fn(...args);"
                + "globalThis.sink=sink;console.log(String(process.hrtime.bigint()-start));"
            )
        return ["node", "--input-type=module", "-e", driver]
    if language == "java":
        content = (folder / path).read_text()
        cls = re.search(r"\bclass\s+([a-zA-Z_]\w*)", content)
        if not cls:
            raise CodeWeaverError("expected Java class")
        package = re.search(r"^package ([\w.]+);", content, re.M)
        prefix = package[1] + "." if package else ""
        body = "".join(f"emit({cls[1]}.{function}({row}));\n" for row in rows)
        if benchmark:
            table = ",".join("{" + row + "}" for row in timed)
            args = ",".join(f"row[{k}]" for k in range(len(cases[0])))
            body += (
                f"int[][] table = {{{table}}}; long start = java.lang.System.nanoTime();"
                + f"for(int i=0;i<{iterations};i++) for(int[] row:table) sink = {cls[1]}.{function}({args});"
                + "java.lang.System.out.println(java.lang.System.nanoTime()-start);"
            )
        driver = (
            (package[0] if package else "")
            + "class CWProbe {static volatile long sink;"
            + "static void emit(java.lang.Object value) {if (!(value instanceof java.lang.Integer || value instanceof java.lang.Long))"
            + 'throw new java.lang.IllegalArgumentException("expected integer return"); java.lang.System.out.println(value);}'
            + "public static void main(java.lang.String[] args){"
            + body
            + "}}"
        )
        (folder / "CWProbe.java").write_text(driver)
        _command(
            ["javac", "-d", "classes", "CWProbe.java", *[p for p in files if p.endswith(".java")]],
            folder,
            timeout,
        )
        return ["java", "-cp", "classes", prefix + "CWProbe"]
    cpp = language == "cpp"
    header = path.with_suffix(".hpp" if cpp else ".h") if generated else path
    prefix = ""
    if generated and cpp:
        namespace = re.search(r"^namespace ([\w:]+) \{", (folder / header).read_text(), re.M)
        if not namespace:
            raise CodeWeaverError("cannot resolve generated namespace")
        prefix = namespace[1] + "::"
    # Verify the native type before printf can silently truncate a floating-point value.
    native_type = "int64_t" if generated else "int"
    includes = "#include <stdint.h>\n" + ("#include <type_traits>\n" if cpp else "")
    body = ""
    for row in rows:
        call = f"{prefix}{function}({row})"
        if cpp:
            body += f'static_assert(std::is_same_v<decltype({call}), {native_type}>, "expected integer return");\n'
        else:
            body += f'_Static_assert(_Generic({call}, {native_type}:1, default:0), "expected integer return");\n'
        body += f'printf("%lld\\n", (long long){call});\n'
    if benchmark:
        table = ",".join("{" + (row or "0") + "}" for row in timed)
        args = ",".join(f"table[j][{k}]" for k in range(len(cases[0])))
        body += (
            f"volatile int table[][{max(1, len(cases[0]))}]={{{table}}};volatile long long sink;"
            + "struct timespec start,end;clock_gettime(CLOCK_MONOTONIC,&start);"
            + f"for(int i=0;i<{iterations};i++) for(int j=0;j<{len(timed)};j++) sink={prefix}{function}({args});"
            + 'clock_gettime(CLOCK_MONOTONIC,&end);printf("%lld\\n", (long long)(end.tv_sec-start.tv_sec)*1000000000LL+end.tv_nsec-start.tv_nsec);'
        )
    driver = f'#define _POSIX_C_SOURCE 200809L\n#include <time.h>\n#include <stdio.h>\n{includes}#include "{header}"\nint main(void) {{\n{body}return 0;}}'
    name = "cw_driver.cpp" if cpp else "cw_driver.c"
    (folder / name).write_text(driver)
    _command(
        [
            "c++" if cpp else "cc",
            "-std=c++20" if cpp else "-std=c11",
            "-O2",
            name,
            *(["-Isrc", str(path)] if generated else []),
            "-o",
            "cw_run",
            "-lm",
        ],
        folder,
        timeout,
    )
    return [str(folder / "cw_run")]


def sample(
    folder: Path,
    files: dict[str, str],
    language: str,
    function: str,
    cases: list[list[int]],
    policy: ExecutionPolicy,
    *,
    generated: bool,
    repeats: int = 1,
    timed_count: int | None = None,
) -> dict:
    if not (policy.allow_tests and policy.allow_typecheck):
        raise CodeWeaverError("executing trusted source and target code requires --allow-tests")
    check_cases(function, cases)
    timeout = min(policy.timeout_seconds, 30)
    times, peaks = [], []
    answers: list[int] = []
    with tempfile.TemporaryDirectory() as tmp:
        workspace = Path(tmp)
        for name, expected in files.items():
            src = safe_file(folder, name)
            dest = safe_file(workspace, name)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(src.read_bytes())
            if digest(dest) != expected:
                raise CodeWeaverError(f"input changed: {name}")
        command = _driver(
            workspace,
            list(files),
            language,
            function,
            cases,
            generated,
            timeout,
            repeats > 1,
            timed_count,
        )
        for _ in range(repeats):
            code, elapsed, peak, stdout, err = json.loads(
                _command(
                    [sys.executable, "-I", "-c", _MEASURE, str(timeout), *command],
                    workspace,
                    timeout + 5,
                )
            )
            if repeats > 1 and not code:
                stdout, _, duration = stdout.rstrip().rpartition("\n")
                elapsed = int(duration)
                if elapsed <= 0:
                    raise CodeWeaverError("invalid measurement duration")
            if (
                code
                or len(stdout.splitlines()) != len(cases)
                or not all(re.fullmatch("-?[0-9]+", line) for line in stdout.splitlines())
            ):
                raise CodeWeaverError(f"driver did not return one integer per case: {err}")
            values = [int(line) for line in stdout.splitlines()]
            if answers and values != answers:
                raise CodeWeaverError("non-repeatable results")
            answers = values
            times.append(elapsed)
            peaks.append(peak)
    return {"values": answers, "medianNs": median(times), "peakBytes": max(peaks), "timesNs": times}


def _cached_pair(
    cache: Path,
    src: Path,
    dst: Path,
    data: dict,
    function: str,
    cases: list,
    policy: ExecutionPolicy,
    spec: dict | None = None,
) -> tuple[list, list, dict]:
    from codeweaver.incremental import observe

    reuse: dict = {}
    rows: dict = {}

    def run(side: str, folder: Path, files: str) -> list:
        values, reuse[side] = observe(
            cache,
            folder,
            data[files],
            data[side],
            function,
            cases,
            policy,
            generated=side == "target",
            spec=spec,
            details=rows.setdefault(side, {}),
        )
        return values

    expected = run("source", src, "inputs")
    actual = run("target", dst, "outputs")
    return expected, actual, {"incremental": reuse, "incrementalRows": rows}


def _feedback(path: Path | None, data: dict, domain: str, witness: dict) -> dict:
    if path is None:
        return {}
    from codeweaver.fault_models import learn

    failed = [a != b for a, b in zip(witness["sourceValues"], witness["targetValues"], strict=True)]
    return {
        "faultModel": learn(path, data["source"], data["target"], domain, witness["cases"], failed)
    }


def verify(
    root: Path,
    output: Path,
    policy: ExecutionPolicy,
    function: str | None = None,
    cases: list[list[int]] | None = None,
    *,
    generate_cases: bool = False,
    repair_to: Path | None = None,
    incremental: Path | None = None,
    observe_types: bool = False,
    adaptive_budget: int | None = None,
    fault_model: Path | None = None,
    guided_budget: int | None = None,
    around_budget: int | None = None,
    guards_first: bool = False,
    online: bool = False,
    minimize: int | None = None,
) -> dict:
    if guards_first and guided_budget is None:
        raise CodeWeaverError("use --guards-first with --guided")
    if around_budget is not None and (
        type(around_budget) is not int
        or not 1 <= around_budget <= 255
        or not function
        or not cases
        or generate_cases
        or guided_budget is not None
        or observe_types
    ):
        raise CodeWeaverError(
            "use --around 1–255 with an integer function and a witness followed by cases"
        )
    if guided_budget is not None and (
        type(guided_budget) is not int
        or not 1 <= guided_budget <= 64
        or adaptive_budget is not None
        or not function
        or observe_types
    ):
        raise CodeWeaverError(
            "use --guided 1–64 with an integer function, without --adaptive or --observe"
        )
    if online and (guided_budget is None or incremental):
        raise CodeWeaverError("use --online with --guided and without a replay cache")
    if minimize is not None and (
        type(minimize) is not int or not 1 <= minimize <= 128 or observe_types or not function
    ):
        raise CodeWeaverError("use --minimize 1–128 with an explicit integer function")
    if (online or minimize is not None) and not (policy.allow_tests and policy.allow_typecheck):
        raise CodeWeaverError("online or minimized execution requires --allow-tests")
    if guided_budget is not None:
        generate_cases = True
    if fault_model is not None:
        fault_model = fault_model.expanduser()
        if fault_model.is_symlink() or any(
            fault_model.resolve().is_relative_to(tree.resolve()) for tree in (root, output)
        ):
            raise CodeWeaverError("keep a regular fault model file outside source and output trees")
        if generate_cases and adaptive_budget is None and guided_budget is None:
            raise CodeWeaverError("use --adaptive to generate with a fault model")
        if not function or (not generate_cases and (cases is None or not policy.allow_tests)):
            raise CodeWeaverError(
                "fault models need an explicit function and adaptive generation or trusted cases"
            )
    if adaptive_budget is not None and (
        not generate_cases or type(adaptive_budget) is not int or not 1 <= adaptive_budget <= 16
    ):
        raise CodeWeaverError("use --generate with --adaptive and a budget from 1 to 16")
    if incremental is not None:
        if not (policy.allow_tests and policy.allow_typecheck):
            raise CodeWeaverError("incremental verification requires --allow-tests")
        incremental = incremental.expanduser().resolve()
        if incremental.is_relative_to(root.resolve()) or incremental.is_relative_to(
            output.resolve()
        ):
            raise CodeWeaverError("keep the incremental cache outside source and output trees")
    if repair_to is not None and not policy.allow_tests:
        raise CodeWeaverError("repair requires --allow-tests")
    data = inspect_manifest(root, output)
    saved = data.get("witness")
    if isinstance(saved, dict) and "certificate" in saved:
        from codeweaver.observations import seal as typed_seal

        if saved["certificate"] != (typed_seal if "contract" in saved else seal)(data, saved):
            raise CodeWeaverError("invalid return certificate")
    if "tuning" in data:
        from codeweaver.tuning import check_tuning

        check_tuning(root, data)
    if observe_types or (
        isinstance(saved, dict)
        and "contract" in saved
        and function is None
        and cases is None
        and policy.allow_tests
    ):
        if repair_to:
            raise CodeWeaverError("typed observation does not support integer repair")
        return _typed(
            root,
            output,
            data,
            policy,
            function,
            cases,
            generate_cases,
            incremental,
            adaptive_budget,
            fault_model,
        )
    if data.get("numericDomain") == "binary64" and (function or cases or generate_cases):
        raise CodeWeaverError("use --observe with decimal inputs for binary64 functions")

    def pair(rows):
        left = sample(
            root, data["inputs"], data["source"], function, rows, policy, generated=False
        )["values"]
        right = sample(
            output, data["outputs"], data["target"], function, rows, policy, generated=True
        )["values"]
        return left, right

    live: list[tuple[int, int]] = []

    def observe(row):
        left, right = pair([row])
        live.append((left[0], right[0]))
        return live[-1]

    selection = None
    program = None
    seeds = cases or []
    if around_budget is not None:
        from codeweaver.adaptive import around

        assert function and cases
        check_cases(function, cases)
        order = around(cases[1:], cases[0], around_budget)
        if not order:
            raise CodeWeaverError("supply at least one input distinct from the witness")
        selection = {"anchor": cases[0], "caseIndices": [i + 1 for i in order]}
        cases = [cases[i + 1] for i in order]
        if not policy.allow_tests:
            return {
                "integrity": "matched",
                "behavior": "unverified",
                "inputs": cases,
                "selection": selection,
            }
    if generate_cases:
        from codeweaver.counterexamples import generate
        from codeweaver.pipeline import analyse_project

        if not function:
            raise CodeWeaverError("supply --function with --generate")
        if cases is not None:
            check_cases(function, cases)
        analysis = analyse_project(root, source_language=data["source"])
        if guided_budget is not None:
            from codeweaver.fault_models import predictor
            from codeweaver import guided

            if (
                data["source"] != "python"
                or len(analysis.modules) != 1
                or analysis.parse_failures
                or analysis.diagnostics.has_errors
            ):
                raise CodeWeaverError("guided probes require a single Python library")
            program = guided.Program(
                (analysis.root / analysis.modules[0].path).read_text(encoding="utf-8"),
                function,
                data["target"],
            )
            predict = (
                predictor(fault_model, "python", data["target"], "integer", len(program.names))
                if fault_model
                else None
            )
            select = guided.guards_first if guards_first else guided.explore
            selection = select(program, seeds, guided_budget, observe if online else None, predict)
        else:
            selection = generate(
                analysis,
                function,
                data["target"],
                cases or [],
                adaptive_budget=adaptive_budget,
                fault_model=fault_model,
            )
        cases = [*(cases or []), *selection["added"]]
        if not policy.allow_tests:
            return {
                "integrity": "matched",
                "behavior": "unverified",
                "inputs": cases,
                "selection": selection,
            }
    if not policy.allow_tests:
        if function or cases is not None:
            raise CodeWeaverError("supply --allow-tests to execute code")
        return {
            "integrity": "matched",
            "behavior": "unverified",
            "unsupported": data["unsupported"],
        }
    previous = data.get("witness", {})
    if not isinstance(previous, dict):
        raise CodeWeaverError("invalid saved witness")
    if function is None and cases is None:
        function, cases = previous.get("function"), previous.get("cases")
    if not function or cases is None:
        raise CodeWeaverError("supply --function and --cases to record the first witness")
    if fault_model and not generate_cases:
        check_cases(function, cases)
        if not cases[0]:
            raise CodeWeaverError("fault models require at least one argument")
    reuse: dict = {}
    expected: list[int]
    actual: list[int]
    if online:
        expected, actual = [], []
        if seeds:
            expected, actual = pair(seeds)
        expected.extend(a for a, _ in live)
        actual.extend(b for _, b in live)
    elif incremental is None:
        expected, actual = pair(cases)
    else:
        expected, actual, reuse = _cached_pair(
            incremental, root, output, data, function, cases, policy
        )
    reduction = {}
    if minimize is not None and expected != actual:
        from codeweaver.guided import Undefined, shrink

        first = next(i for i, (a, b) in enumerate(zip(expected, actual, strict=True)) if a != b)
        smaller: dict = {"source": expected[first], "target": actual[first]}

        def fails(row):
            if program is not None:
                try:
                    program.trace(row)
                except Undefined:
                    return False
            a, b = pair([row])
            if a != b:
                smaller.update(source=a[0], target=b[0])
            return a != b

        reduced = shrink(cases[first], fails, minimize)
        reduction["minimization"] = {**reduced, **smaller}
    witness: dict = {
        "function": function,
        "cases": cases,
        "sourceValues": expected,
        "targetValues": actual,
    }
    if (
        previous
        and previous.get("function") == function
        and previous.get("cases") == cases
        and any(previous.get(k) != value for k, value in witness.items())
    ):
        raise CodeWeaverError("replay disagrees with saved observations")
    if inspect_manifest(root, output) != data:
        raise CodeWeaverError("translation changed during verification")
    if expected == actual:
        witness["certificate"] = seal(data, witness)
    data["witness"] = witness
    data["preserved"] = ["integer return values on recorded cases"] if actual == expected else []
    atomic_write(output / MANIFEST, encode(data).encode())
    result: dict = {
        "integrity": "matched",
        "behavior": "matched" if expected == actual else "different",
        "cases": len(cases),
        **({"selection": selection} if selection else {}),
        **reduction,
        **reuse,
        **_feedback(fault_model, data, "integer", witness),
        "counterexamples": [
            {"inputs": row, "source": a, "target": b}
            for row, a, b in zip(cases, expected, actual, strict=True)
            if a != b
        ],
        "mismatches": [i for i, (a, b) in enumerate(zip(expected, actual, strict=True)) if a != b],
    }

    if repair_to is not None and actual != expected:
        from codeweaver.repair import repair

        result["repair"] = repair(root, output, repair_to, policy, data)
    return result


def _typed(
    root: Path,
    output: Path,
    data: dict,
    policy: ExecutionPolicy,
    function: str | None,
    cases: list | None,
    generate_cases: bool,
    incremental: Path | None,
    adaptive_budget: int | None,
    fault_model: Path | None,
) -> dict:
    from codeweaver import alias_probes, observations

    lang = data["source"]
    saved = data.get("witness", {})
    replay = function is None and cases is None
    if generate_cases and replay:
        raise CodeWeaverError("supply separate control inputs with --function and --cases")
    if replay:
        function, cases = saved.get("function"), saved.get("cases")
    if not function or (cases is None and not generate_cases):
        raise CodeWeaverError("typed observation requires --function and --cases or --generate")
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / "src", Path(tmp) / "dst"
        _stage(root, src, data["inputs"])
        _stage(output, dst, data["outputs"])
        spec = observations.signature(
            src / observations.library(data["inputs"], lang), function, lang
        )
        if cases is not None:
            observations.validate(spec, cases)
        selection = None
        binary64 = spec["returns"] == "float" and set(spec["arguments"]) == {"float"}
        if fault_model and not binary64:
            raise CodeWeaverError("typed fault models require binary64 inputs and return")
        if generate_cases:
            if binary64:
                from codeweaver import float_probes
                from codeweaver.fault_models import predictor

                predict = (
                    predictor(fault_model, lang, data["target"], "binary64", len(spec["arguments"]))
                    if fault_model
                    else None
                )
                selection = float_probes.select(
                    src,
                    lang,
                    function,
                    cases or [],
                    adaptive_budget=adaptive_budget,
                    predict=predict,
                )
            elif adaptive_budget is not None:
                raise CodeWeaverError("adaptive observation requires binary64 arithmetic")
            elif lang == "python" and cases:
                selection = alias_probes.select(
                    src / observations.library(data["inputs"], lang), function, spec, cases
                )
            else:
                raise CodeWeaverError("provide list controls or a binary64 arithmetic function")
            cases = [*(cases or []), *selection["added"]]
        assert cases is not None
        observations.validate(spec, cases)
        if not policy.allow_tests:
            return {
                "behavior": "unverified",
                "integrity": "matched",
                "contract": spec,
                "selection": selection,
            }
        if not policy.allow_typecheck:
            raise CodeWeaverError("typed execution requires type checking")
        reuse: dict = {}
        if incremental:
            expected, actual, reuse = _cached_pair(
                incremental, src, dst, data, function, cases, policy, spec
            )
        else:
            expected = observations.execute(
                src, data["inputs"], lang, function, spec, cases, original=True
            )
            actual = observations.execute(
                dst, data["outputs"], data["target"], function, spec, cases
            )
    witness = {
        "contract": spec,
        "function": function,
        "cases": cases,
        "sourceValues": expected,
        "targetValues": actual,
    }
    if expected == actual:
        witness["certificate"] = observations.seal(data, witness)
    if replay and witness != saved:
        raise CodeWeaverError("typed replay disagrees with saved evidence")
    if inspect_manifest(root, output) != data:
        raise CodeWeaverError("translation changed during typed observation")
    data["witness"] = witness
    data["preserved"] = ["typed return values on recorded cases"] if expected == actual else []
    if expected == actual and observations.LIST in spec["arguments"]:
        data["preserved"].append("caller-visible list contents after recorded calls")
    atomic_write(output / MANIFEST, encode(data).encode())
    fields = [
        "return",
        *[f"argument {i}" for i, t in enumerate(spec["arguments"]) if t == observations.LIST],
    ]
    mismatches = [
        {"case": i, "field": fields[j], "source": a, "target": b}
        for i, (left, right) in enumerate(zip(expected, actual, strict=True))
        for j, (a, b) in enumerate(zip(left, right, strict=True))
        if a != b
    ]
    return {
        "integrity": "matched",
        "behavior": "different" if mismatches else "matched",
        "contract": spec,
        "cases": len(cases),
        "mismatches": mismatches,
        **_feedback(fault_model, data, "binary64", witness),
        **reuse,
        **({"selection": selection} if selection else {}),
        **(
            {"sharingFailures": alias_probes.diagnose(selection, expected, actual, fields)}
            if selection and "contrasts" in selection
            else {}
        ),
    }
