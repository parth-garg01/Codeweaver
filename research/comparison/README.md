# Historical translation defects under a shared time limit

This follow-up is separate from the original study. The cases in `corpus.py`
are a purposive sample of four CodeWeaver fixes. Each fixture comes from or
reduces a regression in the specified fixing commit. The evaluator must build
the actual translations from its parent and the fix, require a discrepancy
on the parent and require agreement across the complete finite pool on the fix.
No mutation of generated programs is allowed.

| Function | Historical regression in tests/integration | Reduction | Directions |
| --- | --- | --- | --- |
| score | 214c05f test_semantics.py | isolate signed addition in Java | Java to Python, C, C++, TypeScript |
| size | 263213d test_observations.py | extract Unicode length | Python to Java, C, C++, TypeScript |
| rewrite | d1e576d test_observations.py | literal replace including repeated matches | Python to TypeScript |
| rounded | dcf6545 test_semantics.py | extract async ties-to-even rounding | Python to TypeScript |

## Plan before running the comparison

- Use 64 fixed, bounded inputs per fixture. Randomize their order identically
  across tools within each of 12 paired seeds, starting at 241226. Rotate tool
  order. Distinguish 4 root fixes from 10 route cases and from repeated trials.
- Give each strategy 25 ms of elapsed time per route and trial. Start with
  loaded generators and compiled, warmed source and target processes.
  Include generation, ranking, communication, both executions and comparison
  in the deadline. Charge a late answer as a miss. Stop at the first mismatch.
- Compare Hypothesis and fast-check generating indices into the same pool
  against CodeWeaver ranking four rows before exploring remaining inputs in
  shuffled order. Also record plain shuffled order as a control. Use the
  integer effect model for score. The other fixtures have no applicable
  static model, so use exploration alone. Give no tool the prior failures,
  fixed outputs or the discrepancy map.
- Report detection by deadline, calls and first detection time. The finite
  pool measures selection and driver costs, not unconstrained generation,
  build time, time to translate or default whole-framework CLI performance.
  Repeated routes, easy faults and small samples limit generalization.

## Reproduction

Use the project root and full Git history including the pinned fixes and their
parents. Only run in a trusted environment. The harness compiles and executes
local historical code and provides no OS sandbox. It uses POSIX pipes and
requires Python 3.13, Node 26, Java 21, cc and c++. The Python and JavaScript
testing dependencies are confined to the study.

```sh
npm install --prefix "$PWD/.codeweaver/study" fast-check@5.0.1 pure-rand@8.4.2 typescript@5.9.3
export PATH="$PWD/.codeweaver/study/node_modules/.bin:$PATH" PYTHONPATH=src:.
uv run --no-project --python python3.13 --with hypothesis==6.177.3 python -m research.comparison \
  .codeweaver/study/node_modules/fast-check /tmp/codeweaver-comparison.json
```

Choose a new output path on each run. No results are overwritten. The harness
invokes Hypothesis `find` and fast-check `assert` without shrinking or a saved
example database. The parent process uses a single monotonic clock and an
identical line protocol to request inputs from each strategy. All strategies
receive the entire shuffled pool. Each proposal selects one row. Each trial
records original pool indices, elapsed time to first disagreement or stop,
and whether the result arrived late. The Java model uses the single expression
from the minimized fixture. Neither external tool receives a custom model.
Framework setup within a trial, pipe latency, scheduling and warm-up effects
can dominate these small programs. A result arriving after the limit receives
no credit, even if the final call reveals a discrepancy. The limit does not
kill an in-flight call. Cleanup after a hit or stop is excluded. The driver
aborts on setup errors, an unresponsive child, missing pre-fix differences or
any post-fix disagreement. Interpret median times conditional on detection.

Use `python3.13 -m research.comparison.check /tmp/codeweaver-comparison.json`
to audit the record without invoking testing tools. The checker predicts
the pre-fix differences from the four historical behaviors, checks the
route and seed schedule and recomputes the deadline decisions and totals.
It cannot authenticate elapsed times or establish that the trials occurred.
