# CodeWeaver

Local-first, LLM-free code migration through a shared intermediate
representation.

CodeWeaver parses a source project into a typed IR, records module and symbol
relationships in a dependency graph, generates a target-language project from
that IR, and then runs the target's own toolchain over the result. There is no
LLM, no remote inference, no account and no API key. The runtime has no
third-party Python dependencies at all.

The point of the tool is not that it translates everything. It is that it tells
you exactly what it did not.

## Status

| Source | Target | Status | Validated with |
| ------ | ------ | ------ | -------------- |
| Python 3.11+ | TypeScript 5 | partial — documented construct subset | `tsc --noEmit` (strict) |
| Python 3.11+ | C++20 | partial — documented construct subset | `c++ -std=c++20 -fsyntax-only` |
| Python 3.11+ | Java 17 | partial — documented construct subset | `javac` |
| Python 3.11+ | C11 | partial — narrower subset (no dict/set/tuple, no try/except) | `cc -std=c11 -fsyntax-only` |

C, C++, Java and TypeScript can also serve as inputs for **integer or binary64
function libraries**. Each translates to the other three and to Python. This gives
20 directed pairs with different coverage. Check the
[portable subset](docs/support-matrix.md#portable-integer-functions) before
using these newer directions. Python output is syntax-checked with `compile()`.

The native targets are built for speed as well as fidelity: int is a 64-bit
integer, float a double, indexing inside `for i in range(len(xs))` skips the
bounds check it provably cannot fail, and only methods that are actually
overridden dispatch dynamically. On the CPU-bound workload in
[`benchmarks/`](benchmarks/README.md) the generated C runs about 24x faster
than CPython (about 32x with int overflow checks turned off), C++ about 14x
and Java about 5x, with byte-identical output. A 64-bit int result that
Python would grow past raises `OverflowError` rather than wrapping.

For Python input, `partial` is not a softer word for `supported`. A deliberately scoped set of
constructs is translated; everything else produces a diagnostic, a
`CODEWEAVER-UNSUPPORTED` marker in the generated file, and a line in the report.
See [`docs/support-matrix.md`](docs/support-matrix.md) for the exact lists,
including the behaviour differences that translate but are not identical.

A migration never reports `passed` unless a validation check actually ran, and
even then the report states plainly that compiling is not equivalence.

## Install

```bash
git clone https://github.com/parth-garg01/Codeweaver.git
cd Codeweaver
python3 -m pip install -e .          # optional; installs the `codeweaver` command
```

Running from a checkout works without installing:

```bash
PYTHONPATH=src python3 -m codeweaver.cli --help
```

Validation uses the target's own toolchain, found on your `PATH`: `tsc`
(`npm install -g typescript`) for TypeScript, a C++20 compiler (`c++`,
`clang++` or `g++`, or `$CXX`) for C++, `javac` (JDK 17+) for Java, and a C11
compiler (`cc`, `clang` or `gcc`, or `$CC`) for C. Without it, validation is
reported as **skipped** and the migration as **incomplete** — never as a pass.

## Use it

```bash
codeweaver languages                 # what this build actually implements
codeweaver scan   ./my-project       # which files would be used, and what was skipped
codeweaver analyze ./my-project      # parse, index symbols, build the graph
codeweaver plan   ./my-project --to typescript
codeweaver migrate ./my-project --to typescript --out ../my-project-ts
codeweaver migrate ./my-project --to cpp  --out ../my-project-cpp    # CMake project
codeweaver migrate ./my-project --to java --out ../my-project-java   # Maven project
codeweaver migrate ./my-project --to c    --out ../my-project-c      # CMake project
codeweaver migrate ./integer-lib --from java --to cpp --out ../integer-cpp
codeweaver migrate ./integer-lib --from c --to python --out ../integer-py
codeweaver validate ../my-project-ts
codeweaver report ./my-project --format markdown
```

Translate one project to several targets in a single run with
`codeweaver migrate ./integer-lib --from java --to c,cpp,python,typescript --out ../ports`.
Each language gets a directory under `../ports` and its own validation result.
The batch shares parsing, graph construction and compatible transforms for
that invocation. The first report includes shared setup time. Use
`--format json` to capture all reports as an array. The project checkpoint
and `codeweaver report` retain the last requested target.

Use [verification, synchronization and tuning](docs/semantic-migration.md)
to generate distinguishing inputs with `verify --generate`, replay
certificates with a standalone checker, or try an integer repair
in a new tree with `--repair-to`. Use `verify --observe` to compare
floating-point results in all 20 directions or to check typed Python
returns and list mutations. See the [measured coverage and limitations](benchmarks/semantic-results.md).
Use `verify --generate --adaptive 4` to explore up to four additional
arithmetic inputs while retaining greedy coverage. An optional
[`--fault-model FILE`](docs/fault-models.md) learns numeric failure conditions
from previous runs. For deterministic integer and typed libraries,
`--incremental DIR` reports and reuses unchanged observations. The guide also covers
`sync --watch`, host tuning and declarative dialects.

Or open the local UI:

```bash
codeweaver ui                        # http://127.0.0.1:8731
```

The UI binds to the loopback interface only, refuses requests addressed
anywhere else, and sends no CORS headers. It shows the same records the CLI
prints.

### Exit codes

| Code | Meaning |
| ---- | ------- |
| `0` | passed, or passed with warnings |
| `1` | failed, or a validation check failed |
| `2` | used incorrectly, or the environment prevents it |
| `3` | **incomplete**: unsupported constructs were left in the output, or no check ran |

`3` is the one worth wiring into CI. Check the report for missing validation,
unsupported constructs or unverified behavior.

## What it will not do

- Guarantee behavioural equivalence. It does not try, and it says so in every
  report.
- Execute your project, your tests or any package script unless you pass
  `--allow-tests` or `--allow-install`. Type checking reads files; it does not
  run them.
- Write into your source directory, or replace files in a non-empty output
  directory without `--overwrite`.
- Reach the network during analysis, translation or validation.
  [`tests/security/test_no_network.py`](tests/security/test_no_network.py) runs
  the whole pipeline with sockets cut off and asserts it.
- Translate a construct it has no mapping for. It reports it instead.

## Develop

```bash
python3 -m pip install -e '.[dev]'
./scripts/sanity-check               # the full gate: format, lint, types, tests, privacy audit
./scripts/sanity-check --fast        # while iterating
```

[`docs/architecture.md`](docs/architecture.md) explains the pipeline and where
language-specific knowledge is allowed to live.
`PYTHONPATH=src python3 benchmarks/run.py` measures conversion speed for every
target and the speed of the generated native programs; see
[`benchmarks/README.md`](benchmarks/README.md).
[`CONTRIBUTING.md`](CONTRIBUTING.md) has the workflow for a change.

## License

MIT. See [LICENSE](LICENSE).
