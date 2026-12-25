# Replicating the branch and external studies

The [local plan](EXTENSION.md) preceded execution. Treat the earlier
working tree as development data. The base revision alone omits the
changes in this working copy. Preserve a copy of the tree with the results.
All commands start in the repository root.

## Check the saved observations

```sh
export PYTHONPATH=src:.
python3.13 -m unittest tests.unit.test_guided tests.unit.test_extension
python3.13 -m research.discovery | cmp research/results/discovery.json -
python3.13 -m research.architecture --audit research/results/native-arm64.json
```

The audit checks all 160 controlled fault counts and first hits against
the saved queries. The external analysis reconstructs selection orders and
paired statistics. It also checks the identity list, original witnesses and
input variation scheme. These checks do not execute third-party programs.

## Controlled experiment

```sh
work=$(mktemp -d)
uv run --no-project --python python3.13 --with-requirements research/requirements-branches.txt python -m research.branches "$work/branches.json"
```

The optional container runs the evidence tests by default. Its build context
excludes the review forms, manuscript, repository history and upstream code.
The Python patch release and base image can vary. Docker is unverified on
the study host. The image has no native benchmarking or external execution
toolchains.

```sh
docker build -f research/Dockerfile -t codeweaver-study .
docker run --rm --network none codeweaver-study
docker run --rm --network none codeweaver-study python -m research.discovery | cmp research/results/discovery.json -
docker run --rm --network none codeweaver-study sh -c 'python -m research.branches /tmp/b.json && cat /tmp/b.json' > "$work/container.json"
```

Each case has four visible disjoint intervals and a single faulty target
interval. Count every target call, including the metamorphic anchor. A
source call accompanies each ordinary differential probe. Source modeling
is additional work, charged in elapsed time. The solver extracts and
solves each conjunction using Z3. Hypothesis uses the generate phase only.
The edge and distance strategies are small custom adaptations. All methods
receive one seeded run per case. The seven budgets score prefixes of the
same run. The affine variant ranks a reduced candidate pool. The other
effect variants rank the entire domain.

Keep both phases when comparing exact Z3 query sequences. A guard can
have several satisfying integers. Running Z3 alone without the intervening
timed solves changed the selected integers in five of 160 cases on this
host. It preserved every guard and first-hit index. Replaying all methods
with the original method order and intervening solver calls reproduced
all 1,920 query sequences and first-hit outcomes for the call budgets.

The 25 ms trial reruns each method in a separately randomized order, with
a 64-call ceiling. Count only hits completed within the limit. Setup
includes proposals, modeling and ranking, with imports and fixture
construction outside the core trial. Offline methods plan up front.
Online methods can stop on detection. Hypothesis can finish its generation
phase after we stop making target calls. Treat timing as descriptive and
machine dependent. Compare call counts and the saved first-hit vectors
separately from elapsed time. The scaling grid times modeling and selection
in nanoseconds, with five repetitions per configuration.

## Reproduce the precision example

This example uses a hand-written Python fixture and compiles the
translation with TypeScript. Review the [saved input and
observations](results/guided-example.json) before running. An exit code of
one from verification reports the expected behavioral mismatch.

```sh
mkdir "$work/source"
printf 'def score(x: int) -> int:\n    if x >= 100000000:\n        return (x*x+1)-x*x\n    return 1\n' > "$work/source/lib.py"
codeweaver migrate "$work/source" --to typescript --out "$work/out"
codeweaver verify "$work/source" --out "$work/out" --function score --guided 2 --online --minimize 32 --allow-tests
```

## External and open-source reruns

Read the [isolation and toolchain notes](README.md#check-and-reproduce-the-extensions)
first. External execution requires a disposable macOS environment with
reviewed inputs. The code can read local files. Run only in an appropriate
isolated workspace. The lock comparison retrieves no new material once the
archive is cached.

```sh
python3.13 -m research.external "$work/archive" --fetch
python3.13 -m research.external.expand "$work/archive" | cmp research/external/expanded.json -
python3.13 -m research.external.expand "$work/archive" --record "$work/expanded.json"
python3.13 -m research.discovery --expanded "$work/expanded.json" > "$work/discovery.json"
python3.13 -m research.oss "$work/oss-final.json"
python3.13 -m research.oss "$work/oss-additional.json" --additional
```

The original archive panel contains 50 confirmed problems. Of 110 further
candidates, 104 reproduced both archived outputs. Three failed to compile
and three did not reproduce. The 1,664 witness-excluding variations test
differential discovery. They may violate input constraints. No correctness
oracle is claimed for them. A failed pair consumes a probe and counts as
a miss. The primary four-call feedback contrast uses a paired estimate,
5,000 problem bootstrap replicates and an exact two-sided sign test.
The power calculation is a design sensitivity scenario, independent of the
observed effect. We adjust the other four budgets together using Holm.
We group whole-file outcomes by repository before resampling. The original
eight projects alone contribute to the paired estimate.

## Blinded output review

The [pack](review-pack/) contains randomized A/B outputs and blank forms.
Give each reviewer the same cases and their own form. Do not show them the
model logs or the other reviewer's answers before both forms are frozen.
For each problem, compare the outputs with the reference on the supplied
input. Record which output agrees using A, B, both, neither or uncertain.
Check numeric tolerance and valid alternative answers against the task
statement if available. Record a short reason and reference for each
decision. Keep ambiguous cases for adjudication. This exercise reviews
witness outputs only. It cannot establish independent causes or validate
the generated variations.

```sh
python3.13 -m research.review "$work/forms"
# After the two reviewers complete independent forms
python3.13 -m research.review "$work/forms" --score
```

Scoring rejects missing entries and returns raw agreement, Cohen's kappa
and contested IDs. Kappa is null when expected agreement is one. Preserve
the initial forms and document adjudication separately. No human votes
have been recorded. For native replication see [architecture.md](architecture.md).

## Applicability and comparators

Use the same Python environment and upstream isolation precautions as above.
The [local plan](APPLICABILITY.md) describes the comparison. The previous
results remain available. To check the new saved data without executing
upstream code, run

```sh
export PYTHONPATH=src:.
python3.13 -m unittest tests.unit.test_applicability
python3.13 -m research.around | cmp research/results/around.json -
```

Use a fresh temporary folder and the archive cache described above.
The remaining block excludes all 160 prior candidates, including exclusions.
The fresh generated panel uses five guard counts with 40 programs each.
The solver reads conditions from the source AST. The two CodeWeaver methods
share the generated pool restricted to the signed domain. The diversity and
shuffle controls use the complete signed interval. Planning excludes target
execution. Expect timing variation and different satisfying models from Z3.

```sh
python3.13 -m research.external.expand "$work/archive" --remaining | cmp research/external/remaining.json -
python3.13 -m research.external.expand "$work/archive" --remaining --record "$work/remaining.json"
uv run --no-project --python python3.13 --with-requirements research/requirements-branches.txt python -m research.guard_trials "$work/guards.json"
```

Set CHECKOUT to the parent of the local upstream repositories. The [original](oss/files.json),
[additional](oss/additional.json) and [conversion](oss/conversions.json)
manifests pin each file. In particular use the date-fns checkout at a9739fb3.
The following commands compile and run trusted source and generated code.
Use Node with native TypeScript support and import.meta.main.

```sh
python3.13 -m research.oss "$work/original.json" --checkout "$CHECKOUT"
python3.13 -m research.oss "$work/additional.json" --additional --checkout "$CHECKOUT"
python3.13 -m research.oss.drivers "$CHECKOUT" > "$work/driver-execution.json"
python3.13 -m research.oss.conversions "$CHECKOUT" "$work/conversions.json"
```

The entry-point runner compares process success and console text for three
programs. The conversion runner extracts all literal numeric expectations
from the 21 upstream test files and checks them against Node before scoring
the four translations. It compares binary64 bits, including signed zero,
and stores the source bits and target digests. It does not run the package's
full Vitest suite. The extra cases include both signed zeros, positive and
negative values of 0.5, 1, 1000.5, 2^53 and 10^100. Preserve exclusions
when reusing the data. The earlier blinded review forms cover 154 cases.
