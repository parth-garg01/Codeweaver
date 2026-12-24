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
