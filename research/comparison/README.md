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
