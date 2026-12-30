---
date: 2027-02-03T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: feet-and-inches
draft: true
description: "Type 3' 6\" and the library reads it. Issue a sheet set in feet and inches from a metric design, with no second set of calls to learn."
tags:
  - cabling
  - spaces
  - draw
---

# New feature: feet and inches in, metric inside

Standards for this industry are written in metric, and a great many buildings are built in feet and inches. A designer in the US reads a clearance off a tape as 3' 6", orders a cord in feet, and issues a plan at 1/4" = 1'-0". The library now takes lengths that way and gives them back that way, or in both units, while the design in between stays metric.

<!-- more -->

## Why there is no imperial set of calls

The obvious way to support both systems is to write everything twice: a `width_mm` and a `width_in`, a `run_m` and a `run_ft`. Every call would need its twin, and every caller could pass both and be left wondering which one won.

SketchUp has long had a better answer. It [holds every length in one unit](https://developer.sketchup.com/article-lengths-and-units), inches, and [reads whatever unit you type](https://help.sketchup.com/en/using-measurements-box). We do the same with millimeters. One function reads a length:

```pycon
>>> from ictdesign.units import length_mm
>>> # Four ways to write the same length
>>> [length_mm(t) for t in ("3' 6\"", "3 ft 6 in", "42 in", "1066.8 mm")]
[1066.8, 1066.8, 1066.8, 1066.8]
```

It goes wherever a millimeter argument does, so every call in the library already takes feet and inches. `length_m` does the same for meters. We part from SketchUp on one point: a bare `36` is an error here, because a script has no document setting to say whether that is inches or millimeters.

## In the text forms

Rooms, cables, cross-connects, optical networks and pole hardware can all be written as lines of text, and those lines read lengths the same way. A cord keeps the unit it was ordered in:

```pycon
>>> from ictdesign.cabling.build import parse
>>> # A cord in feet and inches
>>> cord = parse("2 x LC/UPC -> 2 x LC/UPC, OS2, 3' 6\"")
>>> # It keeps your units, and knows the meters
>>> cord.length, cord.length_unit, cord.length_m
(3.5, 'ft', 1.0668)
```

That helps a coding agent as much as a person: both can pass on what the drawing or the client said, with no arithmetic on the way.

## On the sheets

A design is drawn once and may be issued in either system. `units="ft-in"` on a sheet set shows its dimensions, schedules and graphic scales in feet and inches. The room below was typed in feet; the cabinet and the tray schedule are in millimeters:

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
# A cabinet and a table in mm
cabinet = Rack(rack_type("generic-cabinet-42u-600x1070"), name="R2")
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
# Put the room on a sheet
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
# A set in feet and inches
ss = SheetSet(
    Project("Example office"), [sheet], "ANSI B", cover=False, index_number="", units="ft-in"
)
page = ss.pages()[0]
# Now show both units
ss.units = "ft-in+mm"
both = ss.pages()[0]
# Did anything mix them up?
print([p.message for p in ss.check() if p.kind == "units"])
```

<!-- output: page as feet-and-inches-sheet.svg -->
<!-- output: both as feet-and-inches-both.svg -->
![Sheet T-401 with a telecom room plan and a cabinet plan dimensioned in feet and inches, a tray schedule with widths in feet and inches and runs in feet, and graphic scales in feet](../images/feet-and-inches-sheet.svg)

![The same sheet with each dimension in feet and inches and in millimeters, scale bars in feet and in meters, and each length column of the schedule in both units](../images/feet-and-inches-both.svg)

The cabinet is 600 mm wide and prints as 1'-11 5/8", the nearest sixteenth. The set changes only a number it can prove is the length drawn, and `check` names any dimension it had to leave in millimeters.

Some jobs need both on the page. `units="ft-in+mm"` puts feet and inches first, as on the second sheet above, and `"mm+ft-in"` puts metric first. A dimension too short for both in a row takes the second unit on the other side of its line.

Making this work also turned up a mistake of ours: a graphic scale in feet was drawn 25.4 times too short, and so was a drawing made in inches when it was placed on a sheet. Both now print at the scale they state.

## Learn more

- [Work in feet and inches](../../howto/feet-and-inches.md), the how-to, has every form a length can take and what a sheet set changes
- [Put drawings on sheets as a construction set](../../howto/drawing-sets.md) and [submittal-grade sheets](2027-01-04-submittal-grade-sheets.md)
- [Units and naming](../../topics/units.md), on why the library is metric first
- The reference: [`units`](../../reference/units.md) and [`draw.lengths`](../../reference/draw/lengths.md)
