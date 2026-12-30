---
index: 55
group: "Cabling and fiber"
summary: "a long cable channel or assembly drawn at a set scale and spread over letter, tabloid or A3 pages, cut only along plain cable, with matching continuation marks and a numbered key, then placed in a sheet set."
---

# Spread a long cable drawing over pages

A channel drawing coils any run over 5 m so it fits on one page, which keeps it short but
hides how long the run is. When the run has to be read at a scale, the drawing is far wider
than a page. [`draw.paginate`](../reference/draw/paginate.md) keeps the scale and
spreads the drawing over as many pages as it needs. It cuts the drawing only along plain cable,
never through a plug, a part, a label or a bend. Each cut gets a lettered match line on both
pages, which says where the drawing goes on.

Each code block is run as a test, so the output shown here is what you'll see.

## A channel at its true length

Take a 60 m backbone between two patch panels, with a 3 m cord at each end. This is the
[first tutorial](../intro/tutorial01.md)'s channel with a shorter link:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.cabling.assemblies import assembly
>>> from ictdesign.cabling.channels import Channel, Equipment, Part
>>> # A long link, from switch to switch
>>> cord = assembly("lc-lc-duplex-os2-3m")
>>> backbone = replace(cord, name="Backbone, OS2, 60 m", length=60)
>>> channel = Channel(
...     (
...         Equipment("Switch A", "lc", ports=2),
...         cord,
...         Part("lc-adapter", panel="1MC.AA01-40"),
...         backbone,
...         Part("lc-adapter", panel="2TR.AB01-40"),
...         cord,
...         Equipment("Switch B", "lc", ports=2),
...     ),
...     name="MDF to TR 2",
... )
>>> channel.length_m
66.044
```

`channel_pages` draws every cable to scale, here 10 mm of paper per meter (1:100), with the
plugs and parts at 1:1 as `channel_drawing` draws them. A run over 15 m (`coil_over_m`) is
drawn 15 m long, with the rest in a slack coil that says how much it holds, so a long backbone
doesn't fill pages with plain cable. A cord too short to read at the scale is drawn at least
60 mm long (`min_cable_mm`) and never cut. The pages state all three in their header. Then it
spreads the drawing over letter pages in landscape:

```pycon
>>> from ictdesign.cabling.channels import channel_pages
>>> # Draw it at 1:10, on as many letter pages as it takes
>>> pages = channel_pages(channel, "letter", scale=10, wavelength_nm=1310)
>>> len(pages), pages[0].title
(3, 'MDF to TR 2, 1 of 3')
>>> pages[0].view
(0.0, 0.0, 279.4, 215.9)
```

<!-- output: pages[0] as long-channel-1.svg -->
![Page 1 of 3: Switch A, the 3 m cord and the first adapter at 1:100, the loss budget under them, and match line A at the right edge, which says the drawing continues on page 2 and how far along the channel the cut is](images/long-channel-1.svg)

The first page has the switch, the cord and the first panel, and the loss budget under them.
The drawing goes on along the backbone at match line **A**, which gives the page it continues
on and how far along the channel the cut is, measured from the first plug. Under the title is a
key of the whole channel, each page's part outlined and numbered under it, this page's in
heavy. Each page states the scale, its number in the set and the credit. Page 2 starts a few millimeters before the same match line,
so the reader can see where they came from:

```pycon
>>> page = pages[1]
```

<!-- output: page as long-channel-2.svg -->
![Page 2 of 3: the backbone at 1:100 with 45 m of it in a slack coil, between match line A, continued from page 1, and match line B, continuing on page 3, each with its distance along the channel](images/long-channel-2.svg)

To draw every run at its true length, coil nothing:

```pycon
>>> import math
>>> # With the slack not coiled, it takes more pages
>>> len(channel_pages(channel, "letter", scale=10, coil_over_m=math.inf))
5
```

In a PDF, every match line links to its partner's page. `pdf_pages` writes the pages at 1:1,
so they print at the scale they state (this needs `ictdesign[pdf]`):

```pycon
>>> from ictdesign.draw.pdf import pdf_pages
>>> # All the pages in one PDF
>>> pages = channel_pages(channel, "letter", scale=10, wavelength_nm=1310)
>>> pdf = pdf_pages(pages, invariant=True)
>>> pdf[:5]
b'%PDF-'
```

## Portrait pages wrap into rows

On a portrait page, the strips stack one under another, so the run reads like lines of text.
A match line between two rows on the same page says "continues below":

```pycon
>>> # On tall, larger paper it takes two
>>> pages = channel_pages(channel, "tabloid", orientation="portrait", scale=10)
>>> len(pages)
2
```

<!-- output: pages[0] as long-channel-portrait.svg -->
![A tabloid page in portrait with three rows of the channel, joined by match lines A and B that continue below, and match line C at the end that continues on page 2](images/long-channel-portrait.svg)

## A long assembly on its own

[`assembly_pages`](../reference/cabling/assemblies.md) does the same for one assembly, and keeps
what `assembly_drawing` puts under it: the end faces, the bend radius note and the lane map. Here
it is a 40 m MPO-8 to LC breakout at 1:50. Its fanned legs and eight plugs stay together on the
last page:

```pycon
>>> from ictdesign.cabling.assemblies import assembly_pages
>>> # A 40 m fanout, on pages of its own
>>> breakout = replace(
...     assembly("mpo8-lc-breakout-os2-5m"), name="MPO-8 to 8 × LC, OS2, 40 m", length=40
... )
>>> pages = assembly_pages(breakout, "tabloid", orientation="portrait", scale=20)
>>> len(pages)
3
```

<!-- output: pages[1] as long-breakout-2.svg -->
![Page 2 of 3: the middle of the 40 m breakout at 1:50 with its slack coil whole between match lines A and B, each with its distance from end A](images/long-breakout-2.svg)

```pycon
>>> page = pages[2]
```

<!-- output: page as long-breakout-3.svg -->
![Page 3 of 3: the furcation and eight LC plugs fanned on legs, after match line B, with end B's face under them](images/long-breakout-3.svg)

A slack coil is never cut, and its loops keep their least bend radius at 1:1 on every page.

A hybrid cable, fiber and DC power in one jacket ([written as text](text.md)), goes through the same function. Its jacket is drawn to scale,
and each end keeps its fiber and power legs on one page:

```pycon
>>> from ictdesign.cabling.build import parse
>>> # Fibers and power in one cable
>>> hybrid = parse("2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 12 AWG Cu stranded, 30 m, type B")
>>> pages = assembly_pages(hybrid, "tabloid", orientation="portrait", scale=20)
>>> len(pages)
3
```

<!-- output: pages[0] as long-hybrid-1.svg -->
![Page 1 of 3 of a 30 m hybrid cable: two LC plugs and a red and black power pair gather into one jacket, which goes on past match line A](images/long-hybrid-1.svg)

A drawing too tall for the page, or a part with its plugs too wide for one, raises a
`PaginateError` that says what to change: a smaller scale, larger paper or the other
orientation.

## A busy channel: splices in trays, pigtails and a splitter

A passive optical network channel has much more in it than a link between two panels. A
pigtail is a short bulk fiber with a plug on one end only, fusion spliced to the next cable.
The drawing shows it as its 900 µm buffer in its TIA-598 color, `Bulk(..., color=...)`, Blue
when not given, and names the color in its label. `Part(..., tray=...)` names the splice tray
a splice sits in, and the drawing outlines that tray round the sleeve and names it under it.
A channel is one light path, so it takes one port of the splitter: `Part(..., port=...)` names
it. The drawing labels that port and draws all eight outputs at 1:1, the other seven with
short tails, grouped as other channels. A cassette works the same way, by its duplex port. The cuts still fall
only on the feeder and distribution cables, never on a pigtail, and each match line names the
cable it cuts, so a page of plain cable still says which cable it is:

```pycon
>>> from ictdesign.cabling.assemblies import End
>>> from ictdesign.cabling.channels import Bulk
>>> # A passive network with a splitter in the middle
>>> pon = Channel(
...     (
...         Equipment("OLT", "sc", polish="apc"),
...         Bulk("Pigtail", "smf-os2", 2, a=End("sc", "apc")),
...         Part("fusion-splice-40", tray="OLT FDP, tray 1"),
...         Bulk("Feeder", "smf-os2", 120, outside_plant=True),
...         Part("fusion-splice-40", tray="Hub closure HC-2, tray 3"),
...         Bulk("Pigtail", "smf-os2", 2, b=End("sc", "apc")),
...         Part("plc-splitter-1x8", port=3),
...         Bulk("Distribution", "smf-os2", 60, a=End("sc", "apc")),
...         Part("fusion-splice-40", tray="Terminal T-14, tray 1"),
...         Bulk("Drop pigtail", "smf-os2", 3, b=End("sc", "apc")),
...         Equipment("ONT", "sc", polish="apc"),
...     ),
...     name="OLT to ONT",
... )
>>> # An empty list: every part fits the next
>>> pon.problems()
[]
>>> pages = channel_pages(pon, "tabloid", scale=5, wavelength_nm=1310)
>>> len(pages)
3
```

<!-- output: pages[1] as long-pon-2.svg -->
![Page 2 of 3 of a PON channel at 1:200: the feeder's end in a fusion splice inside a dashed outline of hub closure HC-2, tray 3, a 2 m blue pigtail into port 3 of a 1:8 PLC splitter whose other seven ports, drawn at 1:1, are labeled as other channels, and the distribution cable, between match lines A and B that name the page, the distance and the cable they cut](images/long-pon-2.svg)

## Will one page do?

Sometimes shrinking the drawing to one page is fine.
[`fit_problems`](../reference/draw/paginate.md) says when it isn't, because the smallest text would
print under 1.8 mm:

```pycon
>>> from ictdesign.cabling.assemblies import assembly_drawing
>>> from ictdesign.draw.paginate import fit_problems
>>> # Would it be readable on one page?
>>> whole = assembly_drawing(hybrid)
>>> print(fit_problems(whole, "letter")[0].message)
On one landscape ANSI A page the drawing prints at 46% and its smallest text at 1.1 mm, under 1.8 mm: use ANSI C, or spread it over pages with paginate.
>>> # On a large sheet, yes
>>> fit_problems(whole, "ANSI C")
[]
```

<!-- output: whole as long-hybrid-whole.svg -->
![The whole 30 m hybrid cable in one drawing, its length not to scale: both ends, the slack coil, the end faces, the lane map and the power pairs](images/long-hybrid-whole.svg)

## Onto a sheet set

To put the pages in a [sheet set](drawing-sets.md) with title blocks, draw them for the room a
sheet has, and give the sheets' numbers in `sheets`. The match lines then name the sheets and link
to them in the PDF:

```pycon
>>> from ictdesign.draw.sheets import Paper, Project, Sheet, SheetSet, View
>>> # The same pages inside a sheet set
>>> sheet_set = SheetSet(Project("Campus backbone"), [], paper="ANSI C", cover=False)
>>> x, y, w, h = sheet_set.area
>>> room = Paper("sheet area", w, h, (0, 0, 0, 0))
>>> # Two sheets for the trunk
>>> trunk = replace(cord, name="Riser trunk, OS2, 60 m", length=60)
>>> pages = assembly_pages(trunk, room, scale=25, sheets=["T-601", "T-602"])
>>> for page in pages:
...     view = View(page, (x, y, w, h), scale="1:1")
...     sheet_set.sheets.append(Sheet(page.anchor, trunk.name, views=[view]))
>>> [sheet.number for sheet in sheet_set.ordered()], sheet_set.check()
(['T-001', 'T-601', 'T-602'], [])
>>> pdf = sheet_set.pdf()
>>> sheet = sheet_set.pages()[1]
```

<!-- output: sheet as long-sheet-set.svg -->
![Sheet T-601 of the set: the first part of the riser trunk beside the title block, ending at match line A, which says it continues on T-602](images/long-sheet-set.svg)

## Any drawing, at any scale

`paginate` works on any `Drawing`, at `scale` millimeters of paper per unit of the drawing
(1 for a drawing already in paper millimeters). It finds where it may cut by itself: never
through a shape narrower than half a page, a label or a dimension's text. `keep` adds spans of
your own, and `at` gives the words for how far along the run a cut is:

```pycon
>>> from ictdesign.draw import Drawing, Line, Rect, Text
>>> from ictdesign.draw.paginate import paginate, plan
>>> # Any long drawing can be cut into strips
>>> run = Drawing(view=(0.0, -12.0, 900.0, 24.0), title="Tray run T-1")
>>> _ = run.add(Line(0, 0, 900, 0, width=2.0))
>>> for x in range(0, 900, 150):
...     _ = run.add(Rect(x + 60, -6, 30, 12), Text(x + 75, -8, f"Support {x // 150 + 1}", 2.5))
>>> layout = plan(run, "A4", orientation="portrait")
>>> layout.pages, layout.rows
(1, 6)
>>> [round(s.x1) for s in layout.strips]
[155, 304, 453, 602, 751, 900]
>>> # Say where each strip starts and ends
>>> pages = paginate(run, "A4", orientation="portrait", at=lambda x: f"{x / 100:.1f} m")
```

<!-- output: pages[0] as long-tray-run.svg -->
![An A4 portrait page with a tray run in six rows, each cut between two supports and marked with a lettered match line and its distance](images/long-tray-run.svg)

`plan` gives the cuts and the pages without drawing them. Use it to try papers and scales.
`cut_spans` and `keep_spans` are the two steps it takes: where a cut may fall, and the fewest,
most even cuts outside those spans.
