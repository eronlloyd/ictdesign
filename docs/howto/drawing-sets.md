---
index: 350
group: "Drawings and sheets"
summary: "paper sizes, standard scales, views, a title block with revisions, UDS sheet numbers, a cover sheet and index, and checks for what would print wrong."
---

# Put drawings on sheets as a construction set

A plan, an elevation and a single line drawn by the library are drawings at full size. A
contractor builds from sheets: each drawing at a standard scale on a sheet of a standard size,
with a border, a title block, the revision it was issued at, a sheet number and an index that
lists every sheet. This recipe makes such a set with
[`draw.sheets`](../reference/draw/sheets.md). The worked example is a Division 27 set for one
NVIDIA DGX H100 scalable unit,
[`examples/sheets/h100_su.py`](https://github.com/eronlloyd/ictdesign/blob/main/examples/sheets/h100_su.py),
which the [blog post](../blog/posts/2026-12-10-h100-su-drawing-set.md) walks through.

## Paper, scales and sheet numbers

`PAPER` has the ISO A sizes, ANSI A to E and the ARCH sizes, landscape, each with its border.
A view is drawn at a standard scale only: `scale` reads one, and refuses anything else.
`fit_scale` finds the largest one at which a drawing fits a box on the sheet:

```pycon
>>> from ictdesign.draw.sheets import PAPER, fit_scale, scale
>>> # Paper sizes are in millimeters
>>> PAPER["ARCH D"].width_mm, PAPER["ARCH D"].height_mm
(914.4, 609.6)
>>> # How long 19.2 m is on paper at 1:50
>>> scale("1:50").paper(19200)
384.0
>>> scale('1/8" = 1\'-0"').ratio
96.0
>>> # The largest standard scale that fits a box on the sheet
>>> fit_scale(19200, 13200, 600, 500).label
'1:50'
>>> # A scale nobody uses is refused
>>> scale("1:33")
Traceback (most recent call last):
...
ictdesign.draw.sheets.SheetError: '1:33' isn't a standard scale; use one of 1:1, 1:2, 1:5, 1:10, 1:20, 1:25, 1:50, 1:75, 1:100, 1:200, 1:250, 1:500, 1:1000, FULL SIZE, 6" = 1'-0", 3" = 1'-0", 1-1/2" = 1'-0", 1" = 1'-0", 3/4" = 1'-0", 1/2" = 1'-0", 3/8" = 1'-0", 1/4" = 1'-0", 3/16" = 1'-0", 1/8" = 1'-0", 3/32" = 1'-0", 1/16" = 1'-0", 1" = 20'-0", 1" = 30'-0", 1" = 40'-0", 1" = 50'-0", 1" = 100'-0" or NTS.
```

Sheets are numbered as the National CAD Standard's Uniform Drawing System numbers them: a
discipline designator, a sheet type digit and a sequence. `parse_number` takes one apart, and
the set is ordered by discipline, then by number:

```pycon
>>> from ictdesign.draw.sheets import parse_number, sheet_number
>>> # Discipline T, sheet type 4, first sheet
>>> sheet_number("T", 4, 1)
'T-401'
>>> parse_number("T-601").type_name
'Schedules and diagrams'
```

## A sheet set

A `Project` says what every title block says. A `Sheet` holds `View`s, each a drawing placed in
a box on the sheet at a scale, with its notes and legend. The `SheetSet` puts the sheets on one
paper size with the set's revisions, adds a cover sheet with the sheet index, and draws every
page:

```python
from ictdesign.draw import Drawing, Rect, Text
from ictdesign.draw.logos import ictdesign_logo
from ictdesign.draw.sheets import Project, Sheet, SheetSet, View
from ictdesign.draw.store import Revision

# Draw the hall at full size, in millimeters
plan = Drawing().add(
    Rect(0, 0, 19200, 13200, stroke="#000", width=50.0),
    Text(9600, 6600, "Data hall 1", 400),
)
# What the title block says
project = Project(
    "Example data center",
    "P-001",
    firm="Example Design Group",
    date="2026-12-10",
    drawn="CDG",
    checked="EL",
    logo=ictdesign_logo(),  # yours goes here: read_logo("our-logo.svg")
)
ss = SheetSet(
    project,
    [],
    "ARCH D",
    [
        Revision("A", "2026-12-01", note="Issued for review"),
        Revision("0", "2026-12-10", note="Issued for construction"),
    ],
)
box = ss.split(notes=True)[0]  # the drawing area, less the sheet notes column
# Put the plan on a sheet, at 1:50
ss.sheets.append(
    Sheet(
        "T-101",
        "Floor plan",
        [View(plan, box, "1:50", "Floor plan", "1")],
        notes=["Dimensions are in millimeters."],
    )
)
# Each page is a drawing of the whole sheet
pages = ss.pages()  # cover, sheet index and T-101, each a Drawing of the whole sheet
print([p.title for p in pages])
```

<!-- output: pages[2] as sheet-t101.svg -->
![Sheet T-101 drawn from the code: the placeholder floor plan of data hall 1 in its view box, with the title block down the right edge](images/sheet-t101.svg)

Each page is a drawing in millimeters the size of the paper, so `svg_file`, `png_file` and
`pdf_file` write it as any other drawing, and `ss.save("set.pdf")` writes the whole set as one PDF, a
page a sheet at its paper size, with the layers of every page switchable in the viewer.

A view folds its drawing onto the sheet: every shape is moved and scaled into sheet
millimeters and keeps the look its own drawing gave it (line widths, dimension text, named
styles), with lines no thinner than the set's `min_line_mm`. `crop` shows part of a drawing,
for an enlarged plan, clipped at the crop's edges: SVG, PDF and PNG clip the page's shapes
as they are, so a shape cut by the edge keeps its title and `Meta`, and a label is cut where it
crosses; DXF has no clip, so it cuts lines and outlines there and keeps other shapes whole when
their anchor is inside. `min_text_mm` makes the view's text annotative, set at that size when it
would print smaller.

A floor plan has a title, a scale bar, a north arrow and a legend for when it is a page of its
own. In a view with a `title` it leaves them to the sheet, so the page has one of each: the
view's title, its graphic scale and a north arrow at the title's right end, and the sheet's
`legend`. Without one, the plan's own legend goes to the notes column when nothing else is there.
`View(..., as_drawn=("legend",))` keeps a part on the plan, and `Drawing.add_page_part` marks such
parts on a [drawing](../reference/draw/drawing.md) of your own.

A set made for a job in feet and inches takes `units="ft-in"`: its dimensions, graphic scales,
length columns and the areas and lengths written on its drawings are shown in feet and inches, whatever its drawings were made in, and
`"ft-in+mm"` or `"mm+ft-in"` shows both units
([Work in feet and inches](feet-and-inches.md)).

## Your logo in the title block

The title block shows a logo above the firm's name. The examples on this site show the ictdesign.dev
logo there, and so does any set whose project names no firm yet. To put your own in its place,
read it from an SVG file with [`draw.logos`](../reference/draw/logos.md) and give it to the
project:

```python
from pathlib import Path

from ictdesign.draw.logos import read_logo
from ictdesign.draw.sheets import Project, Sheet, SheetSet

# A small logo, as an SVG file
Path("our-logo.svg").write_text(
    """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 40">
  <title>Example Design Group</title>
  <path fill="#8a1c1c" d="M0 40 20 0 40 40ZM13 32H27L20 18Z"/>
  <rect x="50" y="6" width="70" height="6" fill="#333333"/>
  <rect x="50" y="17" width="54" height="6" fill="#333333"/>
  <rect x="50" y="28" width="62" height="6" fill="#333333"/>
</svg>"""
)
# Name the logo once, and every title block carries it
project = Project(
    "Example data center",
    "P-001",
    firm="Example Design Group",
    logo=read_logo("our-logo.svg"),
)
ss = SheetSet(project, [Sheet("T-101", "Floor plan")], "ANSI B", cover=False, index_number="")
page = ss.pages()[0]
```

<!-- output: page as sheet-logo.svg -->
![An empty sheet T-101 whose title block opens with the example firm's own logo, a dark red triangle beside three gray bars, above the firm's name](images/sheet-logo.svg)

The logo is drawn as shapes, so it stays sharp in SVG and PDF and is filled in its own colors in
DXF. Export it with its text turned to outlines: `read_logo` raises an error for text, pictures and
gradients instead of leaving them out. Pass `logo=False` for a title block with no logo.

A photo or a maker's detail goes on a sheet as a view of its own
([Put photos and other people's details on a sheet](static-graphics.md)).

## A title block of your own

A firm that issues drawings under its own standard can lay out the whole title block. Describe it in
a TOML file: its areas from left to right along the bottom, or from the top down the right edge, and
what each one shows. [`draw.title_block`](../reference/draw/title_block.md) reads it, and the set
draws every sheet with it:

```python
from pathlib import Path

from ictdesign.draw import Drawing, Rect
from ictdesign.draw.logos import ictdesign_logo
from ictdesign.draw.sheets import Project, Sheet, SheetSet, View
from ictdesign.draw.store import Revision

# The firm's title block, in a file
Path("our-title-block.toml").write_text(
    """
[title_block]
name = "Example Design Group"
side = "bottom"
size_mm = 32

[[area]]
width_mm = 62
[[area.part]]
show = "logo"
height_mm = 9
gap_mm = 4
end_mm = 2
[[area.part]]
text = "{firm}"
size_mm = 2.6
[[area.part]]
text = "{firm_address}"
color = "muted"

[[area]]
label = "Project"
[[area.part]]
text = "{name}"
size_mm = 3.5
[[area.part]]
text = "{client}"
[[area.part]]
text = "{notice}"
size_mm = 1.8
y_mm = 29.5
color = "muted"

[[area]]
label = "Issued"
width_mm = 84
[[area.part]]
show = "revisions"
rows = 4
gap_mm = 2

[[area]]
at = "end"
width_mm = 70
[[area.part]]
show = "fields"
row_mm = 7.6
fields = [
    { label = "Drawn", value = "{drawn}" },
    { label = "Checked", value = "{checked}", required = true },
    { label = "Project no.", value = "{number}" },
    { label = "Client's drawing no.", value = "{client_drawing}" },
    { label = "Building", value = "{building}" },
    { label = "Scale", value = "{scale}" },
]

[[area]]
label = "Sheet"
at = "end"
width_mm = 72
[[area.part]]
text = "{sheet_title}"
upper = true
size_mm = 2.8
lines = 2
[[area.part]]
text = "{sheet_number}"
size_mm = 8
y_mm = 22
[[area.part]]
text = "{page} / {pages}"
align = "end"
y_mm = 29
""",
    encoding="utf-8",
)
# The building is the same on every sheet, and the client numbers each drawing
project = Project(
    "Example data center",
    "P-001",
    client="Example Owner LLC",
    firm="Example Design Group",
    firm_address="100 Main Street, Example City",
    drawn="CDG",
    checked="EL",
    logo=ictdesign_logo(),  # yours goes here: read_logo("our-logo.svg")
    fields={"building": "B2"},
)
plan = Drawing(units="mm").add(Rect(0, 0, 19200, 13200, stroke="#000", width=50.0))
ss = SheetSet(
    project,
    [
        Sheet(
            "T-101",
            "Floor plan, level 1",
            [View(plan, (30, 30, 440, 300), "1:50", "Floor plan", "1")],
            fields={"client_drawing": "OWN-2210"},
        ),
        Sheet("T-102", "Floor plan, level 2"),
    ],
    "A2",
    [Revision("A", "2026-12-01", note="Issued for review")],
    cover=False,
    index_number="",
    title_block="our-title-block.toml",
)
page = ss.pages()[0]
```

<!-- output: page as sheet-own-title-block.svg -->
![Sheet T-101 with a title block along the bottom: the logo and firm, the project and its client, one revision, six fields with the building and the client's drawing number, and the sheet's title and number](images/sheet-own-title-block.svg)

A name in braces is filled in from the project and the sheet: `{name}`, `{client}`, `{sheet_number}`,
`{scale}` and the rest of `title_block.NAMES`. Any other name is a field of your own. Give it in the
project's `fields`, or in a sheet's, which win over the project's. The set's `check` says what is
missing, so nothing goes out with a gap in its title block:

```python
for p in ss.check():
    print(p.refs[0], p.message)
```

```text
T-102 The title block's field Client's drawing no. asks for {client_drawing}, which neither the project nor the sheet gives.
```

It also reports an empty field of your own, an empty text or field with `required = true`, text that
doesn't fit its area, and a block that is too big for the paper.

- **An area** has a `label` and one or more parts. Along the bottom, `width_mm` sets its width, and the
  areas without one share the rest. `at = "end"` holds it at the right, or at the bottom of a block
  down the side.
- **A part** is a `text`, or what `show` names: `logo`, `stamps`, `revisions`, `fields`, `key-plan` or
  `design-stamp`. `gap_mm` is the space above it. `y_mm` puts it at a fixed depth in the area.
- **Paper sizes:** the same file works on every paper. `share` is the most of the paper the block may
  take, 0.16 unless you say otherwise. If a block is for some sizes only, name them, such as
  `papers = ["A1", "A2"]`, and a set on another size raises an error.

The library's own title block is written in the same format. Save a copy and change it:

```python
from pathlib import Path

from ictdesign.draw.title_block import standard_text

Path("our-title-block.toml").write_text(standard_text(), encoding="utf-8")
```

## Your copyright notice

Every sheet carries a notice over its title, "© 2026 ictdesign.dev · CC BY 4.0" with the year of
the library's release. A firm that issues a set gives its own with `notice`, and `notice=""` leaves
it out. The page's SVG file and the set's PDF say the same: the firm is their author, or
ictdesign.dev when the project names none, and the notice is in the PDF's keywords.

```pycon
>>> from ictdesign.draw.sheets import Project
>>> ours = Project("Hall 1", firm="Example Co.", notice="© 2026 Example Co. All rights reserved.")
>>> ours.notice_text()
'© 2026 Example Co. All rights reserved.'
>>> # What each file says of the set
>>> ours.about("Hall 1")["creator"], Project("Hall 1").about("Hall 1")["creator"]
('Example Co.', 'ictdesign.dev')
```

A set's PDF doesn't say when it was written, so the same set always gives the same file.

## Text on the sheets

Every output sets text in IBM Plex Sans and [equations](equations.md) in IBM Plex Math, open
fonts that come with the library. SVG and PDF files embed the characters they use and the PNG
draws with them, so a label fitted with [`draw.text`](../reference/draw/text.md) fits in each of
them. A character Plex lacks comes from DejaVu Sans, which has many more. A DXF names the fonts:
install [IBM Plex](https://github.com/IBM/plex) to see it as drawn, in a CAD program or in an SVG
editor such as Inkscape. A newline starts a new line,
`line_spacing` times the size below, and `valign` places the lines from the point given: by the
top of the capitals (`top`), the middle (`middle`, the default), the last baseline (`bottom`)
or the first (`baseline`):

```pycon
>>> from ictdesign.draw import Text
>>> from ictdesign.draw.text import has_glyph, text_height, text_width
>>> # How large a text is on paper
>>> note = Text(150, 20, "Fill trays to 50 %\nat most", 2.5, anchor="start", valign="top")
>>> round(text_width(note.text, note.size), 2), round(text_height(note.text, note.size), 2)
(18.93, 4.75)
>>> # Can the font draw this sign?
>>> has_glyph("⌀")
True
```

## Pens and line weights

A set prints its lines in the widths of a pen table when given one. A
[`draw.pens.PenTable`](../reference/draw/pens.md) names pens by their widths on paper and the
pen each layer takes; `PenTable.standard()` is [`pens.toml`](../reference/data/pens.md): the
ISO 128-2 series from 0.13 to 2 mm, with walls and rooms wide, equipment and pathways medium,
cabling thin and every label, dimension and note fine. With `pens` set, each view's lines print
in their layer's pen, a sublayer taking its parent's (`cabling/fiber`) or its annotation's
(`cabling/labels`); lines on no layer of the table, and the frame, title block and notes, move
to the nearest pen at or above their width. `pen_table` prints the table on a sheet:

```python
from ictdesign.draw import Drawing, Line, Rect, Text, standard_layers
from ictdesign.draw.pens import PenTable
from ictdesign.draw.sheets import Project, Sheet, SheetSet, View, pen_table

# Put each item on a layer
plan = Drawing(layers=standard_layers()).add(
    Rect(0, 0, 19200, 13200, stroke="#000", width=50.0, layer="spaces"),
    Rect(2000, 2000, 600, 1200, stroke="#000", width=10.0, layer="equipment"),
    Line(2300, 3200, 9000, 3200, stroke="#000", width=5.0, layer="cabling"),
    Text(9600, 6600, "Data hall 1", 400, layer="labels"),
)
# A pen table gives each layer its line width
pens = PenTable.standard()
ss = SheetSet(Project("Example data center"), [], cover=False, index_number="", pens=pens)
plan_box, notes_box = ss.split(notes=True)[0], ss.notes_box()
# Add the plan to the set
ss.sheets.append(
    Sheet(
        "T-101",
        "Floor plan",
        [View(plan, plan_box, "1:50", "Floor plan", "1")],
        tables=[(pen_table(pens), notes_box[0], notes_box[1])],
    )
)
pens_page = ss.pages()[0]
# The pen for a layer, and the pen nearest to 0.3 mm
print(pens.for_layer("cabling/labels"), pens.snap(0.3))
print(ss.check())
```

<!-- output: pens_page as sheet-pens.svg -->
![Sheet T-101 with the data hall's walls printed wide, the rack medium and the cable thin, and the pen table in the notes column listing each pen, its width and its layers](images/sheet-pens.svg)

`check` reports lines that print at a width on no pen of the table, as a set's own extra shapes
can. The layer pens are this library's convention for now, to be checked against the US
National CAD Standard's plotting guidelines; make your own table with `PenTable` for an office
standard.

## Discipline layers

A plan that carries the A/V and security overlays puts each on a layer of its own, so a reader
switches the displays or the cameras off in the PDF viewer, Inkscape or CAD.
`standard_layers` takes a discipline's name (`av`, `security`) for its parent layer and
sublayers, stacked above cabling and under the labels; `discipline_layers` gives them alone.
They print with the equipment's pen:

```pycon
>>> from ictdesign.draw import discipline_layers, standard_layers
>>> from ictdesign.draw.pens import PenTable
>>> # The layers for the disciplines you name
>>> list(standard_layers("spaces", "cabling", "security", "labels"))
['spaces', 'cabling', 'security', 'security/doors', 'security/access', 'security/video', 'security/intrusion', 'security/perimeter', 'labels']
>>> list(discipline_layers("av"))
['av', 'av/displays', 'av/audio', 'av/video', 'av/control', 'av/infrastructure']
>>> PenTable.standard().for_layer("av/displays")
0.35

```

The A/V room plans draw displays and their viewing areas on `av/displays`, control panels and
schedulers on `av/control` and backboxes and floor boxes on `av/infrastructure`; camera
coverage plans draw their fields of view on `security/video`.

## Layers of your own

A firm or a client often has layer names of its own. A
[`LayerTable`](../reference/draw/layers.md) puts drawings on them without changing how the drawings
are made. Each row names a layer and can say which layers it `takes`, what it lies `above` or
`below`, its color, and whether it starts hidden, locked or left out of print. What a row leaves out
stays as it was. Keep the table in a file, and use it on one drawing or on a whole set:

```python
from pathlib import Path

from ictdesign.draw import Drawing, Line, Rect, Text
from ictdesign.draw.layers import layer_names, read_layers

# The firm's layers, in a file
Path("layers.toml").write_text("""
[[layer]]
name = "T-RACK"
takes = ["equipment"]
color = 5

[[layer]]
name = "T-CABL"
takes = ["cabling", "pathways"]
below = "T-RACK"

[[layer]]
name = "notes"
visible = false
""")

# A plan on the library's layers: its cable is drawn over the racks
plan = Drawing(view=(0, 0, 120, 50)).add(
    Rect(10, 15, 20, 20, fill="#dfe6ee", stroke="#333333", layer="equipment"),
    Rect(90, 15, 20, 20, fill="#dfe6ee", stroke="#333333", layer="equipment"),
    Line(20, 25, 100, 25, stroke="#b5460f", width=2, layer="cabling"),
    Text(60, 43, "Check the route on site", 4, layer="notes"),
)

# The same plan on the firm's: the cable goes under the racks, and the note starts hidden
d = read_layers("layers.toml").apply(plan)
assert layer_names(plan) == ["equipment", "cabling", "notes"]
assert layer_names(d) == ["T-CABL", "T-RACK", "notes"]
```

<!-- output: d as sheet-layers.svg -->
![Two racks with a cable that passes under them, on the layers T-RACK and T-CABL; the note is on a layer that starts hidden](images/sheet-layers.svg)

For a set, give the file to `SheetSet(layers="layers.toml")`. Every sheet, the title block too, is
then on those layers in PDF, SVG and DXF. The pen table and the set's checks still go by the
library's names, so neither needs to know yours. To group photos and other people's details, see
[static graphics](static-graphics.md#group-graphics-on-layers).

## Schedules as tables

Every schedule on a sheet is a [`draw.sheets.Table`](../reference/draw/sheets.md): an equipment
or room schedule, a door schedule, a hardware set, a cable schedule. Its columns carry a unit,
printed in the heading and kept out of the cells, and `from_records` fills it from records by
each column's `key` and number `format`. A `Heading` row groups the rows under it; when a long
table is split to fit a sheet, the group's heading is repeated, continued, and no heading is
left alone at the foot of a table. `csv` writes the same table as CSV:

```pycon
>>> from ictdesign.draw import Drawing
>>> from ictdesign.draw.sheets import Column, Heading, Table
>>> # Columns first: heading, width in mm, alignment
>>> cols = [
...     Column("Room", 18, key="room"),
...     Column("Type", 26, key="type"),
...     Column("Seats", 14, "end", key="seats"),
...     Column("Occupant load", 26, "end", unit="people", key="load"),
...     Column("Displays", 16, "end", key="displays"),
... ]
>>> # Rows can be grouped under headings
>>> rooms = Table.from_records(
...     "Room schedule",
...     cols,
...     [
...         Heading("Level 2"),
...         {"room": "2.101", "type": "Huddle", "seats": 4, "load": 6, "displays": 1},
...         {"room": "2.102", "type": "Boardroom", "seats": 16, "load": 22, "displays": 2},
...         Heading("Level 3"),
...         {"room": "3.110", "type": "Training", "seats": 30, "load": 45, "displays": 3},
...     ],
... )
>>> print(rooms.csv())
Group,Room,Type,Seats,Occupant load (people),Displays
Level 2,2.101,Huddle,4,6,1
Level 2,2.102,Boardroom,16,22,2
Level 3,3.110,Training,30,45,3
<BLANKLINE>
>>> # Draw the table
>>> table = Drawing(title="Room schedule").add(*rooms.draw(0, 0)).fit(4)
```

<!-- output: table as room-schedule-table.svg -->
![A room schedule grouped by level, with units in its headings](images/room-schedule-table.svg)

When a schedule is issued again, `compare_tables` marks what changed since the last issue: rows
are matched by their key columns, so a row that only moved is left alone, and every added or
changed row of the new issue is drawn in a revision cloud with a delta holding the revision.
Rows that are gone are named in a note under the table, and `changes` lists every change, for a
revision narrative or a transmittal:

```pycon
>>> from ictdesign.draw.sheets import compare_tables
>>> # The same schedule after a change
>>> revised = Table.from_records(
...     "Room schedule",
...     cols,
...     [
...         Heading("Level 2"),
...         {"room": "2.101", "type": "Huddle", "seats": 6, "load": 6, "displays": 1},
...         {"room": "2.102", "type": "Boardroom", "seats": 16, "load": 22, "displays": 2},
...         Heading("Level 3"),
...         {"room": "3.112", "type": "Training", "seats": 24, "load": 36, "displays": 2},
...     ],
... )
>>> # Compare the two by room
>>> diff = compare_tables(rooms, revised, "B", keys=("Room",))
>>> for c in diff.changes:
...     print(c.kind, c.key[0], *c.columns)
changed 2.101 Seats
added 3.112
removed 3.110
>>> # Each change gets a cloud
>>> clouded = Drawing(title="Room schedule, revision B").add(*diff.table.draw(8, 0)).fit(4)
```

<!-- output: clouded as room-schedule-revision.svg -->
![The room schedule's revision B: the changed and added rows clouded with a B delta, and the removed room named under the table](images/room-schedule-revision.svg)

## Issue a set again

[`draw.revise.revise`](../reference/draw/revise.md) does this for a whole set. Give it the set as
last issued, the set as it is now and the new revision. It pairs the sheets by number and compares
everything on them. Each plan stays as it is, in its own colors, with a cloud round each place that
changed and a triangle with the revision's letter:

```python
from ictdesign.draw import Dim, Drawing, Group, Rect, Text
from ictdesign.draw.revise import revise
from ictdesign.draw.sheets import Project, Sheet, SheetSet, View
from ictdesign.draw.store import Revision


def cabinet(name, x_mm):
    shapes = (
        Rect(x_mm, 2400, 600, 1200, fill="#cfe3ff", stroke="#000", width=15.0),
        Text(x_mm + 300, 3000, name, 160),
    )
    return Group(shapes, title=name)


def room_set(**cabinets):
    # The walls and a dimension, then the cabinets
    walls = Rect(0, 0, 9144, 6000, stroke="#000", width=50.0)
    room = Drawing(units="mm").add(walls, Dim(0, 6000, 9144, 6000, "9144 mm", -700, size=160))
    plan = Drawing(units="mm").add(*room.items, *(cabinet(n, x) for n, x in cabinets.items()))
    return SheetSet(
        Project("Example telecom room"),
        [
            Sheet("T-101", "Cabinets", [View(plan, (30, 30, 260, 210), "1:50", "Cabinets", "1")]),
            Sheet("T-102", "Room", [View(room, (30, 30, 260, 210), "1:50", "Room", "1")]),
        ],
        "A3",
        units="ft-in",
        cover=False,
    )


# The first issue, and the room as it is now
issued = room_set(AA01=1200, AA02=1800, AA03=3000)
issued.revisions = [Revision("A", "2026-12-01", note="Issued for review")]
now = room_set(AA01=1200, AA02=1800, AA03=5400, AA04=6000)
# Issue it at revision B
again = revise(issued, now, Revision("B", "2026-12-30", note="AA03 moved, AA04 added"))
print(again.summary())
for sheet in again.set.sheets:
    print(sheet.number, sheet.revisions)
page = again.set.pages()[1]  # after the sheet index
```

<!-- output: page as set-revised.svg -->
![Sheet T-101 at revision B: the plan in its own colors with its dimension in feet and inches, a red cloud where cabinet AA03 was and one round AA03 and AA04 where they are now, each with a triangle that says B, and revisions A and B in the title block](images/set-revised.svg)

T-102 didn't change, so it stays at revision A. You don't type a sheet's `revisions`: a sheet
lists a revision only when something on it changed. Dimensions and lengths are still in the set's
units. Changed rows of a schedule and changed notes get clouds too, and a new sheet starts at the
new revision. `again.summary()` says what changed, for a transmittal. The clouds are for this issue
only: at the next one, they make way for the new ones.

To review a change in detail, `compare(old, new).drawing()` still draws it with everything else in
gray, the old in blue and the new in red
([compare two revisions](../blog/posts/2026-12-09-visual-diff.md)). To cloud one plan on a sheet you
lay out yourself, give its view `changes=compare(old, new).clouds("B")`.

## Sections, details and the north arrow

A section cut, a detail callout or an elevation marker on a plan points to the view it refers
to, and its bubble reads that view's number over the number of its sheet. Give the target view a
`ref` and put a [`draw.marks.Reference`](../reference/draw/marks.md) to it in the plan view's
`marks`, placed in the plan's own units: the set fills in the bubble when it draws the page, and
links it to that sheet in the PDF and SVG, so moving a view to another sheet moves every bubble
that points to it. `north_deg` puts a north arrow in the view's top right corner, turned from
straight up the page:

```python
from ictdesign.draw import Drawing, Rect, Text
from ictdesign.draw.marks import Reference
from ictdesign.draw.sheets import Project, Sheet, SheetSet, View

# The plan, a section and a detail
plan = Drawing().add(
    Rect(0, 0, 19200, 13200, stroke="#000", width=50.0),
    Text(9600, 9000, "Data hall 1", 400),
)
section = Drawing().add(Rect(0, 0, 19200, 4200, stroke="#000", width=50.0))
detail = Drawing().add(Rect(0, 0, 2400, 2400, stroke="#000", width=20.0))
# Marks on the plan that point to the other drawings
marks = (
    Reference("section", "A", at=(2000, 6000), to=(17000, 6000), side="left"),
    Reference("detail", "rack-row", at=(15000, 2500), radius=1500),
    Reference("elevation", "east-wall", at=(17500, 11000), look_deg=0),
)
# Sheets in any order; the marks find their numbers
ss = SheetSet(
    Project("Example data center"),
    [
        Sheet(
            "T-101",
            "Floor plan",
            [View(plan, (40, 40, 560, 420), "1:50", "Floor plan", "1", marks=marks, north_deg=0)],
        ),
        Sheet(
            "T-201",
            "Elevations",
            [View(plan, (40, 40, 300, 200), "1:100", "East wall", "2", ref="east-wall")],
        ),
        Sheet(
            "T-301",
            "Sections",
            [View(section, (40, 40, 560, 200), "1:50", "Section A", "1", ref="A")],
        ),
        Sheet(
            "T-501",
            "Details",
            [View(detail, (40, 40, 300, 300), "1:10", "Rack row", "4", ref="rack-row")],
        ),
    ],
    cover=False,
    index_number="",
)
plan_page = ss.pages()[0]
# Where each mark leads
print(ss.targets())
```

<!-- output: plan_page as sheet-references.svg -->
![Sheet T-101 with a section cut whose bubbles read 1 over T-301, a detail callout reading 4 over T-501, an elevation marker reading 2 over T-201 and a north arrow](images/sheet-references.svg)

`check` reports a mark whose target view isn't in the set, two views with the same `ref`, and a
target with no view number for the bubble to read; the bubble of a mark that points nowhere
draws question marks, so the page shows it too.

## Turn a view, or give a sheet its own paper

A long, narrow building drawn along the page may only fit a sheet upright, or run up it. `turn_deg`
turns a view that many degrees counterclockwise at the same scale. Its marks and north arrow turn
with it, and no text ends up upside down. A sheet that needs more room, or less, takes a `paper` of
its own; the others keep the set's:

```python
from ictdesign.draw import Drawing, Rect, Text
from ictdesign.draw.sheets import Project, Sheet, SheetSet, View

# A corridor 40 m long, drawn up the page
corridor = Drawing().add(
    Rect(0, 0, 3600, 40000, stroke="#000", width=50.0),
    Text(1800, 20000, "Corridor 1", 400, rotate=90, anchor="middle"),
)
hall = Drawing().add(
    Rect(0, 0, 38400, 13200, stroke="#000", width=50.0),
    Text(19200, 6600, "Data hall 1", 400, anchor="middle"),
)
ss = SheetSet(Project("Example data center"), [], "A3", cover=False)
# The corridor lies along an A3 sheet once it is turned a quarter
along = View(corridor, (30, 40, 280, 100), "1:200", "Corridor", "1", north_deg=0, turn_deg=90)
# The hall is on a larger sheet
large = View(hall, (30, 40, 560, 400), "1:75", "Data hall 1", "1", north_deg=0)
ss.sheets += [
    Sheet("T-101", "Corridor", [along]),
    Sheet("T-102", "Data hall 1", [large], paper="A1"),
]
turned = ss.pages()[1]
for row in ss.index_rows():
    print(row)
print(ss.check())
```

<!-- output: turned as sheet-turned-view.svg -->
![Sheet T-101 with a long corridor lying along the page, its name reading left to right and its north arrow pointing left](images/sheet-turned-view.svg)

The PDF has a page of each size, and the index names each sheet's paper when they differ. To lay out
a sheet with its own paper, measure with `ss.on(sheet)`: its `area`, `split` and `notes_box` are
where that sheet has room. `check` looks at each sheet on its own paper, and reports a
[title block of your own](#a-title-block-of-your-own) that isn't meant for that size.

## Match lines

A plan too big for one sheet is cut into views, each showing part of it with `crop`, and a match
line on each marks where it continues. Put a [`draw.marks.MatchLine`](../reference/draw/marks.md)
in the view's `match_lines`, along the cut in the plan's own units, naming the `ref` of the view
that carries on and the `side` it lies on (to the right or left of the line from `at` to `to`, as
on the page). The set draws a heavy phantom line with what it reads, `MATCH LINE · SEE 2/T-102`,
filled in and linked as a reference mark's bubble is:

```python
from ictdesign.draw import Drawing, Rect, Text
from ictdesign.draw.marks import MatchLine
from ictdesign.draw.sheets import Project, Sheet, SheetSet, View

# A hall too long for one sheet
plan = Drawing().add(
    Rect(0, 0, 38400, 13200, stroke="#000", width=50.0),
    Text(9600, 6600, "Data hall 1, west", 400),
    Text(28800, 6600, "Data hall 1, east", 400),
)
ss = SheetSet(Project("Example data center"), [], cover=False, index_number="")
box = ss.split(notes=True)[0]
# Cut it at the middle, and show each half
cut = ((19200, 0), (19200, 13200))
west = View(
    plan,
    box,
    "1:50",
    "Floor plan, west",
    "1",
    crop=(0, 0, 19200, 13200),
    ref="west",
    match_lines=(MatchLine("east", *cut, side="left"),),
)
east = View(
    plan,
    box,
    "1:50",
    "Floor plan, east",
    "1",
    crop=(19200, 0, 19200, 13200),
    ref="east",
    match_lines=(MatchLine("west", *cut, side="right"),),
)
# One sheet for each half
ss.sheets += [
    Sheet("T-101", "Floor plan, west", [west]),
    Sheet("T-102", "Floor plan, east", [east]),
]
west_page = ss.pages()[0]
print(ss.check())
```

<!-- output: west_page as sheet-match-line.svg -->
![Sheet T-101 with the west half of data hall 1 and a match line along its east edge reading MATCH LINE · SEE 1/T-102](images/sheet-match-line.svg)

`check` reports a match line whose view isn't in the set, as it does a reference mark's.

## Tags on plans

A door number, a hardware set or a device tag is a [`draw.tags.Tag`](../reference/draw/tags.md):
the point it names, its text and a frame (`circle`, `hexagon`, `box`, `diamond` or `none`).
`place` sets each tag on its point when there is room, otherwise steps around it until it
clears the tags before it and any obstacle boxes you pass, and draws a leader back to the point
when it had to move. Each tag goes on the `labels` sublayer of the layer it annotates:

```pycon
>>> from ictdesign.draw import Drawing, Line
>>> from ictdesign.draw.tags import Tag, place
>>> # Tags that would overlap are moved, with a leader line
>>> wall = Line(0, 20, 60, 20, stroke="#000", width=1.0)
>>> placed = place(
...     [
...         Tag((15, 20), "101"),
...         Tag((15, 20), "S1", shape="hexagon"),
...         Tag((45, 20), "102"),
...         Tag((45, 20), "S2", shape="hexagon"),
...     ],
...     size=3,
...     obstacles=((0, 19.5, 60, 20.5),),
... )
>>> [(p.tag.text, p.leader) for p in placed]
[('101', True), ('S1', True), ('102', True), ('S2', True)]
>>> doors = Drawing(title="Door tags").add(wall, *(s for p in placed for s in p.shapes())).fit(4)
```

<!-- output: doors as door-tags.svg -->
![Door and hardware set tags placed clear of a wall, with leaders](images/door-tags.svg)

## Plan symbols and their legend

A discipline draws its devices with a family of plan symbols from
[`draw.families`](../reference/draw/families.md): `family("av")` for displays, projectors,
screens, speakers, microphones, cameras, touch panels, schedulers, floor boxes, wall plates and
backboxes, and `family("security")` for cameras, readers, keypads, locks, door position
switches, request-to-exit devices, panels, power supplies and intrusion sensors. Each symbol
is a component, written once and inserted for each device (an SVG `<use>`, a DXF block insert),
on its discipline's layer, with a `Meta` that says what it is. `legend_entries` builds a legend
of only the symbols the plan places, and a set's general sheet lists them too:

```pycon
>>> from ictdesign.draw import Drawing, Rect
>>> from ictdesign.draw.families import family, legend_entries
>>> from ictdesign.draw.sheets import Legend
>>> # Place symbols by name, position and direction
>>> sec = family("security")
>>> lobby = Drawing(title="Lobby security devices").add(
...     Rect(0, 0, 9000, 6000, stroke="#000", width=40),
...     sec.place("camera-fixed", (400, 400), facing_deg=-35, tag="C1"),
...     sec.place("camera-ptz", (4500, 3000), tag="C2"),
...     sec.place("reader", (8600, 2200), tag="R1"),
...     sec.place("rex", (8300, 3800), tag="RX1"),
...     sec.place("door-position", (8800, 3000), tag="DC1"),
...     sec.place("panel", (1000, 5500), tag="ACP-1"),
...     sec.place("motion", (8500, 5600), facing_deg=135, tag="M1"),
... )
>>> # Each symbol is on its own layer
>>> sorted({u.layer for u in lobby.items[1:]})
['security/access', 'security/doors', 'security/intrusion', 'security/video']
>>> # The legend lists the symbols used
>>> [text for _, text in legend_entries(lobby)]
['Camera, fixed', 'Camera, pan-tilt-zoom', 'Card reader', 'Door position switch', 'Request-to-exit device', 'Access control panel', 'Motion sensor']
>>> from ictdesign.draw.sheets import Project, Sheet, SheetSet, View
>>> # Put it on a sheet with its legend
>>> ss = SheetSet(Project("Example office"), [], paper="ARCH B", cover=False, index_number="")
>>> view = View(lobby, ss.split(notes=True)[0], "1:50", "Lobby security plan", "1")
>>> ss.sheets.append(
...     Sheet("Y-101", "Security plan", [view], legend=Legend("Symbols", legend_entries(lobby)))
... )
>>> symbols_page = ss.pages()[0]

```

<!-- output: symbols_page as plan-symbols.svg -->
![Sheet Y-101 with a lobby plan at 1:50: a fixed camera in a corner, a PTZ dome in the middle, a card reader, request-to-exit and door position switch at the door, an access control panel and a motion sensor, and a symbols legend in the notes column listing exactly those seven](images/plan-symbols.svg)

The symbols are the library's own letter codes in outlines, not a standard's figures. An
office with its own standard makes a `Family` of `FamilySymbol`s and passes it to
`legend_entries(extra=...)`.

## Walls and door swings

A room's walls come from its outline with [`spaces.walls`](../reference/spaces/walls.md), and a
door is a `WallOpening` in one of them, with the end its hinges are at and whether it swings
into the room. `swings` gives each leaf standing open, `tag_point` is where its tag goes
(`place` keeps it off the floor each leaf sweeps, its `box`), and `plan_shapes` draws the walls
with their openings cut out and each door's leaf and arc. The same hinge and swing give the
door's hand for the door schedule (`security.fit.plan_handing`), so plan and schedule can't
disagree:

```pycon
>>> from ictdesign.draw import Drawing
>>> from ictdesign.draw.tags import Tag, place
>>> from ictdesign.security.fit import plan_handing
>>> from ictdesign.spaces.floor import rect
>>> from ictdesign.spaces.walls import WallOpening, plan_shapes, walls
>>> # A room with two doors
>>> room = walls(rect(0, 0, 6000, 4500))
>>> doors = [
...     WallOpening(4, 900, 2100, offset_mm=600, hinge="end", swing="in", tag="104A"),
...     WallOpening(1, 1800, 2100, leaves=2, hinge="end", swing="out", tag="104B"),
... ]
>>> # Which hand each door is, seen from outside
>>> [plan_handing(d, room[d.wall - 1]) for d in doors]
['RHR', 'RH']
>>> # Keep the tags out of the door swings
>>> swept = tuple(sw.box for d in doors for sw in d.swings(room[d.wall - 1]))
>>> tags = place(
...     [Tag(d.tag_point(room[d.wall - 1], inset_mm=-500), d.tag) for d in doors],
...     size=250,
...     obstacles=swept,
... )
>>> plan = (
...     Drawing(title="Room 104")
...     .add(*plan_shapes(room, doors), *(s for t in tags for s in t.shapes()))
...     .fit(200)
... )
```

<!-- output: plan as door-swings.svg -->
![A room with a single door swinging in and a pair swinging out, tagged](images/door-swings.svg)

## Fields of view behind walls

A camera's field of view, or a display's viewing area, is a fan of rays from one point that
stops at every wall. [`geometry.plan.visibility`](../reference/geometry/plan.md) casts the
fan, with a ray just either side of each wall's end so the shadows' edges are exact, and
[`draw.fans.fan_bands`](../reference/draw/fans.md) draws it in bands of distance, each with
its own translucent style, cut short behind the walls:

```pycon
>>> from ictdesign.draw import Circle, Drawing, Polygon
>>> from ictdesign.draw.fans import fan_bands
>>> from ictdesign.geometry.plan import visibility
>>> from ictdesign.spaces.floor import rect
>>> from ictdesign.spaces.walls import plan_shapes, walls
>>> # A room with a column in it
>>> room = walls(rect(0, 0, 12000, 8000))
>>> column = rect(6000, 3000, 600, 600)
>>> sides = list(zip(column, column[1:] + column[:1], strict=True))
>>> # What the camera sees from its corner
>>> camera = (300, 300)
>>> rays = visibility(
...     camera, [(w.start, w.end) for w in room] + sides, radius_mm=15000, start_deg=-80, end_deg=-10
... )
>>> # Color it by distance
>>> bands, styles = fan_bands(
...     camera,
...     rays,
...     [(3800, "Identify", "#b2182b"), (7700, "Recognize", "#ef8a62"), (15000, "Observe", "#fddbc7")],
... )
>>> view = (
...     Drawing(title="Camera C1", styles=styles)
...     .add(
...         *bands,
...         *plan_shapes(room),
...         Polygon(column, fill="#000000"),
...         Circle(*camera, 150, fill="#000000"),
...     )
...     .fit(300)
... )
```

<!-- output: view as camera-fan.svg -->
![A camera in a room's corner, its field of view in three bands of distance, with the shadow of a column cut out of them](images/camera-fan.svg)

## Key plans

A key plan in the title block shows where on the whole floor each sheet sits. Give the set a
`keyplan`, a small drawing of the floor in any units, and each sheet the `key_areas` it shows:
the `Meta` ids of the key plan's areas, or boxes in its units, as a view's `crop`. Every title
block draws the key plan with that sheet's areas shaded
([`key_outlines`](../reference/draw/sheets.md) finds them):

```python
from ictdesign.draw import Drawing, Meta, Rect, Text
from ictdesign.draw.sheets import Project, Sheet, SheetSet, View

# The plan, and a small outline of the building
plan = Drawing().add(
    Rect(0, 0, 38400, 13200, stroke="#000", width=50.0),
    Text(9600, 6600, "Data hall 1, west", 400),
    Text(28800, 6600, "Data hall 1, east", 400),
)
key = Drawing().add(
    Rect(0, 0, 19200, 13200, stroke="#000", width=200.0, meta=Meta(id="west")),
    Rect(19200, 0, 19200, 13200, stroke="#000", width=200.0, meta=Meta(id="east")),
    Rect(38400, 3000, 6000, 7000, stroke="#000", width=200.0, meta=Meta(id="tr")),
)
ss = SheetSet(Project("Example data center"), [], cover=False, index_number="", keyplan=key)
box = ss.split(notes=True)[0]
# Each sheet shades its part of the building
ss.sheets += [
    Sheet(
        "T-101",
        "Floor plan, west",
        [View(plan, box, "1:50", "Floor plan, west", "1", crop=(0, 0, 19200, 13200))],
        key_areas=("west",),
    ),
    Sheet(
        "T-102",
        "Floor plan, east",
        [View(plan, box, "1:50", "Floor plan, east", "1", crop=(19200, 0, 19200, 13200))],
        key_areas=((19200, 0, 19200, 13200),),
    ),
]
keyed = ss.pages()[0]
print(ss.check())
```

<!-- output: keyed as sheet-key-plan.svg -->
![Sheet T-101 with the west half of data hall 1, and in the title block a key plan of the hall and its telecom room with the west half shaded](images/sheet-key-plan.svg)

`check` reports a key area that isn't a rectangle or polygon of the key plan, and key areas on a
set with no key plan.

## Split a large plan

[`draw.split`](../reference/draw/split.md) does the last two steps for you. Give `split_plan` the
plan, a scale and the first sheet's number, and it adds the sheets: as few as fit, each with its
part of the plan, match lines that name the sheets beside it, and a key plan with that part shaded.
It moves each cut a little to go round labels and equipment, and so that no match line runs along a
wall, where it can:

```python
from ictdesign.draw import Drawing, Rect, Text
from ictdesign.draw.sheets import Project, SheetSet
from ictdesign.draw.split import split_plan

# A floor with six rooms, too large for one sheet at 1:50
floor = Drawing().add(Rect(0, 0, 57600, 26400, stroke="#000", width=80.0))
for n in range(6):
    x, y = 19200 * (n % 3), 13200 * (n // 3)
    floor.add(
        Rect(x, y, 19200, 13200, stroke="#000", width=50.0),
        Text(x + 9600, y + 6600, f"Data hall {n + 1}", 400, anchor="middle"),
    )
ss = SheetSet(Project("Example data center"), [], "A2", cover=False, index_number="")
for sheet in split_plan(ss, floor, "1:50", "Floor plan", "T-101"):
    print(sheet.number, sheet.title, [m.target for m in sheet.views[0].match_lines])
split_page = ss.pages()[0]
print(ss.check())
```

<!-- output: split_page as sheet-split-plan.svg -->
![Sheet T-101 with part of a floor of six data halls, match lines on its right and lower edges naming the sheets that continue it, and a key plan with area A shaded](images/sheet-split-plan.svg)

`paper` puts these sheets on a size of their own, `turn_deg` turns the plan by quarter turns, and
`crop` splits part of it. A plan that fits stays on one sheet. The sheets are ordinary ones, so you
can add notes, marks or tables to them. `check` reports a match line that leads to a view at another
scale, or turned another way, where the two halves wouldn't meet.

## Keynotes

A keynote is a note kept once for the whole set and tagged, with its key in a hexagon, wherever
it applies. The notes live in one [`draw.keynotes.KeynoteRegister`](../reference/draw/keynotes.md),
kept with the design: `add` refuses a key already used and a note the register already says
under another key, and `dumps` and `loads` keep it as TOML beside the design in version control.
A view tags keynotes with `KeynoteRef`s, and every part of its drawing whose `Meta` data names a
keynote is tagged too, so a tray that carries a keynote in the design is tagged on every plan of
it. Each sheet lists only the keynotes tagged on it:

```python
from ictdesign.draw import Circle, Drawing, Meta, Rect, Text
from ictdesign.draw.keynotes import KeynoteRef, KeynoteRegister
from ictdesign.draw.sheets import Project, Sheet, SheetSet, View

# Number the notes once
notes = (
    KeynoteRegister()
    .add("T1", "Bond the cable tray to the TGB.", "27 05 26")
    .add("T2", "Fire-stop the sleeve after the cables are pulled.", "27 05 28")
    .add("T3", "Label both ends of every cable.")
)
# Give the tray and the sleeve their numbers
tray = Rect(
    1000,
    2000,
    16000,
    600,
    stroke="#000",
    width=30.0,
    meta=Meta(id="tray-1", data=(("keynote", "T1"),)),
)
sleeve = Circle(16400, 2300, 250, stroke="#000", width=30.0)  # where the tray leaves the hall
plan = Drawing().add(
    Rect(0, 0, 19200, 13200, stroke="#000", width=50.0),
    tray,
    sleeve,
    Text(9600, 9000, "Data hall 1", 400),
)
# The view points each number at its item
view = View(
    plan,
    (40, 40, 560, 420),
    "1:50",
    "Floor plan",
    "1",
    keynotes=(KeynoteRef("T2", (16400, 2300), tag_at=(13600, 4600), text=True),),
)
ss = SheetSet(
    Project("Example data center"),
    [Sheet("T-101", "Floor plan", [view])],
    cover=False,
    index_number="",
    keynotes=notes,
)
keynoted = ss.pages()[0]
# Which notes are used, and on which sheets
print(ss.keynote_usage())
print([(p.kind, p.message) for p in ss.check()])
```

<!-- output: keynoted as sheet-keynotes.svg -->
![Sheet T-101 with keynote T1 tagged on the tray, T2 tagged with a leader to the sleeve and its text written beside the tag, and a keynote list of T1 and T2 in the notes column](images/sheet-keynotes.svg)

A `KeynoteRef` with `text=True` writes the note's text beside its tag as well, as Revit's
keynote tags can show the number and the text: use it for a note a reader shouldn't have to look
up in the list, such as the fire-stop at the sleeve. The note stays in the list either way.
Keynote tags are hexagons unless the set's `keynote_shape` names another frame from
`draw.tags.SHAPES` (`"circle"`, `"box"`, `"diamond"` or `"none"`), and the list and the general
sheet's symbol draw the same one.

`keynote_usage` says which sheets tag each keynote, and `check` reports a tag whose key isn't in
the register as an error and a keynote no sheet tags as a warning: T3 above can be tagged where
it applies or removed. `rename_keynote` changes a key in the register and in every view's tags;
`merge` brings in another set's register, keeping this one's key for a note it already has.

## General notes, symbols and abbreviations

A set opens with a sheet of what holds on every sheet: the general notes, the symbols, and the
abbreviations. Give the set a `general_number` and it draws that sheet after the sheet index,
from the set itself: the `general_notes` numbered, every symbol the views draw (reference marks,
the north arrow, keynote tags) with each sheet's legend entries once each, and only those of the
project's `abbreviations` that some page or general note uses as a whole word:

```python
from ictdesign.draw import Drawing, Rect, Text
from ictdesign.draw.marks import Reference
from ictdesign.draw.sheets import Legend, Project, Sheet, SheetSet, View, swatch

# A plan for a sheet with a section mark on it
plan = Drawing().add(
    Rect(0, 0, 19200, 13200, stroke="#000", width=50.0), Text(9600, 6600, "TR-1", 400)
)
# Ask for a sheet of general notes and symbols
ss = SheetSet(
    Project("Example data center"),
    [],
    cover=False,
    general_number="T-002",
    general_notes=[
        "Bond every rack to the TGB.",
        "Field verify dimensions before fabrication.",
    ],
    abbreviations={
        "TGB": "Telecommunications grounding busbar",
        "TR": "Telecommunications room",
        "UPS": "Uninterruptible power supply",
    },
)
box = ss.split(notes=True)[0]
# Mark the section, and show north
cut = Reference("section", "S1", (2000, 3000), (2000, 9000))
ss.sheets += [
    Sheet(
        "T-101",
        "Floor plan",
        [View(plan, box, "1:50", "Floor plan", "1", marks=(cut,), north_deg=0.0)],
        legend=Legend("Legend", [(swatch("#dddddd"), "Cable tray")]),
    ),
    Sheet("T-301", "Sections", [View(plan, box, "1:100", "Section", "1", ref="S1")]),
]
# The general sheet explains only what the set uses
general = ss.pages()[1]
print(general.title)
print(ss.abbreviations_used())
```

<!-- output: general as sheet-general.svg -->
![Sheet T-002 with the general notes in the first column, the symbols (section mark, north arrow and cable tray) in the second and the abbreviations TGB and TR in a table in the third](images/sheet-general.svg)

UPS isn't on any sheet, so it stays off the list. Keep the project's whole list in
`abbreviations` and each set prints the part it needs. Give the set a `Sheet` with the general
sheet's number to title it yourself or to add views to it.

## Specification sections

Notes, keynotes and schedules point to the project manual by section number, cited and never
quoted: "label to Section 27 05 53". [`draw.specs`](../reference/draw/specs.md) reads a number
however it was typed and writes it the CSI MasterFormat way, and finds the numbers a text cites.
Give the set the project's `specs` (number and title, from its own specification; the library
holds no titles) and the general sheet lists every section the set cites: in a general note, in
any text on a page, or as a keynote's `spec`. `check` reports a keynote whose section is no
MasterFormat number, and a section cited that the project's list doesn't hold.
`spec_column` is the schedule column that cites each row's section:

```pycon
>>> from ictdesign.draw import Drawing, Rect, Text
>>> from ictdesign.draw.keynotes import KeynoteRegister
>>> from ictdesign.draw.sheets import Project, Sheet, SheetSet, Table, View
>>> from ictdesign.draw.specs import find_specs, spec_column, spec_number
>>> # Read section numbers out of text
>>> spec_number("271300"), find_specs("Fire stop every sleeve (07 84 00).")
('27 13 00', ['07 84 00'])
>>> # A note and a label that cite sections
>>> plan = Drawing().add(
...     Rect(0, 0, 19200, 13200, stroke="#000", width=50.0),
...     Text(9600, 6600, "Label each cable to 27 05 53", 400),
... )
>>> notes = KeynoteRegister().add("T1", "Ladder rack, 300 mm wide", "27 05 28")
>>> ss = SheetSet(
...     Project("Example data center"),
...     [],
...     cover=False,
...     index_number="",
...     general_number="T-002",
...     general_notes=["Fire stop every penetration (07 84 00)."],
...     keynotes=notes,
...     specs={
...         "27 05 28": "Pathways for communications systems",
...         "27 05 53": "Identification for communications systems",
...         "27 13 00": "Communications backbone cabling",
...     },
... )
>>> ss.sheets.append(
...     Sheet("T-101", "Floor plan", [View(plan, ss.split(notes=True)[0], "1:100", "Floor plan", "1")])
... )
>>> # Every section the set cites
>>> ss.specs_used()
{'07 84 00': '', '27 05 28': 'Pathways for communications systems', '27 05 53': 'Identification for communications systems'}
>>> # One cited section is not in the project's list
>>> [p.message for p in ss.check() if p.kind == "specs"]
["Section 07 84 00 is cited but is not in the project's specification sections."]
>>> # A table can have a column for the section
>>> cables = Table.from_records("Cable schedule", [spec_column()], [{"spec": "27 13 00"}])
>>> cables.rows
[('27 13 00',)]
>>> specs_page = ss.pages()[0]

```

<!-- output: specs_page as sheet-specs.svg -->
![Sheet T-002 with the general note on fire stopping and, under it, the specification sections it and the plan cite: 07 84 00 with no title, 27 05 28 Pathways and 27 05 53 Identification](images/sheet-specs.svg)

Section 07 84 00 is in Division 07, which isn't the project's telecommunications manual here,
so the table leaves its title blank and `check` warns: add it to `specs` or cite it in words.
The titles in this example are the user's to give; check them against the project manual.

## Checking the set

`check` finds what would be wrong on paper: a sheet number that isn't a UDS number, repeated
or out of order, a view that doesn't fit its box at its scale, and text or lines too small to
print:

```pycon
>>> from ictdesign.draw import Drawing, Rect, Text
>>> from ictdesign.draw.sheets import Project, Sheet, SheetSet, View
>>> # A plan too large for its box
>>> plan = Drawing().add(
...     Rect(0, 0, 19200, 13200, stroke="#000", width=50.0), Text(9600, 6600, "Data hall 1", 400)
... )
>>> ss = SheetSet(
...     Project("Example"),
...     [Sheet("T-101", "Plan", [View(plan, (150, 60, 200, 200), "1:50", "Plan", "1")])],
... )
>>> # The check says so
>>> for p in ss.check():
...     print(p.refs[0], p.kind, p.message)
T-101 scale Plan at 1:50 is 384 × 264 mm, more than its 200 × 188 mm box.
```

<!-- output: none (the same placeholder plan, drawn on sheet T-101 above) -->

It then reads each finished page as a reviewer would, and reports:

- content that runs off the paper or into the title block, such as a schedule, a list of notes or
  a sheet index too long for its sheet (`off-page`);
- texts that overlap, found by [`draw.legibility`](../reference/draw/legibility.md)
  (`text-overlap`), and labels cut through by the edge of a cropped view (`text-clipped`). A label
  that the crop hides altogether is no problem;
- text that doesn't fit the title block, or is cut short in it (`title-block`);
- two views on top of each other (`view-overlap`), or with one number (`view-number`);
- a sheet issued at a revision that the set doesn't have (`revision`).

```pycon
>>> from ictdesign.draw.sheets import Column, Table
>>> # A schedule of 200 racks, on one sheet, issued at a revision nobody made
>>> racks = Table("Rack schedule", [Column("Rack", 30)], [(f"R{n}",) for n in range(1, 201)])
>>> long = SheetSet(
...     Project("Example"), [Sheet("T-601", "Racks", tables=[(racks, 50, 30)], revisions=("C",))]
... )
>>> for p in long.check():
...     print(p.refs[0], p.kind, p.message)
T-601 revision The sheet is issued at revision C, which is not one of the set's revisions.
T-601 off-page Content runs 342 mm past the bottom of the drawing space, from “R125”: split it over more sheets, or make it smaller.
```

`Table.split` cuts a long table into pieces that fit. Overlapping views, overlapping or cut
labels and revision notes cut short are warnings (`p.severity`); the rest are errors.

## The sheet index

The index lists the set's sheets by itself. On a project with several firms, name the sheets that
others issue too: each `OtherSheet` in the set's `others` goes under a heading for its firm. Its
`views` give a name to each view a mark of yours points to, with the view's number there, so a
section mark or a match line can lead to a sheet that isn't in your set. `index_issues` adds a
column for each revision, with a dot for each sheet sent at it:

```python
from ictdesign.draw import Drawing, Rect, Text
from ictdesign.draw.marks import Reference
from ictdesign.draw.sheets import OtherSheet, Project, Sheet, SheetSet, View
from ictdesign.draw.store import Revision

plan = Drawing().add(
    Rect(0, 0, 19200, 13200, stroke="#000", width=50.0),
    Text(9600, 9000, "Data hall 1", 400),
)
# The architect has the section of the stair that this plan cuts
stair = Reference("section", "stair", at=(2000, 4000), to=(6000, 4000))
ss = SheetSet(
    Project("Example data center"),
    [
        Sheet(
            "T-101",
            "Floor plan",
            [View(plan, (40, 40, 480, 320), "1:50", "Floor plan", "1", marks=(stair,))],
        ),
        Sheet("T-501", "Details", revisions=("A",)),
        Sheet("T-601", "Rack schedule", revisions=("B",)),
    ],
    "A2",
    [
        Revision("A", "2026-12-01", note="Issued for review"),
        Revision("B", "2026-12-15", note="Issued for permit"),
    ],
    others=[
        OtherSheet("A-101", "Floor plan", "Example Architects", revision="3"),
        OtherSheet("A-301", "Stair sections", "Example Architects", {"stair": "4"}, "2"),
        OtherSheet("E-101", "Power plan", "Example Engineers"),
    ],
    index_issues=True,
)
index = ss.pages()[1]
# What the stair's mark reads: view 4 on the architect's sheet
print(ss.targets())
print(ss.check())
```

<!-- output: index as sheet-index.svg -->
![Sheet T-001 with a sheet index of five sheets, a column of dots for each of the revisions A and B, and the sheets by Example Architects and Example Engineers under headings of their own](images/sheet-index.svg)

An index too long for its sheet goes on over more, at the next free numbers after `index_number`,
and a cover without room for it says where it is. `check` reports a sheet by others with a number
that your set has too, and a view named twice. `revise`, in
[Issue a set again](#issue-a-set-again), fills in which sheets went out at each issue.

## Transmittals

An issue of the set goes out with a transmittal: who it goes to and why, the sheets sent, and
lines for the sender and the receiver to sign.
[`draw.transmittal`](../reference/draw/transmittal.md) draws it from the set, so it lists every
sheet issued at the revision it sends (a sheet whose `revisions` names it, or that names none),
on letter paper for a set in US units and A4 for a metric one:

```python
from ictdesign.draw.sheets import Project, Sheet, SheetSet
from ictdesign.draw.store import Revision
from ictdesign.draw.transmittal import Transmittal, transmittal

# A set, and the sheets that were revised
ss = SheetSet(
    Project("Example data center", "P-001", firm="Example Design Group"),
    [
        Sheet("T-101", "Floor plan"),
        Sheet("T-301", "Sections", revisions=("A",)),
        Sheet("T-501", "Details"),
    ],
    revisions=[
        Revision("A", "2026-12-01", note="Issued for review"),
        Revision("B", "2026-12-15", note="Issued for permit"),
    ],
)
# The cover letter that goes with it
sent = transmittal(
    ss,
    Transmittal(
        "TR-002",
        "Owner's representative\nExample Owner LLC",
        "For approval",
        remarks=["Revision B clouds the changes since revision A."],
    ),
)
print([p.title for p in sent])
```

<!-- output: sent[0] as transmittal.svg -->
![Transmittal TR-002 to the owner's representative, issued for approval at revision B, listing sheets T-000, T-001, T-101 and T-501 with lines to sign at the foot](images/transmittal.svg)

T-301 was issued at revision A only, so it isn't on the list. `ss.pdf(sent + ss.pages())` puts
the transmittal in front of the set in one PDF.

## Learn more

- [`draw.sheets`](../reference/draw/sheets.md), [`draw.marks`](../reference/draw/marks.md) and
  [`draw.keynotes`](../reference/draw/keynotes.md): every class and function.
- [Put links in drawings and drawing sets](links.md): the set's PDF jumps from its index and
  its bubbles to each sheet, and opens with an outline of them.
- [Lay out a data hall](floor-plan.md) and [coordinate it in height](hall-views.md): the
  plans, elevations and sections the example set places.
- [Draw a single line diagram](schematics.md): the diagrams on its T-600 sheets.
