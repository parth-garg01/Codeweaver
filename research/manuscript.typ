#import "figure.typ": *
#set document(title:title)
#set page(paper:"a4",margin:(top:23mm,bottom:23mm,x:23mm),
 header:context {
   set text(size:9pt,font:"Libertinus Sans",fill:teal,weight:600,tracking:0.55pt)
   [CODEWEAVER    /    SOFTWARE TESTING #h(1fr) RESEARCH DRAFT    ·    25 DEC 2026]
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
#text(font:"Libertinus Sans",size:11pt,fill:teal)[An empirical study of fault detection and replay in CodeWeaver]
= Abstract
A translated program can compile and still return the wrong answer. Which inputs expose such changes within four calls? On 1,000 generated expressions, following arithmetic effects to the return detected 11,814 of 12,651 detectable modeled faults. Local scoring detected 9,369. Fixed inputs did better on unmodeled operator replacements. Adaptive selection preserved greedy coverage and reached the modeled optimum on 975 of 1,000 further expressions. We reproduced 277 wrong translations from an external archive. On the last 123, neighborhood testing found disagreements on 111 problems versus 108 for diversity, an inconclusive difference. On 200 injected interval faults, prioritizing distinct guards and solving constraints with Z3 each found 179, compared with 152 for our earlier ranker. Across 15 repositories, 17 of 76 isolated file routes passed validation. In a separate dependency-aware study, four targets matched 1,692 calls to 21 date-fns functions. The benefits of test selection depend on the fault family, input pool and source information available.

#text(size:10pt)[*Keywords*  translation validation, mutation testing, test selection, floating point, differential testing]
= 1. Introduction
A tester who can afford four calls to a translated function must decide which inputs to try. A local difference may disappear before the function returns. For example, replacing a negative zero with positive zero changes its bits. Adding positive zero to either value then produces the same result under round-to-nearest arithmetic. A test focused only on the first operation can spend a call without exposing any discrepancy to a caller.

We ask three questions. *RQ1* How often does propagation expose faults that local scoring misses? *RQ2* Can a selector preserve modeled coverage and still find previously unseen changes? *RQ3* Do those gains extend to external wrong translations and rare branch faults?

Sections 4–6 isolate propagation, Section 10 tests transfer to new fault families and Sections 11–12 evaluate real programs and controlled branches. Replay and timing experiments provide supporting evidence about deployment. The panels use different units and cannot establish an overall translation accuracy rate.

#note[
*Unit of analysis.* We distinguish generated expressions, externally translated problems, replay decisions and timing trials. Each of five languages serves as both source and destination, yielding 20 routes. Routes on the same program are correlated.
]
#pagebreak()
= 2. Prior work and contribution
Translation validation checks an individual compilation. Necula applied this approach to optimizing compilers #cite(1). Alive2 checks LLVM transformations with bounded reasoning #cite(2). VERT uses a WebAssembly-derived reference when evaluating Rust translations #cite(3). CodeWeaver instead records concrete executions on local toolchains. A replay claim is limited to its listed observations.

FPGen uses symbolic execution to generate inputs that expose floating-point error #cite(4). Jeangoudoux, Darulova and Lauter generate mutation tests for numerical specifications under accuracy requirements #cite(5). Jehan and Wotawa evaluate greedy reduction of test suites using mutation coverage #cite(6). These precedents establish several ingredients of the present work. Our comparison asks how much detection changes when the same greedy rule receives propagated effects in place of local effects. We make no claim of priority for mutation testing, greedy selection or translation validation.

Luo et al. compare test prioritization on mutants and real faults #cite(12). We report both separately. Recent translation studies use fuzzing and differential outcomes to locate erroneous lines in tHinter #cite(13) and metamorphic testing for high-performance applications in Kaizen #cite(14). We focus on the first calls needed to observe a discrepancy.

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

We tested integer subtraction and binary64 multiplication in all 20 directions, plus a list append and length example from Python to four destinations. Each of these 44 records was checked under six conditions in each mode. The checker had to produce the expected status and reason. Each invocation used a fresh interpreter with shared checker scripts.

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
= 10. Adaptive selection and specialist comparisons
== 10.1 Preserving the original detections
The operator deficit in Section 6 motivated a second selector. Let $G$ be the union of modeled labels covered by the greedy suite after removing seed coverage. Replace one slot at a time. Reserve later greedy rows and require the new row to cover every label in $G$ missing from the accepted prefix and reserved suffix. Among eligible unused rows prefer untested learned predicates, then additional modeled effects, then novel input features. Use the same ranking to fill unused slots.

The current greedy row is always feasible. By induction the prefix and suffix together retain $G$ after every choice. For equal costs, let $O$ be optimal coverage at budget $k$. At any greedy prefix covering $c$ labels, at least one of the optimal rows adds at least $(O-c)/k$ labels. Iterating the classical coverage bound #cite(9) yields
$ F("adaptive") >= |G| >= (1 - (1 - 1/k)^k) O. $
For four calls the factor is 175/256. This guarantee covers modeled labels on a fixed pool after completing the suite. It says nothing about first-hit latency or unseen faults.

== 10.2 A second block of 1,000 expressions
The next 1,000 distinct trees in the generator stream formed the adaptive holdout. We disabled learned rules. Later, on this same block, we compared adaptive selection with integer programming and fixed-size candidate set adaptive random testing (FSCS-ART) #cite(10).

#tab((1fr,65pt,79pt,80pt),
[Selector],[Calls],[Modeled],[Operators],
[Greedy],[3,646],[11,725],[4,698],
[Greedy with random completion],[4,000],[11,725],[4,807.70],
[Adaptive],[4,000],[11,735],[4,855],
[HiGHS optimum for modeled labels],[4,000],[11,760],[4,803],
[FSCS-ART],[4,000],[4,590.53],[4,697.78],
[Detectable in pool],[ ],[12,545],[4,957])
#cap("Table 5")[The C evaluator scored all methods. Random completion is an exact expectation. FSCS-ART entries average 32 four-call suites per expression. Computation time is outside the call budget.]

Adaptive selection retained all greedy labels and gained 168 operator detections while losing 11. The paired gain was 0.157 per expression (95% bootstrap interval 0.127 to 0.188). Fixed edges and bit diversity detected 4,834 and 4,826 substitutions. Both exceeded adaptive selection on the original panel, where it detected 4,849. The ordering changed between panels.
#pagebreak()
== 10.3 How close is the modeled optimum?
HiGHS maximized the number of covered labels with four binary row choices active. Each label indicator was bounded by the sum of choices exposing it. We required an optimal solver status and checked the objective separately by enumerating unions of maximal label sets. Adaptive selection tied the optimum on 975 programs and missed one label on each of 25 others. The mean shortfall was 0.025 per program (95% bootstrap interval 0.016 to 0.035).

The solver chose one optimum per program. A post hoc enumeration of all attainable four-row unions found that 323 programs had optima with different operator scores. Summing the individual minima and maxima gave 4,515 to 4,938 operator detections. Both the reported solver score and the adaptive score lie inside this range. A change of tie breaking could reverse their ordering.

FSCS-ART began with a random row. Each subsequent choice maximized the minimum Euclidean distance to earlier rows among ten randomly drawn unused candidates. We used numeric coordinate ranks with negative zero immediately before positive zero. This finite-pool adaptation uses no fault information.

== 10.4 Three previously unmodeled structural changes
We froze the selectors and used expressions 2,001 through 3,000. No output of the new fault evaluator entered selection. At a subtraction we reversed the operands. At any binary site we separately returned its left operand alone or supplied the right operand twice. The Python register evaluator matched the C reference on all 132,000 unchanged rows. We scored each changed site separately using the same observation rules.

#tab((1fr,65pt,65pt,65pt),
[Four calls per program],[Reverse],[Left only],[Right twice],
[Eligible sites],[1,663],[5,000],[5,000],
[Detectable in pool],[1,306],[4,881],[3,925],
[*Adaptive*],[*1,303*],[*4,714*],[*3,863*],
[Fixed edges],[1,288],[4,642],[3,814],
[Bit diversity],[1,281],[4,649],[3,736],
[FSCS-ART mean],[1,280.78],[4,569.72],[3,752.41],
[Uniform expectation],[1,273.93],[4,487.91],[3,703.58])
#cap("Table 6")[Single-site injections on new trees from the same generator. Different edits may be observationally equivalent. These counts exclude the historical and external defects.]

Paired mean gains over fixed edges were 0.015, 0.072 and 0.049 per tree. The respective 95% bootstrap intervals were 0.008 to 0.024, 0.030 to 0.116 and 0.024 to 0.075. These exploratory intervals use 5,000 resamples without adjustment for multiple comparisons.
#pagebreak()
= 11. Evidence from real programs
== 11.1 Eight open-source repositories before repairs
We pinned 12 files by revision and digest from TheAlgorithms (C, C++ and Python), Apache Commons Numbers and Math, maath, Click and Werkzeug. We chose 13 short functions close to the supported subset, including two Python text functions. We translated each whole file in isolation, then separately tested the extracts. Java methods required a class wrapper and TypeScript required an export and numeric directive. Function statements were unchanged.

#tab((1fr,44pt,60pt,66pt,60pt,45pt),
[Unit],[Passed],[Warnings],[Incomplete],[Differed],[Failed],
[Whole file routes],[3],[2],[5],[–],[38],
[Extract routes],[46],[–],[–],[3],[3])
#cap("Table 7")[Five of 48 whole-file routes passed validation, including two with warnings. No whole file was executed. Extract passes required agreement and replay. Dashes mark inapplicable outcomes.]

Of 52 function routes, one was rejected and two failed TypeScript observation. This left 4,230 of 4,276 planned comparisons. All 46 fully matching routes replayed their 4,206 observations. The other three completed routes had five differences in 24 calls, all in Click’s #raw("_posixify"). The function splits on whitespace, joins words with hyphens and lowercases the result. C and C++ retained capital omega before a newline where Python returned lowercase omega. C, C++ and Java retained a nonbreaking space between A and B where Python inserted a hyphen. These are two observed behaviors across three targets.

== 11.2 Fifty wrong translations from an independent archive
We recovered one published wrong answer per problem from the CoTran archive for AVATAR-TC #cite(11). The sample favored short programs with one to three numeric inputs and distinct nonempty outputs. We selected the problems after inspecting the logs and pinned them before local execution. We reversed source tokenization, kept each logged translation unchanged and compared whitespace-separated tokens ignoring case and equivalent decimal spelling.

#tab((1fr,108pt,108pt,54pt),
[Archive model],[Java to Python],[Python to Java],[Total],
[CodeT5],[5],[11],[16],
[PLBART],[7],[10],[17],
[CoTranBaseline],[10],[7],[17],
[*Confirmed*],[*22*],[*28*],[*50*])
#cap("Table 8")[Both programs ran for all 50 problems. Each source reproduced the expected answer and each translation reproduced the published discrepant answer.]

The sample covers 31 Codeforces, 14 AtCoder and five Aizu problems. On Codeforces 622A, for example, input 3 produced 2 in Java and −3 in the translated Python. Selection on known failures precludes estimating translation accuracy or counting independent root causes.
#pagebreak()
== 11.3 Can learned failure conditions transfer?
We used five verified problems from each of four computation groups. For each problem we excluded its published witness, sampled 16 calibration and 16 test rows in a fixed hash order and split by even versus odd coordinate sum. Single inputs ranged from 2 to 40 and paired coordinates from 2 to 12, with task-specific restrictions. The split prevents shared inputs across folds but can hide parity-sensitive failures.

We held out a whole computation group at a time. The frozen learner saw only calibration examples from other groups with matching translation direction and input arity. A local variant used only the current problem’s calibration examples. We ranked test rows without static effects, with or without learned hints. Neither method saw test labels. All 640 additional executions of source–target pairs completed.

#tab((1fr,72pt,80pt,74pt,66pt),
[Test group],[Rows],[Differences],[First hit],[By four],
[Sequence generation],[80],[80],[5 / 5],[5 / 5],
[Digits or bits],[80],[62],[5 / 5],[5 / 5],
[Conditions],[80],[36],[3 / 5],[3 / 5],
[Quotients and counts],[80],[74],[5 / 5],[5 / 5])
#cap("Table 9")[Cross-group hints. Differences count test inputs. Detection counts problems with at least one disagreement by the stated call limit.]

#tab((1fr,66pt,66pt,66pt,66pt),
[Ranking],[With rules],[First hit],[By four],[Missed],
[Without hints],[0],[17],[18],[2],
[Cross-group hints],[2],[18],[18],[2],
[Local hints],[4],[17],[18],[2],
[Uniform expectation],[ ],[15.75],[17.91],[2.09])
#cap("Table 10")[All 20 problems enter each comparison. The last column counts problems missed by four calls. Neither of the two missed problems had a discrepancy anywhere in its test pool.]

Cross-group rules flagged 17 of 252 discrepancies and seven agreements. Local rules flagged 18 discrepancies and seven agreements. Most problems produced no rule. Search still found discrepancies frequently because 78.75% of test rows differed. The one extra first-call detection with transfer yielded no additional detection by four calls.

#note[*When the split hides a fault.* In Codeforces 55A, a power-of-two test became a test for evenness. All held-out inputs were odd integers above one. Both programs rejected every one, even though they disagreed on the published input of one.]

== 11.4 Sensitivity to the split
We then swapped calibration and test rows and refit each model. With even sums as tests, 251 of 320 rows differed. Plain and cross-group selection each found 17 problems on the first call. Local hints found 19. All three found all 19 detectable problems by four calls. The one-problem first-call advantage of transfer did not recur.

In a post hoc comparison, FSCS-ART averaged 18.00 problems by four calls on the original split and 18.72 on reversal (32 suites per task). Uniform sampling expected 17.91 and 18.69 respectively. These checks reuse the same programs and observations.

The groups describe computations. Their underlying defect mechanisms may overlap. We did not independently adjudicate the problem constraints or correct answers for the additional inputs. They measure behavioral disagreement only.
#pagebreak()
= 12. Timing, external discovery and branch faults
== 12.1 Search under a time limit
We rebuilt both sides of four CodeWeaver fixes involving Java overflow, Unicode length, literal replacement and rounding. All ten repaired routes matched their 64-row pools. On the faulty versions each method received the same shuffled inputs for 12 paired seeds per route. We rotated method order and stopped on the first discrepancy or at 25 ms. Processes were warm. Ranking, communication and execution were timed. Compilation and startup were excluded.

#tab((1fr,82pt,80pt,86pt),
[Generator],[Detections],[Call pairs],[Median hit],
[CodeWeaver],[120 / 120],[272],[0.383 ms],
[Shuffled order],[120 / 120],[392],[0.147 ms],
[Hypothesis 6.177.3],[120 / 120],[520],[0.638 ms],
[fast-check 5.0.1],[120 / 120],[542],[0.292 ms])
#cap("Table 11")[Hypothesis and fast-check generated pool indices without shrinking. CodeWeaver used integer effects on addition and diversity elsewhere. The 120 trials per arm share four fixes.]

Shuffling was quickest overall. CodeWeaver used the fewest calls in aggregate, yet needed 118 call pairs on rounding against 90 for fast-check. The initial threshold learner detected one of 57 held-out overflow cases per target and none of 53 rounding cases. After inspecting those results we added signed widths and periodic remainders. On 64 fresh inputs per route the revised rules identified all 16 overflow failures per target and eight rounding failures without false alarms. These inputs exercise known defects.

== 12.2 Reusing evidence
Integer subtraction and binary64 multiplication on 20 directions yielded 40 four-call batches. Unchanged runs reused all observations. Substituting an incompatible target reused only the source rows, reran every target row and blocked certification in every batch. This cache assumes deterministic inputs and trusted tools. Independent replay still runs both programs.

== 12.3 Instruction sets on one Apple M5
We compiled each of 24 translations to C or C++ for native arm64 and Rosetta x86-64. Each binary passed 256 oracle cases. Timed loops also passed checksum checks in eight balanced pairs per translation.

#tab((1fr,98pt,78pt,78pt),
[Workload],[Calls per trial],[First run],[Repeat],
[Polynomial],[4,194,304],[1.585],[1.585],
[Loop],[131,072],[1.267],[1.277],
[Recursion],[131,072],[1.099],[1.092])
#cap("Table 12")[Median across eight routes of the within-route median paired x86-64 to arm64 elapsed-time ratio. Timers include calls and accumulation. Larger ratios indicate longer execution under Rosetta.]

The ratios include dynamic translation overhead. They cannot predict native execution on a second processor. The two runs used identical generated files.
#pagebreak()
== 12.4 A second external panel
We locked 110 additional problems and their candidate inputs before execution. We excluded all 50 development problems, screened six logs for short Java and Python pairs with numeric inputs and preferred shorter pairs. Three candidates failed compilation and three did not reproduce both recorded outputs. The other 104 brought the number of reproduced wrong translations to 154. The 104 include 76 Codeforces, 15 Aizu and 13 AtCoder problems. Of these, 58 translated Java to Python and 46 translated Python to Java. Independent human review remains open.

For each confirmed pair we replaced one number on the last input line with a value from 1 to 32, retaining the preceding lines. Each pool contained 16 distinct variations and excluded the original witness. A changed value can violate problem constraints. Without a separate oracle these probes measure output disagreements. They yielded 1,384 disagreements, 170 agreements and 110 unsuccessful pairs. Every attempted pair cost one call. We scored failures to execute as misses.

#tab((1fr,46pt,46pt,46pt,46pt,46pt),
[Order],[1],[2],[4],[8],[16],
[Input diversity],[87],[91],[*98*],[99],[99],
[Online feedback],[87],[93],[*95*],[98],[99],
[FSCS-ART],[85],[90],[95],[97],[99],
[Uniform mean],[86.50],[91.51],[94.81],[96.97],[99.00])
#cap("Table 13")[Problems with a disagreement by each call budget, out of 104. Uniform values are exact expectations without replacement. FSCS-ART used one seeded order per problem and Euclidean distances on raw inputs.]

Without source labels, diversity prioritizes unseen values, magnitude classes and pairwise comparisons. We replayed stored observations in selection order. Before the first hit, feedback favors distance from a single observed output class, then proximity to two classes with different source outputs. It treats execution errors as a shared class. The algorithm only receives the response for the row it just chose.

The planned four-call comparison gave feedback zero wins, three losses and 101 ties. The paired difference was −2.88 percentage points (95% percentile interval −6.73 to 0.00, 5,000 problem resamples, exact two-sided sign test #emph[p] = 0.25). Holm adjustment over the four secondary budgets gave 1.00 throughout. At 30% discordance and a 15-point advantage, the exact test would have 76.6% power at 5% significance. Only three problems actually separated the methods. The data give little information about smaller effects.

#note[*How often can the order matter?* On 70 problems every input revealed a disagreement. On five, no probe did. Only 29 problems offered any opportunity to change the detection outcome by reordering the pool. The high first-call rates reflect this sampling constraint.]
#pagebreak()
== 12.5 Rare branch faults and specialist comparisons
We generated 32 integer programs for each of five failure counts among 256 inputs. Four disjoint guards compute the same linear function as the fallback. A target adds one inside a randomly positioned guard. The source exposes all thresholds. Only the scorer knows which guard is faulty. Exhaustive checks verified each failure count. These are injections in Python fixtures.

#let branch-data = json("results/branches.json")
#let branch-row(label, method) = {
  let counts = ("1","6","18","64","160").map(width => branch-data.totals.at(width).at(method).at(2))
  (label, ..counts.map(n => str(n)), str(counts.sum()), str(branch-data.timed.at(method)))
}
#tab((1fr,33pt,33pt,33pt,33pt,33pt,45pt,47pt),
[Method],[1],[6],[18],[64],[160],[Total],[25 ms],
..branch-row("Shuffle","shuffle"),
..branch-row("Diversity","diversity"),
..branch-row("Local effects","local"),
..branch-row("Return effects","propagated"),
..branch-row("Effects and paths","adaptive"),
..branch-row("With feedback","online"),
..branch-row("Affine pool","affine"),
..branch-row("Z3","z3"),
..branch-row("Edge mutation","coverage"),
..branch-row("Distance search","search"),
..branch-row("Metamorphic","metamorphic"),
..branch-row("Hypothesis","hypothesis"))
#cap("Table 14")[Four-call detections by number of failing inputs, then total out of 160. The last column uses a separate trial capped at 25 ms and 64 target calls. Timings include method setup in a shared process. We check elapsed time at calls, so setup can overrun.]

We scored prefixes of a 64-call order. At 1, 2, 4, 8, 16, 32 and 64 calls the path-aware selector found 6, 45, 119, 160, 160, 160 and 160 faults. Shuffle found 32, 49, 65, 82, 93, 119 and 133. At four calls the paired difference was +33.75 points against shuffle (95% interval +23.13 to +43.75), −3.75 against local effects (−13.13 to +6.25) and −25.63 against Z3 (−32.50 to −18.75). We adjusted exact tests across seven budgets per comparator. These intervals describe the generator.

Z3 4.15.4 solves one conjunction per guard. Hypothesis 6.177.3 generates bounded integers without shrinking. Our edge search mutates inputs that added coverage. Distance search keeps six inputs closest to a guard boundary. The metamorphic check compares each target result to the first and requires twice the input difference. Both calls count. These simple implementations lack the infrastructure of full fuzzing systems.

The path-aware order recovered all 32 single-input faults, compared with nine for local effects. At the broadest failure width it lost nine cases to local selection. A strategy that seeks narrow boundaries can give up early discoveries elsewhere. All 160 fixtures share one template, so the interval counts do not establish performance across unrelated branch structures.
#pagebreak()
== 12.6 Cost of branch reasoning
The bounded interpreter follows typed integer locals, nested decisions and loops in the Python source. It records alternative arithmetic results and inverted comparisons. A second execution with one site changed checks whether the return differs. Path labels distinguish taken edges and distances of −1, 0 and 1 from comparisons. We skip undefined variants. For TypeScript the tool can also model rounding one arithmetic result to binary64. A bound of 64 loop iterations and 2,048 expression evaluations limits each trace.

The affine variant estimates a comparison’s slope from neighboring inputs and proposes a root and its two neighbors. It rechecks concrete paths, since the estimate may cross guards or involve nonlinear terms. In Table 14 we filled 64 slots with these candidates first and then shuffled inputs, in place of the full 256-row pool. This changes both the pool and the cost. Online selection can stop after the first discrepancy, while the offline selector prepares a full order before execution. The optional reducer tries smaller signed coordinates and accepts only re-executed mismatches. We exclude these extra calls from discovery budgets.

#tab((1fr,84pt,100pt,86pt),
[Arithmetic sites],[Candidates],[Model (ms)],[Rank (ms)],
[1],[16],[0.22],[0.06],
[1],[512],[3.61],[1.96],
[8],[256],[34.69],[1.40],
[24],[64],[64.65],[0.59],
[48],[256],[1,012.29],[4.36],
[48],[512],[1,998.54],[9.00])
#cap("Table 15")[Selected medians of five trials on repeated integer additions with 16 selected rows. Modeling includes parsing and re-execution. Timing excludes external compilers. The full grid contains 16 configurations.]

#note[*Reducing a precision failure.* A Python fixture returns 1 below 100,000,000 and computes #raw("(x*x+1)-x*x") otherwise. The TypeScript translation lost the unit at 2,147,483,647. After 32 additional attempts the reducer reached 100,000,000, the first input taking this branch. Python returned 1 and TypeScript returned 0. This illustrates a known rounding mechanism and adds no external defect.]

== 12.7 Whole files after compatibility changes
We revised Unicode whitespace and lowercase handling, translated a restricted form of doctest to assertions and allowed the typed harness to call private TypeScript functions in a temporary module. Now 51 of 52 extracts replayed across 4,257 observations with no disagreements. C still rejected the header classifier. Scalar lowercase mappings can miss context-sensitive forms.

On the original whole files, seven of 48 routes passed validation, four with warnings. Two were incomplete and 39 failed. Both gains came from one repository. Giving each repository equal weight, the mean improvement was 2.08 points (95% bootstrap interval 0.00 to 6.25, eight repositories). Seven more files from Pillow, NetworkX, date-fns, Commons Lang, libpng, curl and GLFW yielded 27 failures and one incomplete route. These results measure isolated file support. They provide no evidence of successful project migrations.
#pagebreak()
== 12.8 Whole programs and local dependencies
We repeated all 76 routes after extending the C and C++ readers to numeric programs with a main function. We also repaired C++ name collisions, doctest literal positions and TypeScript entry-point checks. Passes rose from seven to 17, including 14 with warnings. The ten gains were confined to three files from TheAlgorithms. No prior pass was lost. Three routes remained incomplete and 56 failed. We executed all four translations of each of the three programs. Exit success and output agreed on the bisection self-test, the probability example and the palindrome checks. These are regression results on known failures.

Separately, we supplied the shared constants module to 21 date-fns conversion files at revision a9739fb3. This included the previously isolated milliseconds conversion. We checked 171 literal expectations from upstream tests and 252 extra signed inputs against the original TypeScript. All 423 results per target matched bitwise on C, C++, Java and Python. These related functions share a narrow grammar. The experiment covers selected exports and excludes the rest of the package.

== 12.9 A third, disjoint block of wrong answers
We locked the remaining 153 eligible problems under Section 12.4’s rules. Nineteen failed compilation, seven failed execution and four disagreed with the archive. On the 123 confirmed problems we alternated the closest remaining perturbation to the known input with one maximizing minimum distance to the anchor and selected rows. We scaled coordinates by their ranges. We excluded the witness and charged 254 unsuccessful pairs as misses. In 80 problems every variation disagreed.

#tab((1fr,48pt,48pt,48pt,48pt,48pt),
[Order],[1],[2],[4],[8],[16],
[Neighborhood],[100],[107],[*111*],[112],[112],
[Closest first],[100],[108],[110],[112],[112],
[FSCS-ART],[100],[104],[109],[112],[112],
[Input diversity],[100],[102],[108],[111],[112],
[Online feedback],[100],[103],[107],[110],[112])
#cap("Table 16")[Problems with a disagreement. At four calls the uniform expectation was 107.38. Neighborhood selection beat diversity on four problems and lost on one. The paired gain was 2.44 points (95% interval −0.81 to 6.50, exact #emph[p] = 0.375). Only the first two methods used the witness as an explicit anchor.]

== 12.10 Prioritizing complete guards
After Table 14 we gave credit for entering a conditional body. The revised order found all 160 development faults. We then generated 40 signed cases per guard count from two to six, varying slopes, offsets, comparison order and fault position. Each suite had four calls. The new order and Z3 both detected the same 179 of 200 injected faults. The previous ranker detected 152 using the same generated pools as our new method, a paired gain of 13.5 points (95% interval 6.0 to 20.5, Holm-adjusted #emph[p] = 0.00092). The new order lost on 15 cases and won on 42. Both it and Z3 favor earlier guards in this template.

Over all 2,048 signed inputs, the four-call diversity and shuffle controls found seven and nine faults. Median planning times were 3.14 ms for guard coverage, 4.04 ms for Z3 and 59.11 ms for the previous ranker. These single-host timings exclude target execution. The new objective gives up the earlier guarantee for arithmetic effects.
#pagebreak()
= 13. Interpretation and threats to validity
== 13.1 What the experiment isolates
The key distinction is where an input earns credit. A local selector may spend a call on a fault whose effect disappears before the return. The guided selector asks whether any difference survives. Keeping the budget and candidate pool fixed makes this difference measurable. The operator results show a cost of specializing the objective. If defects outside the model are plausible, retaining some general-purpose tests merits direct evaluation.

On the second block the adaptive extension detected 0.021 more operator changes per program than fixed edges (95% interval −0.006 to 0.050). The transfer panel illustrates why an advantage on generated trees may be hard to observe in practice. On tasks with many failing inputs, simple sampling nearly exhausted the available discoveries.

== 13.2 Internal validity
We defined the labels and the fault families internally. The risk development set directly informed implementation. The separate challenge was also designed internally after examining detector behavior. The second run on its repaired cases measures regression coverage only. Independent annotations and adjudication would improve the evidence.

The selector and C scorer implement the same hypothetical changes. Independent implementations reduce the risk of counting a coding mistake as a successful prediction, but both can share mistaken assumptions. An injected change may have no witness within the pool. The reported conditional detection rate therefore depends on the pool. A sign test across synthetic expressions also cannot characterize uncertainty over software projects.

== 13.3 External validity
The arithmetic corpus contains short, branch-free expressions. The distribution of five-node trees is specific to this generator. Implementations of equivalent formulas, mutations within a program and translations across targets can be correlated. The sample assigns only one expression per route, so effects of languages and expressions cannot be separated there. The FPBench check crosses all five trees with every direction but covers a narrow operator subset.

Only three logical programs entered the replay study. Only one polynomial entered the main timing experiment. Timings depend on compiler settings, runtime warm-up, system load and processor. Training always measured the baseline first. Held-out measurements balanced that order, but used the same timing harness. The unchanged baseline is compared with itself on the route where the tuner retained it.

== 13.4 Practical scope
A developer may use risk labels to select review sites, then inspect a failing input before deciding whether a translation is acceptable. A clean record supports repeating the observed tests. It leaves general equivalence, race freedom and memory safety unresolved. Tuning costs can exceed any benefit on short-lived workloads.
#pagebreak()
= 14. Conclusion
Following arithmetic effects to the return found 2,445 more modeled faults than local selection. Adaptive selection preserved greedy coverage and improved on fixed inputs for three new structural changes. On disjoint affine intervals, prioritizing complete conditions matched a specialized Z3 baseline. The external comparisons gave little evidence of a general advantage over input diversity. Developers should distinguish discovery around a known failure from testing a new program without a witness.

== Reproduction and data availability
The study ran on one Apple M5 under macOS with CPython 3.13.18, Apple Clang 21, OpenJDK 21, Node 26.13.0 and TypeScript 5.9.3. The private package contains the plans, generators, protocols, source manifests, measurements and audit tests. The follow-ups extend an internal plan without external preregistration. Third-party programs are retrieved from pinned sources. Release awaits author review.

== Author review and disclosure
OpenAI Codex assisted with implementation, experimental design, running analyses and drafting the manuscript. Human authors must review the data, interpretation, citations and disclosure before submission. Author details, contributions, funding and competing interests remain unconfirmed.

== Limits on interpretation
The external sample was deliberately enriched for wrong answers. Neither those 277 problems nor the four historical fixes support estimates of defect prevalence. Within each group, programs can share algorithms or failure mechanisms. Our parity split can also change the distribution between training and testing. Future evaluations should include independently labeled faults and a second host running native x86-64 code.
#pagebreak()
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
#refitem(9,"https://doi.org/10.1007/BF01588971")[Nemhauser GL, Wolsey LA, Fisher ML. An analysis of approximations for maximizing submodular set functions I. Mathematical Programming, 1978. doi:10.1007/BF01588971.]
#refitem(10,"https://doi.org/10.1007/978-3-540-30502-6_23")[Chen TY, Leung H, Mak IK. Adaptive random testing. ASIAN, 2004. doi:10.1007/978-3-540-30502-6\_23.]
#refitem(11,"https://doi.org/10.3233/FAIA240968")[Jana P, Jha P, Ju H, Kishore G, Mahajan A, Ganesh V. CoTran: An LLM-based code translator using reinforcement learning with feedback from compiler and symbolic execution. ECAI, 2024. doi:10.3233/FAIA240968.]
#refitem(12,"https://arxiv.org/abs/1807.08823")[Luo Q, Moran K, Poshyvanyk D, Di Penta M. Assessing test case prioritization on real faults and mutants. arXiv:1807.08823, 2018.]
#refitem(13,"https://arxiv.org/abs/2501.09475")[Wu S, Sun X, Wang X, Zhou Y. Guided debugging of auto-translated code using differential testing. arXiv:2501.09475, 2025.]
#refitem(14,"https://arxiv.org/abs/2607.04058")[Ludwig O, et al. Kaizen: Metamorphic fuzzing and differential testing for LLM-translated HPC applications. arXiv:2607.04058, 2026.]

== External materials
#link("https://github.com/PrithwishJana/CoTran/tree/c02d3b4ef856c676c3924dd720824e581a30f1a5")[CoTran archive, revision c02d3b4e]. The external manifest lists the six model logs, source rows, problem identifiers and file digests. The open-source manifest lists all upstream repositories, revisions, file paths, extract boundaries and digests.
