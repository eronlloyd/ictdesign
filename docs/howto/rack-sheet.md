---
index: 270
group: "Cabling and fiber"
summary: "racks front and rear from a TRACE record, every connection routed through gutters and a bus on tracks of its own, net flags, the patching schedule, and the rules it checks."
---

# Draw a TRACE rack sheet

A rack sheet answers one question about a set of racks: what is cabled in them, and where does
it leave? [`cabling.racksheet`](../reference/cabling/racksheet.md) draws it from a
[TRACE record](../standards/trace-format.md), to the rules of
[TRACE 0.1](../standards/trace.md) (sections 7 to 11): plain equipment with port banks, a
gutter beside each rack and a bus over the row, every connection on a track of its own, colored
by plane, dashed by media and weighted by strand class, and a net flag wherever a connection
leaves the sheet.

This guide uses the sample record from the
[TRACE introduction](../blog/posts/2026-12-10-trace.md):
[row-a.trace.json](../blog/files/row-a.trace.json), two racks of a storage row with a leaf
switch, a storage server, a patch panel in each rack and an MPO trunk between them.

## Draw the sheet

```pycon
>>> from ictdesign.cabling import trace
>>> from ictdesign.cabling.racksheet import rack_sheet, turns
>>> # Two racks of a saved row, with the cables between them
>>> doc = trace.load("row-a.trace.json")
>>> sheet = rack_sheet(doc, ["AD02", "AD03"], scale="1:10")
>>> sheet.drawing.desc
'3 routed connections and 0 net flags on 2 racks, front and rear, at 1:10.'
>>> # An empty list: every cable found a way
>>> sheet.problems
[]
>>> # How often each cable turns
>>> {i: turns(route) for i, route in sheet.routes.items()}
{0: 4, 1: 2, 2: 2}
```

Racks are named by their identifiers, with or without their space (`AD02` for `1DC.AD02`); with
none, the sheet shows every rack in the record. Each face's racks stand side by side, the front
on the left and the rear on the right. The two cords stay within their racks (stub, gutter,
stub: 2 turns) and the trunk runs between the racks over the bus (4 turns), as rule G-1
allows.

![The rack sheet of racks AD02 and AD03, front and rear](../blog/images/trace-rack-sheet.svg)

The sheet is drawn in millimeters at full size, with its text, tracks and line weights sized to
print at the scale you name: text 2.5 mm high and tracks 1.5 mm apart on paper (`text_mm` and
`pitch_mm`). Its notes say what departs from the TRACE defaults.

## Read what it checks

`sheet.problems` lists what the drawing breaks, each by its TRACE rule: a line over equipment
it doesn't end on (C-1), a route over its turn budget (G-1), and a stub with no free lane in
its device (G-2). Stubs leave a device on lanes of their own, so a 1U device has room for
three at 1:10; a connection that finds none isn't drawn and is reported, and a larger scale
gives it room. `sheet.details` names the devices whose ports are closer together than the
track pitch, which need a port-patch detail sheet (V-2):

```pycon
>>> # What needs a drawing of its own
>>> sheet.details
['PP-A', 'PP-B']
```

## Flags where a connection leaves the sheet

Draw one rack, and the trunk to the other rack ends in a net flag at each end on the sheet,
naming the far port and the connection (rules F-1 and F-2), both from the record's TIA-606
identifiers:

```pycon
>>> # One rack alone: the cables that leave it get a flag
>>> one = rack_sheet(doc, "AD02")
>>> one.flags[0].to, one.flags[0].label
('1DC.AD03-42:MPO1', 'AD02-42:MPO1 / AD03-42:MPO1')
```

A connection from one face to the other gets a flag at each end too.

## Options

- `faces=("front",)` draws one face.
- `bus="bottom"` puts the bus under the racks, for underfloor pathway.
- A record whose `gutters` is `"plane"` takes each connection's gutter from its plane
  instead of its far end (rule C-5), and the sheet notes it.
- `crossings="break"` breaks the lower line where two cross, instead of casing the upper in
  white; use it for DXF, which has no casing (rule G-4).

## Write the whole drawing set as a PDF

`rack_set` puts the rack sheet into a complete drawing set, a
[`draw.sheets`](../reference/draw/sheets.md) `SheetSet`. The set has a cover sheet and a sheet
index. The rack sheet goes on T-201, at the largest standard scale that fits the paper. The
[detail sheets](detail-sheets.md) it calls for go on T-501 and after, then the path trace of
every channel that starts on equipment, not to scale, and the patching schedule (rule S-4)
goes on T-601 and after. The set's `pdf()` writes it all
as one PDF, and the sheet's `schedule_csv()` gives the schedule as CSV:

```python
from pathlib import Path

from ictdesign.cabling import trace
from ictdesign.cabling.racksheet import rack_set, rack_sheet
from ictdesign.draw.sheets import Project

# The whole set of sheets for the row
doc = trace.load("row-a.trace.json")
drawing_set = rack_set(doc, project=Project("Row A storage", number="EX-0412"))
# Nothing is wrong with it, and these are its sheets
assert drawing_set.check() == []
assert [s.number for s in drawing_set.ordered()] == ["T-000", "T-001", "T-201", "T-501", "T-601"]
# Save the set, and the cable schedule
Path("row-a-set.pdf").write_bytes(drawing_set.pdf())
Path("row-a-schedule.csv").write_text(rack_sheet(doc).schedule_csv())
```

[Download the PDF](../blog/files/row-a-rack-sheet.pdf) to see the result: five ARCH D sheets.
The rack sheet is at 1:5, with its graphic scale and notes, and the sheet notes list anything
the drawing breaks and the detail sheets. At 1:5 the panels' ports have room for a track
each, so this set needs none. The PDF needs
`ictdesign[pdf]`.

`rack_set` takes `rack_sheet`'s options (`faces`, `bus`, `crossings`, …), plus `paper`, a
fixed `scale`, and `paths=False` to leave out the path traces. The set is an ordinary
`SheetSet`, so you can add sheets of your own to `drawing_set.sheets` before you write it. For
DXF, draw the sheet with `crossings="break"` and write it with
[`draw.dxf`](../reference/draw/dxf.md).
