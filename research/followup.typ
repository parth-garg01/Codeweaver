#import "figure.typ": ink, teal
#set document(title:"Adaptive testing of translated code under a coverage constraint")
#set page(paper:"a4",margin:(x:23mm, y:24mm),
  header:context {
    set text(font:"Libertinus Sans",size:9pt,fill:teal,weight:700,tracking:.5pt)
    [CODEWEAVER   /   EMPIRICAL SOFTWARE TESTING #h(1fr) 24 DEC 2026]
    v(3pt)
    line(length:100%,stroke:0.45pt+teal)
  },
  footer:context {
    set text(font:"Libertinus Sans",size:9pt,fill:ink)
    line(length:100%,stroke:0.4pt+rgb("#b4c6d3"))
    v(2pt)
    [Private research supplement   /   Author review pending #h(1fr) #counter(page).display("1 / 1",both:true)]
  })
#set text(font:"Libertinus Serif",size:11.5pt,lang:"en",fill:ink)
#set par(leading:.59em,spacing:.8em)
#show heading: it => block(above:12pt,below:5pt)[#text(font:"Libertinus Sans",size:14pt,fill:teal,weight:700,it.body)]
#let headline(body)=block(above:0pt,below:9pt)[#text(size:22pt,weight:700,hyphenate:false,body)]
#let note(body)=block(width:100%,inset:10pt,fill:rgb("#eff6f5"),stroke:(left:2pt+teal),body)
#let tab(cols,..cells)={
  set text(size:10.5pt,font:"Libertinus Sans")
  table(columns:cols,inset:(x:7pt,y:4.8pt),stroke:none,
    align:(x,y)=>if x==0 {left} else {right},
    fill:(x,y)=>if y==0 {ink} else if calc.odd(y) {rgb("#edf3f6")},
    ..cells.pos().enumerate().map(((i,c))=>if i < cols.len() {text(fill:white,weight:600,c)} else {c}))
}
#headline[Adaptive testing of translated code under a coverage constraint]
#note[*Question.* Can we spend a four-call budget looking for unexpected translation errors while retaining every modeled fault that greedy selection would expose? On 1,000 additional expressions, the adaptive suite retained every such fault and exposed 157 more operator substitutions overall.]
= 1. How a replacement earns its slot
For each valid input, model a single arithmetic change and propagate its effect to the return. Its labels identify all observable site and fault pairs. Remove effects covered by user tests. Greedily select up to $k$ rows by the number of still-uncovered labels. Call their union $G$.

Process the selected rows in order. Release the current slot and reserve all later greedy rows. An alternative must cover every label in $G$ missing from the chosen prefix and the reserved suffix. Prefer a previously untested learned condition, then more additional effects, then novel input features. Fill unused slots by the same rule. The original slot always qualifies. By induction, the prefix and remaining suffix cover $G$ after every step. At completion the prefix alone covers $G$.

For a fixed finite pool, fixed label sets and equal call costs, let $F$ count distinct labels and $O$ denote the optimal count at budget $k > 0$. At any greedy prefix $P$, at most $k$ residual sets cover the missing optimal labels. Some row therefore adds at least $(O-F(P))/k$. Iterating and applying the inclusion invariant gives
$ F("adaptive") >= |G| >= (1 - (1 - 1/k)^k) O. $
This adapts the #link("https://doi.org/10.1007/BF01588971")[classical greedy bound of Nemhauser, Wolsey and Fisher (1978)]. For four calls the factor is 175/256. It applies to completed suites and modeled labels only.
= 2. Transfer to unused expressions
A separate C evaluator scored the next 1,000 distinct expressions in the original generator stream. Each has five operations and 132 candidate inputs. The four modeled families cover rounding, signed zero, subnormals and saturation. Operator replacements were excluded from selection. Neither suite used learned rules.
#tab((1fr,66pt,81pt,91pt),[Suite],[Calls],[Modeled],[Operators],
[Greedy],[3,646],[11,725],[4,698],
[Greedy with uniform completion],[4,000],[11,725],[4,807.70¹],
[*Adaptive*],[4,000],[*11,735*],[*4,855*],
[Detectable in the pool],[—],[12,545],[4,957])
#text(size:9.5pt)[¹ Exact expectation for filling unused slots without replacement, rounded to two decimals.]

Adaptive selection gained 168 operator detections and lost 11. The paired gain per expression was 0.157 (95% bootstrap interval 0.127 to 0.188, 5,000 resamples). Fixed edges and bit diversity caught 4,834 and 4,826. Both beat adaptive selection on the original panel. This reversal limits claims of superiority.
#pagebreak()
#headline[Historical defects and evidence reuse]
= 3. What the elapsed-time comparison measures
We rebuilt the parent and fixed revisions for four CodeWeaver defects involving Java overflow, Unicode length, literal replacement and rounding. They yielded ten source–target cases. Every fix matched all 64 inputs per case. Each generator received the same shuffled pool under 12 paired seeds. We rotated method order and stopped at the first discrepancy or the 25 ms deadline.
#let data=json("results/comparison.json").summary
#let methods=(("CodeWeaver","codeweaver"), ("Shuffled order","shuffled"), ("Hypothesis 6.177.3","hypothesis"), ("fast-check 5.0.1","fast-check"))
#let rows=()
#for (label,key) in methods {
  let r=data.at(key)
  rows.push(label)
  rows.push([#r.detections / #r.trials])
  rows.push(str(r.calls))
  rows.push([#calc.round(r.medianHitNs/1000000,digits:3) ms])
}
#tab((1fr,78pt,80pt,90pt),[Generator],[Detections],[Call pairs],[Median time],..rows)
The timer included proposals, ranking, communication and paired execution on warmed processes. It excluded compilation and startup. Hypothesis and fast-check generated indices without shrinking. CodeWeaver used its integer effect model for addition and input diversity alone elsewhere. Each method detected every trial. CodeWeaver used the fewest calls overall, but took 118 call pairs on rounding against 90 for fast-check. A shuffled order had the lowest median latency. The repeated cases share four defects and one host.
= 4. Learning from disagreements
We withheld half of each numeric fixture under each seed. The original threshold tree found one of 57 held-out overflow failures per target, with seven false positives. It missed all 53 rounding failures. After seeing these results we added a search over signed widths of pairwise arithmetic and periodic remainders. The revised learner recovered 57 of 57 and 35 of 53 respectively on those same splits, with no false positives. These are exploratory regression results.

We then fit each model to its full 64-row historical pool and froze predictions before testing 64 fresh inputs. The learned addition rule flagged sums outside the signed 32-bit range. All 16 flagged rows per target failed on each of four destinations. The rounding rule flagged values with remainder 0.5 modulo 2. All eight flagged rows failed in TypeScript. No other rows failed. The fresh data exercise the same two defects. These predicates guide search and cannot establish correctness.
= 5. Rechecking only affected evidence
Across 20 ordered directions among C, C++, Java, Python and TypeScript, we ran integer subtraction and binary64 multiplication. Each batch contained four calls. All 40 unchanged replays reused all observations. When we substituted an incompatible target, each run kept the four source rows, reran the four target rows, found a disagreement and withheld certification.
#note[For restricted Python arithmetic functions, the cache can retain rows on unchanged branches. Other edits invalidate the affected side conservatively. Reuse assumes deterministic trusted code. Independent certificate replay still executes both sides.]
