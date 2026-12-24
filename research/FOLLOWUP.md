# Follow-up study design

The baseline is f6e564e. This local design precedes the new measurements.
The first paper's data and selectors remain unchanged by default.

1. Compute the ordinary greedy suite for the same pool, seeds and budget.
   Replace each slot only if the prefix plus replacement plus pending greedy
   suffix can still attain the original count of covered modeled effects.
   Rank eligible alternatives using previously untested learned failure
   predicates, input diversity and marginal effects. Spend unused calls on
   exploration. Evaluate the finite coverage bound separately from real faults.
2. Learn hypotheses from disagreements and controls on previous numeric
   translations, separated by language direction, numeric representation and
   arity. Keep learned hints out of certificates. Test feedback on held-out rows.
3. Check reuse after unrelated edits, dependency changes, input changes and
   toolchain changes. Exercise both numeric domains across all 20 directions.
4. Recover real defects from version history. Compare with independently
   maintained generators on the same candidate domains and elapsed budgets.
   Record setup exclusions, overdue evaluations, failures and negative results.
5. Re-evaluate all 1,000 original expressions using the separate C scorer and
   four calls. Compare paired modeled and operator detections against the
   original selector. These are exploratory follow-ups on known data. Do not
   infer general translation accuracy or a speedup from modeled coverage.

Each panel has its own limitations. Historical defects are internal to
CodeWeaver. No second machine is assumed. Keep new outputs separate.

## Additional validation after the known-data panel

Freeze the selector at 109b06d with the feedback integration at 4d31daf.
After seeing the original panel's results, evaluate the next 1,000 distinct
expressions in the same random stream, skipping the original 1,000. Keep
the existing 132-row pool and four-call budget. Score the same fault models
in C and check that all greedy labels survive. Compare operator hits with
greedy, greedy completed uniformly, fixed edges and bit diversity.
Compare paired differences over expressions using bootstrap intervals.
This checks transfer within the same generator only. Keep learned rules
disabled for both generated panels so neither can see failure outcomes.

## Learning diagnostic on historical labels

Separately from the timed contest, use its recorded Java addition overflow
and Python rounding discrepancy maps to test model transfer to unseen rows.
For each paired seed, train on the first half of the shuffled rows and score
all rules on the remaining half with no feedback. Count trials issuing rules,
held-out true and false positives and missed failures. Report negative results.
This exploratory check uses the numeric predictor API directly. The CLI
binary64 generator requires a float result, so it cannot generate probes
for the rounding fixture returning an integer.

## Revision after weak initial transfer

Supplement threshold trees with a bounded search over empirical residues
and signed widths of individual and combined arguments. Retain only pure
training separators supported by validation. Repeat the diagnostic on the
same splits as a regression check. For fresh inputs, train once on all 64
historical rows per function and execute the original pre-fix translations
on the 64 new inputs below, keeping generation separate from scoring.

- Addition uses the Cartesian square of -2147483647, -2000000000, -512,
  -13, 9, 400, 1500000000 and 2147483646.
- Rounding uses quarter steps from 8 inclusive to 24 exclusive.

The new inputs use the same historical defects, so a successful result
does not establish generalization to independent defects.
