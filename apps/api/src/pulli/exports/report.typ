#let given = json(bytes(sys.inputs.data))
#let report = given.report
#let found = given.verdict
#let ink = rgb("#24070F")
#let muted = rgb("#6B4450")
#let colours = (holds: rgb("#00636A"), open: rgb("#8A4B00"), excepted: rgb("#8A4B00"))
#let words = (holds: "Holds", open: "Open", excepted: "Risk accepted")
#let thin = 0.5pt + rgb("#D9C8CE")

#set document(title: "Pulli: " + found.name, author: "Pulli", date: none)
#set page(
  paper: "a4",
  margin: (x: 20mm, top: 20mm, bottom: 22mm),
  footer: context [
    #set text(8pt, fill: muted)
    Run #report.run #h(1fr) Page #counter(page).display() of #counter(page).final().first()
  ],
)
#set text(font: ("PulliText", "PulliTamil"), size: 10pt, fill: ink, lang: "en")
#set par(leading: 0.62em, spacing: 0.9em)
#show heading: set text(font: ("PulliText", "PulliTamil"), weight: "bold")
#show heading.where(level: 1): set text(20pt)
#show heading.where(level: 2): it => block(above: 1.8em, below: 0.8em, sticky: true, text(13pt, it.body))
#show raw: set text(font: ("PulliCode", "PulliTamil"), size: 7.5pt)

#let code(said) = text(font: ("PulliCode", "PulliTamil"), size: 8pt, said)
#let mark(state) = box(width: 8pt, height: 8pt, baseline: 1pt, {
  if state == "holds" { place(center + horizon, circle(radius: 2.6pt, fill: colours.holds)) }
  if state != "holds" { place(center + horizon, circle(radius: 3pt, stroke: 1.2pt + colours.open)) }
  if state == "excepted" { place(center + horizon, line(length: 9pt, angle: -45deg, stroke: 1.2pt + colours.open)) }
})
#let where(place) = if place == none { [] } else [, #place.file line #place.line]

#let row(item) = (
  [#mark(item.state) #h(2pt) #text(fill: colours.at(item.state), weight: "bold", words.at(item.state))],
  [
    *#item.title* \
    #code(item.resource)#text(fill: muted, where(item.place))
    #if item.state == "open" [ \ #item.when_open]
    #if item.risk != none [ \ #item.risk.reason Accepted by #item.risk.owner until #item.risk.expires.]
  ],
  code(item.number),
)

#let listed(items) = table(
  columns: (27mm, 1fr, 16mm),
  stroke: (x, y) => (top: thin),
  inset: (x: 0pt, y: 6pt),
  table.header([*State*], [*Check*], [*CIS*]),
  ..items.map(row).flatten()
)

#grid(
  columns: (1fr, 42mm),
  gutter: 8mm,
  [
    #[
      #show heading.where(level: 1): set text(if found.name.len() > 90 { 13pt } else { 20pt })
      = #found.name
    ]
    #text(13pt, weight: "bold", fill: if found.passes { colours.holds } else { colours.open }, found.headline + ".")

    #report.benchmark.title \
    #text(fill: muted)[Checked on #given.date with #given.tools]
  ],
  if given.seal { image(bytes(sys.inputs.seal), format: "svg", width: 42mm, alt: "The kolam of this run. " + found.headline) },
)

#if found.faults.len() > 0 [
  == Why it could not be checked
  #for item in found.faults [- *#item.summary*#where(item.place) #if item.detail != "" [\ #item.detail]]
]
#if found.missing.len() > 0 [
  == What the request asked for, and is not there
  #for item in found.missing [- #item]
]
#if found.checks.len() > 0 [
  == The checks
  #listed(found.checks.sorted(key: item => ("open", "excepted", "holds").position(state => state == item.state)))
]
#if given.rounds.len() > 0 [
  == After the first draft
  #for item in given.rounds [- #item]
]
#if report.at("left_out", default: ()).len() > 0 [
  == Left out
  #for item in report.left_out [- #item.what. #item.why.]
]

== What this does not prove
#if report.at("without_a_check", default: ()).len() > 0 [
  No check looks at these parts, which the request asked for:
  #for item in report.without_a_check [- #item]
]
#if report.at("made_up", default: ()).len() > 0 [
  The request did not give these values, so they are made up. Replace them before you apply:
  #for item in report.made_up [- #item]
]
#if report.not_visible_from_code.len() > 0 [
  Code cannot show these:
  #for item in report.not_visible_from_code [- #item.title (CIS #item.number). #item.why]
]
#if report.not_covered_yet.len() > 0 [
  Pulli does not check these yet:
  #for item in report.not_covered_yet [- #item.title (CIS #item.number). #item.why]
]
#if report.about_the_account > 0 [
  #report.about_the_account more controls are about the whole AWS account, such as its root user. No Terraform stack can prove them.
]
#if given.unreviewed > 0 [
  Which tool checks prove which control was proposed by Claude. No person has reviewed that for #given.unreviewed of the #found.checks.len() checks here yet.
]

#if given.files.len() > 0 [
  == The code
  #for (name, body) in given.files [
    === #name
    #block(width: 100%, {
      set par(leading: 0.5em)
      for (at, line) in body.trim("\n", at: end).split("\n").enumerate(start: 1) {
        grid(
          columns: (8mm, 1fr),
          text(font: "PulliCode", size: 7pt, fill: muted, str(at)),
          text(font: ("PulliCode", "PulliTamil"), size: 7pt, line.replace(" ", sym.space.nobreak)),
        )
        v(-0.62em)
      }
    })
  ]
]
