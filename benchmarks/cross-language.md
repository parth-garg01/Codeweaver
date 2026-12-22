# Measuring cross-language translation

The immediate goal is to reduce time to generate correct output. A compiler
accepting a file establishes a different property from two programs returning
the same result. Measure both, and time them separately.

## Techniques considered

| Technique | Decision for CodeWeaver |
| --- | --- |
| Reusing syntax trees across passes, as in [Babel](https://babeljs.io/docs/options#ast) | Parse each project once per batch. Share the dependency graph and group transformed modules by whether they require type inference. Reuse assumes transforms return new nodes and emitters treat shared inputs as read-only. |
| Explicit target constraints, as in [MLIR dialect conversion](https://mlir.llvm.org/docs/DialectConversion/) | Keep code generation, unsupported constructs, diagnostics and validation separate for each target. A pass declaring a target restriction prevents reuse of that transform result. |
| Dependency-driven reuse in [rustc](https://rustc-dev-guide.rust-lang.org/queries/incremental-compilation-in-detail.html) and content-based caching in [ccache](https://ccache.dev/manual/latest.html) | Bound reuse to one invocation. File contents alone cannot capture changes to inherited fields, imported types or symbol resolution. Persistent reuse needs a versioned dependency model and invalidation tests. |
| Learning translations from monolingual code, as in [TransCoder](https://arxiv.org/abs/2006.03511) | Adopt its focus on executable tests. Model inference conflicts with the local, model-free runtime design. |
| Generating defined programs and comparing executions, as in [Csmith](https://www.flux.utah.edu/paper/yang-pldi11) | Generate bounded integer expressions using a fixed seed. Evaluate them in the original language and compare each target's output. Keep the failing case as a regression. |

These sources informed the design. The measurements compare CodeWeaver
revisions and execution modes only. No other translator was timed.

## What the profile changed

Profiling a 160-module C to C++ migration showed 106,400 calls to
`IRNode.children` and 960 scans for reassigned names in a workload of 320
functions. The updated traversal pushes children directly onto the stack,
caching field order while reading values on each visit. Schema checks use a
registry lookup. Planning collects unsupported nodes and counts in one walk.
C++ emission skips reassignment analysis for scalar-only signatures and
shares one scan across reference candidates in each signature.

The execution tests exposed a separate correctness issue. For inputs
`x = -16` and `y = -3`, C returned `-19` for `-(-x) + y`. The generated
TypeScript compiled successfully and returned `-20` because the two minus
signs became a decrement. Parentheses now separate repeated signs.

## Single-target conversion

This local comparison used Python 3.13.18, one 64-file project per source,
and five runs per direction. Each file contains two integer functions with
distinct names. Times include scanning through file generation and exclude
compiler validation, fixture construction and output hashing. The baseline
used the source tree at `96d0d6b` with the same benchmark harness. The
updated run used `a632174`. The two revisions ran sequentially, so machine
load can affect the difference. The median of the 20 percentage reductions
was **18.5%**. All 20 output tree fingerprints matched the baseline.

| Source → target | Baseline median (ms) | Updated median (ms) | Time saved |
| --- | ---: | ---: | ---: |
| c → cpp | 58.06 | 45.99 | 20.8% |
| c → java | 49.93 | 41.78 | 16.3% |
| c → typescript | 39.70 | 32.44 | 18.3% |
| c → python | 37.61 | 30.42 | 19.1% |
| cpp → c | 55.63 | 45.91 | 17.5% |
| cpp → java | 50.69 | 43.06 | 15.0% |
| cpp → typescript | 40.01 | 34.44 | 13.9% |
| cpp → python | 39.30 | 32.73 | 16.7% |
| java → c | 58.21 | 47.64 | 18.2% |
| java → cpp | 61.37 | 48.07 | 21.7% |
| java → typescript | 42.33 | 35.77 | 15.5% |
| java → python | 39.66 | 32.91 | 17.0% |
| typescript → c | 57.89 | 47.52 | 17.9% |
| typescript → cpp | 60.50 | 46.42 | 23.3% |
| typescript → java | 51.67 | 41.97 | 18.8% |
| typescript → python | 44.05 | 30.74 | 30.2% |
| python → c | 55.91 | 43.11 | 22.9% |
| python → cpp | 61.96 | 42.99 | 30.6% |
| python → java | 51.33 | 38.75 | 24.5% |
| python → typescript | 38.06 | 29.41 | 22.7% |

## Four outputs from one input project

For each source, the benchmark alternated between a batch and four separate
migrations over six runs of each mode on the updated revision. Every run
wrote fresh files. Fingerprints of the two output trees matched in each
trial. Speedup is the separate median divided by the batch median. These
figures measure conversion only. Validation still runs separately by default.

| Input | Separate median (ms) | Batch median (ms) | Speedup |
| --- | ---: | ---: | ---: |
| c | 160.01 | 82.85 | 1.93x |
| cpp | 154.93 | 77.36 | 2.00x |
| java | 168.98 | 89.34 | 1.89x |
| typescript | 170.34 | 86.88 | 1.96x |
| python | 156.69 | 85.55 | 1.83x |

## Reproduction and limits

Run from a checkout with the five language toolchains and Node on PATH.
The execution checks used Apple Clang 21, javac 21, TypeScript 5.9.3 and
Node 26.13.0. Check for skipped tests if any are unavailable.

```sh
PYTHONPATH=src:. python3 benchmarks/language_matrix.py --modules 64 --runs 5 --json /tmp/matrix.json
PYTHONPATH=src:. python3 benchmarks/batch.py --modules 64 --runs 6
PYTHONPATH=src:. python3 -m unittest tests.integration.test_language_matrix tests.integration.test_batch
```

The execution checks compare each original library against each translated
one on 231 input pairs for loops and calls, 231 for recursion and 231 for
generated expressions. Across 20 directions this gives 13,860 comparisons
on three small workloads. The 64-file throughput benchmark checks output
stability separately. Neither exercise establishes correctness outside the
[documented subset](../docs/support-matrix.md#portable-integer-functions).
Measuring independent production projects and peak memory would give a
stronger basis for choosing between sharing and parallel generation.
