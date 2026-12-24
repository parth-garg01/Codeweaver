# CodeWeaver handoff

Last checked 24 December 2026. Work locally on the current branch. The user wants
a Q2 software testing journal paper covering semantic risk detection, targeted
counterexamples, independently replayable certificates and constrained tuning.
The user requested feature commits and a maintained `agent.md` for chat transitions.
The project has a public remote. Keep unpublished work local pending the user's
disclosure decision. No journal submission, public upload or patent filing has
been made as part of this study.

## Resume here

Read this file, `research/PLAN.md`, then run `git status -sb` and
`git log -12 --oneline`. Read the latest version before editing a file and
preserve other chats' changes. Check active work before starting overlapping
benchmarks, especially timing runs. Update this file at each milestone and
before handing off. Record what ran, limitations, artifacts and the next action.
Commit related files together, with no AI trailers.

The four panels and the FPBench cross-check have run. The previous chat left
a result checker and early-stop sensitivity analysis in the working tree.
Both pass their focused tests. Next, integrate these changes, finish the paper
after section 8 and rebuild both PDFs. A clean full-suite run is needed after
integrating all changes.

## Reproduction

Use the repository root with `export PYTHONPATH=src:.`. The study host had
Python 3.13.18, pip 26.2.2, Node 26.13.0, TypeScript 5.9.3, Apple Clang 21 and
JDK 21 on Apple M5. Put `tsc` on PATH. The TypeScript installation was temporary.
For a fresh installation use `npm install --prefix "$(pwd)/.codeweaver/tools" typescript@5.9.3`
and `export PATH="$PWD/.codeweaver/tools/node_modules/.bin:$PATH"`.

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
