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

## Recorded run

The [measurements](results/architecture.json) at revision `d4974a3` used
Apple Clang 21 on an Apple M5. All 12,288 binary/input checks passed in
the initial correctness gate. All 192 paired trials passed their per-process
correctness checks and timed-loop checksum checks.

| Workload | Median ratio across eight routes | Range of route medians |
| --- | ---: | ---: |
| Polynomial | 1.585 | 1.327–1.635 |
| Loop | 1.267 | 1.052–1.385 |
| Recursion | 1.099 | 1.012–1.167 |

Use `python3.13 -m research.architecture --audit research/results/architecture.json`
to recompute these summaries from the saved trials.

## Repeat and portable native run

The [repeat](results/architecture-repeat.json) used the same 24 output
fingerprint sets with the updated timer wrapper. Its median ratios were
1.585, 1.277 and 1.092 in the same order. We also ran the single-ISA path
on [native arm64](results/native-arm64.json). Both runs used the working
tree based on 6a1b879. The revision field records HEAD only.

For independent measurements on a native Linux or macOS host with Python
3.13, Git, C11 and C++20 compilers, use the same checkout and run

```sh
export PYTHONPATH=src:.
python3.13 -m research.architecture --native --record /tmp/native.json
python3.13 -m research.architecture --audit /tmp/native.json
```

The native path uses the default compiler ISA and checks the binary against
the Python host architecture. macOS additionally rejects Rosetta execution.
On Linux verify the physical CPU and absence of emulation independently.
Compare generated file hashes and toolchain metadata before interpreting
timings. The single-host command reports median nanoseconds per call.
Different hosts are independent runs and cannot form paired trials.
Native Linux and native x86-64 remain untested.
