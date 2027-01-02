---
index: 405
group: "Drawings and sheets"
summary: "color and label a layout by rules on its attributes, as QGIS does: list every rack, tray, conduit, support and cable with its attributes, select by an expression, and use the same rules on plans, in 3D and in a style file."
---

# Color and label a layout by rules

In QGIS you color a layer by a rule, such as `"diameter" > 100`, and label it with an expression. The features' attributes
do the work, and the map follows when they change. A layout can be read the same way. Every rack, tray, conduit,
support and cable has attributes, a rule tests them, and the same rule works on a plan and in 3D.

- The attribute table: [`spaces.attributes`](../reference/spaces/attributes.md).
- The expressions: [`draw.expressions`](../reference/draw/expressions.md).
- Label rules: [`draw.label_rules`](../reference/draw/label_rules.md).
- Style files, which hold both kinds of rule: [style drawings and models with style files](style-files.md).

## A room to ask about

An equipment room has four cabinets, a ladder rack with a branch, and a conduit that dodges its way across:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways import systems
>>> from ictdesign.pathways.routing import Cable, route_cables
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # An empty room
>>> room = Layout(Floor("Equipment room", rect(0, 0, 9000, 6000), ceiling_mm=3600))
>>> # Four cabinets
>>> cabinet = rack_type("generic-cabinet-42u-600x1070")
>>> for name, x, y in (("A1", 1800, 1330), ("A2", 2400, 1330), ("B1", 7200, 4800), ("B2", 7800, 4800)):
...     _ = room.place(Rack(cabinet, name=name), x, y)
>>> # Two trays and a conduit
>>> ladder = "generic:ladder-12x4"
>>> room.pathways += [
...     Pathway("Main", ((1200, 1865), (7900, 1865)), 304.8, 2700, product=ladder),
...     Pathway("Row B", ((6300, 1865), (6300, 5335), (8700, 5335)), 304.8, 2700, product=ladder),
...     Pathway(
...         "C-1",
...         ((500, 4000), (3000, 4000), (3000, 5200), (5200, 5200), (5200, 3000), (8600, 3000)),
...         55.8,
...         3200,
...         product="conduit:emt-53",
...     ),
... ]
>>> # Group the trays as one system
>>> trays = systems.create(room, "Trays", ["Main", "Row B"])
>>> # Route some cables
>>> cables = route_cables(
...     room,
...     [
...         Cable("Copper", "A1", "B1", CableLine.of("cat6a", 190)),
...         Cable("Row A", "A1", "A2", CableLine.of("cat6a", 120)),
...         Cable("Backbone", "A2", "B2", CableLine.custom(14.0, 1, min_bend_radius_mm=140)),
...     ],
... )
```

## The attribute table

[`attributes`](../reference/spaces/attributes.md) gives every part of the layout a row, by its key. Give it the routed
cables, and the trays also know what is in them:

```pycon
>>> from ictdesign.spaces.attributes import attributes, where
>>> # Everything we know about every part
>>> table = attributes(room, cables=cables)
>>> # One cabinet
>>> table["rack:A1"]
{'id': 'rack:A1', 'kind': 'rack', 'part': 'rack', 'name': 'A1', 'type': 'Cabinet, 42U, 600 × 1070 mm', 'units': 42, 'height_mm': 2000.0, 'devices': 0, 'status': 'planned', 'facing': 'south', 'width_mm': 600.0, 'depth_mm': 1070.0}
>>> # One cable
>>> table["cable:Backbone"]
{'id': 'cable:Backbone', 'kind': 'cable', 'part': 'cable', 'name': 'Backbone', 'type': 'Custom 14 mm OD', 'count': 1, 'od_mm': 14.0, 'a': 'A2', 'b': 'B2', 'length_m': 10.17, 'bends': 6, 'total_bend_deg': 540, 'tightest_mm': 101, 'least_mm': 140, 'bend_risk': 'tight'}
```

`fields` lists what a rule can ask for, with the values each field takes:

```pycon
>>> from ictdesign.draw.label_rules import fields
>>> # What you can ask about
>>> known = fields(table)
>>> # The kinds of parts there are
>>> known["part"]
('bend', 'cable', 'pathway', 'rack', 'segment', 'support', 'tee', 'waterfall')
>>> # The values that occur in this room
>>> known["pull_bends_deg"], known["bend_risk"]
((360.0,), ('ok', 'tight'))
```

## Select by an expression

`where` gives the parts a condition holds for. Which pieces of tray are more than 40 % full, and which conduit
turns through more than 180 degrees between two pull points?

```pycon
>>> # Which tray parts are over 40 % full?
>>> where(table, "part = 'segment' and fill_pct > 40")
['pathway:Main:1', 'pathway:Main:1:1:s1', 'pathway:Main:1:1:s2', 'pathway:Main:1:1']
>>> # Which conduits bend too much?
>>> where(table, "part = 'segment' and pull_bends_deg > 180")
['pathway:C-1:1', 'pathway:C-1:2', 'pathway:C-1:3', 'pathway:C-1:4', 'pathway:C-1:5']
>>> # Which cables bend too tightly?
>>> where(table, "part = 'cable' and tightest_mm < least_mm")
['cable:Backbone']
```

## Color what a condition holds for

`highlight` lays a style over those parts and leaves the rest of the drawing alone. The rule for this conduit is a
condition on its bends, so it goes back to its own color once the design is put right:

```pycon
>>> from ictdesign.draw import Style, TextBackground
>>> from ictdesign.draw.styles import highlight
>>> from ictdesign.pathways.detail import pathway_plan
>>> # Draw the room
>>> plan = pathway_plan(room, radii=False)
>>> # Red for trouble
>>> red = Style(fill="#ffa8a8", stroke="#c92a2a")
>>> # Color only what matches the rule
>>> flagged = highlight(plan, "carrier = 'conduit' and pull_bends_deg > 180", red, table)
```

<!-- output: flagged as style-rules-highlight.svg -->
![A plan of the room with the conduit that has too many bends filled in red](images/style-rules-highlight.svg)

## Label by rules

A `LabelRule` says which parts get a label (`when`), what it says (`text`), and how it looks. Both are expressions, and
`||` joins text. `per` gives one label to all the parts that share a field, such as the pieces of one pathway. Each label is
placed clear of the others and of the parts, and one with no room beside its part points to it with a line:

```pycon
>>> from ictdesign.draw.label_rules import LabelRule
>>> # What to write on each tray
>>> tray = LabelRule(
...     "tray",
...     "pathway || ' · ' || round(width_mm) || ' mm · ' || fill_pct || ' % full'",
...     when="part = 'segment' and carrier = 'ladder'",
...     per="pathway",
... )
>>> # A warning, only where it is needed
>>> warning = LabelRule(
...     "too many bends",
...     "pathway || ': ' || pull_bends_deg || '° in one pull'",
...     when="part = 'segment' and pull_bends_deg > 180",
...     per="pathway",
...     style=Style(color="#c92a2a", background=TextBackground(fill="#fff5f5", stroke="#c92a2a")),
... )
>>> # A name inside each cabinet
>>> rack = LabelRule("rack", "name || '\n' || units || 'U'", when="part = 'rack'", place="inside")
```

## Keep the look in a style file

A [`StyleSheet`](../reference/draw/styles.md) holds the color rules and the label rules together. `clear_labels` takes away the
plan's own labels on those layers, and `renderers_merge="over"` keeps each part's outline where a rule only sets a fill:

```pycon
>>> from ictdesign.draw.styles import (
...     Graduated,
...     Material,
...     Range,
...     Rule,
...     RuleBased,
...     StyleSheet,
...     apply_style,
...     dumps_style,
...     loads_style,
... )
>>> # Colors and labels together, in one style
>>> review = StyleSheet(
...     "Pathway review",
...     renderers=(
...         Graduated(
...             "fill",
...             "fill_pct",
...             (
...                 Range(None, 40, Style(fill="#8ce99a", material=Material("#8ce99a")), "under 40 %"),
...                 Range(
...                     40, None, Style(fill="#ffc078", material=Material("#ffa94d")), "40 % and over"
...                 ),
...             ),
...             applies="carrier = 'ladder' and part <> 'support'",
...         ),
...         RuleBased(
...             "bends",
...             (
...                 Rule(
...                     "over 180",
...                     Style(fill="#ffa8a8", material=Material("#e03131")),
...                     "carrier = 'conduit' and pull_bends_deg > 180",
...                 ),
...             ),
...         ),
...     ),
...     labels=(tray, warning, rack),
...     clear_labels=("*/labels",),
...     renderers_merge="over",
... )
>>> # Written to a file and read back, it is the same
>>> loads_style(dumps_style(review)) == review
True
>>> # Use it on the plan
>>> styled = apply_style(plan, review, table)
```

<!-- output: styled as style-rules-plan.svg -->
![The plan with trays colored by how full they are, the conduit in red, and labels written by the rules](images/style-rules-plan.svg)

Save the text of `dumps_style(review)` as a file, and any layout can be drawn in that look. In the file, a label rule reads:

```pycon
>>> # What it looks like in the file
>>> print(dumps_style(StyleSheet("Labels", labels=(rack,))).split("\n\n")[-1].strip())
[[labels]]
name = "rack"
text = "name || '\n' || units || 'U'"
when = "part = 'rack'"
place = "inside"
```

## Label a whole system, and a long run again and again

The trays of a [pathway system](pathway-systems.md) share one label with `per="system"`, and the `system_` fields say what
the whole of it comes to. `repeat` labels a long part once for each such length of it, in the drawing's units, since a
reader of a large plan sees only the part of the sheet they are at:

```pycon
>>> from ictdesign.draw.label_rules import place
>>> # One label for all the trays of a system
>>> whole = LabelRule(
...     "system",
...     "system || ' · ' || round(system_length_m, 1) || ' m'",
...     when="part = 'segment' and carrier = 'ladder'",
...     per="system",
...     style=Style(color="#1971c2"),
... )
>>> # The conduit's size, every 3 m of it
>>> often = LabelRule(
...     "size",
...     "pathway || ' · ' || width_mm || ' mm'",
...     when="carrier = 'conduit'",
...     per="pathway",
...     repeat=3000,
... )
>>> bare = apply_style(plan, StyleSheet("No labels", clear_labels=("*/labels",)))
>>> repeated, placed = place(bare, [whole, often], data=table)
>>> # Nothing was left out for want of room
>>> placed.unplaced
()
```

<!-- output: repeated as style-rules-repeat.svg -->
![The plan with one label for both trays and the conduit's size on each long stretch of it](images/style-rules-repeat.svg)

`System.label` and `RoutedCable.label` put a single label on a drawing, and take a rule too, where a
[format string](total-bend.md) isn't enough:

```pycon
>>> # A cable's own label, red if a bend is too tight
>>> bend_note = LabelRule(
...     "bends",
...     "name || ': ' || bends || ' bends, ' || total_bend_deg || '°'",
...     color="if(bend_risk = 'ok', '#1971c2', '#c92a2a')",
... )
>>> noted = cables.cables[2].label(bare, bend_note)
```

<!-- output: noted as style-rules-cable.svg -->
![The plan with a label beside one cable that gives its bends](images/style-rules-cable.svg)

## Change the plan's own labels

What a plan writes by itself is there as rules too, in the built-in style `plan-labels`. Each rule has the name of the
label it stands for. `relabeled` puts your rule in its place, and `off` drops one:

```pycon
>>> from ictdesign.draw.styles import builtin_style
>>> own = builtin_style("plan-labels")
>>> [r.name for r in own.labels]
['rack-label', 'space-label', 'keepout-label', 'pathway-label']
>>> # The cabinets with their size, and no labels on the pathways
>>> sized = own.relabeled(
...     LabelRule("rack-label", "name || '\n' || units || 'U'", when="part = 'rack'", place="inside"),
...     off=["pathway-label"],
... )
>>> changed = apply_style(plan, sized, table)
```

<!-- output: changed as style-rules-own.svg -->
![The plan with each cabinet's name and height in rack units beside it, and no labels on the trays and the conduit](images/style-rules-own.svg)

To turn a label off and leave the others exactly where the plan put them, name it in `clear_labels` alone:

```pycon
>>> quiet = apply_style(plan, StyleSheet("No pathway tags", clear_labels=("pathway-label",)))
```

<!-- output: quiet as style-rules-off.svg -->
![The plan as it draws itself, without the pathways' tags](images/style-rules-off.svg)

The tags of a [tray fill plan](tray-routing.md) are in `fill-labels`, as the rule `fill-label`.

## The same rules in 3D

`model_view` takes the same style file and the same table. The rules' `material` colors the solids, and the labels
follow the parts into the view:

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> # The same style works in 3D
>>> model = ifc_model(room, detail="fine", share=True)
>>> model.spaces = []
>>> view = model_view(model, azimuth_deg=30, elevation_deg=35, labels=False, style=review, data=table)
```

<!-- output: view as style-rules-3d.svg -->
![The room in 3D with the same colors and labels as the plan](images/style-rules-3d.svg)

An element of a model also says what its property sets say, in the library's way: `SupportSpan` of a tray is
`support_span_mm`, and `MaxWeight` of a cabinet is `max_weight_kg`. So a rule can test a model that came from
someone else's IFC file, where there is no layout to make a table from:

```pycon
>>> from ictdesign.ifc.model import element_record
>>> # What the model itself says about one cabinet
>>> kinds = {t.key: t for t in model.types}
>>> said = element_record(next(e for e in model.elements if e.name == "A1"), kinds)
>>> said["phase"], said["facing"], said["max_weight_kg"]
('new', 'south', 1000.0)
```

[`to_ifc`](../reference/ifc/write.md) takes the same `style` and `data`, so the colors are in the IFC file too.

## The same rules on an elevation

The cabinets, the devices in them, the trays and the supports on an elevation have the ids they have on the plan, so
the same table serves. A device in a rack is `equipment`:

```pycon
>>> from ictdesign.spaces.floor import RackGroup
>>> from ictdesign.spaces.hall import row_elevation
>>> from ictdesign.spaces.racks import Device, device_type
>>> # Put a switch and a server in the first row
>>> row_a = RackGroup("row-a", "Row A")
>>> for placed in room.racks[:2]:
...     placed.group = row_a
>>> room.racks[0].rack.devices.append(Device(device_type("switch-48-1u"), 40, name="SW-1"))
>>> room.racks[1].rack.devices.append(Device(device_type("server-2u"), 20, name="SRV-1"))
>>> # The table, with the devices
>>> table = attributes(room, cables=cables)
>>> where(table, "part = 'equipment' and power_w > 200")
['device:SRV-1']
>>> # Color and label the same parts
>>> heavy = StyleSheet(
...     "Power",
...     renderers=(
...         RuleBased(
...             "power",
...             (
...                 Rule(
...                     "over 200 W",
...                     Style(fill="#ffa8a8", stroke="#c92a2a"),
...                     "part = 'equipment' and power_w > 200",
...                 ),
...             ),
...         ),
...     ),
...     labels=(
...         LabelRule(
...             "power",
...             "rack || ' · ' || name || ' · ' || power_w || ' W'",
...             when="part = 'equipment'",
...             place="around",
...         ),
...     ),
...     clear_labels=("equipment/labels",),
...     renderers_merge="over",
... )
>>> front = apply_style(row_elevation(room, "row-a"), heavy, table)
```

<!-- output: front as style-rules-elevation.svg -->
![The front of row A, with the server that draws more than 200 W in red and a label with the cabinet, name and power of each device](images/style-rules-elevation.svg)

A rack that stands on no layout has a table of its own: [`rack_attributes`](../reference/spaces/attributes.md) goes with
its [elevation](../reference/spaces/racks.md).

## Bring label rules from QGIS

If a layer in QGIS has the labels you want, save its style as a `.qml` and read it with
[`read_qml`](../reference/draw/qgis.md). `rename` pairs the layer's fields with the library's, and `scale` is the scale
of your sheet, since QGIS has its text in points on paper:

```pycon
>>> from ictdesign.draw.qgis import read_qml
>>> # What QGIS saved: this much of it, for a short example
>>> qml = """<qgis version="3.34" labelsEnabled="1"><labeling type="rule-based"><rules>
...   <rule description="Steep" filter="&quot;BENDS&quot; > 180"><settings>
...     <text-style fieldName="concat(&quot;ROUTE&quot;, ': ', &quot;BENDS&quot;, '°')" isExpression="1"
...       fontFamily="Open Sans" fontSize="9" fontSizeUnit="Point" textColor="201,42,42,255"/>
...     <placement placement="2" priority="8"/></settings></rule>
...   <rule description="Long" filter="$length > 10"><settings>
...     <text-style fieldName="ROUTE"/></settings></rule>
... </rules></labeling></qgis>"""
>>> gis = read_qml(qml, scale=50, rename={"ROUTE": "pathway", "BENDS": "pull_bends_deg"})
>>> [(r.name, r.when, r.size) for r in gis.rules]
[('Steep', 'pull_bends_deg > 180', 158.75)]
>>> # What didn't carry over, and why
>>> print("\n".join(gis.notes))
Steep: the font, Open Sans
Long: left out, with the rules under it: '$length > 10': $length isn't known here.
>>> # One label a pathway, as the GIS has one line for each, and a line to it if there is no room
>>> from dataclasses import replace
>>> steep = replace(gis.rules[0], per="pathway", callout=True)
>>> from_gis = apply_style(bare, StyleSheet("From QGIS", labels=(steep,)), table)
```

<!-- output: from_gis as style-rules-qgis.svg -->
![The plan with the conduit's bends in red, as the QGIS style writes them](images/style-rules-qgis.svg)

Conditions, text, sizes, colors, halos, placement, priority and repeats carry over. Fonts, shadows and functions of a
feature's geometry don't, and `notes` says so for each rule.

## Attributes of your own

A rule can test anything you know about a part. Give `own` a row by the part's key or by its name. A name passes
to every piece of that pathway:

```pycon
>>> # Add a value of your own
>>> own = {"Row B": {"phase": 2}, "rack:B1": {"phase": 2}, "rack:B2": {"phase": 2}}
>>> # Read the values again
>>> phased = attributes(room, own=own)
>>> # Color what comes in phase 2
>>> later = highlight(plan, "phase = 2", Style(fill="#d0ebff", stroke="#1971c2"), phased)
```

<!-- output: later as style-rules-phase.svg -->
![The plan with the second phase's branch and cabinets in blue](images/style-rules-phase.svg)

## What each part can be asked

Every row has `id`, `kind` and `part`. Rules should test `part`, which is the same in every view. A field that says
nothing about a part isn't in its row, and an expression reads it as `null`, so the condition doesn't hold.

| Part | Some of its fields |
| --- | --- |
| `rack` | `name`, `type`, `role`, `status`, `units`, `width_mm`, `depth_mm`, `height_mm`, `power_w` |
| `equipment` (in a rack) | `name`, `type`, `role`, `rack`, `position_u`, `units`, `power_w`, `weight_kg` |
| `keepout` | `name`, `use`, `elevation_mm`, `top_mm` |
| `space` | `name`, `area_m2` |
| `pathway` | `name`, `system`, `service`, `carrier`, `product`, `width_mm`, `elevation_mm`, `length_m`, `total_bend_deg`, `system_length_m`, `system_bends`, `system_bend_deg` |
| `segment` | the pathway's own, and `stretch` (one name for the pieces between two branches), `length_m`, `fill_pct`, `cables`, `pull_bends_deg`, `pull_length_m`, `pull_status` |
| `bend` and other fittings | `pathway`, `angle_deg`, `radius_mm`, `joins` |
| `support` | `pathway`, `mount` |
| `outlet` | `name`, `use`, `space`, `served_from`, `type`, `mounting`, `jacks` |
| `device` (at an outlet) | `name`, `use`, `type`, `outlet`, `switch`, `space` |
| `cable` | `name`, `a`, `b`, `length_m`, `total_bend_deg`, `tightest_mm`, `least_mm`, `bend_risk` |

Pass `problems=` what a check found, and the parts it is about also have `problem` and `problem_kinds`.
