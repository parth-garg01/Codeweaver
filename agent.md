# CodeWeaver handoff

Last checked 24 December 2026. Work locally on the current branch. The user wants
a Q2 software testing journal paper covering semantic risk detection, targeted
counterexamples, independently replayable certificates and constrained tuning.
The user requested feature commits and a maintained `agent.md` for chat transitions.
The project has a public remote. Keep unpublished work local pending the user's
disclosure decision. No journal submission, public upload or patent filing has
been made as part of this study.

## Resume here

Read this file, `research/FOLLOWUP.md` and `research/PLAN.md`, then run `git status -sb` and
`git log -12 --oneline`. Read the latest version before editing a file and
preserve other chats' changes. Check active work before starting overlapping
benchmarks, especially timing runs. Update this file at each milestone and
before handing off. Record what ran, limitations, artifacts and the next action.
Commit related files together, with no AI trailers.

The five requested follow-up items are implemented locally. Start with
`research/followup.pdf`, `research/README.md`, `research/COVERAGE.md` and the
follow-up results below. The 10-page manuscript predates these experiments.
The final full run passed 1,393 tests with all toolchains. Ruff lint and
formatting, mypy on 126 source files, the original results audit, original
quick replication, the comparison audit and the six deterministic follow-up
replications passed. The two supplement pages were rendered and inspected.
The separate timing contest ran once. No experiment or subagent is pending.

## Original study

The four experiments, FPBench cross-check, early-stop analysis and manuscript
are complete. 4e2ceaa includes the same-host repeat, updated ten-page manuscript
and guide. The editable Typst files and graphical abstract are in `research/`.
See `research/README.md` for
the guide and submission decisions. Changes from the other chat are integrated
in 7a4d484 and 6580ae0. The complete suite passed 1,364 tests after integration.
A clean rerun of the risk and arithmetic panels matched the saved results.
Both quick and full replication at edec122 passed. The independent C evaluation
gave 11,814/12,651 detectable modeled changes versus 9,369 for local selection.
Fixed edges and bit diversity were stronger on operator substitutions.
All 528 replay decisions and 1,600 FPBench comparisons reproduced. The repeat
changed three schedule choices but retained all 20 performance classifications.
Four routes improved by more than 5%, all targeting Python. Keep the initial
and repeat data separate in `research/results/` and `research/results/repeat/`.
Ruff checks, formatting, mypy, the offline audit and PDF render checks passed.

The strongest next study would freeze defects from an independent project,
evaluate the learned predicates on unseen defect families, and repeat the
timed comparison on a second host. The current four fixes are internal.
Work separately from the paper's recorded study. Preserve the 52/72 result on the risk challenge and the negative findings
on operator substitutions and timing. Authors still need to confirm identities,
contributions, disclosures, funding, competing interests and release permission.

## Reproduction

Use the repository root with `export PYTHONPATH=src:.`. The study host had
Python 3.13.18, pip 26.2.2, Node 26.13.0, TypeScript 5.9.3, Apple Clang 21 and
JDK 21 on Apple M5. Put `tsc` on PATH. The TypeScript installation was temporary.
For a fresh installation use `npm install --prefix "$(pwd)/.codeweaver/tools" typescript@5.9.3`
and `export PATH="$PWD/.codeweaver/tools/node_modules/.bin:$PATH"`.

- `bash research/reproduce_followup.sh` compares the six follow-up records and
  audits the timing record. See `research/comparison/README.md` for a fresh
  equal-time contest with Hypothesis and fast-check on an idle machine.
- `bash research/reproduce.sh --quick` or `--full` runs a fresh study outside the checkout.
- `python3.13 -m research.check_results` audits saved evidence offline.
- `python3.13 -m research.sensitivity` rebuilds the C scorer and estimates
  the effect of spending leftover calls uniformly.
- `make test PYTHON=python3.13`, `uvx --offline ruff check .`,
  `uvx --offline ruff format --check .` and `uvx --offline mypy --no-incremental`
  are the local checks. Drop the offline option if the tools are uncached.

## Evidence boundaries

- 49857e4 contains the prospective study plan. The starting revision was
  f8637e9. Detector development is in cd02bdd and 7801278. Reproduce the
  original risk challenge from 459cf80. The follow-up at 06fb9e9 fixed five
  misses. Keep original and post-fix measurements separate.
- 676ce4b and 785d6ea contain the generated counterexample study and sampled
  toolchain runs. The 25,000 injected changes were evaluated by a C interpreter.
  The 20-route sample executed one root replacement per route. The two
  experiments have different denominators. FPBench data are in fe69843.
- 73a4abc covers replay. Typed drivers are shared. Claims cover recorded calls.
- f435395 and b7cbc75 cover performance. One host and one polynomial provide
  limited evidence. Six selected schedules were slightly slower on fresh inputs.
- No whole-project accuracy, proof of equivalence, world-first novelty, patent
  eligibility or journal acceptance has been established.

## Follow-up results

The requested extension starts at f6e564e. See research/FOLLOWUP.md. The
original paper data stay frozen. The new work covers adaptive selection,
learned fault predicates, finer incremental reuse, historical comparison and
coverage analysis. Keep commits local and the follow-up results separate.

fcab701 and CLI integration enable typed incremental checks and emit per-side
reused/executed row indices. Focused integration run passed 13 tests, and
the agent's six cache tests include signed-zero and alias replay.
8fe7bc1 froze the separate historical comparison before measurement.

Adaptive selection now retains every greedy label, a stronger constraint than
the planned count. See research/COVERAGE.md for the proof and conditions.
The three adaptive unit tests passed, including 1,536 matrix/budget cases.
Use verify --generate --adaptive 4, adding --observe for binary64.

8053a87 learns failure regions. Use --fault-model FILE on explicit trusted
numeric batches or --generate --adaptive N. Three new integration tests passed,
including a precision failure and an injected threshold outside the static
model. ab7cf04 adds path-sensitive Python cache invalidation. 308c26c
implements the separate historical generator comparison.

Equal-time comparison run at 4d31daf passed offline audit. Each strategy
found 120/120 under 25 ms, across 10 route cases from four historical fixes.
CodeWeaver took 272 calls (fewest) but median 0.3825 ms was slower than
shuffled and fast-check. See research/comparison/README.md.

The new route panel passed all 40 domain/direction cases. In the original
1,000 expressions adaptive selection exposed 11,821 modeled changes and
4,849 operator changes, preserving all original modeled hits. The new
holdout plan is appended to research/FOLLOWUP.md.

On 1,000 additional expressions, the four-call adaptive suite hit 11,735
modeled faults versus 11,725 and 4,855 unmodeled operator changes versus
4,698. It used 4,000 calls vs 3,646. The expected uniform completion
baseline hit 4,807.70 operators. These share the original generator.

Initial learning diagnostic on historical observations was weak. Across 12
splits per route, overflow had 1 true hit, 7 false positives and 56 misses,
and rounding had 53 misses with no hints. Keep this initial run separate
from all improvements and report the adaptations as exploratory.

The revised learner searches signed ranges of pairwise operations and
periodic remainders before thresholds. On the same diagnostic splits it
recovered 57/57 overflow failures per route and 35/53 rounding failures.
These are regression results after seeing the initial failures. Thirteen
learner and integration tests passed. First full suite passed 1,391 tests.

a0786a7 was exercised against rebuilt historical translations on 64 fresh
inputs per route. Hints predicted 16 overflow differences in each of four
directions and 8 rounding differences on Python to TypeScript, with no
extra predictions. Two underlying bugs only. Use research.fault_fresh.

## External validation in progress

Starting revision 43d4612. The new task covers external OSS migrations,
30–50 real wrong translations, held-out family transfer, specialist baselines,
architecture sensitivity and a unified manuscript. See research/external/PLAN.md
and manifest.json for 50 fixed external candidate problems before replay.
One physical Apple Silicon machine is available. Treat x86-64 under Rosetta
as a translated ISA comparison only. Keep all new work local.
