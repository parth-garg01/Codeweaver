#let ink = rgb("#172f48")
#let teal = rgb("#006c6a")
#let blue = rgb("#39739f")
#let gold = rgb("#a65b20")
#let title = "Coverage-preserving test selection for translated programs"
#let summary = [Following arithmetic effects to the return exposed 93.4% of detectable modeled faults versus 74.1% for local selection. Fixed inputs did better on unmodeled operators. On 200 injected interval faults, prioritizing complete guards and Z3 each detected 179 within four calls. On 123 faulty translations, neighborhood testing found 111 disagreements by problem versus 108 for diversity. The difference was inconclusive.]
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
