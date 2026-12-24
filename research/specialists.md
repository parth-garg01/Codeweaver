# Specialist selectors on a fixed arithmetic pool

## Plan before running

Use the previously scored 1,000 holdout expressions from `adaptive-holdout.json`.
These are expressions 1,001 through 2,000 in the frozen generator stream. This
comparison is a follow-up on known data. Avoid claims of independent validation
on new applications. Use all 132 rows and exactly four distinct calls per
suite. No training hints or measured operator changes may affect selection.
The budget constrains function calls only. Solver time and modeling costs are
outside the budget, so this comparison does not establish a speed advantage.

1. Regenerate the production adaptive selection from the Python effect sets.
   Require exact agreement with prior row indices and verify every modeled
   row against the separate C evaluator after selection.
2. Maximize the number of distinct modeled changes covered by four rows using
   a binary integer program. For each candidate use a binary choice variable
   and for each modeled change use a binary detection variable. Require the
   sum of choices to be four and constrain each detection by the sum of
   choices exposing it. Maximize the sum of detections. Use
   [SciPy's interface to HiGHS](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.milp.html)
   with zero relative gap. Require an optimal solver status and verify the
   objective independently by combinatorial search. Report the operator
   score of the suite returned by the pinned solver. Other optima may differ.
3. Run fixed-size-candidate-set adaptive random testing (FSCS-ART) following
   [Chen, Leung and Mak, 2004](https://doi.org/10.1007/978-3-540-30502-6_23).
   This is a finite-pool adaptation. Rank the distinct coordinate values in
   numeric order, with negative zero immediately before positive zero. This
   avoids overflow and distances dominated by extreme magnitudes. Start at
   a random row. At each next call draw ten distinct remaining candidates
   uniformly and maximize minimum Euclidean distance to previously chosen
   rows. Ties go to the first draw. Run 32 suites per expression from one
   Python random stream seeded with 241226. Average each expression's
   detection counts across the 32 suites, without pooling their coverage.
4. Score all suites using the C evaluator, with operator substitutions
   reported separately. Give paired differences (adaptive minus comparator)
   and percentile bootstrap intervals over expressions, using the original
   study's 5,000 resamples. Treat the contrasts as exploratory.

The exact method and CodeWeaver have the same modeled effect information.
FSCS-ART uses only the input pool. Operator substitutions are invisible to
all three methods during selection. The exact solver's optimum applies to
modeled labels in this finite domain. Optimality for unseen faults or
unrestricted inputs does not follow.
