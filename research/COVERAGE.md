# Coverage guarantee for adaptive selection

## Claim and assumptions

Fix a finite set of valid, distinct argument rows and an execution budget
of at most k additional rows, all of equal cost. Each row r has a fixed
finite label set E(r), excluding effects already covered by user seeds.
Labels can be predicted arithmetic differences or diagnostic events. Count
a label at most once. Learned predictions and exploration features are
preferences, separate from the objective. The selector does not change the
pool or label map during one batch.

Let F(S) be the size of the union of E(r) over S. Let OPT be the greatest
F(S) for at most k rows, with k capped at the number available. For k = 0
both scores are zero. For k > 0 the adaptive suite A satisfies

    F(A) >= F(G) >= [1 - (1 - 1/k)^k] OPT,

where G greedily adds a row with maximum marginal coverage until k or
saturation. More strongly, every label covered by G is covered by A.
At k = 4 the worst-case factor is 175/256, or about 68.36% of the
best attainable modeled coverage with four calls in this pool.

## Proof

Initially the unprocessed greedy suffix covers every label in G. Suppose
the adaptive prefix and remaining suffix together still cover them all.
Release the next greedy row g from the suffix. Require the next selection
to include every greedy label absent from both the current prefix and
shortened suffix. At least g qualifies, because earlier choices excluded
reserved suffix rows. Any qualifying selection preserves the invariant.
Once the suffix is empty, the prefix covers G. Adding exploration rows
cannot reduce coverage. This argument allows arbitrary learned preferences,
even misleading ones, within the eligible set.

For any prefix P, the labels in an optimal suite still missing from P are
contained in the union of at most k residual row sets E(r) minus the labels
of P. Thus some row gains at least (OPT - F(P))/k whenever the gap is
positive. Each greedy step multiplies the remaining gap by at most 1 - 1/k.
Iterating from the empty set proves the factor. Stopping early means all
residual sets are empty. This is the classical maximum coverage argument
of [Nemhauser, Wolsey and Fisher (1978)](https://doi.org/10.1007/BF01588971).
The suffix invariant transfers that result to the adaptive substitutions.

## A computable upper bound

For each prefix P before a greedy step, sum the k largest residual set sizes
and add F(P). This upper-bounds OPT by the same union argument. Taking the
minimum across such prefixes and the full pool union size gives U, reported
as optimumUpperBound. When U is positive, coveredCount / U lower-bounds the
fraction of optimum achieved on this instance. Equality of the two fields
certifies optimal modeled coverage. When U is zero the pool offers no new
labels. Counts exclude seed labels. The output includes greedyLabels and
the required labels per adaptive step so the inclusion test is inspectable.

## Limits and checks

The result covers only completed suites. It gives no prefix guarantee when
a deadline interrupts execution, no lower bound on detection of unknown
faults, no equivalence proof, and no estimate of translation speed. A
different pool, costs, or labels that change online require separate analysis.
Selection uses two passes over the pool per slot with set operations and
a top-k calculation. Model fitting and construction of the effect matrix
are additional costs.

Run `python3.13 -m unittest tests.unit.test_adaptive` with PYTHONPATH=src:.
The exhaustive test compares every 3-by-3 incidence matrix at all three
positive budgets to enumerated optima and independently computed greedy
labels. It also checks the upper bound and uses an arbitrary preference.
