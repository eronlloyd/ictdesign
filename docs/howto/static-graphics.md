---
index: 365
group: "Drawings and sheets"
summary: "a site photo, a maker's detail or a page of a PDF as a view beside the model, with its credit, and checked before it is issued."
---

# Put photos and other people's details on a sheet

A sheet often shows more than the model: a photo of the entrance facility, a maker's anchor detail, a
scanned sketch. [`draw.graphics`](../reference/draw/graphics.md) reads such a file as a *static
graphic*. It sits on a [sheet](drawing-sets.md) as any other view, and is never mistaken for the
design: it has its own layers, prints whose work it is, and is counted in no schedule or bill.

## A photo and a detail beside a view

Read each file with `read_graphic`, and give it an id, what it shows, who made it and what lets you
use it. Then put it in a `View`. This example makes its own two files, where you would use yours:

```python
from pathlib import Path

from ictdesign.draw.graphics import read_graphic
from ictdesign.draw.png import png_file
from ictdesign.draw.sheets import Project, Sheet, SheetSet, View
from ictdesign.spaces.racks import Device, Rack, device_type, elevation, rack_type

rack = Rack(rack_type("generic-2-post-45u"), [Device(device_type("switch-48-1u"), 40)], name="R1")

# Two files to place: a picture of the switch, standing in for a site photo, and a maker's detail
close_up = elevation(rack, ("front",), ports=True)
close_up.view = (-20, 130, 560, 250)
Path("site-photo.png").write_bytes(png_file(close_up, width_px=1400))
Path("anchor.svg").write_text(
    """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 110">
  <style>.steel {fill: #8d99a6; stroke: #333333} .slab {fill: #d9d6cc}</style>
  <rect class="slab" y="50" width="200" height="60"/>
  <rect class="steel" x="40" y="40" width="120" height="10"/>
  <rect class="steel" x="94" y="20" width="12" height="75"/>
  <rect class="steel" x="84" y="28" width="32" height="12"/>
</svg>"""
)

# Read them, each with its credit
photo = read_graphic(
    "site-photo.png",
    "photo-1",
    title="Switch in rack R1",
    by="J. Doe",
    date="2026-12-01",
    license="Used with permission",
)
anchor = read_graphic(
    "anchor.svg",
    "anchor-1",
    title="Floor anchor",
    by="Example Anchors",
    source="Data sheet 12",
    license="CC-BY-4.0",
)

# One view of the model and two static graphics on a sheet
sheet = Sheet(
    "T-501",
    "Rack R1",
    [
        View(
            elevation(rack, ("front",)),
            (30, 25, 90, 210),
            title="Rack R1",
            number="1",
            min_text_mm=1.8,
        ),
        View(photo, (150, 30, 160, 90), title="As found", number="2"),
        View(anchor, (150, 135, 160, 90), title="Floor anchor", number="3"),
    ],
)
project = Project("Example building", firm="Example Design Group")
ss = SheetSet(project, [sheet], "ANSI B", cover=False, index_number="")
page = ss.pages()[0]
assert not ss.check()
```

<!-- output: page as static-graphics.svg -->
![Sheet T-501 with three views: the elevation of rack R1 at a scale, a picture of the switch in the rack as found and a steel anchor in a slab, the last two not to scale and each with a line under it that says who made it and its license](images/static-graphics.svg)

Each credit is printed under its view. It is also in the metadata of the SVG and the PDF, where the
sheet's own notice then covers only the rest.

## A page of somebody else's PDF

An electrical one-line or a page of a data sheet often comes as a PDF. `read_graphic` takes one page
of it, by its number. In your set's PDF it is that page itself, its lines sharp and its words
searchable. SVG, PNG and DXF show a picture of it. This needs `ictdesign[markups]`:

```python
from ictdesign.draw import Drawing, Line, Rect, Text
from ictdesign.draw.graphics import read_graphic
from ictdesign.draw.sheets import Project, Sheet, SheetSet, View

# A one-page PDF, standing in for the electrical engineer's
one_line = Drawing(view=(0, 0, 160, 90), units="mm", stroke=0.5)
for x, name in ((15, "UTILITY"), (65, "UPS-1"), (115, "PDU-1")):
    one_line.add(Rect(x, 35, 30, 20, stroke="#333333"), Text(x + 15, 45, name, 4))
one_line.add(
    Line(45, 45, 65, 45, stroke="#333333", arrow="end"),
    Line(95, 45, 115, 45, stroke="#333333", arrow="end"),
)
one_line.save("electrical.pdf")

# Its page 1, with its credit, as a view
power = read_graphic(
    "electrical.pdf",
    "e-601",
    page=1,
    title="One-line diagram",
    by="Example Electrical",
    source="Sheet E-601, revision B",
    license="Used with permission",
)
sheet = Sheet(
    "T-601",
    "Power for the racks",
    [View(power, (30, 25, 280, 200), title="One-line, by others", number="1")],
)
project = Project("Example building", firm="Example Design Group")
ss = SheetSet(project, [sheet], "ANSI B", cover=False, index_number="")
page = ss.pages()[0]
assert not ss.check()
```

<!-- output: page as static-graphics-pdf.svg -->
![Sheet T-601 with a page of an electrical engineer's PDF as its view: a utility, UPS and PDU joined by arrows, and under it a line that says who drew it, its sheet and its license](images/static-graphics-pdf.svg)

The page's links and private notes are left behind. A page with markups or form fields on it, with a
layer that is off, or from a protected file raises an error that says what to do, so nothing goes
missing or shows that shouldn't.

## Group graphics on layers

Every static graphic is on the layer `static`, so a reader can switch them all off in a PDF viewer,
Inkscape or CAD. Give `read_graphic` a `layer` to sort them. A sublayer, with a slash in its name,
has a switch of its own and still goes off with `static`:

```python
from ictdesign.draw import Drawing, Rect, Text
from ictdesign.draw.graphics import read_graphic
from ictdesign.draw.layers import LayerRow, LayerTable
from ictdesign.draw.png import png_file
from ictdesign.draw.sheets import Project, Sheet, SheetSet, View

# A picture, standing in for a site photo, and a maker's detail
wall = Drawing(view=(0, 0, 160, 90)).add(
    Rect(0, 0, 160, 90, fill="#c9d3dc"),
    Rect(50, 20, 60, 50, fill="#4a525a"),
    Text(80, 48, "PANEL", 8, color="#ffffff"),
)
bracket = '<svg viewBox="0 0 30 10"><path fill="#555555" d="M0 0H30V10H20V3H0Z"/></svg>'

# Each kind of graphic on a layer of its own, under "static"
photo = read_graphic(
    png_file(wall, width_px=1600),
    "p1",
    title="West wall",
    license="CC-BY-4.0",
    layer="static/photos",
)
detail = read_graphic(
    bracket, "d1", title="Bracket", license="Used with permission", layer="static/details"
)

# This set calls the photos "Site photos", and leaves them out when it is printed
layers = LayerTable([LayerRow("static/photos", label="Site photos", printable=False)])
sheet = Sheet(
    "T-503",
    "Panel",
    [
        View(photo, (30, 30, 130, 110), title="As found", number="1"),
        View(detail, (180, 30, 130, 110), title="Bracket", number="2"),
    ],
)
project = Project("Example building", firm="Example Design Group")
ss = SheetSet(project, [sheet], "ANSI B", cover=False, index_number="", layers=layers)
page = ss.pages()[0]
```

<!-- output: page as static-graphics-layers.svg -->
![Sheet T-503 with a picture of a panel on a wall, which is on the layer Site photos, beside a bracket on the layer Details](images/static-graphics-layers.svg)

A [`LayerTable`](../reference/draw/layers.md) also renames, merges and reorders layers, from code or
from a file your firm keeps: see [layers of your own](drawing-sets.md#layers-of-your-own).

## At a scale

A static graphic is not to scale, since a file doesn't say how large what it shows is. If you know,
give `width_mm`, the width in life of everything in it, and the view takes a scale as a plan does:

```pycon
>>> from ictdesign.draw.graphics import read_graphic
>>> from ictdesign.draw.sheets import View
>>> bracket = '<svg viewBox="0 0 30 10"><path fill="#555555" d="M0 0H30V10H20V3H0Z"/></svg>'
>>> # Without a width, its view is not to scale
>>> View(read_graphic(bracket, "b1"), (0, 0, 200, 100)).resolved("metric").label
'NTS'
>>> # 600 mm wide in life, so it can be drawn at 1:5
>>> View(read_graphic(bracket, "b1", width_mm=600), (0, 0, 200, 100), "1:5").resolved("metric").label
'1:5'
```

<!-- output: none (the bracket is a file to read, and only its scale matters here) -->

## What the check says

The set's `check` warns about a graphic with no license, and a picture too coarse for the size it is
printed at:

```pycon
>>> from ictdesign.draw import Drawing, Rect
>>> from ictdesign.draw.graphics import read_graphic
>>> from ictdesign.draw.png import png_file
>>> from ictdesign.draw.sheets import Project, Sheet, SheetSet, View
>>> # A picture 200 pixels wide, on a view 200 mm wide
>>> small = png_file(Drawing().add(Rect(20, 20, 60, 60, fill="#257de0")), width_px=200)
>>> sheet = Sheet(
...     "T-502", "Site", [View(read_graphic(small, "p2", title="Sketch"), (60, 60, 200, 200))]
... )
>>> for problem in SheetSet(Project("Example"), [sheet], cover=False, index_number="").check():
...     print(problem)
warning (credit): Sketch: say what lets you use it (read_graphic's license), so the sheet can be issued.
warning (picture): Sketch has 25 pixels per inch at its size on the sheet, under 150: use a larger picture or a smaller view.
```

## What it reads

- **PNG and JPEG.** The notes a camera or an editor leaves in the file, such as where a photo was
  taken, are left out ([`draw.pictures`](../reference/draw/pictures.md)).
- **SVG**, as shapes that stay sharp: paths, rectangles, circles, lines and polygons, in groups, with
  `<use>`, dashes, see-through fills and a style sheet's plain rules. Turn text into outlines first.
  Anything that can't be drawn the same raises one error that names all of it.
- **PDF**, one page at a time.

A DXF can't hold a picture. Saving a drawing as `sheet.dxf` also writes its pictures beside it, and
the DXF names them, so send the files together.

## Learn more

- [Make a drawing set](drawing-sets.md): sheets, views, title blocks and your logo.
- [Put links in drawings and drawing sets](links.md): `read_graphic` takes an `href` too.
- [`draw.diff`](../reference/draw/diff.md) compares two issues: a graphic that changed is one change.
