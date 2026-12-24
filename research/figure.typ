#let ink = rgb("#172f48")
#let teal = rgb("#006c6a")
#let blue = rgb("#39739f")
#let gold = rgb("#a65b20")
#let title = "Effect-guided testing of translated programs under a four-call budget"
#let summary = [CodeWeaver ranks inputs by whether a local arithmetic change reaches the return value. Across 1,000 generated programs, up to four calls exposed 93.4% of pool-detectable modeled faults versus 74.1% for local selection. Fixed edges and bit diversity exposed more unmodeled operator changes.]
#let panel() = {
  let data = json("results/probes.json")
  let total = data.reachable.slice(0,4).sum()
  let bar(n, color) = {
    let width = n * 100%
    grid(columns:(1fr,34pt),gutter:4pt,
      block(width:100%, fill:rgb("#e7edf1"),height:10pt,
        block(width:width,height:10pt,fill:color)),
      align(right,text(size:9pt,weight:600)[#calc.round(100*n,digits:1)%]))
  }
  set text(font:"Libertinus Sans",size:10pt,fill:ink)
  let cells = ()
  for (label,key) in (("Return-guided","guided"),("Local change","local"),("Fixed edges","fixed"),("Bit diversity","diverse"),("Uniform¹","uniform")) {
    let vals=data.detected.at(key)
    cells.push(text(weight:if key=="guided" {700} else {400},label))
    cells.push(bar(vals.slice(0,4).sum()/total,if key=="guided" {teal} else {blue}))
    cells.push(bar(vals.last()/data.reachable.last(),gold))
  }
  grid(columns:(85pt,1fr,1fr),row-gutter:7pt,column-gutter:13pt,align:horizon,
    [*Strategy*],[*Modeled arithmetic faults*],[*Unmodeled operator faults*],..cells)
  v(6pt)
  text(size:8.8pt)[¹ Exact expectation for four draws without replacement. Both scales run from zero to 100%.]
}
