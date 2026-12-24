# Cross-architecture execution on Apple silicon

From the repository root, run these commands using native arm64 Python, Apple
Clang, macOS and Rosetta. The first verifies the fixtures without collecting
performance data. Run the second on an idle machine with a new output path.
The third audits the record offline on any supported host.

```sh
export PYTHONPATH=src:.
python3.13 -m research.architecture
python3.13 -m research.architecture --record /tmp/architecture.json
python3.13 -m research.architecture --audit /tmp/architecture.json
python3.13 -m unittest tests.unit.test_architecture
```

This executes trusted local fixtures. A temporary tree holds all generated
projects and binaries. Study three integer workloads from the repository,
the repeated polynomial in `research.optimization`, and the loop and recursive
functions in `tests.integration.test_language_matrix`. Each of the five
source languages is translated to C and C++ excluding identity pairs. Build
each generated library twice with `-O2` and the same separate driver, once
for arm64 and once for x86_64. Each binary reports its compile-time ISA and
the runtime translation flag from `sysctl.proc_translated`. Reject an x86_64
trial without Rosetta or an arm64 trial under translation.

Check 256 distinct signed input pairs per workload against independent
closed-form integer results, with all intermediate values bounded to int32.
Every new process first checks these rows, then executes the repeated calls.
Retain a checksum over all timed returns and require the expected value.
Use 4,194,304 calls per polynomial trial and 131,072 calls for each looping
or recursive trial. The internal monotonic clock covers the call loop and
accumulation only. Compilation, startup, verification and output are excluded.

Shuffle the 24 workload and direction combinations using seed 241226.
Run eight paired trials per combination with four pairs in each order,
shuffled using the same random stream. Within each combination report the
median of the paired x86_64 to arm64 elapsed-time ratios. Values above one
mean a longer x86_64 execution time. Summarize the eight route medians for
each workload descriptively. These routes use translations of the same
source algorithm, so their measurements are correlated.

This is a comparison of two instruction sets on **one physical machine**.
The x86_64 timings include Rosetta overhead and cannot predict performance
on native Intel or AMD hardware. These measurements do not compare translator
latency or optimizer schedules. The offline audit checks completeness, trial
order and medians. It cannot authenticate the observations or elapsed times.
