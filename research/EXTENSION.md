# Branch-aware testing and replication protocol

Local plan, 24 December 2026. Base HEAD 6a1b879 plus the prior working tree.
We inspected archive structure and eligibility counts. The original 50
problems, original expressions and original eight repositories are development
data. Keep all original measurements unchanged. No external registration.

1. Reserve 110 additional distinct problems from the pinned six CoTran logs.
   Exclude all 50 prior tasks. Use short Java/Python pairs with numeric input,
   small outputs, executable-looking single-file code and limited imports.
   Prefer shorter pairs and one candidate per problem. Freeze identities and
   input pools before execution. Confirm both archived outputs on the original
   witness. Retain all exclusions and failures. Only verified wrong answers
   count as external defects. These are already known failures.
2. Separately test discovery on each confirmed pair using 16 numeric variations
   that exclude the witness. Preserve line structure, perturb a final-line
   value, keep any leading size field on multiline records. Generate pools
   before looking at their outcomes. These are differential observations,
   without a task-specific correctness oracle. Report first hits and detection
   by 1, 2, 4, 8 and 16 calls, including failed executions charged to the budget.
   Compare input diversity, response-guided ordering, uniform expectation and
   adaptive random testing. No training on this panel. The primary contrast
   is feedback versus diversity at four calls, paired by problem.
3. Separately test rare failures in controlled integer branches. Use 256
   inputs and failure counts 1, 6, 18, 64 and 160, corresponding to <1%,
   1–5%, >5–20%, >20–50%, >50%. Vary positions with seed 241226. Use
   32 programs per group and budgets 1, 2, 4, 8, 16, 32 and 64. Compare
   shuffled order, diversity, local labels, propagated effects, adaptive
   selection and online feedback. Include a boundary solver, coverage-guided
   search, a metamorphic check, search-based generation and full Hypothesis
   generation where supported. Keep wall-clock trials separate from call caps.
   Record setup and exclusions. Do not count injected errors as observed bugs.
4. Report paired differences, bootstrap intervals and exact paired binary tests.
   Apply Holm correction within each secondary budget family. Plan power against
   specified discordance assumptions. Group resampling by project when multiple
   observations share a repository. Measure scaling separately from discovery.
5. Keep the eight original OSS projects fixed during repairs. Add at least
   seven independent repositories as a separate panel. Preserve unsupported
   outcomes. Publish no material. Two human labels and a native x86-64
   replication require independent resources.
