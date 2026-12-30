---
index: 345
group: "Drawings and sheets"
summary: "type a length in any unit, and show a sheet set's dimensions and schedules in feet and inches while the design stays metric."
---

# Work in feet and inches

The library holds every length in metric and says so in its names: `width_mm`, `run_m`. You
don't have to think in metric to use it. Type a length the way your tape reads, and issue the
sheets in the unit the job is built in. There is no second, imperial set of calls to learn:
[`units`](../reference/units.md) reads lengths on the way in and writes them on the way out.

## Read a length

`length_mm` reads a length as people write it, in any unit, and gives the millimeters that a
`_mm` argument takes. `length_m` does the same for an `_m` argument:

```pycon
>>> from ictdesign.units import length_m, length_mm
>>> # Five ways to write the same length
>>> [length_mm(t) for t in ("3' 6\"", "3 ft 6 in", "42 in", "3.5 feet", "106.68 cm")]
[1066.8, 1066.8, 1066.8, 1066.8, 1066.8]
>>> length_m("150 ft")
45.72
```

It reads `mm`, `cm`, `m`, `km`, `in`, `ft`, `yd` and `mi`, the units' names, the marks `'` and
`"` (straight or curly), and fractions such as `1 1/2 in`. The conversion is exact: nothing is
rounded.

A number with no unit is an error, because nothing says which unit it is in:

```pycon
>>> # A number with no unit is refused
>>> length_mm("36")
Traceback (most recent call last):
...
ictdesign.units.UnitError: “36” is not a length. Write a number and a unit: 3' 6", 36 in or 1 m.
```

## Pass it to any call

Read the length where you pass it. Here the clearance in front of a rack is checked against the
36 in that the job asks for:

```pycon
>>> from ictdesign.precision import at_least
>>> # 900 mm is less than 36 in
>>> front_mm = 900
>>> at_least(front_mm, length_mm("36 in"))
False
```

900 mm is short of 36 in by 14.4 mm, which a rounded conversion would have hidden.

## Type it in a line of text

The text forms read lengths the same way: rooms, cables, channels, cross-connects, passive
optical networks and pole hardware. A cable keeps the unit it was ordered in:

```pycon
>>> from ictdesign.cabling.build import parse
>>> # Cord lengths can be in feet and inches too
>>> cord = parse("2 x LC/UPC -> 2 x LC/UPC, OS2, 3 ft 6 in")
>>> cord.length, cord.length_unit, cord.length_m
(3.5, 'ft', 1.0668)
```

In these lines a `"` right after a digit is an inch mark, and any other `"` opens a quoted name:

```pycon
>>> # The marks for feet and inches work inside quotes
>>> cord = parse('2 x LC/UPC -> 2 x LC/UPC, OS2, 3\' 6", label "Row 1, left"')
>>> cord.length, cord.label
(3.5, 'Row 1, left')
```

## Write a length

`length_text` writes one for people to read, to the nearest 1/16 in unless you ask for another
fraction. With `exact`, a length that isn't on that fraction stays in millimeters, so it reads
back unchanged:

```pycon
>>> from ictdesign.units import length_text
>>> # Write a length out, to the nearest 1/16 or 1/8 in
>>> length_text(1066.8), length_text(900), length_text(900, denominator=8)
('3\'-6"', '2\'-11 7/16"', '2\'-11 3/8"')
>>> length_text(1066.8, words=True), length_text(900, exact=True), length_text(1066.8, "mm")
('42 in', '900 mm', '1066.8 mm')
```

## Issue a sheet set in feet and inches

Give a [`SheetSet`](../reference/draw/sheets.md) `units="ft-in"`. The drawings and schedules on
it can come from anywhere in the library: this room plan was typed in feet, the rack's plan is
dimensioned in millimeters, and so is the schedule.

```python
from ictdesign.draw.sheets import Column, Project, Sheet, SheetSet, Table, View
from ictdesign.spaces import placing
from ictdesign.spaces.rack_views import rack_plan
from ictdesign.spaces.racks import Rack, rack_type

# A room written in feet and inches
room = placing.from_text("""
room TR-1, 12 ft x 10 ft
door D1, south wall, 36 in, 12 in from west
rack R1, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in
  rear 36 in from north wall
  left 60 in from west wall
""")
cabinet = Rack(rack_type("generic-cabinet-42u-600x1070"), name="R2")
# A table in millimeters
trays = Table(
    "Tray schedule",
    [
        Column("Tray", 24),
        Column("Width", 24, "end", unit="mm"),
        Column("Bottom", 24, "end", unit="mm"),
        Column("Run", 20, "end", unit="m"),
    ],
    [("CT-1", "304.8", "2743.2", "18.3"), ("CT-2", "457.2", "2438.4", "42.0")],
)
# Both on one sheet
sheet = Sheet(
    "T-401",
    "Telecom room",
    [
        View(placing.drawing(room), (25, 15, 200, 190), '1/2" = 1\'-0"', "Room TR-1", "1"),
        View(
            rack_plan(cabinet),
            (235, 15, 105, 190),
            '1/2" = 1\'-0"',
            "Cabinet R2",
            "2",
            min_text_mm=2.0,
        ),
    ],
    tables=[(trays, 40, 215)],
)
# Ask for feet and inches: each length is shown in them
ss = SheetSet(
    Project("Example office"), [sheet], "ANSI B", cover=False, index_number="", units="ft-in"
)
page = ss.pages()[0]
print([p.message for p in ss.check() if p.kind == "units"])
```

<!-- output: page as sheet-feet-inches.svg -->
![Sheet T-401 with a telecom room plan and a cabinet plan dimensioned in feet and inches, a tray schedule with widths in feet and inches and runs in feet, and graphic scales in feet](images/sheet-feet-inches.svg)

What changes is only what the sheet shows:

| On the sheet | With `units="ft-in"` |
| --- | --- |
| A dimension | Feet and inches, to the nearest 1/16 in |
| A graphic scale | Feet |
| A column in mm | Feet and inches, or hundredths of an inch below one inch |
| A column in m or m² | Feet or square feet, with the decimals each cell had |

`units="mm"` goes the other way for dimensions and graphic scales. Leave `units` out and each
drawing and table keeps the units it was made in.

## Show both units

A job may need both: metric equipment in a building laid out in feet, say. `units="ft-in+mm"`
shows feet and inches first with millimeters after, and `units="mm+ft-in"` puts metric first:

```python
from ictdesign.draw import Circle, Dim, Drawing, Rect
from ictdesign.draw.sheets import Column, Project, Sheet, SheetSet, Table, View

# A bracket drawn in millimeters
bracket = Drawing(font=30).add(
    Rect(0, 0, 1200, 200, stroke="#000", width=8),
    *[Circle(x, 100, 12, stroke="#000", width=5) for x in (150, 1050)],
    Dim(0, 0, 150, 0, "150", 120),
    Dim(150, 0, 1050, 0, "900", 120),
    Dim(1050, 0, 1200, 0, "150", 120),
    Dim(0, 200, 1200, 200, "1200", -120),
)
# Its bolts, in a table
bolts = Table(
    "Bracket schedule",
    [Column("Mark", 20), Column("Length", 26, "end", unit="mm")],
    [("B-1", "1200"), ("B-2", "900")],
)
view = View(bracket, (25, 25, 165, 85), '1" = 1\'-0"', "Wall bracket B-1", "1")
detail = Sheet("T-502", "Details", [view], tables=[(bolts, 40, 130)])
# Show both units on the sheet
both = SheetSet(
    Project("Example office"),
    [detail],
    "ANSI A",
    cover=False,
    index_number="",
    units="ft-in+mm",
)
page = both.pages()[0]
```

<!-- output: page as sheet-both-units.svg -->
![Sheet T-502 with a wall bracket dimensioned in feet and inches with millimeters in parentheses, the 150 mm end dimensions split above and below their lines, scale bars in feet and in meters, and a schedule with a length column in each unit](images/sheet-both-units.svg)

- A dimension too short for both in a row puts the second unit on the other side of its line, as
  the 150 mm ones do.
- Each view has a graphic scale in feet and one in meters.
- A length column in mm, m or m² gains a second column beside it, so the table gets wider. `check`
  names a table that then runs into its neighbor or out of the drawing area.

Millimeters keep the digits they were drawn with. A dimension drawn in feet or inches is given to
the nearest millimeter, or a tenth below 100 mm.

### Decide it for one label

Any drawing's dimension that gives one length in two units splits the same way, on a sheet or not,
even when you typed the text yourself. `stack` on a
[`Dim`](../reference/draw/shapes.md) settles it for that one: `True` always splits it, `False`
always keeps it in a row.

```python
from ictdesign.draw import Dim, Drawing, Rect

# Write a label in both units yourself
shelf = Drawing(font=40).add(
    Rect(0, 0, 1500, 120, stroke="#000", width=8),
    Dim(0, 0, 300, 0, '11 13/16" (300 mm)', 120),
    Dim(300, 0, 1500, 0, "3'-11 1/4\" (1200 mm)", 120),
    Dim(0, 120, 1500, 120, "4'-11 1/16\" (1500 mm)", -120, stack=True),
)
```

<!-- output: shelf as shelf-stacked-labels.svg -->
![A shelf with three dimensions typed in both units: the 300 mm one is split above and below its line because it is short, the 1200 mm one is in a row, and the 1500 mm one is split because it asks to be](images/shelf-stacked-labels.svg)

A text in parentheses that isn't the same length, such as `900 mm (typical)`, is split only with
`stack=True`. In a DXF file a drawing's dimensions stay CAD dimensions, with their text in one row.

## Know what was left alone

A dimension holds text, so the set changes only a number that is the length the dimension is
drawn at. A note such as `18 m of cable` on a diagram that isn't to scale stays as written. When
a dimension that names no unit can't be converted, `check` names it, so nobody reads millimeters
as something else:

```pycon
>>> from ictdesign.draw import Dim, Drawing, Rect
>>> from ictdesign.draw.sheets import Project, Sheet, SheetSet, View
>>> # A label with no unit in it
>>> rail = Drawing(font=60).add(
...     Rect(0, 0, 1200, 300, stroke="#000", width=8),
...     Dim(0, 0, 1200, 0, "2 × 610", 150),
... )
>>> view = View(rail, (30, 30, 200, 100), '1" = 1\'-0"', "Rail", "1")
>>> ss = SheetSet(
...     Project("Example office"),
...     [Sheet("T-501", "Details", [view])],
...     "ANSI B",
...     cover=False,
...     index_number="",
...     units="ft-in",
... )
>>> # The check can't tell what it means
>>> [p.message for p in ss.check() if p.kind == "units"]
["Rail: no unit says what these dimensions are in, and they can't be shown in ft-in: 2 × 610."]
```

<!-- output: rail as rail-left-in-mm.svg -->
![A rail drawn 1200 wide with a dimension that reads 2 × 610](images/rail-left-in-mm.svg)

The words on a drawing follow the set too, where they give a unit: a room's `30.5 m²` becomes
`328.3 ft²` and an aisle's `1.829 m` becomes `6'-0"`. A number with no unit, such as the `600 wide` on a
tray's tag, stays as it is. So does a sheet note.

## What stays in its own unit

Routed cable lengths are held in whole millimeters, so a 6 in drop is routed as 152 mm. Shown to
the nearest 1/16 in it still reads 6 in. Trade sizes and bar sizes are names, not measurements: a
trade size 1 conduit is never "converted" ([units and naming](../topics/units.md)).

## Learn more

- [Put drawings on sheets as a construction set](drawing-sets.md)
- The reference: [`units`](../reference/units.md), [`draw.lengths`](../reference/draw/lengths.md)
  and [`draw.sheets`](../reference/draw/sheets.md)
