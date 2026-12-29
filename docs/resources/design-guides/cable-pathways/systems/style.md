# Style and label a system

A drawing can carry the answers. If every part knows its fill and its bends, a rule can color it and write its
label, and both change when the design does. QGIS users will know the idea: a condition, a style, and an expression for the label.

The room again, before the conduits were moved under the duct, with its cables routed:

```pycon
>>> from ictdesign.pathways import systems
>>> from ictdesign.pathways.arrays import conduit_array
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # The hall from the earlier pages: a duct, three cabinets, three trays and three conduits
>>> duct = Keepout("Supply duct", rect(5000, 0, 700, 5000), "duct", 2950, 3350)
>>> room = Floor("North end", rect(0, 0, 12000, 5000), ceiling_mm=3900, keepouts=[duct])
>>> hall = Layout(room)
>>> cabinet = rack_type("generic-cabinet-42u-600x1070")
>>> for name, x, y in (("MDA", 700, 182), ("A1", 2700, 3700), ("B1", 7700, 3700)):
...     _ = hall.place(Rack(cabinet, name=name), x, y)
>>> def tray(name, *points):
...     return Pathway(name, points, 304.8, 2700, product="generic:ladder-12x4")
>>> def conduit(name, *points):
...     return Pathway(name, points, 55.8, 3100, product="conduit:emt-53")
>>> hall.pathways += [
...     tray("Main", (500, 1000), (11500, 1000)),
...     tray("Tray 12", (8000, 1000), (8000, 4500)),
...     tray("Tray 9", (3000, 1000), (3000, 4500)),
... ]
>>> first = conduit("C", (500, 1700), (10500, 1700), (10500, 4500))
>>> hall.pathways += conduit_array(first, columns=3, rows=1, spacing_mm=120)
>>> trays = systems.create(hall, "Trays", connected_to="Main")
>>> _ = trays.rename_pathways(trays.branch_names())
>>> backbone = systems.create(hall, "Backbone", ["C-A1", "C-A2", "C-A3"])
```

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.routing import Cable, route_cables
>>> # Route the cables, then list every part with its values
>>> def table_of(layout):
...     cables = [
...         Cable("Copper A", "MDA", "A1", CableLine.of("cat6a", 144)),
...         Cable("Copper B", "MDA", "B1", CableLine.of("cat6a", 96)),
...     ]
...     return attributes(layout, cables=route_cables(layout, cables))
>>> from ictdesign.spaces.attributes import attributes
>>> table = table_of(hall)
```

## Flag what is over a limit

`highlight` takes a condition and a style. Which trays are over the 25 % kept for the first installation?

```pycon
>>> from ictdesign.draw import Style, TextBackground
>>> from ictdesign.draw.styles import highlight
>>> from ictdesign.pathways.detail import pathway_plan
>>> # Draw the parts that match the expression in amber
>>> plan = pathway_plan(hall, radii=False)
>>> amber = Style(fill="#ffd8a8", stroke="#d9480f")
>>> over = highlight(plan, "carrier = 'ladder' and fill_pct > 25", amber, table)
```

<!-- output: over as style-highlight.svg -->
![The plan with the main tray's first stretch in amber](images/style-highlight.svg)

## A look you can keep

A style file holds as many rules as you like, for color and for labels. This one colors trays by fill and conduits by their
pulls. It gives each stretch of tray between two
branches its own label, and the conduits one for the whole system:

```pycon
>>> from ictdesign.draw.label_rules import LabelRule
>>> from ictdesign.draw.styles import (
...     Graduated,
...     Material,
...     Range,
...     Rule,
...     RuleBased,
...     StyleSheet,
...     apply_style,
...     dumps_style,
... )
>>> # One color for the plan, and one for the 3D view
>>> def colored(fill, solid):
...     return Style(fill=fill, material=Material(solid))
>>> # A style sheet: rules for color, and rules for labels
>>> review = StyleSheet(
...     "Pathway review",
...     renderers=(
...         # Color each ladder tray by how full it is
...         Graduated(
...             "fill",
...             "fill_pct",
...             (
...                 Range(None, 25, colored("#8ce99a", "#8ce99a"), "under 25 %"),
...                 Range(25, 50, colored("#ffc078", "#ffa94d"), "25 to 50 %"),
...                 Range(50, None, colored("#ffc9c9", "#e03131"), "over 50 %"),
...             ),
...             applies="carrier = 'ladder' and part <> 'support'",
...         ),
...         # Color a conduit red when a pull has too many bends
...         RuleBased(
...             "pulls",
...             (
...                 Rule(
...                     "over",
...                     colored("#ffa8a8", "#e03131"),
...                     "carrier = 'conduit' and pull_status <> 'ok'",
...                 ),
...             ),
...         ),
...     ),
...     labels=(
...         LabelRule(
...             "trays",
...             # An expression: names are columns of the table, and || joins text
...             "pathway || ': ' || cables || ' cables, ' || round(fill_pct) || ' %'",
...             when="part = 'segment' and carrier = 'ladder' and cables > 0",
...             # One label for each stretch of tray that carries cables
...             per="stretch",
...         ),
...         LabelRule(
...             "conduits",
...             "system || ': ' || pull_bends_deg || '° in a pull'",
...             when="part = 'segment' and carrier = 'conduit'",
...             # One label for the whole system
...             per="system",
...             # The label's color can follow a value too
...             color="if(pull_status = 'ok', '#1864ab', '#c92a2a')",
...             style=Style(background=TextBackground(fill="#ffffff", stroke="#868e96")),
...         ),
...         LabelRule("cabinets", "name", when="part = 'rack'", place="inside"),
...     ),
...     # Clear the drawing's own labels first
...     clear_labels=("*/labels",),
...     renderers_merge="over",
... )
>>> drawn = apply_style(plan, review, table)
```

<!-- output: drawn as style-plan.svg -->
![The plan with trays colored by fill, each labeled with its cables and its fill, and one label on the conduits](images/style-plan.svg)

## The same look after a change

Now take the conduits under the duct, without the pull boxes, and draw the model in the same style. Nobody has to remember to mark
them:

```pycon
>>> # Dip the conduits under the duct, to bring on a problem
>>> for pathway in backbone.pathways:
...     y = pathway.points[0][1]
...     _ = backbone.between((4000, y), (7000, y)).elevate(2850)
>>> from ictdesign.ifc import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> # A 3D view, without the room itself or labels
>>> def look(layout, **options):
...     model = ifc_model(layout, detail="fine", share=True)
...     model.spaces = []
...     return model_view(model, azimuth_deg=30, elevation_deg=35, labels=False, **options)
>>> # The same style sheet works in 3D
>>> flagged = look(hall, style=review, data=table_of(hall))
```

<!-- output: flagged as style-3d-flagged.svg -->
![The room in 3D: the three conduits are red and their label says 270 degrees in a pull](images/style-3d-flagged.svg)

Add the pull boxes, and the red goes away by itself:

```pycon
>>> from ictdesign.pathways.drops import PullBox
>>> # Add the pull boxes, and the red goes away by itself
>>> for number, name in enumerate(("C-A1~3", "C-A2~3", "C-A3~3"), 1):
...     hall.pathway_items.append(PullBox(f"PB-{number}", 7600, 1580 + 120 * number, name))
>>> fixed = look(hall, style=review, data=table_of(hall))
```

<!-- output: fixed as style-3d-fixed.svg -->
![The same view with pull boxes: the conduits are gray again and their label is blue](images/style-3d-fixed.svg)

## Keep it as a file

`dumps_style(review)` is a short text file. Put it with the project, and every drawing of every room can use the same rules:

```pycon
>>> # The end of the style sheet, as it is saved in a file
>>> print("\n".join(dumps_style(review).split("\n")[-6:-1]))
[[labels]]
name = "cabinets"
text = "name"
when = "part = 'rack'"
place = "inside"
```

Rules can test your own attributes too, such as a phase or a contractor. See
[Color and label a layout by rules](../../../../howto/style-rules.md), and
[style files](../../../../howto/style-files.md) for patterns, markers and effects.

---

Sources: [`draw.styles`](../../../../reference/draw/styles.md), [`draw.label_rules`](../../../../reference/draw/label_rules.md). The example is made up. Its limits are defaults
and still to be validated: check them against the code and the standard your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
