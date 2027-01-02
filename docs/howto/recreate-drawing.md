---
index: 322
group: "Drawings and sheets"
summary: "read a telecom room off a bare vector sheet, find its racks from one example, settle the scale, rebuild the room as a native layout with its overhead tray and rack heights, check the clearance in front of each rack and mark up the sheet."
---

# Recreate a drawing from a PDF

Another firm sends its telecom room as a PDF, and the model stays with them. What arrives is
linework: lines, letters and nothing that says which lines are a rack.
[`takeoff`](../reference/takeoff.md) reads such a sheet, finds the racks from one example,
works out the scale and rebuilds the room as a native [floor layout](floor-plan.md), so the
checks you run on your own designs run on theirs.

You need the `pdf` and `markups` extras:

```console
$ pip install "ictdesign[pdf,markups]"
```

!!! warning "Tested on one real set so far"

    The sheets here imitate a vector PDF exported from Revit. The only real sheets tried are four
    telecom room plans plotted from AutoCAD: their racks, rooms, rack heights and ladder trays
    came out right, with all four doors. Clearances that a section mark or an open door crosses
    are left unknown. No real Revit file has been measured yet. [What a real export does differently](#what-a-real-revit-export-does-differently)
    lists what to expect.

## The sheet

[`revit_sheet`](../reference/takeoff/revit.md) designs a made-up telecom room, plots it as a
bare sheet and keeps the answer. The PDF has no layers, object names or
[part map](../reference/draw/partmap.md): every line is a stroke of its own, in no useful
order, some broken and some drawn twice.

```pycon
>>> from ictdesign.markups import page_png
>>> from ictdesign.takeoff import Example, recreate, revit_sheet
>>> # Make up a practice sheet; we know what is really on it
>>> s = revit_sheet(5)
>>> # Its scale, and the mistake put in it on purpose
>>> s.scale, s.planted
('1/2" = 1\'-0"', ('blocked',))
>>> sheet = page_png(s.pdf, 0, dpi=60)
```

<!-- output: sheet as takeoff-sheet.png -->
![A synthetic sheet T-401 in the style of a Revit export: an enlarged telecom room plan with six racks, a UPS, a cooling unit, a workbench and an overhead tray, beside a rack elevation, a legend and a title block](images/takeoff-sheet.png)

It has traps for a reader. The title block says *As indicated*, the elevation is at another
scale than the plan, the legend isn't to scale, a tray crosses the racks, and the UPS has
exactly a rack's footprint.

## Show it one rack

A CAD program plots a symbol as the same few lines every time. Give one copy as an example: a
box round it, in millimeters from the sheet's top left corner, and the side its front is on.
The legend has one here; a rack in the plan does as well:

```pycon
>>> # The box drawn around one rack, on the page
>>> [round(v, 1) for v in s.example]
[565.0, 360.0, 25.0, 44.6]
>>> # Find everything that looks like that rack
>>> t = recreate(s.pdf, [Example("rack", s.example, facing="south")])
>>> for d in t.detections:
...     print(d.name, d.kind, d.facing or "-", d.confidence, d.method)
A01 rack south 1.0 signature
A02 rack south 1.0 signature
A03 rack south 1.0 signature
A04 rack south 1.0 signature
A05 rack south 1.0 signature
A06 rack south 1.0 signature
BENCH-1 unidentified - 1.0 rectangle
CRAC-1 unidentified - 1.0 rectangle
UPS-1 unidentified - 1.0 rectangle
column 1 column - 1.0 rectangle
```

[`SignatureDetector`](../reference/takeoff/detect.md) looks for the example's lines in all eight
ways a symbol can be turned and mirrored. The confidence says how well the lines fit, less a
penalty for lines the example doesn't have. It isn't a probability. A symbol that looks the same turned round, as many two-post racks do,
gets its front from a small arrow drawn beside it; without one the front is a guess, and a note
says so. The UPS has a rack's size
but not its lines, so it is an object to keep clear of and not a rack.

## The scale, and what it rests on

Every source of scale on the sheet is read and compared: the text under the view's title, each
dimension against the length it is drawn at, the graphic scale, and the size of a known
cabinet.

```pycon
>>> # The scale it settled on, and what that rests on
>>> t.calibration.ratio, t.calibration.basis
(24.0, 'text and dimension')
>>> # Each piece of evidence, and the scale it points to
>>> for e in t.calibration.evidence:
...     print(f"{e.kind:9} 1:{e.ratio:.2f}  {e.detail}")
text      1:24.00  1/2" = 1'-0"
dimension 1:23.96  2' - 11 3/8" drawn 37.51 mm long
dimension 1:24.01  11' - 9 3/4" drawn 149.99 mm long
dimension 1:24.00  11' - 1 7/8" drawn 141.67 mm long
dimension 1:23.98  2' - 5 1/2" drawn 31.24 mm long
dimension 1:23.99  3' - 6 1/8" drawn 44.60 mm long
dimension 1:23.99  4' - 5 1/8" drawn 56.24 mm long
bar       1:24.00  0 to 2 ft drawn 25.40 mm long
object    1:24.00  Cabinet, 42U, 600 × 1070 mm at 1/2" = 1'-0"
```

Measured evidence beats what the sheet says. Here is a sheet printed at half size, whose scale
text is now wrong:

```pycon
>>> # The same sheet, printed at half size
>>> half = revit_sheet(5, print_scale=0.5)
>>> h = recreate(half.pdf, [Example("rack", half.example)])
>>> # It measures the real scale instead of trusting the title
>>> round(h.calibration.ratio, 1)
48.0
>>> print(h.calibration.problems[0].message)
The sheet says 1/2" = 1'-0" (1:24) but its dimensions measure 1:48.0: printed at 50% of its size, most likely. The measured scale is used.
```

## The room as native objects

`t.layout` is a [`Layout`](../reference/spaces/floor.md) like one you design: racks with names,
positions and facings, objects to keep clear of, and walls, with the door beside it in `t.openings`. Give each rack
its clearance, and the layout's own check and drawing work as they do on a design:

```pycon
>>> from ictdesign.spaces.clearances import clearance
>>> from ictdesign.spaces.floor import floor_plan
>>> # Tell each rack how much room it needs, then check
>>> for placed in t.layout.racks:
...     placed.clearance = clearance("tia-569-equipment-room")
>>> for p in t.layout.check():
...     print(p.message)
A01: front clearance is blocked by BENCH-1.
A02: front clearance is blocked by BENCH-1.
>>> # Doors it found, and which way they swing
>>> [(o.name, o.wall, o.width_mm, o.swing) for o in t.openings]
[('Door 1', 3, 900, 'out')]
>>> # Draw the room again from the objects
>>> plan = floor_plan(t.layout, labels="name", dimensions=True, title="Telecom room, recreated")
```

<!-- output: plan as takeoff-plan.svg -->
![The same room drawn by ictdesign from the recreated layout: six named racks with their front and rear clearances, two of them outlined as problems where the workbench stands in the front clearance, the UPS, the cooling unit and a column](images/takeoff-plan.svg)

What a plan can't say is written down instead of guessed quietly:

```pycon
>>> # What it had to assume
>>> for note in t.notes:
...     print("-", note)
- North taken as up the page; facings are on the page.
- Racks taken as “Cabinet, 42U, 600 × 1070 mm”, the library's type with that footprint.
- Heights read from the rack elevation: A01 2000 mm, A02 2000 mm.
- No elevation shows A03, A04, A05, A06: taken as high as the others of the same footprint.
- Kept clear of but not identified: BENCH-1, CRAC-1, UPS-1.
- Trays taken as 100 mm deep, their underside at 2300 mm, 300 mm over the tallest rack: a plan gives neither.
- Door heights taken as 2100 mm: a plan gives none.
- Floor load rating and ceiling height are the library's defaults: a plan gives neither.
```

## Heights and the overhead tray

A plan has no heights, but the elevation beside it does. Its two racks are named, so their
outlines are measured at the elevation's own scale:

```pycon
>>> # Rack heights come from the elevations
>>> for h in t.heights.values():
...     print(h.rack, h.height_mm, "mm, seen from the", h.side, "at", h.scale)
A01 2000 mm, seen from the front at 3/4" = 1'-0"
A02 2000 mm, seen from the front at 3/4" = 1'-0"
```

The height counts only when the outline is as wide as the rack is on the plan, or as deep from
the side. Racks with no elevation take the height of the others of the same footprint. When no
elevation shows any of them, the height is the rack type's, and a note says so. When the plan
names no rack at all, an elevation of racks as wide as the plan's gives the height of them all.

A straight ladder tray is two dashed lines with rungs across them at an even pitch. It comes
back as a [`Pathway`](../reference/spaces/floor.md):

```pycon
>>> # The tray it found, with its width and height
>>> for tray in t.layout.pathways:
...     print(tray.name, tray.points, tray.width_mm, tray.elevation_mm)
Tray 1 ((300, 1285), (6683, 1285)) 300.0 2300.0
```

Its width and route are measured. How high it hangs is not on this sheet, so its underside is
taken 300 mm over the tallest rack, a gap this library assumes and no standard gives. Give your
own with `recreate(..., tray_above_rack_mm=450)`. Two dashed lines *without* rungs could be a
duct, a beam or a tray drawn plainly: a note gives their size, and nothing is recreated.

Other sheets draw what is overhead in solid lines, on a plan of its own beside the floor plan.
When the floor plan has no dashed tray, the same room is looked for elsewhere on the sheet by the
lines of its walls, at the same scale. The ladder trays there, two solid rails with rungs at an
even pitch, are laid over the floor plan, and a note says so.

## Check the clearance

`clearances` measures the clear distance in front of and behind each rack and holds it against
the [equipment room clearance of TIA-569](../reference/data/clearances.md):

```pycon
>>> # Measure the room in front of and behind each rack
>>> for c in t.clearances():
...     print(f"{c.rack} {c.side:5} {c.clear_mm:6.0f} mm to {c.against}: {c.outcome}")
A01 front    599 mm to BENCH-1: missed
A01 rear     750 mm to the wall: met
A02 front    599 mm to BENCH-1: missed
A02 rear     750 mm to the wall: met
A03 front   1350 mm to the wall: met
A03 rear     750 mm to the wall: met
A04 front   1350 mm to the wall: met
A04 rear     750 mm to the wall: met
A05 front   1350 mm to the wall: met
A05 rear     750 mm to the wall: met
A06 front   1350 mm to the wall: met
A06 rear     750 mm to the wall: met
>>> # Only the ones that miss
>>> for p in t.problems():
...     print(p.severity, "-", p.message)
warning - A01 has 599 mm clear in front of it, up to BENCH-1; 900 mm needed.
warning - A02 has 599 mm clear in front of it, up to BENCH-1; 900 mm needed.
```

There are three outcomes, not two. A distance closer to the limit than the sheet can be
measured is `unknown`, and so is a space with lines in it that nothing explains: something may
stand there. Every finding is a warning, since it rests on a detection a person hasn't
confirmed.

A code's limit works the same way. `provision_clearance` reads it from the
[provision](provisions.md) that states it, for what you say of the equipment, so a finding cites the
clause its limit came from. Here is the working space the NEC asks for in front of live parts at
277 V to ground, held against the same racks:

```pycon
>>> from ictdesign.spaces.clearances import provision_clearance
>>> # The depth in front of 480Y/277 V equipment, with a grounded wall facing it
>>> given = {"voltage_to_ground_v": 277, "condition": 2}
>>> nec = provision_clearance("nfpa-70:2023/working-space", given)
>>> nec.front_mm, nec.source
(1000.0, 'nfpa-70:2023/working-space/depth, 110.26(A)(1)')
>>> # Every rack that misses it
>>> [(c.rack, c.clear_mm) for c in t.clearances(nec) if c.outcome == "missed"]
[('A01', 599.0), ('A02', 599.0)]
```

`markup` writes the takeoff on the sheet as ordinary PDF markups, for a reviewer to accept or
reject in Bluebeam Revu or any other PDF editor:

```pycon
>>> from ictdesign.takeoff import markup
>>> # Mark up the original sheet with the results
>>> marked = page_png(markup(s.pdf, t), 0, dpi=60)
```

<!-- output: marked as takeoff-marked.png -->
![The sheet with a blue box round each rack found, green boxes round the other objects, an orange box round the tray, red clouds round the racks short of clearance and a note with the scale and the findings](images/takeoff-marked.png)

## From the command line

[`ictutils takeoff`](../reference/commands.md#ictutils-takeoff) does the same without any Python.
Save the sheet to try it:

```pycon
>>> from pathlib import Path
>>> # Save the sheet, to read it with the command line
>>> saved = Path("T-401.pdf").write_bytes(s.pdf)
```

Give `--rack` the box round one rack, from the sheet's top left corner in millimeters. Whole
millimeters will do: the rack's size is taken from the lines in the box. Add the side its front
is on when that isn't the south, as in `565,360,25,45,east`. The quantities are a table, and
each problem goes to standard error, shown last here:

```console
$ ictutils takeoff T-401.pdf --rack 565,360,25,45
T-401.pdf, page 1: 1:24, from text and dimension

Qty    Unit  Kind          Item                         Confidence  Names
-----  ----  ------------  ---------------------------  ----------  ----------------------------
6      ea    rack          Cabinet, 42U, 600 × 1070 mm  1.00        A01, A02, A03, A04, A05, A06
1      ea    column        300 × 300 mm                 1.00        column 1
1      ea    unidentified  1070 × 600 mm                1.00        UPS-1
1      ea    unidentified  1200 × 750 mm                1.00        BENCH-1
1      ea    unidentified  900 × 800 mm                 1.00        CRAC-1
1      ea    door          900 mm wide                  -           Door 1
6.38   m     tray          ladder, 300 mm wide          1.00        Tray 1
25.04  m2    room          floor area                   -
22.14  m     room          wall length, inside face     -

Clearances: 10 met, 2 missed, 0 unknown
Not counted: 1 copy outside the room, such as a legend's or another room's

Assumed or left out:
  North taken as up the page; facings are on the page.
  Racks taken as “Cabinet, 42U, 600 × 1070 mm”, the library's type with that footprint.
  Heights read from the rack elevation: A01 2000 mm, A02 2000 mm.
  No elevation shows A03, A04, A05, A06: taken as high as the others of the same footprint.
  Kept clear of but not identified: BENCH-1, CRAC-1, UPS-1.
  Trays taken as 100 mm deep, their underside at 2300 mm, 300 mm over the tallest rack: a plan gives neither.
  Door heights taken as 2100 mm: a plan gives none.
  Floor load rating and ceiling height are the library's defaults: a plan gives neither.
T-401.pdf: A01 has 599 mm clear in front of it, up to BENCH-1; 900 mm needed.
T-401.pdf: A02 has 599 mm clear in front of it, up to BENCH-1; 900 mm needed.
```

Only the room with the most racks is counted. A copy of the symbol anywhere else, in the legend or
in another room, is reported as not counted, so check that line on a sheet with several rooms.
`--tray-above-rack 450` sets the gap from the racks to the tray. Name other symbols to count them by kind, `--symbol ups=295,101,25,45`, and give one `--rack` for
each size of rack.

`--csv` writes the quantities for a spreadsheet, or prints them with `-` for a path. `--json` has
them with each object's place on the sheet, the trays, the rack heights, the clearances and the notes:

```console
$ ictutils takeoff T-401.pdf --rack 565,360,25,45 --csv -
kind,item,quantity,unit,confidence,names
rack,"Cabinet, 42U, 600 × 1070 mm",6,ea,1.0,A01; A02; A03; A04; A05; A06
column,300 × 300 mm,1,ea,1.0,column 1
unidentified,1070 × 600 mm,1,ea,1.0,UPS-1
unidentified,1200 × 750 mm,1,ea,1.0,BENCH-1
unidentified,900 × 800 mm,1,ea,1.0,CRAC-1
door,900 mm wide,1,ea,,Door 1
tray,"ladder, 300 mm wide",6.38,m,1.0,Tray 1
room,floor area,25.04,m2,,
room,"wall length, inside face",22.14,m,,
...
$ ictutils takeoff T-401.pdf --rack 565,360,25,45 --json > takeoff.json
```

`--markup` writes the marked sheet [shown above](#check-the-clearance), and
`--fail-on-clearance` makes the exit code 1 when a rack is short of clearance or it can't be told,
for a job that should stop:

```console
$ ictutils takeoff T-401.pdf --rack 565,360,25,45 --markup marked.pdf --fail-on-clearance
...
Wrote marked.pdf
...
$ echo $?
1
```

![The sheet with a blue box round each rack found, green boxes round the other objects, an orange box round the tray, red clouds round the racks short of clearance and a note with the scale and the findings](images/takeoff-marked.png)

Without `--fail-on-clearance` a finished takeoff exits 0, whatever it found, since its findings rest on
detections a person hasn't confirmed. A sheet it can't work from, such as a scan, exits 2.

`--clearance` takes another row of the clearances, or a provision's id with what its limit depends on:

```console
$ ictutils takeoff T-401.pdf --rack 565,360,25,45 --clearance nfpa-70:2023/working-space --given voltage_to_ground_v=277 --given condition=2
...
Clearances: 4 met, 2 missed, 0 unknown
...
```

In Python, `t.quantities()` gives the same lines:

```pycon
>>> # Count what is on the sheet
>>> for q in t.quantities()[:2]:
...     print(q.quantity, q.unit, q.kind, q.item)
6 ea rack Cabinet, 42U, 600 × 1070 mm
1 ea column 300 × 300 mm
```

## Score it

The generator knows the answer, so the takeoff can be scored. `false_met` counts the worst
mistake, a clearance reported as met that isn't:

```pycon
>>> from ictdesign.takeoff import score
>>> # Compare with what is really there
>>> r = score(t, s)
>>> r.racks, r.racks_found, r.racks_wrong, r.facings_right, r.names_right
(6, 6, 0, 6, 6)
>>> # No clearance passed that should have failed
>>> r.outcomes, r.outcomes_agree, r.false_met, r.perfect
(12, 12, 0, True)
```

## Practice on an AutoCAD-style sheet

Technology sheets are often drafted in AutoCAD, and look different.
[`autocad_sheet`](../reference/takeoff/autocad.md) makes up one of those: filled walls with a
plywood lining, an alcove, racks that look the same from both sides with an arrow at the front,
dashed clearance zones, a busbar and a panel on the walls, and the trays on a plan of their own.

```pycon
>>> from ictdesign.takeoff import autocad_sheet
>>> # Another made-up room, drawn the way AutoCAD users often draw them
>>> a = autocad_sheet(3)
>>> room = page_png(a.pdf, 0, dpi=60)
```

<!-- output: room as takeoff-autocad.png -->
![A synthetic sheet T-401 in the style of an AutoCAD plot: a telecom room with filled gray walls, an alcove, four open racks with an arrow at the front of each and dashed clearance zones, beside an overhead plan of the same room with its ladder trays and above an elevation of the racks](images/takeoff-autocad.png)

The plan names no rack, so the takeoff numbers them itself. The arrows give the fronts:

```pycon
>>> # One rack of the plan is the example; an arrow shows which side is its front
>>> ta = recreate(a.pdf, [Example("rack", a.example, facing="west")])
>>> for rack in ta.layout.racks:
...     print(rack.rack.name, rack.facing)
rack 1 west
rack 2 west
rack 3 west
rack 4 west
>>> # The trays come from the overhead plan, laid over the floor plan
>>> len(ta.layout.pathways)
2
>>> score(ta, a).perfect
True
```

To try it on a sheet of your own, `strip(pdf)` takes the part map, layers and names out of a PDF
the library made, and what is found on the bare page can be held against the original.

## What a real Revit export does differently

The synthetic sheets were made from Autodesk's help and users' reports, not from a real file.
Expect these to differ:

- **Views can be pictures.** A view with shading, shadows, sketchy lines, a point cloud or a
  gradient background is exported as an image even when vector is chosen
  ([Autodesk's list](https://help.autodesk.com/cloudhelp/2027/ENU/Revit-DocumentPresent/files/GUID-EDEA2E5D-6094-4B9D-A4E7-43C95A3E0615.htm)).
  An image has no lines, and the takeoff refuses it.
- **Line weights are the project's own.** The pens in
  [`takeoff.toml`](../reference/data/takeoff.md) are suggested widths. The takeoff compares
  widths on one sheet with each other and never relies on these values.
- **Lettering shifts.** Users report text that comes out
  [larger than drawn](https://forums.autodesk.com/t5/revit-architecture-forum/text-prints-larger-when-using-built-in-export-to-pdf/td-p/11430784)
  or [breaks into extra lines](https://forums.autodesk.com/t5/revit-architecture-forum/export-to-pdf-causes-text-to-overlap-does-not-happen-when/td-p/12802450),
  so a dimension or a tag may not read as one word.
- **Unknown until a real file is measured:** the order lines come in and where they break,
  whether arcs stay curves, white masks that hide lines still in the file, crop regions,
  halftoned linked models, and symbols with far more detail than these.

## What it can't do yet

This is a prototype ([#717](https://github.com/eronlloyd/ictdesign/issues/717)):

- Rooms have square corners, and racks face the page's edges. A room with a sloping or curved
  wall is refused.
- A room is closed by its heaviest lines, or by solid walls as AutoCAD plots them. One open to a
  corridor is refused.
- A symbol is found at the example's own size. Racks of another size need an example each.
- A scan is refused. So is a sheet with too many lines missing or too coarse a plot.
- Lettering drawn as shapes isn't read: racks are still found, without their names, and the
  scale rests on a cabinet of known size, with a warning.
- Only straight ladder trays along the page's edges are recreated: no bends, wire basket or solid
  tray, and nothing else overhead. Trays that meet come back as separate runs, without the tee or
  cross between them. A tray's height is assumed.
- An overhead plan is found only on the same sheet and at the same scale as the floor plan.
- Only the racks' heights are read from an elevation, and only racks it names. Doors and other
  objects have an assumed height or none.
