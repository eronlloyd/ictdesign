---
index: 280
group: "Cabling and fiber"
summary: "port-patch maps of dense panels, breakouts with their lit and dark positions, splice-to-patch cassettes, and the loss so far on a path trace."
---

# Draw TRACE detail sheets

A rack sheet shows where every connection goes, but not always which port meets which. When a
panel's ports are closer together than a track, when a breakout fans one port out to several,
or when a cassette splices its pigtails to a cable inside, a detail sheet says it instead.
[`cabling.details`](../reference/cabling/details.md) draws the three kinds that
[TRACE 0.1](../standards/trace.md) calls for (rules V-2 and V-3), from a
[TRACE record](../standards/trace-format.md), and the path trace counts the loss along the way.

Each detail sheet is a two-column map on the layout of a
[splice diagram](../reference/cabling/splices.md), not to scale. There is a row for each port
or position. The near face is on the left and the far face on the right, with what lies beyond
each face outside its column. One line across each row shows what joins the two faces, colored
by its plane and dashed unless single-mode, as on the rack sheet. Spare rows are gray.

This guide uses two sample records. [row-a.trace.json](../blog/files/row-a.trace.json) is the
storage row from the [TRACE introduction](../blog/posts/2026-12-10-trace.md) and the guide to
[rack sheets](rack-sheet.md). [row-b.trace.json](../blog/files/row-b.trace.json) is a compute
row: a switch whose first MPO-8 port breaks out to three servers and a splice-to-patch
cassette, and a 120 m single-mode cable spliced between a cassette in each rack.

## Map a dense panel's ports

At 1:10, each of the panels in row A has 48 LC ports across 1U. That is too dense for each
port's stub to have a track of its own, so the rack sheet names both panels in `details` (rule
V-2). `port_patch` draws one panel's ports, all of them or `count` from port `start`:

```pycon
>>> from ictdesign.cabling import details, trace
>>> from ictdesign.cabling.racksheet import rack_sheet
>>> # Read the record of the row, and see which details it needs
>>> doc = trace.load("row-a.trace.json")
>>> rack_sheet(doc, scale="1:10").details
['PP-A', 'PP-B']
>>> # Draw the first 16 ports of one panel
>>> drawing = details.port_patch(doc, "PP-A", count=16)
>>> drawing.title, drawing.desc
('Port-patch detail: PP-A, ports 1 to 16 of 48 (NTS)', '16 ports, 12 cabled.')

```

<!-- output: drawing as ../blog/images/trace-port-patch.svg -->
![The first 16 front ports of panel PP-A, each joined to its rear MPO position](../blog/images/trace-port-patch.svg)

A panel's row joins a front port to the rear position it passes to. The cord on the front is
outside the left column, so the leaf's two lanes land on ports 01 and 02. The MPO trunk on the
rear is outside the right column, where its type B polarity turns position 1 into the far
panel's position 12. Ports 13 to 16 are spare. For equipment, which has no rear, each row
joins a port to the far end of its cable, and the far end of the channel goes beyond it.

## Show a breakout's lit and dark positions

`breakouts` lists the connections whose assembly fans out, and `breakout_detail` draws one
(rule V-3). Each row is a position on the trunk end, joined to the leg it reaches. A position
is lit when its lane reaches equipment both ways, through every panel on the way, and dark
when it stops short:

```pycon
>>> from ictdesign.cabling import details, trace
>>> # Find the breakout cables, and draw the first
>>> row_b = trace.load("row-b.trace.json")
>>> details.breakouts(row_b)
[0]
>>> drawing = details.breakout_detail(row_b, 0)
>>> drawing.title, drawing.desc
('Breakout detail: SW-1 Eth1 \\ SRV-1 P1 (NTS)', '6 of 8 positions lit.')

```

<!-- output: drawing as ../blog/images/trace-breakout.svg -->
![The MPO-8 breakout from SW-1 Eth1: six positions lit to three servers, two dark](../blog/images/trace-breakout.svg)

Positions 7 and 8 reach the cassette in rack BD02, where nothing is patched yet, so they are
dark. The note under the rows gives the assembly, its cable profile, its polarity and the count.

## Show a cassette's splices apart from its mated pairs

A splice-to-patch cassette is a panel whose rear port has the NetBox type `splice`: its front
adapters take patch cords, and inside, a pigtail behind each adapter is fused to a fiber of the
incoming cable. `cassettes` lists them, and `cassette_detail` draws one (rule V-3). The mated
pair at each front adapter is drawn at the front face, and the splice is a dot apart from it.
The incoming fiber is named by its number and TIA-598 color, as text, never as a line color
(rule K-2):

```pycon
>>> from ictdesign.cabling import details, trace
>>> # Find the cassettes, and draw one
>>> row_b = trace.load("row-b.trace.json")
>>> details.cassettes(row_b)
['CAS-1', 'CAS-2']
>>> drawing = details.cassette_detail(row_b, "CAS-1")
>>> drawing.title, drawing.desc
('Cassette detail: CAS-1 (NTS)', '12 adapters, 12 spliced.')

```

<!-- output: drawing as ../blog/images/trace-cassette.svg -->
![Cassette CAS-1: each front adapter, its pigtail and its splice to a fiber of the cable to BD02](../blog/images/trace-cassette.svg)

## Count the loss on the path trace

A channel through a cassette crosses a mated pair and a splice. The
[path trace](../standards/trace-format.md#path-traces) counts both on each hop, and adds up the
loss so far from the ANSI/TIA-568.3 maxima: the cable's attenuation, 0.75 dB for each mated
pair and 0.3 dB for each splice. A hop shows its counts as `(2C 2S)`, two mated pairs and two
splices:

```pycon
>>> from ictdesign.cabling import trace
>>> # Follow one port to the far end, with the loss at each step
>>> row_b = trace.load("row-b.trace.json")
>>> for hop in row_b.path("SRV-1 front P2"):
...     print(hop, hop.loss_db)
SRV-1 P2.1 0.0
BD01-42:02 (1C 1S) 1.053
BD01-42:SPLICE1.2 1.053
BD02-42:SPLICE1.2 (2C 2S) 2.223
BD02-42:02 2.223
>>> row_b.path_drawing("SRV-1 front P2").desc
'5 hops, 2 mated pairs, 2 splices, 2.22 dB at most.'

```

The loss is a design ceiling to hold against the link budget, not a measurement. Pass
`wavelength_nm` to `path` for a wavelength other than 1310 nm on single-mode or 850 nm on
multimode.

## Put them in the drawing set

`rack_set` adds the detail sheets that the rack sheet calls for, three to a sheet, from T-501.
That is a port-patch detail for each device in the sheet's `details` (48 ports to a view), a
cassette detail for each cassette on the sheet, and a breakout detail for each breakout. The
path traces follow on the next T-5xx sheets, and the sheet notes on T-201 list the details:

```python
from pathlib import Path

from ictdesign.cabling import trace
from ictdesign.cabling.racksheet import rack_set
from ictdesign.draw.sheets import Project

# Every sheet for the row, as one set
row_b = trace.load("row-b.trace.json")
drawing_set = rack_set(row_b, project=Project("Row B compute", number="EX-0413"))
# Nothing is wrong with the set, and these are its sheets
assert drawing_set.check() == []
assert [s.number for s in drawing_set.ordered()] == [
    "T-000",
    "T-001",
    "T-201",
    "T-501",
    "T-502",
    "T-601",
]
assert [s.title for s in drawing_set.sheets[1:3]] == ["Detail sheets", "Path traces"]
Path("row-b-set.pdf").write_bytes(drawing_set.pdf())
```

[Download the PDF](../blog/files/row-b-drawing-set.pdf) to see the result. T-501 holds the two
cassette details and the breakout detail. The PDF needs `ictdesign[pdf]`.
