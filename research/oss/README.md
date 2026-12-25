# Independent open-source input panel

## Design before measurement

Use 12 files from eight external repositories. The panel deliberately
selects 13 small, self-contained functions near CodeWeaver's supported
domains. It includes two Python string operations likely to stress the
subset. This is a convenience sample of upstream inputs. The measurements
are by the tool developers and do not estimate repository-wide accuracy.

1. Fetch the complete pinned files listed in [files.json](files.json).
   Verify SHA-256 before parsing. A GitHub source URL has the form
   `https://github.com/{repo}/blob/{revision}/{file}`. The function ranges
   are inclusive and one-based. No upstream source is bundled.
2. For each file migrate its unmodified bytes in isolation to the other
   four destinations. Use standard validation and report every status.
   Dependencies from other files are unavailable. No whole file is executed.
3. Isolate the reviewed functions from the same files. Do not modify
   statements. Normalize line endings, wrap Java static methods in a
   class, and add the TypeScript binary64 directive and an export.
   Run each function on its fixed input grid in [corpus.py](corpus.py)
   with each destination. Retain translation and execution failures.
   Compare source and target observations on the same rows. Replay all
   matched records with the separate certificate checker. It shares
   typed observation drivers with the issuer.
4. Count completed comparisons per function and direction, keeping
   mismatches separate from unexecuted cases. Observations measure the
   behavior of the extracted functions even where inputs may be outside
   application conventions. No defect is counted from parser rejection.

| Upstream | License file at pinned revision | Functions |
| --- | --- | --- |
| [TheAlgorithms/C](https://github.com/TheAlgorithms/C) | LICENSE (GPL 3) | Bisection polynomial, board key |
| [TheAlgorithms/C-Plus-Plus](https://github.com/TheAlgorithms/C-Plus-Plus) | LICENSE (MIT) | Two probability addition rules |
| [apache/commons-numbers](https://github.com/apache/commons-numbers) | LICENSE (Apache 2.0) | Representable delta, compensated product residual |
| [apache/commons-math](https://github.com/apache/commons-math) | LICENSE (Apache 2.0) | Midpoint |
| [pmndrs/maath](https://github.com/pmndrs/maath) | LICENSE (MIT) | Signed triangle area |
| [pallets/click](https://github.com/pallets/click) | LICENSE.txt (BSD 3-Clause) | POSIX name conversion |
| [pallets/werkzeug](https://github.com/pallets/werkzeug) | LICENSE.txt (BSD 3-Clause) | Entity header classification |
| [TheAlgorithms/Python](https://github.com/TheAlgorithms/Python) | LICENSE.md (MIT) | Sequence sum, palindrome, determinant |

## Measured results

Of 48 whole-file attempts, 38 failed validation, five were incomplete,
three passed and two passed with warnings. All five passes came from
TheAlgorithms/Python. None of the complete files were executed.
Of 52 function routes, 46 replayed successfully on 4,206 calls. The C
backend rejected Werkzeug's header classifier. TypeScript observation
failed for the Click and Werkzeug extracts. These exclusions account for
46 of 4,276 planned calls.

The remaining 24 calls exercised Click's `_posixify` on C, C++ and Java.
The [record](../results/oss.json) retains the five differing calls.
On C and C++, `Ω\nX` returned `Ω-x` instead of `ω-x`. On all three targets
`A\u00a0B` retained the nonbreaking space instead of returning `a-b`.
These observations are grouped by input and target, without assuming
independent causes. See the [reproduction commands](../README.md#check-and-reproduce-the-extensions).

## Compatibility follow-up

The [intermediate run](../results/oss-repaired.json) after the text fixes
had zero differences on 4,230 comparisons. The private TypeScript functions
still failed during observation. We added an export only to the temporary
test module and implemented guarded translation of literal doctest examples.
The [rerun](../results/oss-final.json) replayed 4,257 comparisons across 51
routes. C rejected one extract with 19 planned cases. Whole-file outcomes
were seven passes (four with warnings), two incomplete and 39 failed.

The [seven extra files](additional.json) come from distinct projects and
were tested as whole files only. [No route passed](../results/oss-additional.json).
The counts describe one file per repository and four target languages.
See the [replication instructions](../REPLICATION.md).
