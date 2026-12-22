# Checking behavior across languages

The [support matrix](support-matrix.md) defines the input languages and each
target's limits. Python has the broadest input coverage. The other four
readers handle self-contained integer libraries. All commands run locally.

## Run a small example

Use a fresh directory. The commands below execute the example library on
your host. Use `--allow-tests` only after reviewing the source, output and
verification file. The temporary workspace is **not a sandbox**.

```sh
mkdir java-lib
echo 'class Calc { public static int score(int x, int y) { return (x+y)*(x+y)-(x+y); } }' > java-lib/Calc.java
echo '[[1,2],[0,0],[-3,2],[-10,20]]' > cases.json
codeweaver sync java-lib --from java --to python,c,cpp,typescript --out ports
codeweaver verify java-lib --out ports/python --function score --cases cases.json --allow-tests
codeweaver verify java-lib --out ports/python --allow-tests
codeweaver tune java-lib --from java --to python --out tuned --function score --cases cases.json --allow-tests
codeweaver verify java-lib --out tuned --allow-tests
```

For continuous synchronization, repeat the first `sync` command with
`--watch`. Stop with Ctrl+C. Keep the source and destination trees separate.

## How synchronization handles local work

The source is authoritative. Each poll checks input contents. A change
regenerates the batch in a temporary directory. CodeWeaver compares each
previously generated file in `.codeweaver-sync.json` with its current local
contents and the new translation. Independent line edits merge. Overlaps,
missing managed files and collisions with unrelated files stop publication.
Inspect the reported previous and incoming text, reconcile the destination,
and rerun sync. A watcher checks for changes to the source only.

Target checks run on the staged merge. A failing check blocks publication.
Skipped checks remain visible. `--no-validate` yields incomplete status.
Files retired by the generator stay on disk for review. Replacements are
atomic per file. An interrupted batch can require manual reconciliation.
The state contains generated source. Keep it alongside the projections and
protect it like the code itself. Edits never propagate back to the source.

## What can be verified

Each generated project includes `codeweaver.verify.json`. A reviewer can
recompute SHA-256 over the input files and listed outputs, inspect the
validation outcomes, and run the listed calls with a separate harness.
The manifest itself is unsigned. Keep a trusted copy for comparison.
Additional unlisted output files are outside the integrity check.

- `codeweaver verify java-lib --out ports/python` checks fingerprints
  without running library code. Exit 3 means behavior remains unverified.
- With `--allow-tests`, the first run requires a function and a JSON array
  of 1–256 argument lists of equal length, each with up to 12 signed int32
  values. Use a trusted single-file integer library with a simple filename.
  Check source-language preconditions, especially signed overflow in C and
  C++. Execution uses POSIX process measurements and the local toolchains.
- The witness records inputs and both sets of return values. A mismatch
  gives exit 1 and zero-based case indices. Repeating with only
  `--allow-tests` replays the saved observations. Supplying new inputs
  replaces the witness. Sync drops stale observations after edits.
- `preserved` covers observed return values only. `unverified` lists gaps
  such as side effects and scheduling. `unpreserved` identifies known
  losses such as inexact integer literals. `unsupported` and `failedInputs`
  describe constructs or files the translator could not handle.

## Choosing an implementation

Use a fresh destination on the intended deployment machine. Tuning accepts
one typed integer return expression using parameters, literals, unary minus,
addition, subtraction and multiplication. It compares direct evaluation
with a sequence that shares identical subexpressions. A structural check
compares operands and operators in order. Verification reconstructs the
schedule from the source. This check covers the expression rewrite only.
The compiler and generated machine code still require testing.

The tuner checks outputs against the source, rejects an increase in
arithmetic operations, and can reject candidates exceeding `--memory-mib N`.
This is a measured peak RSS filter, not an enforced limit. The lowest
median over five timed loops wins, with peak process memory and operation
count breaking ties. Timing includes the call loop and excludes compilation
and process startup. Both schedules have constant complexity for a fixed
expression. Results can vary with system load, JIT warmup and the input
distribution. Tuning adds work during conversion.

Run `PYTHONPATH=src:. python3 benchmarks/tuning_matrix.py` from the checkout
to exercise both candidates and replay winners for all 20 directions. It
executes repository fixtures and requires all five toolchains.

## Deriving a language reader

The [example declaration](../examples/integer-dialect.json) accepts files
ending in `.idemo` containing functions such as
`fn twice(x: i32): i32 { give x times 2; }`. From the checkout, use
`codeweaver --adapter examples/integer-dialect.json migrate ./dialect --from integer_demo --to python --out ../demo-py`.
Supply the declaration again for integrity verification.

The declaration selects a prefix (C-like) or postfix (TypeScript-like)
grammar, token spellings, an int32 type and a bounded or wrapping overflow
policy. It registers an input reader for that invocation. New grammar
structures, execution drivers and output generators still require code.

## Research direction

[TransCoder-ST](https://arxiv.org/abs/2110.06773) uses generated tests in
translation and [Alive2](https://pldi21.sigplan.org/details/pldi-2021-papers/5/Alive2-Bounded-Translation-Validation-for-LLVM)
validates bounded LLVM transformations. The open question here is how
much more evidence a fixed execution budget can buy across several target
languages and successive edits.

The first experiment runs during Java tuning. Evaluate each operation
under signed 32-bit and unbounded arithmetic. Record positive and negative
overflows by evaluation index and separately record whether the final
answer differs. For `(x + 1) - 1` at 2147483647 both intermediate operations
wrap while the answer stays unchanged. A return-value test alone cannot
establish what happened internally.

Starting with the supplied workload, score a deterministic pool of boundary
inputs by how many new events each would expose. Greedily add up to 16 cases
within the 256-case cap. Run those cases on both implementations and the
source, timing only the original workload. `tuning.boundaryCases` records
simulated coverage. Unobserved events can be impossible or simply missed.
The target drivers currently observe returns only.

**Next experiment.** Attach an observable event to each language difference
in the IR, such as a write through an alias, an exception leaving a handler
or the order in which async results become visible. Generate inputs on which
competing rules disagree. Select the next test by newly distinguished
rule and target pairs per measured millisecond. Instrument just the earliest
disagreeing operation, then repeat without instrumentation to detect
observer effects. Reuse evidence across sync only if the operation, its
dependencies, target runtime and observation method are unchanged.

Evaluate on held-out functions with deliberately changed rules. Compare
against random inputs and a fixed boundary suite at equal wall time. Report
missed changes, false alarms, time to first discrepancy and evidence
invalidated per edit for each direction. A new algorithm or a comparative
advantage would need evidence from that study.
