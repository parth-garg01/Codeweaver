#import "figure.typ": *
#set document(title:title)
#set page(paper:"a4",margin:(top:23mm,bottom:23mm,x:23mm),
 header:context {
   set text(size:9pt,font:"Libertinus Sans",fill:teal,weight:600,tracking:0.55pt)
   [CODEWEAVER    /    SOFTWARE TESTING #h(1fr) RESEARCH DRAFT    ·    24 DEC 2026]
   v(3pt)
   line(length:100%,stroke:.45pt+teal)
 },
 footer:context {
   set text(size:9pt,font:"Libertinus Sans",fill:ink)
   line(length:100%,stroke:0.4pt+rgb("#b4c6d3"))
   v(2pt)
   [Private working manuscript #h(1fr) #counter(page).display("1 / 1",both:true)]
 })
#set text(font:"Libertinus Serif",size:12pt,fill:ink,lang:"en")
#set par(justify:true,leading:.67em,spacing:.85em)
#set heading(numbering:none)
#show heading.where(level:1): it => block(above:12pt,below:7pt)[#text(font:"Libertinus Sans",weight:700,size:17pt,fill:ink,it.body)]
#show heading.where(level:2): it => block(above:11pt,below:4pt)[#text(font:"Libertinus Sans",weight:700,size:12pt,fill:teal,it.body)]
#show raw: set text(size:9.4pt)
#let cap(n,body) = block(above:6pt,below:10pt)[#set par(justify:false,leading:.45em)
#text(size:9.7pt,font:"Libertinus Sans")[#text(fill:teal,weight:700)[#n.] #body]]
#let tab(cols,..cells) = {
  set text(size:10pt,font:"Libertinus Sans")
  table(columns:cols,inset:(x:6pt,y:4.2pt),stroke:none,align:(x,y)=>if x==0 {left} else {right},
    fill:(x,y)=> if y==0 {ink} else if calc.odd(y) {rgb("#edf3f6")},
    ..cells.pos().enumerate().map(((i,c))=>if i < cols.len() {text(fill:white,weight:600,c)} else {c}))
}
#let note(body)=block(width:100%,inset:10pt,fill:rgb("#eff6f5"),stroke:(left:2pt+teal),body)
#let cite(n)=text(fill:teal)[\[#n\]]
#block[#set par(justify:false)
#text(size:24pt,weight:700,fill:ink,hyphenate:false,title)]
#v(2pt)
#text(font:"Libertinus Sans",size:11pt,fill:teal)[An empirical study of semantic differences, replay and schedule selection in CodeWeaver]
= Abstract
Translating a function can change its behavior even when the output compiles. We study how to allocate a small execution budget to detect such changes. A selector models one arithmetic fault at a time and prioritizes inputs that keep its effect visible at the return. A separate C evaluator tested 25,000 single-site mutants of 1,000 generated expressions. With at most four calls per expression, the selector detected 11,814 of 12,651 detectable modeled faults, compared with 9,369 for selection based on local changes. On unmodeled operator replacements, fixed boundary inputs detected more faults. In a second experiment, 20 directed language pairs reproduced the evaluator's predictions on 2,640 inputs. An isolated checker rejected 88 false records with recomputed checksums on replay. A correctness gate rejected two inaccurate schedules. On one integer polynomial, selected schedules reduced median loop time by more than 5% on four routes, all targeting Python. The evidence supports prioritizing observable effects when the fault model is appropriate. Broader generalization remains open.

#text(size:10pt)[*Keywords*  translation validation, mutation testing, test selection, floating point, differential testing]
= 1. Introduction
A tester who can afford four calls to a translated function must decide which inputs to try. A local difference may disappear before the function returns. For example, replacing a negative zero with positive zero changes its bits. Adding positive zero to either value then produces the same result under round-to-nearest arithmetic. A test focused only on the first operation can spend a call without exposing any discrepancy to a caller.

We evaluate four linked decisions in a translator for Python, C, C++, Java and TypeScript. First, which operations merit review? Second, which inputs make a possible fault observable? Third, what can another process establish from an execution record? Fourth, after rejecting incorrect candidates, does the selected implementation run faster on fresh inputs?

The main experiment isolates the second decision. The other experiments measure the limits of static labels, replay and optimization separately. They use different fixtures, so their success rates cannot be multiplied into an estimate of end-to-end translation accuracy.

#note[
*Unit of analysis.* The arithmetic study samples programs. The replay study counts decisions on specified records. The performance study repeats one polynomial under different toolchains. Each of the five languages serves as both a source and a destination, yielding 20 ordered routes. Routes on the same program are correlated.
]
#pagebreak()
= 2. Prior work and contribution
Translation validation checks an individual compilation. Necula applied this approach to optimizing compilers #cite(1). Alive2 checks LLVM transformations with bounded reasoning #cite(2). VERT uses a WebAssembly-derived reference when evaluating Rust translations #cite(3). CodeWeaver instead records concrete executions on local toolchains. A replay claim is limited to its listed observations.

FPGen uses symbolic execution to generate inputs that expose floating-point error #cite(4). Jeangoudoux, Darulova and Lauter generate mutation tests for numerical specifications under accuracy requirements #cite(5). Jehan and Wotawa evaluate greedy reduction of test suites using mutation coverage #cite(6). These precedents establish several ingredients of the present work. Our comparison asks how much detection changes when the same greedy rule receives propagated effects in place of local effects. We make no claim of priority for mutation testing, greedy selection or translation validation.

Performance tuning under an accuracy constraint also has precedents. Precimonious searches floating-point configurations #cite(7). Our tuning experiment changes the schedule of an integer computation and requires exact agreement on selected cases. We do not execute any of these published systems as baselines.
= 3. Implementation and scope
CodeWeaver normalizes a self-contained numeric subset into typed functions and a shared intermediate representation. Built-in C and C++ inputs use free functions, Java inputs use static methods, and TypeScript inputs use explicit number types. Files consistently use integer or binary64 arithmetic. TypeScript requires an explicit directive to choose binary64. Java integer operations wrap at 32 bits. Other portable integer sources require bounded intermediates. Python input also supports a subset of lists, text, exceptions and asynchronous functions.

== 3.1 Risk detection
The detector walks the source representation and records rule names, locations and counts for each destination. It distinguishes wrapping, bounded integer arithmetic, potential loss of integer precision and binary64 operations. Python type inference separates sequence concatenation from addition and scalar copies from possible aliases. A single indexed update can emit both mutation and overflow labels. Exception, rounding and scheduling sites have separate labels. These labels communicate review obligations even if the backend compensates correctly.

== 3.2 Observations
Each portable call produces a return token. The typed driver distinguishes negative zero and positive zero by their binary64 encodings. It groups NaN payloads together. For annotated Python lists, it also records caller-visible contents after the call. An argument may refer to a preceding list to create sharing. The asynchronous TypeScript driver checks that the result is a promise before awaiting it. These checks leave object lifetime, task scheduling and exception identity outside the observation model.
#pagebreak()
= 4. Selecting counterexamples
== 4.1 Single-site propagation
Let $P$ be an arithmetic expression, $D$ a finite set of input rows and $M$ a set of site and fault pairs. Write $P_m$ for the expression with change $m$ applied once. The observation $O$ is the binary64 token described above. For an input $x$, define its detection set as
$ K(x) = { m in M : O(P_m(x)) != O(P(x)) }. $
The evaluator traverses the expression in postorder. At each binary node it computes the ordinary value, propagates each alternative from the left child with the ordinary right value, and then propagates each right alternative with the ordinary left value. It adds the node's own alternatives. It never combines two changed sites. The label of each alternative follows its value to the root, where the evaluator discards alternatives with matching observations.

#note[
*Selection rule.* Start with the union of effects exposed by any seed calls. For each remaining row, count the fault labels it exposes beyond that union. Choose a row with maximum gain, break ties by pool order, and update the union. Stop at the budget or when no additional label can be exposed. If there are no seeds and no gains, retain one sanity check.
]

For $n$ operations and $f$ changes per site, propagating a single alternative through its ancestors requires at most $n$ operator evaluations. One row therefore costs at most $O(f n^2)$ arithmetic evaluations for a skewed tree. The stored detection sets require at most $O(abs(D) f n)$ labels. Selecting $b$ calls with a linear scan per choice costs $O(b abs(D) f n)$ set operations at the label level. A small call budget can still incur substantial analysis cost.

== 4.2 Corpus and fault model
We fixed the selector before this study. A seeded generator (241226) drew 1,000 syntactically distinct binary expression trees, each with five internal nodes, two variables and no literals. It chose a left subtree size uniformly from the feasible sizes, sampled leaves from the two variables, sampled operators uniformly from addition, subtraction and multiplication, and rejected expressions missing a variable. Distinct trees can compute the same function.

Four modeled changes round an intermediate to binary32, erase the sign of zero, flush subnormals to signed zero, or replace an infinity with the largest finite value of the same sign. A fifth family, excluded from selection, replaces addition by subtraction and either subtraction or multiplication by addition. The design yields 20,000 modeled and 5,000 unmodeled site changes. The C evaluator applies those changes to a register program, independently of the Python tree evaluator. They share the models and input domain.
#pagebreak()
== 4.3 Controls and analysis
We used the same pool of 132 ordered input pairs for every expression. One argument takes a fill value from positive or negative zero, ±1, 2 and the maximum finite double. The other also admits 0.1, 0.5, both signs of the smallest subnormal, the smallest positive normal, the most negative finite double, the successor of 1, and $2^(-53)$. Both argument positions are tried. Bitwise deduplication preserves signed zeros.

*Local selection* uses the same greedy rule and tie order, scoring faults where they change an intermediate value. *Fixed edges* uses the four pairs $(+0,-0)$, $(s,1)$, $(M,2)$ and $(1,0.1)$, with $s$ the smallest positive subnormal and $M$ the maximum finite double. *Bit diversity* starts at $(1,1)$ and maximizes minimum Hamming distance between 128-bit input encodings. *Uniform* reports the exact expectation without replacement. A mutant exposed on $k$ rows has detection probability $1 - binom(132-k,4) / binom(132,4)$.

The four-call cap applies equally. A method may stop early. We count a mutant once if any selected input exposes it. We call a fault pool-detectable if any of the 132 rows exposes it. The rest may be equivalent or may require other inputs. We report both denominators. Greedy selection from the separate C evaluator’s detection sets reproduced every Python selection, including tie order.

We bootstrap paired differences in modeled detection counts over expressions with 5,000 resamples and seed 241226. We focus on return versus local selection. The plan fixed a call budget and baselines. The locality ablation, fault families, statistical details and cross-check sampling rule were added during implementation. Intervals describe variation under this generator.

= 5. Semantic detection results
#tab((1fr,44pt,44pt,44pt,44pt,70pt),
[Detector and panel],[TP],[FP],[FN],[TN],[Exact sets],
[Baseline, development],[230],[72],[23],[3,251],[207 / 298],
[Typed, development],[253],[0],[0],[3,323],[298 / 298],
[Typed, separate challenge],[44],[0],[20],[800],[52 / 72],
[After fixes, regression only],[64],[0],[0],[800],[72 / 72])
#cap("Table 1")[Each rule contributes a binary judgment. Exact sets count translations whose complete set of labels matches the internal annotations.]

The 33 development examples yielded 81 source files and 324 translation attempts. We excluded 20 syntax controls and six unsupported outputs before comparing 12 labels per translation. We disabled compilation for this study. A second panel used six previously studied library functions and 12 new Python examples on four targets. The typed detector missed sums over integers and floats, absolute value, conditional aliases and nested aliases on all four targets. Fixing those five patterns closed the regression cases. The original 52/72 remains the relevant result on that challenge.
#pagebreak()
= 6. Counterexample results
#panel()
#cap("Figure 1")[Fraction of pool-detectable single-site changes exposed within four calls. Blue and teal bars use 12,651 modeled changes. Orange bars use 4,952 unmodeled changes. The methods rank differently across these two sets.]

#tab((1fr,60pt,57pt,50pt,50pt,53pt),
[Fault family],[Detectable],[Guided],[Local],[Fixed],[Diverse],
[Binary32 rounding],[4,486],[4,421],[3,229],[3,815],[1,428],
[Loss of zero sign],[2,318],[2,169],[1,952],[932],[535],
[Subnormal flush],[2,650],[2,452],[2,315],[526],[0],
[Saturation],[3,197],[2,772],[1,873],[1,406],[2,456],
[*Modeled total*],[*12,651*],[*11,814*],[*9,369*],[*6,679*],[*4,419*],
[Operator substitution],[4,952],[4,717],[4,618],[4,853],[4,864])
#cap("Table 2")[Each family contains 5,000 injected changes. Uniform sampling expects 4,377.37 modeled detections and 4,664.99 operator detections.]

Guided selection detected 59.1% of all 20,000 modeled faults, or 93.4% of the 12,651 visible anywhere in the pool. Local selection detected 46.8% and 74.1%, respectively. On 809 expressions, guided selection exposed more modeled faults. The other 191 tied. The paired mean gain was 2.445 changes per expression (95% percentile interval 2.328–2.568). A two-sided exact sign test on non-tied programs gave $p < 0.001$. This comparison concerns the four families explicitly favored by the objective.

Guided selection used 3,679 calls, local selection 3,804, and each fixed-size baseline 4,000. Median time to analyze one Python expression and select its inputs was 1.46 ms, excluding compilation and execution. The selector ran under concurrent development workloads. We did not compare end-to-end latency against the baselines.

The operator family tests transfer to a different objective. Bit diversity exposed 147 more operator substitutions than guided selection. Early stopping may also contribute to this gap. A practitioner who expects arbitrary substitutions should consider reserving calls for broad input coverage.

== 6.1 Post hoc sensitivity to early stopping
Guided selection stopped early on 235 programs, leaving 321 unused calls. We computed the exact expected gain from filling those slots uniformly without replacement from the remaining pool. This raised expected operator detections from 4,717 to 4,815.54, still below 4,853 for fixed edges. Modeled detection stayed at 11,814. The same calculation for local selection raised modeled detections from 9,369 to 9,382.10. This analysis uses the frozen prefixes and distinguishes an early-stop effect from the choice of objective.
#pagebreak()
= 7. Cross-language checks
== 7.1 Compiled sample
We sampled expression indices 0, 50, …, 950 in generation order, pairing each with a different directed language pair. For each, we translated the original and a copy with its root operator changed. The changed target ran against the original source. Each version ran on the whole input pool, including inputs outside the selected suite.

All 2,640 original source and target comparisons matched the direct C evaluation. The altered outputs disagreed with the originals on 1,892 rows, exactly the rows predicted by the C evaluator. The selected calls exposed 19 of the 20 substitutions. This check validates the operator experiment on sampled toolchains. It does not execute the full 25,000-mutant panel in every language.

#note[
*The missed case.* Program 700, Java to C++, computes
$ (x+y) + ((x times x) times (x-x)). $
Replacing the outer addition with subtraction changed one result. When both inputs were negative zero, the left operand was negative zero and the right was positive zero. Addition produced positive zero and subtraction preserved negative zero. The selector stopped after two inputs, missing this pair.
]

== 7.2 External arithmetic trees
We selected five FPBench kernels #cite(8) that use the implemented operators. The Rosa examples are rigidBody1, rigidBody2, sqroot and sineOrder3. The FPTaylor example is kepler0. A small renderer preserves the operator trees, converts constants to binary64 and places all five in a common dispatch function. A separate recursive interpreter computes expected values directly from the FPCore trees. Each kernel receives its two box corners and 14 seeded random rows. Open endpoints move one representable value inward.

All 80 inputs on each of 20 routes matched the reference bits on both sides (1,600 comparisons). The Python interpreter and Python executions share host arithmetic. These are binary64 evaluations of the specified formulas. They cannot establish approximation accuracy against real arithmetic. The five compatible kernels were selected deliberately, so the result cannot estimate support for the entire FPBench suite.

== 7.3 Scope beyond kernels
The earlier library pilot in the repository compared six extracted CPython and pip-vendored functions, with 132 calls matching after repairs. In a separate whole-file audit, 22 of 24 compiler checks failed and two translations retained unsupported constructs. Files were processed without their surrounding packages. This gap limits any claim about translating production applications.
#pagebreak()
= 8. Independent replay
A certificate records language identifiers, source and output fingerprints, the callable, the argument rows and the observations. Typed records include a contract. A matching pair receives a checksum over the claim. A reviewer can inspect the binding alone or compile and re-execute both sides. An isolated Python interpreter ran outside the repository with only the checker and typed observation module. The integer checker uses separate execution drivers. Typed verification and replay share a driver implementation.

We tested integer subtraction and binary64 multiplication in all 20 directions, plus a list append and length example from Python to four destinations. Each of these 44 records was checked under six conditions in each mode. The checker had to produce the expected status and reason. Every process used a fresh temporary workspace.

#tab((1fr,119pt,118pt),
[Condition],[Integrity only],[Execution requested],
[Original record],[44 unverified],[44 matched],
[Source changed],[44 file errors],[44 file errors],
[Output changed],[44 file errors],[44 file errors],
[Observation edited],[44 seal errors],[44 seal errors],
[False observation, resealed],[44 unverified],[44 source mismatches],
[Changed output, resealed],[44 unverified],[44 target mismatches])
#cap("Table 3")[Observed outcomes of 528 isolated invocations. Validation stops on the first failed check. A request to execute may end before compilation.]

File and seal checks caught all 132 stale records in each mode. The 88 internally consistent false records illustrate the additional information replay supplies. One group changed both sets of observations while retaining agreement. The other replaced the target program and recomputed the output fingerprints and seal while retaining the previous observations. In the latter group, the source passed replay before the changed output failed.

For an intact record, median elapsed time was 33.39 ms for integrity alone and 515.38 ms with execution. Times include interpreter startup and applicable toolchains. No false acceptance, false rejection or unexpected diagnostic occurred in the tested conditions.

== 8.1 Trust boundary
The checksum is unsigned. Anyone able to rewrite the files and evidence can publish a different, internally consistent claim. A reviewer needs a trusted reference to identify the intended artifacts. Re-execution can test their reported behavior but cannot identify their author. Running code requires explicit permission and trusted inputs. The isolated interpreter provides no operating-system sandbox. Toolchain defects, shared driver errors and nondeterminism can invalidate a conclusion.
#pagebreak()
= 9. Correctness-constrained optimization
The tuner compares the emitted expression with a schedule that evaluates identical subexpressions once. It verifies the structure of the schedule, evaluates source and candidate results on training and generated inputs, and rejects any disagreement before timing. Candidates must also fit a 256 MiB peak process memory budget. The selector minimizes the median of five training loop times, using peak memory and then arithmetic count to break ties.

We studied one integer polynomial. Sharing reduced the operation count from 11 to 7. To check both implementations we used an algebraically expanded oracle, with signed 32-bit wrapping for Java inputs.
$ (x-y)^2 + (x+y)^2 - (x-y)(x+y) = x^2 + 3 y^2. $
Eight training rows plus generated cases produced 183 selection observations across 20 routes. After selection, both implementations were regenerated and the chosen file fingerprints checked. Each route used 32 disjoint held-out rows and eight paired trials of 100,000 calls per schedule. Each trial ran in a fresh process. We balanced which implementation ran first and randomized the order. The driver checked the held-out results against the oracle. All checks passed.

#tab((1fr,57pt,57pt,57pt,58pt,58pt),
[Source ↓ / Target →],[C],[C++],[Java],[Python],[TS],
[C],[—],[0.996],[0.954],[*0.905*],[1.009],
[C++],[1.000],[—],[0.963],[*0.913*],[1.001],
[Java],[1.005],[1.000],[—],[*0.661*],[0.997],
[Python],[1.009],[0.957],[0.961],[—],[1.000],
[TypeScript],[1.036],[1.018],[0.989],[*0.921*],[—])
#cap("Table 4")[Median held-out loop time of the selected schedule divided by the baseline median. Lower is faster. Bold entries improved by more than 5%. The baseline was selected for Python to TypeScript.]

The shared schedule won selection on 19 routes. Of the 20 ratios, 11 were below one, three equaled one and six exceeded one. Four decreased by more than 5%, all targeting Python. The largest slowdown was 3.64%. The 5% band is descriptive. It does not establish statistical equivalence. Selected peak process memory ranged from 0.9984 to 1.0044 times baseline, excluding compilers. Median tuning time was 3.459 seconds per route.

The median selected-to-baseline ratio across directions was 0.9963. The four improvements on Python targets ranged from 7.85% to 33.88%. With only one workload, these timings provide little evidence about how often a new user would benefit.

A separate control translated $(x times x + 1) - x times x$ from Python to TypeScript. The generated input 94,906,267 exposed a result of zero instead of one. The tuner rejected both number-based schedules before timing. An exact integer implementation passed four further inputs.

== 9.1 Same-host repeat
In a post hoc rerun from a fresh directory, three routes changed their choice to the baseline. The shared schedule won 16 routes. The median time ratio was 0.9841. All 20 classifications using the 5% band remained unchanged. The same four Python destinations improved by more than 5%. The detector counts, arithmetic detections, kernel results and 528 replay decisions reproduced. This repeat checks stability on one host.
#pagebreak()
= 10. Interpretation and threats to validity
== 10.1 What the experiment isolates
The key distinction is where an input earns credit. A local selector may spend a call on a fault whose effect disappears before the return. The guided selector asks whether any difference survives. Keeping the budget and candidate pool fixed makes this difference measurable. The operator results show a cost of specializing the objective. If defects outside the model are plausible, retaining some general-purpose tests merits direct evaluation.

The prefix study estimates how much the operator deficit might shrink under one completion policy. It cannot establish the benefit of a new adaptive strategy. A subsequent experiment should choose its policy before collecting defects and evaluate it under equal wall time as well as equal call counts.

== 10.2 Internal validity
We defined the labels and the fault families internally. The risk development set directly informed implementation. The separate challenge was also designed internally after examining detector behavior. The second run on its repaired cases measures regression coverage only. Independent annotations and adjudication would improve the evidence.

The selector and C scorer implement the same hypothetical changes. Independent implementations reduce the risk of counting a coding mistake as a successful prediction, but both can share mistaken assumptions. An injected change may have no witness within the pool. The reported conditional detection rate therefore depends on the pool. A sign test across synthetic expressions also cannot characterize uncertainty over software projects.

== 10.3 External validity
The arithmetic corpus contains short, branch-free expressions. The distribution of five-node trees is specific to this generator. Implementations of equivalent formulas, mutations within a program and translations across targets can be correlated. The sample assigns only one expression per route, so effects of languages and expressions cannot be separated there. The FPBench check crosses all five trees with every direction but covers a narrow operator subset.

Only three logical programs entered the replay study. Only one polynomial entered the main timing experiment. Timings depend on compiler settings, runtime warm-up, system load and processor. Training always measured the baseline first. Held-out measurements balanced that order, but used the same timing harness. The unchanged baseline is compared with itself on the route where the tuner retained it.

== 10.4 Practical scope
A developer may use risk labels to select review sites, then inspect a failing input before deciding whether a translation is acceptable. A clean record supports repeating the observed tests. It leaves general equivalence, race freedom and memory safety unresolved. Tuning costs can exceed any benefit on short-lived workloads.
#pagebreak()
= 11. Conclusion
On the generated arithmetic corpus, propagating modeled changes to the return exposed 2,445 additional faults compared with local selection, using 125 fewer calls. The advantage did not extend to the held-out operator family against the two strongest general-purpose baselines. A separate replay experiment caught every resealed false record tested, and a constrained tuner rejected inaccurate candidates. These findings support a bounded testing workflow. A broader comparison on naturally occurring translation defects remains necessary.

== Reproduction and data availability
The study ran on an Apple M5 under macOS with CPython 3.13.18, Apple Clang 21, OpenJDK 21, Node 26.13.0 and TypeScript 5.9.3. The private replication package contains the plan, generator, C evaluator, per-program rows, risk labels, replay outcomes, timing samples and FPBench extracts. The plan was committed before measurement and was not externally preregistered. Public availability and repository identifiers remain to be confirmed by the authors.

== Author review and disclosure
OpenAI Codex assisted with implementation, experimental design, running analyses and drafting the manuscript. Human authors must review the data, interpretation, citations and disclosure before submission. Author details, contributions, funding and competing interests remain unconfirmed.

= References
#set text(size:10.5pt)
#set par(justify:false,leading:.48em,spacing:.7em)
#let refitem(n,url,body) = block(inset:(left:22pt),width:100%)[#place(left,dx:-22pt)[#cite(n)]#link(url,body)]
#refitem(1,"https://doi.org/10.1145/349299.349314")[Necula GC. Translation validation for an optimizing compiler. PLDI, 2000. doi:10.1145/349299.349314.]
#refitem(2,"https://doi.org/10.1145/3453483.3454030")[Lopes NP, Lee J, Hur CK, Liu Z, Regehr J. Alive2: Bounded translation validation for LLVM. PLDI, 2021. doi:10.1145/3453483.3454030.]
#refitem(3,"https://arxiv.org/abs/2404.18852")[Yang AZH, Takashima Y, Paulsen B, Dodds J, Kroening D. VERT: Verified equivalent Rust transpilation with large language models as few-shot learners. arXiv:2404.18852, 2024.]
#refitem(4,"https://doi.org/10.1145/3377811.3380359")[Guo H, Rubio-González C. Efficient generation of error-inducing floating-point inputs via symbolic execution. ICSE, 2020. doi:10.1145/3377811.3380359.]
#refitem(5,"https://doi.org/10.1145/3460319.3464808")[Jeangoudoux C, Darulova E, Lauter C. Interval constraint-based mutation testing of numerical specifications. ISSTA, 2021. doi:10.1145/3460319.3464808.]
#refitem(6,"https://doi.org/10.1109/ACCESS.2023.3289073")[Jehan S, Wotawa F. An empirical study of greedy test suite minimization techniques using mutation coverage. IEEE Access, 2023. doi:10.1109/ACCESS.2023.3289073.]
#refitem(7,"https://doi.org/10.1145/2503210.2503296")[Rubio-González C, et al. Precimonious: Tuning assistant for floating-point precision. SC, 2013. doi:10.1145/2503210.2503296.]
#refitem(8,"https://github.com/FPBench/FPBench/tree/408c85c030990e6bf08b7b9f5abeb6b23ac452e7/benchmarks")[FPBench Project Contributors. FPBench benchmark suite. Rosa and FPTaylor collections, revision 408c85c0. Extracts used under the MIT license.]
