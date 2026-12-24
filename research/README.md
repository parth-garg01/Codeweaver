# CodeWeaver journal study

[Read the draft](manuscript.pdf) · [Graphical abstract](graphical-abstract.pdf) · [Study plan](PLAN.md) · [Saved results](results/)

The paper asks whether selecting inputs by their effect on a return value
improves fault detection under a four-call cap. The measurements are local and
the draft is private. No manuscript or repository release has been submitted.

## Adaptive verification follow-up

The [two-page supplement](followup.pdf) and [study design](FOLLOWUP.md)
describe a separate extension to the original paper. The [coverage proof](COVERAGE.md)
covers the completed batch with a fixed model, pool and equal costs.
The [CLI guide](../docs/semantic-migration.md#adaptive-arithmetic-probes)
and [learning guide](../docs/fault-models.md) describe use on trusted libraries.

From the repository root with the five toolchains on PATH and full Git history,
run `bash research/reproduce_followup.sh`. It audits the stored timing record,
loads the initial learner from 29d29fd, executes historical translations and
rebuilds all six deterministic records in a fresh directory. It runs trusted
code without a sandbox. To measure elapsed times again, separately follow the
[comparison protocol](comparison/README.md) on an idle machine. The generator
dependencies are needed only for that timed experiment.

| Evidence | Scope |
| --- | --- |
| [Original corpus](results/adaptive.json) and [disjoint holdout](results/adaptive-holdout.json) | Rows are in generator order. The holdout skips the first 1,000 expressions. The unmodeled operator comparison includes uniform completion of early stops. Learned rules were disabled in both panels. |
| [Language matrix](results/adaptive-routes.jsonl) | Forty cases covering adaptive selection and incremental replay. Each entry gives the source and target hit counts for first execution, unchanged replay and incompatible target in that order. |
| [Historical trials](results/comparison.json) | Four underlying fixes and ten cases on one host. The 120 trials per arm reuse the same inputs across seeds. Each call count represents a source and target pair. |
| [Initial learner](results/fault-transfer-initial.json) and [revised learner](results/fault-transfer-revised.json) | Repeated splits of the same historical observations. Revisions followed inspection of the initial weaknesses. |
| [New input rows](results/fault-fresh.json) | Both learners' diagnostic panels use the predictor API. The revised learner predicted the failures on 64 fresh inputs per route for two known defects. The CLI arithmetic generator cannot generate the mixed float-to-integer rounding fixture. |

## Start with the saved evidence

Run the following from the repository root. The first command checks saved
records using Python and repository code. The second also compiles an
independent C evaluator, reconstructs the prefixes and recomputes the expected
gain from spending unused calls. Both leave the records unchanged.

```sh
export PYTHONPATH=src:.
python3.13 -m research.check_results
python3.13 -m research.sensitivity
```

Use the audit to check pairing, counts, per-program aggregates, sampled changes,
replay decisions, medians, memory budgets and selected schedules. It cannot
establish provenance, prove equivalence or establish that saved measurements
actually occurred. Re-execute trusted code to test the claims independently.

| Question | Materials | What to check |
| --- | --- | --- |
| RQ1. Which sites need review? | [Detector study](risks.py), [challenge](stress.py), [development](results/risks.json), [first challenge](results/stress.json), [regression](results/stress-regression.json) | Keep the initial 52/72 challenge score separate from the post-fix 72/72. The denominator excludes rejected and unsupported cases in the development panel. |
| RQ2. Which inputs expose a change? | [Selector evaluation](probes.py), [C evaluator](mutants.c), [rows](results/programs.jsonl), [totals](results/probes.json), [sensitivity](results/sensitivity.json) | Of 20,000 modeled changes, 12,651 were detectable in the finite pool. Guided selection caught 11,814. Fixed edges and bit diversity performed better on the unmodeled operators. |
| RQ2. Do the predictions survive compilation? | [Sample](results/toolchains.json), [FPBench](results/kernels.json) | The sample spans 20 different expressions on 20 routes. The kernel panel uses the same five arithmetic trees on every route. |
| RQ3. What can an independent process verify? | [Study](replay.py), [outcomes](results/replay.json) | Of 528 checker invocations, half requested execution. Checksums alone left the 88 resealed false claims unverified. Actual replay rejected them. |
| RQ4. Does tuning help? | [Study](optimization.py), [samples](results/tuning.json) | Fresh measurements use disjoint inputs. Read selected-to-baseline time ratios below one as faster. The 5% band is descriptive. |

The primary corpus has 1,000 syntactically distinct programs, five change
locations per program, four modeled fault families and one additional operator
family. Each line of `programs.jsonl` stores the expression, selection time in
nanoseconds, zero-based row indices into `probes.pool()`, detectable counts and
per-strategy hits. Family order is given in `probes.json`. The uniform baseline
uses exact probabilities without replacement. Fractional detections are
expectations. The analysis resamples programs and preserves within-program
pairing. The locality ablation and completion analysis extend the original
plan. Neither was externally preregistered.

## Fresh replication

Use a trusted complete Git checkout with local history including `f8637e9`
and `459cf80`. The scripts execute generated programs and local compilers.
Use a disposable controlled host. They provide no OS sandbox. The original
machine used macOS arm64 on Apple M5, Python 3.13.18 with pip 26.2.2, Apple
Clang 21, OpenJDK 21, Node 26.13.0 and TypeScript 5.9.3. The challenge checks
hashes of the installed CPython and pip-vendored function bodies. Review any
changed source separately instead of disabling the check.

```sh
# When TypeScript is missing, install the pinned compiler locally.
npm install --prefix "$PWD/.codeweaver/tools" typescript@5.9.3
export PATH="$PWD/.codeweaver/tools/node_modules/.bin:$PATH"

bash research/reproduce.sh --quick
bash research/reproduce.sh --full
```

The quick path needs Python, its reviewed library sources, Git, Bash, tar and
a C compiler. It compares the historical detector with the first revision,
re-evaluates the challenge and regression separately, then rebuilds the
arithmetic scores and sensitivity analysis. It checks each program after
excluding elapsed time. The full path includes those steps and all five
toolchains. It reruns the sample, kernels, certificate controls and timing
panel followed by the consistency audit. Keep the host idle during timing.
Timings, schedule choices and performance classifications can change.

Both modes work from the committed revision and print a fresh temporary
directory. `run.txt` records the revision and mode. `recorded/` holds the
original data and `research/results/` holds the new measurements. Running
the individual experiment scripts directly can overwrite the tracked files.
Do not replace the original results with a faster rerun.

## Same-host repeat

A second full run at `edec122` reproduced all non-timing fields of the
arithmetic summaries, the toolchain and kernel records, the risk panels
and all 528 replay decisions. The [repeat files](results/repeat/) retain
the new summaries, checker timings and raw tuning trials. The first timing
panel selected the shared schedule 19 times and the repeat selected it 16
times. TypeScript to C++, C to TypeScript and C to C++ switched to baseline.
All 20 classifications stayed in the same 5% bands. Both runs used an Apple M5.

To audit the repeat files after setting `PYTHONPATH`, run

```sh
python3.13 - <<'PY'
from research.check_results import load, certificates, schedules
certificates(load("repeat/replay"))
schedules(load("repeat/tuning"))
a, b = load("probes"), load("repeat/probes")
for data in (a, b):
    del data["medianGuidedNs"]
assert a == b
PY
```

## Rebuild the paper

The editable sources are [manuscript.typ](manuscript.typ),
[graphical-abstract.typ](graphical-abstract.typ) and [figure.typ](figure.typ).
The figure reads the recorded score file. The prose and tables describe the
original run. Reconcile them explicitly before changing the data.

```sh
uv run --no-project --with typst==0.15.2 python - <<'PY'
from pathlib import Path
import typst
for name in ("manuscript", "graphical-abstract", "followup"):
    src = Path("research", name + ".typ")
    src.with_suffix(".pdf").write_bytes(typst.compile(str(src)))
PY
```

The five FPBench extracts are pinned to
[408c85c0](https://github.com/FPBench/FPBench/tree/408c85c030990e6bf08b7b9f5abeb6b23ac452e7/benchmarks)
with the [MIT notice](fpbench/LICENSE.txt). The older real-library pilot
and whole-file failures are described in [the pilot report](../benchmarks/semantic-results.md).

## Before submission

The intended venue is *Software Testing, Verification and Reliability*.
Check the applicable year, subject category and ranking system with the
institution. Follow the [journal author instructions](https://onlinelibrary.wiley.com/page/journal/10991689/homepage/forauthors.html).
The local PDF is a research draft. Human authors must confirm the author
order, affiliations, corresponding author, contribution and AI disclosures,
funding, competing interests, data availability and release decision.
Add confirmed authors to the graphical abstract and check all claims and
references. Resolve patent and prior-disclosure questions before public release.

Remaining external validity gaps include defects from independent projects,
independent labeling and performance across additional hosts and workloads.
Preserve this panel as a completed study when designing the next one.
