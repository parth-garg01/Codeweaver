# How much behavior does a small test budget expose?

These runs used macOS arm64, CPython 3.13.18, pip 26.2.2, Apple Clang
21.0.0, javac 21.0.13.0.3, Node 26.13.0 and TypeScript 5.9.3. The
[verification guide](../docs/semantic-migration.md) describes the contracts.
Only run these commands with trusted code and toolchains.

## Across all five languages

| Experiment | Observed result |
| --- | --- |
| Integer subtraction changed to addition | Detected and repaired in 20/20 directions. Both replays matched and the failed translation stayed unchanged. |
| Binary64 multiplication, addition and subtraction | 17 calls × 3 operators × 20 directions. All 1,020 results matched the reference bits on both sides and passed standalone replay. |
| Product changed to product plus positive zero | Detected in 20/20 directions. The control passed. Three added cases exposed one negative-zero mismatch per direction. No mutant received a certificate. |

The binary64 benchmark compares the observed tokens with separately computed
Python binary64 results. Inputs include signed zeros, the smallest subnormal,
values near rounding boundaries and finite operands whose result overflows.
The standalone process uses the same typed drivers. This leaves common
driver errors possible. The three simple expressions do not exercise general
numerical programs, compiler optimization levels or other architectures.

```sh
export PYTHONPATH=src:.
python3.13 benchmarks/semantic_matrix.py --repair
python3.13 benchmarks/binary64_matrix.py --all-operators --sign-fault
```

## Choosing one shared-list test

Each Python function takes four lists with the same initial contents.
The translator emits C, C++, Java and TypeScript. The injected fault
reads an element or length before a write and returns the stale value.
The benchmark requires clean translations to match on all nine rows.
It runs the union once per translation and scores just one separate-list
control and one further input per strategy. Each count is a detected
program and target combination. Four translations of the same fault are
correlated.

| Additional input | 8 design programs × 4 | 12 seeded programs × 4 |
| --- | ---: | ---: |
| Pair ranked by matching write and read effects | 32/32 | 40/48 |
| Pair ranked by read and write order alone | 24/32 | 0/48 |
| First pair | 8/32 | 24/48 |
| Uniform pair, expected count over all six pairs | 7.33/32 | 16/48 |
| Share all lists | 20/32 | 28/48 |
| Change values only | 0/32 | 0/48 |

The eight design programs influenced the heuristic. The second set used
seed 7331, shuffled roles and competing writes with the selector fixed.
The two missed programs both wrote 4 into a slot already containing 4.
That write tied with a real change and the selector chose the wrong pair.
Sharing all lists can also hide a failure when two changed reads cancel.
Median selection times were 87.6 and 94.8 microseconds respectively.
Each program contributed one timing, including parsing and excluding
translation, compilation and execution. The comparison fixes the number
of calls, with no claim about end-to-end speed.

```sh
PYTHONPATH=src:. python3.13 benchmarks/alias_selection.py
PYTHONPATH=src:. python3.13 benchmarks/alias_selection.py --holdout
```

## Library functions and complete files

The function benchmark extracts six installed bodies, removes docstrings,
checks reviewed AST hashes, renames the functions and supplies annotations.
They come from CPython's calendar, difflib and _pydatetime modules and
pip's vendored idna, tomli and packaging. Other versions may require source
review before execution.

The first run failed 5 of 24 function and target combinations. IDNA's
length check exposed byte or UTF-16 unit counting on all four targets.
Packaging's tag normalization exposed first-match replacement in TypeScript.
After corrections, all 24 combinations passed, with 132 calls and replay.

The separate module audit copies each entire file unchanged into an isolated
directory and runs compiler checks. **None of the 24 translations was
complete.** Checks failed for 22. C output for idna/core and tomli/_parser
passed compilation with 110 and 305 reported gaps respectively. Package
context is missing in this setup. The audit does not run whole libraries.

```sh
PYTHONPATH=src:. python3.13 benchmarks/real_libraries.py
PYTHONPATH=src:. python3.13 benchmarks/real_libraries.py --modules
```

## What the comparison establishes

[Randoop](https://randoop.github.io/randoop/api/randoop/main/GenInputsAbstract.html)
already controls argument reuse in generated tests.
[FPGen](https://web.cs.ucdavis.edu/~rubio/includes/icse20.pdf) generates
floating-point inputs using symbolic execution.
[VERT](https://arxiv.org/abs/2404.18852) uses an oracle to check translations
to Rust. The research question for CodeWeaver is whether holding values
constant, ranking one change in sharing by its predicted effect and
replaying both results and mutations gives better fault detection per call.

These results support that hypothesis on synthetic stale reads. They do
not establish algorithmic novelty or superiority over existing systems.
The comparison uses local baselines. A stronger study would freeze the
selector before collecting real translation defects, include competing
tools, measure false alarms and compare time to the first failure.
