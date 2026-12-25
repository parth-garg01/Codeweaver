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

## Measurements

The protocol was committed at `4321493` before running either method against
the panel. The prior adaptive scores were already known. The pinned solver
and the separate search agreed on all 1,000 modeled optima.

| Four-call selector | Modeled hits | Operator hits |
| --- | ---: | ---: |
| Adaptive CodeWeaver | 11,735 | 4,855 |
| Optimal modeled coverage via HiGHS | 11,760 | 4,803 |
| FSCS-ART, mean over replicated suites | 4,590.53 | 4,697.78 |
| Detectable in the 132-row pool | 12,545 | 4,957 |

CodeWeaver attained the modeled optimum on 975 expressions and fell short
by one on the remaining 25. It attained 99.79% of the aggregate optimum.
The paired modeled difference per expression was −0.025 with a 95% bootstrap
interval of −0.035 to −0.016 against the solver. On the unmodeled operators,
the difference was +0.052 with an interval of 0.026 to 0.078, conditional
on the solver's choice of one optimum. See [the score file](results/specialists.json)
for all contrasts. A high fraction of the optimum applies to these generated
expressions and finite predictions. It does not measure translation accuracy.

## Reproduce the comparison

Run from the project root with a C11 compiler and the pinned scientific Python
environment. There are no changes to CodeWeaver's runtime dependencies.

```sh
export PYTHONPATH=src:.
uv run --no-project --python python3.13 --with scipy==1.17.1 --with numpy==2.4.2 python -m research.specialists > /tmp/specialists-repeat.json
cmp /tmp/specialists-repeat.json research/results/specialists.json
python3.13 -m unittest tests.unit.test_specialists
```

The result records the input indices of one modeled-optimal suite and the
two scores in modeled, operator order for each method. FSCS-ART indices are
regenerated from the seed. Pinned versions on this host reproduced the
file byte for byte. Other builds can break solver ties differently.

The objective cross-check discards duplicate masks and masks contained in
another modeled mask. Replacing a subset with its superset never decreases
the union. If the superset was already selected, any unused row can fill
the vacated slot. Enumerating combinations of up to four remaining maximal
masks therefore suffices to check the optimal count.

## Sensitivity to ties

After scoring the solver, we enumerated attainable unions of exactly four
distinct rows, retaining multiplicities for identical masks. For each
modeled optimum we computed the minimum and maximum operator hits. On 323
expressions that range was nonzero. Summing extrema yielded 4,515 to
4,938, spanning both the solver's 4,803 and adaptive selection's 4,855.
This diagnostic uses operator labels after selection. It cannot serve as
a blind baseline. Recompute [the ranges](results/specialist-ties.json)
with `PYTHONPATH=src:. python3.13 -m research.specialist_ties`.
