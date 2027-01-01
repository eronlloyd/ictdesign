---
index: 90
group: "Drawings and sheets"
summary: "symbols of lines, fills, markers, generated geometry and effects, labels placed clear of each other, and style files that restyle any drawing by its data and color 3D model views and IFC files."
---

# Style drawings and models with style files

A drawing says *what* each part is, and a style says *how* it looks. This guide covers both halves of the style engine. A `Style` can carry a symbol, a stack of layers drawn from the shape: lines, fills, markers, generated geometry and effects, much as a QGIS symbol draws a feature. A style file holds styles and renderers that pick each part's look from its data. You can save it, share it and apply it to any drawing, as a QGIS `.qml` file is applied to any layer. The same file also colors 3D model views and IFC files.

- Symbol layers: [`draw.symbols`](../reference/draw/symbols.md).
- Expressions, the small language that renderers test parts with: [`draw.expressions`](../reference/draw/expressions.md).
- Style files and renderers: [`draw.styles`](../reference/draw/styles.md).
- Label placement and text along a line: [`draw.labels`](../reference/draw/labels.md).
- Rules on a layout's racks, trays, conduit and cables: [color and label a layout by rules](style-rules.md).
- 3D model views: [`ifc.view`](../reference/ifc/view.md).

Each code block is run as a test, so the output shown here is what you'll see.

## A symbol: a tray as three lines

A symbol is a tuple of layers drawn bottom to top. Here a cable tray is a dark casing, a pale band and a dash-dot centerline:

```pycon
>>> from ictdesign.draw import Drawing, Polyline, Style
>>> from ictdesign.draw.symbols import SimpleLine
>>> # Three lines on top of each other: edge, fill and center
>>> tray = Style(
...     symbol=(
...         SimpleLine("#6b5a17", 4.2),
...         SimpleLine("#f3d36b", 3.4),
...         SimpleLine("#6b5a17", 0.25, pattern=(3, 1, 0.5, 1)),
...     )
... )
>>> # Draw a tray with it
>>> d = Drawing(view=(0, 0, 80, 40), styles={"tray": tray})
>>> d = d.add(Polyline(((5, 30), (40, 30), (40, 8), (75, 8)), style="tray"))
```

<!-- output: d as style-tray.svg -->
![A cable tray drawn as a dark casing, a pale band and a dash-dot centerline](images/style-tray.svg)

Every output draws symbols: SVG, PDF and PNG, and DXF as one entity for each layer.

## Lines, fills and markers

Lines take layers drawn along them:

- `MarkerLine`: chevrons along a route, or a dot on each bend.
- `HashLine`: ticks or rungs across the line.
- `ArrowLine`: the line drawn as a filled arrow.

Closed shapes take fill layers:

- `LinePatternFill` and `PointPatternFill`: patterns of lines or of markers.
- `GradientFill` and `ShapeburstFill`: bands of color, across the shape or following its outline.
- `CrossOut`: an X across the shape.

```pycon
>>> from ictdesign.draw import Drawing, Polyline, Rect, Style
>>> from ictdesign.draw.symbols import (
...     ArrowLine,
...     GradientFill,
...     HashLine,
...     LinePatternFill,
...     MarkerLine,
...     ShapeburstFill,
...     SimpleFill,
...     SimpleLine,
... )
>>> # Four styles: chevrons, rungs, arrows and hatching
>>> styles = {
...     "route": Style(
...         symbol=(SimpleLine("#2b6cb0", 1.2), MarkerLine("chevron", 1.4, "#ffffff", interval=8))
...     ),
...     "ladder": Style(
...         symbol=(
...             SimpleLine("#4a5568", 0.3, offset=1.5),
...             SimpleLine("#4a5568", 0.3, offset=-1.5),
...             HashLine(3.0, "#4a5568", 0.3, interval=2.5),
...         )
...     ),
...     "feed": Style(symbol=(ArrowLine(1.5, fill="#c05621"),)),
...     "hatched": Style(
...         symbol=(
...             SimpleFill("#fefcbf"),
...             LinePatternFill("#d69e2e", 0.2, 2.0),
...             SimpleLine("#744210", 0.3),
...         )
...     ),
...     "gradient": Style(symbol=(GradientFill("#ebf8ff", "#2b6cb0", 90), SimpleLine("#1a365d", 0.3))),
...     "burst": Style(symbol=(ShapeburstFill("#9ae6b4", "#ffffff", 3.0), SimpleLine("#276749", 0.3))),
... }
>>> # One shape in each
>>> d = Drawing(view=(0, 0, 120, 50), styles=styles)
>>> d = d.add(
...     Polyline(((5, 10), (55, 10)), style="route"),
...     Polyline(((5, 22), (55, 22)), style="ladder"),
...     Polyline(((5, 36), (55, 36)), style="feed"),
...     Rect(65, 5, 16, 40, style="hatched"),
...     Rect(84, 5, 16, 40, style="gradient"),
...     Rect(103, 5, 14, 40, style="burst"),
... )
```

<!-- output: d as style-layers.svg -->
![A route with chevrons, a ladder with rungs, an arrow, and rooms with hatched, gradient and shapeburst fills](images/style-layers.svg)

Fill layers draw nothing on an open line, so one symbol can serve lines and areas alike.

## Fences and zone boundaries

Some lines carry letters in their gaps: a fence is an X in each one, an intrusion detection
zone's boundary DZ, a perimeter clear zone's limit CZ. They are line types, like `DASHED`, so
a `Style` names them with `linetype` and their dashes and letters scale with the line's width.
SVG and PDF set the letters along the line, turned to it and kept upright, in the line's color;
DXF writes `FENCE`, `DETECTION_ZONE` and `CLEAR_ZONE` as complex line types, so a CAD program
draws the letters itself. `linetype_text` gives a line type's letters and their height, in
widths ([`linetypes.toml`](../reference/data/linetypes.md) lists them all).

```pycon
>>> from ictdesign.draw import Drawing, Line, Polygon, Polyline, Style, Text, linetype_text
>>> # The letter this line carries, and how often
>>> linetype_text("FENCE")
('X', 4.0)
>>> # Line types with a name
>>> styles = {
...     "fence": Style(stroke="#0b0b0b", width=0.5, linetype="FENCE"),
...     "zone": Style(stroke="#c53030", width=0.35, linetype="DETECTION_ZONE"),
...     "clear": Style(stroke="#2b6cb0", width=0.35, linetype="CLEAR_ZONE"),
... }
>>> # Draw a yard with its fence and zones
>>> d = Drawing(view=(-14, -14, 148, 108), styles=styles)
>>> d = d.add(
...     Polygon(((0, 0), (120, 0), (120, 80), (0, 80)), style="fence"),
...     Polyline(((10, 10), (110, 10), (110, 70), (10, 70), (10, 10)), style="zone"),
...     Polyline(((-10, 90), (-10, -10), (130, -10)), style="clear"),
...     Text(60, 40, "Yard", 4),
...     Text(60, -5, "Clear zone limit: CLEAR_ZONE", 2.5, color="#2b6cb0"),
...     Text(60, 5, "Fence: FENCE", 2.5),
...     Text(60, 15, "Detection zone boundary: DETECTION_ZONE", 2.5, color="#c53030"),
... )
```

<!-- output: d as style-fence.svg -->
![A fence drawn with an X in each gap, a detection zone boundary inside it with DZ in each gap, and a clear zone limit outside it with CZ in each gap](images/style-fence.svg)

## Generated geometry and effects

A `Generator` layer makes new geometry from the shape and draws it with a symbol of its own, as a QGIS geometry generator does. It can make an offset clearance zone, the centroid, the vertices, points along the shape, its hull or envelope, or a stretch of it. `DropShadow` and `OuterGlow` draw a symbol's shadow or a glow round it.

```pycon
>>> from ictdesign.draw import Drawing, Polyline, Rect, Style
>>> from ictdesign.draw.symbols import (
...     DropShadow,
...     Generator,
...     OuterGlow,
...     SimpleFill,
...     SimpleLine,
...     SimpleMarker,
... )
>>> # A dashed outline at a distance around the rack
>>> clearance = Generator(
...     "offset", (SimpleFill("#fff5f5"), SimpleLine("#e53e3e", 0.25, pattern=(1.2, 0.8))), distance=4
... )
>>> # Use it with a shadow
>>> styles = {
...     "rack": Style(
...         symbol=(
...             clearance,
...             DropShadow("#a0aec0", 0.8, 0.8),
...             SimpleFill("#2d3748"),
...             SimpleLine("#1a202c", 0.3),
...         )
...     ),
...     "run": Style(
...         symbol=(
...             OuterGlow("#90cdf4", 1.6, 4),
...             SimpleLine("#2b6cb0", 0.8),
...             Generator("vertices", (SimpleMarker("circle", 1.4, "#ffffff", "#2b6cb0", 0.3),)),
...         )
...     ),
... }
>>> # Draw two racks and a cable
>>> d = Drawing(view=(0, 0, 100, 50), styles=styles)
>>> d = d.add(
...     Rect(10, 10, 12, 24, style="rack"),
...     Rect(26, 10, 12, 24, style="rack"),
...     Polyline(((50, 40), (50, 12), (75, 12), (75, 35), (92, 35)), style="run"),
... )
```

<!-- output: d as style-generators.svg -->
![Two racks with their clearance zones and shadows, and a glowing cable run with a dot on each bend](images/style-generators.svg)

The clearance zone is drawn, not modeled: it scales with the rack on any sheet.

## Labels: halos, backgrounds and placement

A style's `halo`, `background` and `shadow` set text apart from what lies under it. `place_labels` places labels where they collide with nothing. It tries places round a point, along a line or inside an area, and draws a leader to a label it has to move:

```pycon
>>> from ictdesign.draw import Circle, Drawing, Polyline, Style, TextBackground
>>> from ictdesign.draw.labels import Label, place_labels
>>> from ictdesign.draw.symbols import SimpleLine
>>> # A tray and some outlets, too close for plain labels
>>> d = Drawing(
...     view=(0, 12, 100, 24),
...     font=2.4,
...     styles={
...         "tray": Style(symbol=(SimpleLine("#6b5a17", 2.4), SimpleLine("#f3d36b", 1.8))),
...         "tag": Style(color="#1a365d", halo="#ffffff", halo_width=0.35),
...         "box": Style(color="#ffffff", background=TextBackground("round", "#2b6cb0")),
...         "lead": Style(stroke="#4a5568", width=0.18),
...     },
... )
>>> # Where they are
>>> tray = ((5, 25), (95, 25))
>>> outlets = [(30, 27), (34, 22), (38, 27), (70, 30)]
>>> # Draw them
>>> d = d.add(Polyline(tray, style="tray"), *(Circle(x, y, 0.9, fill="#c53030") for x, y in outlets))
>>> # The labels, the tray's first
>>> labels = [Label("TR-A 300×100", 2.4, tray, priority=2, style="box")]
>>> labels += [Label(f"WAO-{i + 1}", 2.0, p, style="tag", clearance=0.8) for i, p in enumerate(outlets)]
>>> # Find a place for each
>>> placed = place_labels(d, labels, leader_style="lead")
>>> # All five fit
>>> len(placed.placed), len(placed.unplaced)
(5, 0)
>>> # Add them to the drawing
>>> d = d.add(*placed.items)
```

<!-- output: d as style-labels.svg -->
![A tray labeled in a blue box, and four outlets whose labels are placed clear of each other and of the tray](images/style-labels.svg)

## Detail by scale

A style with `scales` shows its shapes in that range of scales only, so a plan can hold more than
fits one view: bundles from afar, cables up close. `Style(scales=(1, 100))` is drawn at 1:50 and
1:100 and left out at 1:200, on a [sheet](drawing-sets.md) and on a page alike. On a page the
[interactive script](../reference/draw/assets.md) does it as a person zooms a drawing marked
`data-draw-zoom`, counting 96 pixels to an inch of paper, as CSS does.

## A style file

A style file is TOML. Its `styles` are laid over a drawing's own styles, and its `renderers` give each part a style by its data. A part's data comes from its `Meta`: its kind and fields such as a tray's fill. There are four kinds of renderer:

- `single`: one style for every part it applies to.
- `categorized`: a style for each value, such as a cable's service.
- `graduated`: a style for each range of a number, such as a tray's fill.
- `rule-based`: rules, each a condition and a style.

```pycon
>>> from ictdesign.draw import Drawing, Meta, Polyline, Style
>>> from ictdesign.draw.styles import apply_style, loads_style
>>> # A style file: color by how full
>>> sheet = loads_style("""
... [style]
... name = "Tray fill review"
...
... [[renderers]]
... name = "Fill"
... type = "graduated"
... applies = "kind = 'tray'"
... value = "fill_pct"
... ranges = [
...   { upper = 40, label = "Under 40 %", style = { stroke = "#2f855a", width = 2.5 } },
...   { lower = 40, upper = 50, label = "40 to 50 %", style = { stroke = "#d69e2e", width = 2.5 } },
...   { lower = 50, label = "50 % and over", style = { stroke = "#c53030", width = 2.5, pattern = [3, 1] } },
... ]
... """)
>>> # Three trays with their fill
>>> d = Drawing(view=(0, 0, 90, 40), styles={"tray": Style(stroke="#000000", width=1.0)})
>>> for i, fill in enumerate((22, 44, 61)):
...     d = d.add(
...         Polyline(
...             ((5, 8 + 12 * i), (85, 8 + 12 * i)),
...             style="tray",
...             meta=Meta.of(f"T-{i + 1}", "tray", fill_pct=fill),
...         )
...     )
>>> # Color them
>>> review = apply_style(d, sheet)
```

<!-- output: review as style-fill-review.svg -->
![Three trays colored by fill: green under 40 percent, amber from 40 to 50, red and dashed over 50](images/style-fill-review.svg)

`save_style` and `load_style` write and read the file, and `legend(sheet, drawing, x, y)` draws its legend. Expressions are parsed, never run as Python. A bare or `"double-quoted"` name is a field, and a `'single-quoted'` one is a string, as in QGIS.

## Phases

The built-in `phases` style draws each part by its `phase`. New work keeps its own look, existing work to remain is light and thin, and work to be removed is dashed and crossed out:

```pycon
>>> from ictdesign.draw import Drawing, Meta, Rect
>>> from ictdesign.draw.styles import apply_style, builtin_style
>>> # New, existing and to be removed
>>> d = Drawing(view=(0, 0, 80, 40), stroke=0.35)
>>> for i, phase in enumerate(("new", "existing", "demolition")):
...     d = d.add(
...         Rect(
...             6 + 25 * i,
...             8,
...             18,
...             24,
...             fill="#2d3748",
...             stroke="#000000",
...             meta=Meta.of(f"A0{i + 1}", "rack", phase=phase),
...         )
...     )
>>> # A style that comes with the library
>>> phased = apply_style(d, builtin_style("phases"))
```

<!-- output: phased as style-phases.svg -->
![Three racks: a new one in full ink, an existing one light gray, and one to be removed dashed and crossed out](images/style-phases.svg)

## Built-in styles

The library comes with style files of its own (`builtin_styles()`):

- `phases`: new, existing and demolition work, in 2D and 3D.
- `tray-fill`: trays shaded by their fill.
- `plan-labels`, `fill-labels`: the labels a floor plan and a tray fill plan write, as
  [rules you can change](style-rules.md#change-the-plans-own-labels).
- `colorblind`: the tray fill plan's status colors in blue, orange and vermilion, which colorblind readers tell apart.
- `monochrome`: every color as the gray of its lightness, for a monochrome print.
- `revit`: cable trays as Revit's default types draw them in plan. `pathway_plan(look="revit")` applies it.
- `ifc`: the surface colors of IFC models.

A style name in a file can be a pattern. `[styles."rail-*"]` restyles every style whose name starts with `rail-`, so one entry covers the styles a drawing makes for each tray material. Here the tray fill plan from the [tray routing guide](tray-routing.md) is drawn colorblind-safe:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.draw.styles import apply_style, builtin_style
>>> from ictdesign.pathways.routing import Cable, fill_plan, route_cables
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # A hall with two rows and a cabinet to feed them
>>> lay = Layout(Floor("Hall 1", rect(0, 0, 12000, 8000), ceiling_mm=3600))
>>> cab = rack_type("generic-cabinet-42u-600x1070")
>>> for row, y in (("A", 1330), ("B", 5330)):
...     for i in range(6):
...         _ = lay.place(Rack(cab, name=f"{row}{i + 1}"), 1800 + i * 600, y)
>>> _ = lay.place(Rack(cab, name="MDA"), 10700, 3330)
>>> # Its trays
>>> lay.pathways += [
...     Pathway("Row A", ((1200, 1865), (10500, 1865)), 304.8, product="generic:ladder-12x4"),
...     Pathway("Row B", ((1200, 5865), (10500, 5865)), 304.8, product="generic:ladder-12x4"),
...     Pathway("Spine", ((10500, 1865), (10500, 5865)), 457.2, product="generic:ladder-18x4"),
... ]
>>> # Cables from every cabinet to the MDA
>>> cables = [
...     Cable(f"{p.rack.name}-MDA", p.rack.name, "MDA", CableLine.of("cat6a", 72))
...     for p in lay.racks
...     if p.rack.name != "MDA"
... ]
>>> # Route them
>>> plan = route_cables(lay, cables)
>>> # Draw the fill in colors that color-blind people can tell apart
>>> d = apply_style(fill_plan(lay, plan, routes=False), builtin_style("colorblind"))
```

<!-- output: d as style-colorblind.svg -->
![A tray fill plan in colorblind-safe colors: stretches within the target in blue, dense ones in orange, over the limit in vermilion and dashed](images/style-colorblind.svg)

## The same style in 3D

A style's `material` gives a color, a transparency and an edge color. `ifc.view.model_view` and the IFC writer (`ifc.write.to_ifc(..., style=sheet)`) take a style sheet and color each element by it. An element's fields are its `kind` (its style, such as `telecom-carrier` or `cabinet`), its IFC class, name and tag, and its `phase` from its status. Here a pathway review colors the trays orange and shows the cabinets see-through:

```pycon
>>> from ictdesign.draw.styles import loads_style
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.rackbuild import parse
>>> # A small room with two racks
>>> lay = Layout(Floor("TR 1", rect(0, 0, 4000, 3000), ceiling_mm=3000))
>>> _ = lay.row(
...     [
...         parse("rack A01, generic-cabinet-42u-600x1070"),
...         parse("rack A02, generic-cabinet-42u-600x1070"),
...     ],
...     (1500, 1000),
...     facing="south",
... )
>>> # A cable runway over them
>>> lay.pathways.append(
...     Pathway("Runway", ((500, 1900), (3500, 1900)), elevation_mm=2400, product="generic:runway-12")
... )
>>> # A style for 3D: one color for each kind of part
>>> review = loads_style("""
... [style]
... name = "Pathway review"
... [styles.telecom-carrier]
... material = { color = "#f6ad55", edges = "#9c4221" }
... [styles.cabinet]
... material = { color = "#cbd5e0", transparency = 0.7, edges = "#4a5568" }
... """)
>>> # Draw the room with it
>>> d = model_view(ifc_model(lay), style=review, labels=False)
```

<!-- output: d as style-3d.svg -->
![A telecom room in 3D: an orange runway over two see-through cabinets](images/style-3d.svg)

Without a style sheet, the view and the IFC file keep the library's colors, unchanged.
