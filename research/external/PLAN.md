# External validation, 24 December 2026

CodeWeaver baseline 43d4612. This internal protocol follows inspection of
the published failure logs and precedes local execution. No external
preregistration. Keep the original and follow-up results unchanged.

## External wrong-answer corpus

Use the [CoTran archive](https://github.com/PrithwishJana/CoTran/tree/c02d3b4ef856c676c3924dd720824e581a30f1a5)
and [AVATAR-TC study](https://doi.org/10.3233/FAIA240968). The manifest
fixes a purposive sample of 50 distinct test problems with short, nonempty,
apparently different outputs, one to three numeric input tokens and reviewable
programs. We inspected candidate lengths and outputs before selection. Use
the source at its published one-based row and the detokenized output from
the corresponding model's execution log. Reverse source tokenization only.
Require successful source and translated execution, source agreement with
the published expected answer and target agreement with the published wrong
answer. Compare whitespace-separated tokens, ignoring case and equivalent
numeric spelling. Report compilation, execution, timeout or discrepancy
failures separately. Never replace a failed case after selection.

The unit is one externally generated faulty translation per distinct problem.
This sample cannot establish independent compiler root causes or an overall
translation accuracy rate. These are errors by other translators. Keep the
four internal fixes separate. No benchmark code is redistributed.

## Transfer beyond the two historical defects

Use the frozen learner directly, with no tuning. Analyze four previously
untested computation families with five problems each, using these test rows.

- Sequence generation uses 23, 352, 666, 1052 and 1540.
- Digit or bit processing uses 47, 785, 850, 1061 and 1016.
- Conditions use 65, 205, 510, 568 and 598.
- Quotient and counting logic uses 132, 138, 172, 786 and 1564.

Use 16 calibration and 16 test rows per verified pair. Choose one or two
positive integer coordinates in 2..40 or 2..12 respectively, using the lower
triangle restriction x < y for ordered intervals (598, 1564) and k <= n²
for 138. Exclude the published input. Sort independent of outcomes by a
fixed hash. Split by parity of the sum to prevent train/test input overlap
across tasks. Exclude and count execution errors.

1. Zero-shot transfer fits hints from calibration rows of the other three
   families only, using the same direction, integer domain and arity.
2. Local adaptation fits a fresh model from the same program's calibration
   rows only, then predicts its unseen test rows. No changes to the learner.
3. Report abstentions, hits, false alarms, missed discrepancies and prevalence.
   Run the production adaptive ranker on the same test inputs with no
   static effects, with and without learned hints, measuring first-hit and
   four-call detection separately. Compare expected uniform detection.
   No test labels may be available to the selectors. These are differential
   probes of observed behavior outside the reference witness. Problem-specific
   validity and source correctness on extra inputs remain unverified.

The computation groups are assigned manually by task, not independently
validated causal labels. Keep their measurements separate from the 50
published witnesses and the independently sourced open-source library study.
