# Checking behavior across languages

The [support matrix](support-matrix.md) defines the input languages and each
target's limits. Python has the broadest input coverage. The other four
readers handle self-contained integer or binary64 libraries. All commands run locally.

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
- For integer verification with `--allow-tests`, supply a function and either `--generate` or a JSON
  array of 1–256 argument lists of equal length, each with up to 12 signed
  int32 values. Use a trusted single-file integer library with a simple filename.
  Check source-language preconditions, especially signed overflow in C and
  C++. Execution uses POSIX process measurements and the local toolchains.
- The witness records inputs and both sets of return values. A mismatch
  gives exit 1 and zero-based case indices. Repeating with only
  `--allow-tests` replays the saved observations. Supplying new inputs
  replaces the witness. Sync drops stale observations after edits.
- `preserved` lists the observations that matched. `unverified` lists gaps
  such as side effects and scheduling. `unpreserved` identifies known
  losses such as inexact integer literals. `unsupported` and `failedInputs`
  describe constructs or files the translator could not handle.

## Check binary64 results in all 20 directions

Use one self-contained file and a simple function name. A TypeScript
source needs the first line `// codeweaver: binary64` and an exported
function. Use `double` in C, C++ and Java, or `float` annotations in Python.

```sh
mkdir products
echo 'double product(double x, double y) { return x * y; }' > products/lib.c
codeweaver migrate products --from c --to python --out products-py
codeweaver verify products --out products-py --function product --observe --generate --allow-tests
python3 -I src/codeweaver/certificate.py products products-py --allow-tests
```

For functions returning one expression of up to 64 arithmetic operations
on float arguments and constants, `--generate` models a change at one
operation at a time. It propagates rounding to binary32, loss of a zero
sign, flushing a subnormal to signed zero or saturation of an infinity to
the return. An input earns credit only for changes still visible there.
The selector greedily adds up to 16 rows from a fixed boundary pool.
`distinguished` and `uncovered` refer to modeled changes found in that pool.
They cannot establish coverage of all possible inputs or compiler behaviors.

For other supported functions, pass `--cases` with finite JSON decimals
such as `[[0.0,-0.0],[5e-324,1.0]]`. Each float result is compared by its
binary64 bits, including the sign of zero. All NaNs compare alike. Native
replay disables contraction with `-ffp-contract=off`. A different compiler
or production build can change the result.

## Check shared state from Python

```sh
mkdir lists
printf 'def subject(a: list[int], b: list[int]) -> int:\n    a.append(7)\n    return len(b)\n' > lists/lib.py
echo '[[[4],[4]]]' > controls.json
codeweaver migrate lists --from python --to cpp --out lists-cpp
codeweaver verify lists --out lists-cpp --function subject --cases controls.json --observe --generate --allow-tests
codeweaver verify lists --out lists-cpp --allow-tests
```

The control passes two distinct lists with the same contents. The added
case `[[4],{"ref":0}]` passes one list twice. The return changes from
1 to 2 in Python. Each target must agree on both returns and the contents
of each list after each call. A backward reference uses a zero-based
argument index. Supply such cases directly by omitting `--generate`.

Starting from separate equal-valued lists, the generator ranks sharing
pairs by whether a write affects a later read of length or elements,
then by lexical order of writes and reads. It follows simple local aliases.
It can miss branch conditions, indirect effects and writes that leave
values unchanged. `selection.contrasts` pairs controls with generated
variants. `sharingFailures` identifies differing fields where the control
passed and the shared variant failed. A failed control remains a mismatch.

Python input supports an undecorated top-level positional function with
`bool`, `int`, `float`, `str` or `list[int]` annotations. A return may also
be `None`. Async results require TypeScript. Use 1–256 rows with at most
12 arguments, signed 32-bit input integers, at most 1,024 integers per list
and at most 4,096 UTF-8 bytes per string without NUL. Backend support
still applies. Annotations alone cannot make an unsupported body executable.

Omit `--allow-tests` for a preview. A matching typed run records the
contract, cases and observations in the witness. The standalone checker
rederives the source signature and reruns both sides. It shares the trusted
`observations.py` driver with the verifier and runs independently of the
translator. Keep both checker files together. These finite checks leave
object lifetimes, returned object identity, exception identity, task
scheduling and unobserved state unverified. Automatic repair, caching
and tuning currently apply to integer libraries only.

## Find and repair a precision mismatch

Each manifest groups potential semantic differences by file and rule in
`semanticRisks`. It counts sites and lists up to 16 distinct line numbers.
Portable frontends report lines in the normalized input. These are review
hints. A reference assignment can be harmless, for example.

The following example uses a Python expression whose result is always
one. For a sufficiently large `x`, TypeScript can round away the addition
before subtraction. Run in a new directory with the CLI installed.

```sh
mkdir arithmetic
printf 'def score(x: int) -> int:\n    return (x*x + 1) - x*x\n' > arithmetic/lib.py
codeweaver migrate arithmetic --to typescript --out numbers
codeweaver verify arithmetic --out numbers --function score --generate --allow-tests --repair-to corrected
codeweaver verify arithmetic --out corrected --allow-tests
```

Omit `--allow-tests` and `--repair-to` to preview generated inputs without
running either library. A preview returns exit 3. Use `--cases` with
`--generate` to keep a workload and add distinguishing inputs.

The generator handles typed, single-return arithmetic functions of up to
64 operations. For each site it models a changed operator, reversed
subtraction or dropped negation and propagates that change to the return.
It also compares exact and binary64 evaluation. From a deterministic pool
it greedily selects up to 16 additional rows that expose the most new
differences. `selection.uncovered` lists events reachable in the pool that
did not fit. Only differences seen in actual execution appear in
`counterexamples`.

C, C++ and TypeScript inputs stay within signed int32 at every operation.
Java wraps after each operation. For Python input the generator restricts
native intermediates to signed int64 and TypeScript results to safe
integers. `excludedOutOfDomain` counts skipped candidates. Supplied seeds
outside the domain are rejected in generated mode. Hand-written tests
without `--generate` remain the caller's responsibility.

On a mismatch, `--repair-to` regenerates a fresh project from the source.
For Python to TypeScript it replaces the selected arithmetic expression
with exact BigInt intermediates and guards the final conversion to a safe
integer number. Regeneration can omit local target edits, so review the
new tree. The original code stays put and its manifest records the failure.
The CLI returns success on a published repair and reports the original
`behavior` and corrected `repair.behavior` separately. If the original
already matches, no new tree is created.

## Probe integer branches and loops

For a trusted single-file Python library with a typed integer function,
preview an input plan before executing code.

```sh
codeweaver verify arithmetic --out numbers --function score --guided 4
codeweaver verify arithmetic --out numbers --function score --guided 4 --online --minimize 8 --allow-tests
```

The first command only plans probes. The second runs each new input and
uses its results when breaking ties. Use deterministic functions without
persistent state. Online verification launches fresh processes for each
pair, can repeat compilation and cannot use the incremental cache.

`--guided N` adds up to 64 inputs, with up to 256 rows including any
`--cases` seeds. Use it separately from `--adaptive` and `--observe`.
Supported expressions include integer addition, subtraction, multiplication,
simple comparisons, boolean connectives and conditional expressions.
Local assignments, nested branches, bounded while loops and for loops over
range are supported. The interpreter caps each trace at 64 iterations per
loop and 2,048 expression evaluations. A reported uncovered label refers
only to the explored pool. Threshold estimates can miss feasible paths.

`--minimize N` tries up to 128 additional reductions of the first integer
mismatch. It moves signed coordinates toward zero and only keeps another
observed mismatch. This heuristic can miss smaller inputs. Read the
`minimization` field separately from the original recorded witness.
Both online selection and minimization require `--allow-tests`.

A [recorded TypeScript example](../research/results/guided-example.json)
starts with a mismatch at 2,147,483,647. The reducer reached 100,000,000
in 32 attempts. Below that threshold the example always returns one.
Above it, TypeScript can round away the unit added to the square.

### Prioritize distinct guards or regression inputs

Use `--guided 4 --guards-first` to prioritize taking different conditional
arms. Only a complete true condition earns a label. This changes the
coverage objective to branch arms and gives up arithmetic effect coverage.
It is useful for exploring narrow intervals with a small test budget.
A source with no eligible conditions falls back to input diversity.

To look for nearby regressions, put a known failing argument list first
in a cases file, followed by candidate rows of the same arity. Use
`--around 4 --cases cases.json` with an explicit integer function. This
separate mode alternates points near the witness with points far from
those already selected. Each coordinate is scaled by its range. The witness
and duplicates are excluded. The reported indices are zero-based. Omit
`--allow-tests` to preview either order without running code.

## Adaptive arithmetic probes

Add `--adaptive 4` to `verify --generate` to explore up to four new rows.
Use `--observe` for binary64. The budget accepts 1 to 16 additional rows
and includes no user seeds. The total stays within 256 rows. Each adaptive
batch reserves the effects of the remaining greedy rows. An alternative
must cover the labels still required from its slot. Among eligible rows,
the selector prefers fresh learned rules, additional modeled effects, then
new input values, categories and pairwise orderings. Input order breaks ties.
Any unused slots explore the remaining pool. The default selector still
stops when no extra predicted effects are available.

See the [coverage proof](../research/COVERAGE.md) and the
[optional fault model](fault-models.md). Only execution can establish
whether selected inputs expose an actual disagreement.

## Independent and incremental checks

Matching executions add a finite return certificate to `witness`. It
binds language names, listed file hashes, function, cases and observed
integer results. From a trusted checkout run the standalone checker with
the paths to the example directories.

```sh
python3 -I src/codeweaver/certificate.py arithmetic corrected --allow-tests
```

The checker uses the standard library and local compilers. It has separate
execution drivers and does not import CodeWeaver or read its cache. Without
`--allow-tests` it checks the binding and files only, returning exit 3.
The certificate is unsigned and covers those calls only. An independently
recomputed checksum alone cannot establish a return value.

Use a trusted cache outside both projects for deterministic, self-contained
functions. Repeat this command to see per-side hits and executions.

```sh
codeweaver verify arithmetic --out corrected --allow-tests --incremental observations
```

The same option works with `--observe`. Reuse is per argument row and per
side. The JSON report lists zero-based `reused` and `executed` indices under
`incrementalRows.source` and `incrementalRows.target`. Keys include the
function, role, language, observation contract, driver fingerprints,
platform, tool versions and selected environment settings. Typed keys
distinguish signed zeros and shared list references from independent copies.
Typed entries include the recorded post-call list contents.

After a change, regenerate the translation and use the same cache. All
manifest fingerprints must still match the files under verification. A
successful comparison binds a new certificate to the current files. The
standalone checker always ignores the cache.

* `files` scope includes all listed file hashes on that side. A change
  anywhere on that side invalidates its old rows.
* `python-path` scope applies only to a single Python library of plain
  functions. The selected function must return arithmetic over its numeric
  parameters and literals using signs, addition, subtraction or multiplication.
  It may first compare one parameter to a numeric constant and return one
  of two such expressions. The verifier checks both branches and compiles
  the module before lookup. The key includes the signature, comparison and
  return expression selected by that row. Editing only the other branch or an
  unrelated function can preserve the row. Calls to helpers, global lookups,
  decorators, defaults and unsupported syntax force the whole-file policy.

Cache entries are unsigned and contain observed values. Keep them private.
Unlisted dependencies, external state, effects between calls and nondeterminism
invalidate the assumption behind reuse. Omit `--incremental` for a fresh
execution. Delete a cache you no longer trust.

## Choosing an implementation

Use a fresh destination on the intended deployment machine. Tuning accepts
one typed integer return expression using parameters, literals, unary minus,
addition, subtraction and multiplication. It compares direct evaluation
with a sequence that shares identical subexpressions. A structural check
compares operands and operators in order. Verification reconstructs the
schedule from the source. This check covers the expression rewrite only.
The compiler and generated machine code still require testing.

The tuner checks supplied and generated cases before timing. If a binary64
difference reaches a Python to TypeScript return, an exact-intermediate
candidate also competes. A failed candidate receives no timing score.
The winner must pass independent replay before publication. Only supplied
rows enter the timing loop. The tuner rejects an increase in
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
The integer tuning drivers observe returns only. See the [comparison](../benchmarks/semantic-results.md) for typed verification and sharing probes.

**Next experiment**

Attach an observable event to each language difference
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
