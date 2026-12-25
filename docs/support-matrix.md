# Support matrix

CodeWeaver only advertises language pairs that are implemented end to end:
parsing, IR mapping, code generation and target-toolchain validation.

| Source | Target | Status | Notes |
| ------ | ------ | ------ | ----- |
| Python 3.11+ | TypeScript 5 | partial | Documented construct subset. Unsupported constructs are reported, never approximated. |
| Python 3.11+ | C++20 | partial | CMake project; header-only runtime; validated with a C++20 compiler. |
| Python 3.11+ | Java 17 | partial | Maven project; single-file runtime; validated with `javac`. |
| Python 3.11+ | C11 | partial | CMake project; header-only runtime; validated with a C11 compiler. Narrowest subset. |

## Portable integer functions

| Source | Available targets | Input form |
| --- | --- | --- |
| C | C++, Java, Python, TypeScript | `.c` files with free functions |
| C++ | C, Java, Python, TypeScript | `.cpp`, `.cc`, `.cxx` files with free functions |
| Java | C, C++, Python, TypeScript | One class per file with static methods |
| TypeScript | C, C++, Java, Python | Named functions with explicit `number` types |

Use `--from c`, `--from cpp`, `--from java` or `--from typescript`.
Each file must be self-contained. The parser accepts `int` parameters and
returns, initialized function-level locals (`let x: number = ...;` in
TypeScript), assignment, `+=`, `-=`, `*=`, calls, addition, subtraction,
multiplication, unary minus and parentheses. Use braces for `while` and
`if`/`else`, with a single comparison as the condition. End statements
with semicolons. Every path must return a value.

Use signed 32-bit integer arguments. Java inputs preserve signed 32-bit
wraparound after each supported arithmetic operation on every target.
For other built-in portable inputs keep all intermediate values in signed
32-bit range. The translator does not prove these bounds. Fractional
inputs, division, remainder, imports, entry points, pointers, class state
and overloaded functions fall outside this contract. Python built-in names
are reserved. The parser rejects unsupported syntax with a file diagnostic
and omits that file. Check that the input compiles in its source language.
Generated Python uses the typed function text produced during parsing and
is syntax-checked without execution. Other targets use the shared IR.
Generated line mappings refer to normalized function text.

Run `PYTHONPATH=src:. python3 benchmarks/language_matrix.py` to measure
median conversion time over five runs per direction, excluding validation.
Run `PYTHONPATH=src python3 -m unittest tests.integration.test_language_matrix`
to compare source and target executions. Install all five toolchains and
Node.js for complete coverage. The tests exercise loops, calls and recursion
on 231 input pairs per workload, including negatives and zero. Integer
results use one zero. TypeScript code relying on a distinct negative zero
falls outside the integer subset.

## Portable binary64 functions

The same four built-in readers also accept homogeneous floating-point
files. Declare all parameters, locals and results as `double` in C, C++
and Java. Start TypeScript files with `// codeweaver: binary64` on the
first line and use `number`. Use finite decimal literals such as `1.0`
with digits on both sides of the point and no exponent. The integer
subset's control flow, calls and arithmetic operators carry over. Mixed
numeric types and division are unsupported. Use
[typed verification](semantic-migration.md#check-binary64-results-in-all-20-directions)
to check rounding and signed zeros on concrete inputs.

## Numeric entry points

A restricted C/C++ driver can include standard math, assertion, console and
stream headers, literal numeric macros, double functions, integer counters,
division by a nonzero literal, comparisons, loops, assertions, a static void
helper and a final no-argument main returning zero. Use bounded arithmetic
and keep counters in range. Check target output formatting and build-time
assertion settings. Generated TypeScript entry points use ES modules with
`import.meta.main`. The tested host was Node 26.13.0.

For TypeScript, repeat `--ts-entry` with a project-relative path for each
entry to translate. An entry contains one local named import and one
exported function over a number. The dependency must be a declaration-only
constant module. The imported value must be a decimal literal. The reader
supports a single arithmetic operation on the parameter and literal, an
optional temporary, Math.trunc and optional normalization of signed zero.
Other exports are excluded. The manifest fingerprints the input tree and
records each selected entry and its constant dependency.

```sh
codeweaver migrate units --from typescript --to c,cpp,java,python --out converted \
  --ts-entry daysToWeeks/index.ts --ts-entry hoursToSeconds/index.ts
```

## Python input

For Python input, an unsupported construct produces a
diagnostic, a `CODEWEAVER-UNSUPPORTED` marker in the generated source, and an
entry in the report, which makes the migration **incomplete** (exit code 3).
That holds whether the frontend or the backend found the gap, so a `dict` that
C cannot represent counts just like a mapping pattern no target supports.

The TypeScript project is checked with `tsc --noEmit` under `strict`. The one
strictness option left off is `noUncheckedIndexedAccess`: it models a language
where `xs[i]` may be `undefined`, whereas Python raises `IndexError`, so
enabling it would flag every faithful index expression. Turning it on is a
reasonable step for a human hardening the output.

`partial` is not a softer word for `supported`: it means a deliberately scoped
set of constructs is translated and everything else produces an explicit
diagnostic plus a marker in the generated source.

Run `codeweaver languages` for the live matrix, which is generated from the
adapters themselves rather than from this document.

All four Python output destinations translate `match` on an integer variable into an `if` chain.
Cases can use integer literals, alternatives such as `case -1 | 0:`, and an
optional final `case _:`. Guards, captures, structured patterns and computed
subjects are reported as unsupported.

## Python → TypeScript

### Translated

- Modules, module docstrings, absolute and relative imports
- Module-level constants (`UPPER_CASE` becomes `const`) and variables
- Functions and `async` functions, with parameter types, defaults, `*args`
- Classes with single inheritance, class and instance fields, methods,
  constructors (including `super().__init__`), `@staticmethod`, `@property`,
  `@abstractmethod`
- Arithmetic, bitwise, shift, logical and comparison operators; `//` is
  lowered to `Math.floor`; `is` maps to `===`
- Chained comparisons, conditional expressions, lambdas
- Calls, attribute access, indexing, slicing without a step
- `list`, `tuple`, `set` and `dict` literals; f-strings without format specs
  (a format specification is lowered to `format()`, which is reported)
- Single-clause list, set and dict comprehensions, generated as
  `.filter(...).map(...)` chains
- Destructuring assignment of names (`a, b = b, a`), lowered by the frontend
  to element-wise assignments with temporaries where the order matters
- `for` loops with tuple targets, nested ones included
  (`for i, (k, v) in ...`), and over `enumerate(xs, start)`, lowered by the
  frontend to a plain loop and a hidden counter
- A generator passed to `sum`, `min`, `max`, `sorted`, `list`, `tuple`, `set`
  or `str.join`, which consume it completely, is evaluated as a list; so is
  one passed to `any`/`all` when it makes no calls (they stop early)
- Builtins with a faithful counterpart: `len`, `print`, `str`, `int`, `float`,
  `bool`, `abs`, `round`, `list`, `tuple`, `set`, `sum`, `sorted`,
  `isinstance`, `min`, `max`
- Builtin exceptions mapped onto JavaScript error constructors, with `new` at
  every `raise` site
- Instance fields that Python only ever assigns, declared on the class
- `if`/`elif`/`else`, `while`, `for ... in ...`, `break`, `continue`
- `try`/`except`/`else`/`finally`, `raise`, `raise ... from ...`, `assert`.
  Exceptions in `else` bypass the preceding handlers.
- One-argument `round(x)` on finite numbers rounds ties to even.

### Reported, not translated

Each of these produces a diagnostic and a `CODEWEAVER-UNSUPPORTED` marker in
the generated file:

| Construct | Reason |
| --------- | ------ |
| Multi-clause comprehensions; other generator expressions | Not lowered by this build |
| `with` / `async with` | No direct equivalent; needs explicit try/finally |
| Other `match` forms | Only integer cases as described above |
| Nested `def` / `class` | Not lifted to module scope |
| Starred or nested destructuring, starred `for` targets | Needs explicit element access |
| `global` / `nonlocal` | No equivalent scoping |
| `yield` / `yield from` | Generators are not modelled |
| Walrus `:=` | No equivalent in an expression position |
| `async for` | No asynchronous iteration mapping |
| Imports inside a function body | Not hoisted |
| `a @ b` | No matrix-multiply operator |
| Stepped slices `xs[::2]` | No equivalent slice form |
| `del x` on a binding | No equivalent |
| `enumerate` outside a `for` loop, `zip`, `map`, `filter`, `reversed`, `iter`, `next` | Depend on Python's iterator protocol |
| `format()`, `repr()`, f-string format specifications | Python's format mini-language is not modelled |
| `getattr` / `setattr` / `hasattr` | Dynamic attribute access is not modelled |
| `eval` / `exec` | Dynamic evaluation is deliberately never generated |

### Behaviour differences the report always flags

These translate, but not identically. The migration report lists every
occurrence, because a passing `tsc` run does not make them safe:

- **Integer arithmetic** becomes IEEE-754 double arithmetic. Large integers
  lose precision and `/` is no longer exact.
- **Keyword arguments** become a trailing options object; the callee must
  accept one.
- **`await asyncio.gather(...)`** uses `Promise.all` by default or with
  literal `return_exceptions=False`. Literal `True` uses `Promise.allSettled`
  and collects results and rejection reasons in input order. Dynamic
  flags are unsupported. Scheduling, exception identity and cancellation
  can differ.
- **`while`/`else`** and **`for`/`else`** bodies are not emitted at all.
- **Chained comparisons** evaluate the middle operand twice.
- **Membership tests** (`x in xs`) assume an array or string unless the
  container's type is known.
- **Multiple inheritance** keeps only the first base class.
- **`ValueError`, `KeyError`, `RuntimeError` and friends** all become `Error`,
  so a `catch` can no longer tell them apart.
- **A class extending a builtin exception** extends `Error` instead, so the
  hierarchy above it differs.
- **`sorted()`** becomes `[...xs].sort()`, which compares elements as strings
  unless a comparator is supplied.
- **`int()`** truncates toward zero and accepts inputs Python's `int()` rejects.
- **Integer literals** that cannot be represented exactly in binary64
  produce warning `CW0678`.
- **`isinstance(x, int)`** becomes a `typeof number` test and cannot tell
  integers from floats.

## Python → native targets (C++, Java, C)

The three native backends share the frontend, the type inference pass and the
analyses in `backends/common/`, so they agree on what a construct means. Every
statement that is translated keeps Python's semantics exactly unless it is
listed under *behaviour differences*; `tests/integration/test_native_targets.py`
builds the fixtures with warnings as errors and requires byte-identical output
against CPython.

### Translated by all three

- Modules with imports, module-level variables and statements (run once, in
  import order, at start-up in Java and C)
- Functions with typed parameters, defaults and keyword arguments matched to
  the callee's signature
- Classes with single inheritance, fields, methods and `super().__init__`;
  dynamic dispatch only for methods that are overridden somewhere
- `/`, `//`, `%`, `**` with Python's semantics (floor division and modulo round
  toward negative infinity; `/` is always true division)
- Negative and bounds-checked indexing; slices with steps on lists
- `for`/`else` and `while`/`else` with exact semantics; a loop variable that is
  read after its loop keeps its last value
- f-strings, `str()`, `repr()` and `print()` with Python's formatting,
  including the shortest round-tripping float repr (`0.1 + 0.2` prints
  `0.30000000000000004`, `1e20` prints `1e+20`)
- f-string format specifications and `format(value, spec)`: fill, alignment,
  sign, `#`, zero padding, width, `,`/`_` grouping, precision and the types
  `d x X o b e E f F g G % s`, rounded from the exact binary value as
  CPython does (`f"{2.675:.2f}"` is `2.67`)
- `round(x, n)` rounded from the exact binary value, halves to even
- `for` loops over `enumerate()` and with nested tuple targets; generator
  arguments to `sum`, `min`, `max`, `sorted` and friends
- `print()` evaluates its arguments left to right, as Python does (C and C++
  leave call-argument order unspecified, so the backends sequence it)
- int `+`, `-`, `*` and `**` are overflow checked: a result outside 64 bits
  raises `OverflowError` instead of wrapping (see below)
- Floating point keeps Python's results bit for bit: the generated C and C++
  turn off multiply-add contraction (`-ffp-contract=off` and a pragma), which
  clang otherwise applies
- List comprehensions; `len`, `print`, `str`, `int`, `float`, `bool`, `abs`,
  `round` (halves to even), `min`, `max`, `sum`, `sorted`, `list`, `range`
- Common `str` and `list` methods; `math` functions and constants
- `raise` of builtin and project exception classes; an uncaught exception
  prints its type and message and exits with status 1

### Additionally translated by C++ and Java

- `dict` (insertion ordered), `set` and their methods and comprehensions
- `try`/`except`/`else`/`finally` with exact `else` and `finally` ordering;
  exception classes and hierarchies (Java maps builtins onto its own, e.g.
  `ValueError` → `IllegalArgumentException`)
- `isinstance`, `any`, `all`, `zip`; lambdas (Java captures copies of
  reassigned locals explicitly, and renames a comprehension variable that
  would shadow a local)
- C++: unannotated parameters become template parameters

### Reported, not translated (native)

| Construct | C++ | Java | C |
| --------- | --- | ---- | - |
| `dict`, `set`, `tuple` values | translated | translated | reported |
| `try`/`except` | translated | translated | reported |
| `try`/`finally` without handlers | translated | translated | translated (finally is skipped if the body raises, which ends the program) |
| Lambdas, nested functions, closures | lambdas only | lambdas only | reported |
| Generators, `async`, `with`, other `match` forms | reported | reported | reported |
| Values whose type inference cannot determine | `auto`/templates | `Object` | reported |
| Multiple inheritance | first base only | first base only | first base only |

In C, a function that contains a gap is replaced by a stub that stops with
`NotImplementedError`, and the partial translation is kept beneath it in an
`#if 0` block for review, so the project still compiles and the gap is visible.

### Behaviour differences the report flags

- **int** is a 64-bit signed integer in all three; Python's arbitrary
  precision is not modelled. `+`, `-`, `*` and `**` raise `OverflowError`
  when the result does not fit (`fact(25)` stops the program rather than
  printing a wrapped number). In C and C++, `-DCODEWEAVER_UNCHECKED=ON`
  removes the checks (and, in C++, index bounds checks) for maximum speed.
- **String length** counts Unicode code points on valid text in C, C++,
  Java and typed TypeScript. Indexing and slicing can still use UTF-8
  bytes in C/C++ or UTF-16 units in Java and TypeScript. Non-ASCII
  literals in C/C++ receive a `CW0682` warning.
- **C++ container aliases** borrow stable local list, dict and set bindings.
  Straight-line rebinding keeps earlier references alive. List `+=`
  mutates the existing list and snapshots self-extension. Conditional
  rebinding or escaping aliases can still produce copies.
- **C never frees memory**; define `CW_ALLOC` (for example as Boehm GC's
  `GC_MALLOC`) for long-running programs.
- **`/=` on an int variable** keeps the integer type in the target.
