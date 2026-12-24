# Learning input conditions from translation failures

CodeWeaver can use observed differences between a source and a target to
prioritize future test inputs. For example, failures concentrated in one
quadrant can lead to a rule such as `arg[0] >= 0 and arg[1] <= -1`.
The learner knows neither the cause of the discrepancy nor whether any
untested input will fail. A rule affects test selection only. Verification
still compares actual observations.

Use one private model file per family of related functions, outside both
projects. Its JSON stores **numeric input values and mismatch labels**.
Keep sensitive inputs private. CodeWeaver separates source and destination
languages, argument count and numeric domain within the file. Different
functions with the same signature and route share evidence when given the
same file. Use a fresh file for a new experiment or an incompatible
implementation. Updates atomically replace the file. Use one writer at a
time.

## How the learner decides

1. Keep the most recent 512 distinct rows per group. Duplicate observations
   never add support. A row observed with both labels is marked conflicted
   until it leaves this window. The complete file is limited to 8 MiB.
2. Order rows in each class by the SHA-256 digest of their compact JSON
   encoding. Withhold the first third of each class, rounded down, for
   validation. Conflicted rows are excluded from both sets.
3. Fit a decision tree of depth at most two. Select the argument and split
   with the largest absolute difference between the fractions of failing
   and passing training rows below the cut. Ties favor the first argument
   and then the lowest cut. Leave the gap between adjacent observations
   unclassified. For binary64, negative zero precedes positive zero, so
   `arg[0] <= -0.0` excludes positive zero.
4. Keep only pure failure leaves with at least two distinct training
   failures and a further validation failure. A validation pass or
   conflicting row matching the rule vetoes it. At least three distinct
   controls and three distinct failures are needed overall.

For each update, the report lists training, validation and conflict counts
and the accepted predicates with training and validation hits. Reopening
the model refits the rules from observations. Validation is internal to
each fit and can change after updates. It does not estimate performance
on independent programs. This model can miss rare failures, nonlinear
relationships and patterns requiring deeper splits. A missing rule says
nothing about translation correctness.

## Python example

This example uses synthetic labels to illustrate the API.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from codeweaver.fault_models import learn, predictor

with TemporaryDirectory() as tmp:
    route = Path(tmp) / "examples.json", "java", "python", "integer"
    rows = [[x, y] for x in (-2, 4) for y in range(3)]
    report = learn(*route, rows, [False] * 3 + [True] * 3)
    predict = predictor(*route, 2)
    assert predict([7, 9]) == {"arg[0] >= 4"}
    assert not predict([-1, 9])
```

The API accepts batches of 1–256 rows with 1–12 arguments each. Each
argument must be a signed 32-bit integer in the `integer` domain or a
finite float in `binary64`. A predictor is a snapshot. Create a new one
after training to see updated rules.

## From the command line

For trusted numeric libraries, record observed successes and failures in
one file, then use a snapshot of its learned rules for the next batch.

```sh
codeweaver verify arithmetic --out numbers --function score --cases rows.json --fault-model history.json --allow-tests
codeweaver verify arithmetic --out numbers --function score --generate --adaptive 4 --fault-model history.json --allow-tests
```

For homogeneous binary64 functions add `--observe` to both commands.
Generated probes require one supported arithmetic return expression.
A disagreement gives the ordinary failure exit status even when learning
succeeds. Inspect `faultModel.rules` for the resulting hypotheses. During
selection, `selection.adaptive.steps[].newRules` records which previously
untested rules matched each input. Dropping `--allow-tests` from the second
command previews the suite without updating the file. Learning is opt-in.
