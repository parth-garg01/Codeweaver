# CodeWeaver journal study plan

Prepared 24 December 2026. The implementation baseline is `f8637e9`. This
is an internal prospective plan. There is no external preregistration.
The intended venue is *Software Testing, Verification and Reliability*,
subject to the authors' ranking requirements at submission.

## Question and unit of analysis

Can a translator use a small budget of executions to expose changes in
observable behavior, replay its findings independently, and avoid
optimizations that fail those checks? Study the portable subset of Python,
C, C++, Java and TypeScript. Treat a program as the primary experimental
unit. A translation direction is a deployment condition. Count repeated
observations on the same program separately from independent programs.

## Work packages in execution order

1. **RQ1 — semantic differences.** Evaluate the manifest's rule predictions
   against explicitly labeled positive and negative fixtures across all
   20 ordered language pairs. Report false positives and negatives per
   rule and count rejected inputs separately. Risk flags describe possible
   semantic changes. A flag alone cannot establish a behavioral defect.
2. **RQ2 — counterexamples.** Freeze the existing effect selector. Test a new
   arithmetic corpus with a budget of four extra calls per program against
   uniform sampling, a fixed boundary suite and a value-diversity strategy.
   Inject single-operation precision and range faults. Count detected,
   missed and indistinguishable faults separately. Verify a sample with real
   toolchains across all directions. Retain prior list-sharing results as a
   pilot. Use paired comparisons at program level and report uncertainty,
   selection cost and limits on generalization.
3. **RQ3 — certificates.** Execute a checker in an isolated interpreter across
   the 20 directions. Test valid records, edits to source and target,
   modified evidence and a consistent but false observation with a new
   checksum. Separate integrity from execution. Report any incorrect
   acceptance or rejection and disclose shared code and trusted tools.
4. **RQ4 — constrained optimization.** Measure the original and transformed
   schedules, correctness gate, selection and fresh validation on unseen
   inputs. Compare observed runtime and memory on all 20 directions.
   Report ties, slowdowns and failures. One machine and small workloads
   cannot establish a general speed improvement.
5. **Synthesis.** Save machine-readable results, environment and commands.
   Run the repository suite, lint and type checks. Write a paper draft with
   prior work, methods, observations and threats to validity. Identify open
   publication requirements and keep the package private pending patent review.

## Interpretation and release

Report modeled faults separately from executed translations. Preserve
negative outcomes, use counts with denominators, and never infer proof of
equivalence from finite replay. The previous library study covered six
extracted functions and no complete modules. A broader independent corpus,
direct comparisons with external systems, a second host, provenance review,
author approval and a disclosure decision remain submission checkpoints.
