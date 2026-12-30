---
date: 2026-12-13T18:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: ifc-telecom-rooms
description: "The new ifc package writes a telecom room as an IFC model that validates, with the same GlobalIds on every issue, and reads models back."
tags:
  - ifc
  - spaces
  - pathways
---

# New feature: telecom rooms as IFC models

On a building project, the architect, the structural engineer and the MEP engineers each issue
a model, and the coordinator federates them to find clashes and agree on space. The ICT
designer usually issues drawings. The cable trays, cabinets and cords that fill a telecom room
reach the model late, if at all, redrawn by someone else from a PDF. The new
[`ifc`](../../reference/ifc/index.md) package writes them as an
[IFC](https://technical.buildingsmart.org/standards/ifc/) model that the rest of the team can
federate: cabinets with their panels, cable runway with its fittings and trapeze supports,
conduit, and cords connected port to port, each with the same GlobalId on every issue. It
reads models back too, both its own and an architect's.

<!-- more -->

The writer works through [IfcOpenShell](https://ifcopenshell.org/) (LGPL-3.0-or-later),
installed with `pip install "ictdesign[ifc]"`. It writes IFC4X3 Reference View files by
default, and IFC4 for tools that need it. Every file in this post passes IfcOpenShell's schema
and rule validation, buildingSMART's validation rules run locally, and opens in
[IFC Lite](https://github.com/louistrue/ifc-lite) and in Blender through IfcOpenShell's geometry.

## A telecom room

The room is a [`Layout`](../../reference/spaces/floor.md): a floor with a column, a
telecommunications room, three cabinets in a row, a 12 in runway with a branch over them, and a
power conduit along the wall. The cords between the patch panels are in a
[`Plant`](../../reference/cabling/connections.md).

```pycon
>>> from ictdesign.cabling.connections import Plant
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, Space, rect
>>> from ictdesign.spaces.rackbuild import parse
>>> # The room's floor
>>> lay = Layout(
...     Floor(
...         "TR 1.01",
...         rect(0, 0, 6000, 4500),
...         ceiling_mm=3200,
...         code="1TR",
...         keepouts=[Keepout("Column C3", rect(5500, 0, 500, 500), "column")],
...     ),
...     name="Telecom room",
... )
>>> # Make it a telecom room
>>> tr = Space("telecommunications-room", "TR-1", rect(0, 0, 6000, 4500))
>>> lay.spaces.append(tr)
>>> # Three cabinets, each with a panel
>>> racks = [
...     parse(f"rack A0{n}, generic-cabinet-42u-600x1070\nU42 PP-A0{n}-1, patch-panel-24-1u")
...     for n in (1, 2, 3)
... ]
>>> # Stand them in a row
>>> placed = lay.row(racks, (1500, 1500), facing="south", space=tr)
>>> # Two runways overhead
>>> lay.pathways += [
...     Pathway(
...         "Runway A", ((800, 2035), (5200, 2035)), product="generic:runway-12", elevation_mm=2450
...     ),
...     Pathway(
...         "Runway B", ((3000, 2035), (3000, 4200)), product="generic:runway-12", elevation_mm=2450
...     ),
...     Pathway(
...         "Feed",
...         ((200, 300), (200, 4200)),
...         product="conduit:emt-27",
...         elevation_mm=2900,
...         service="power",
...     ),
... ]
>>> # The equipment that can be cabled
>>> plant = Plant.from_racks([p.rack for p in lay.racks])
>>> # Six cords from the first cabinet to the other two
>>> for i in range(1, 7):
...     cord = plant.connect(
...         [("PP-A01-1", "front", str(i))],
...         [(f"PP-A0{2 + i % 2}-1", "front", str(i))],
...         type="cat6a",
...         label=f"PC-{i:02d}",
...     )
```

## The model

[`ifc_model`](../../reference/ifc/model.md) makes every decision of the export as plain data,
with no dependency: each element's IFC class and predefined type, its placement and shape,
its property sets and its ports. The runway is cut at the tee where the branch meets it, and
each cut gets trapeze supports at the product's span; a waterfall drops the cables into each
cabinet the runway passes over:

```pycon
>>> from collections import Counter
>>> from ictdesign.ifc.model import ifc_model
>>> # Make the building model
>>> m = ifc_model(lay, plant)
>>> # What is in it, by IFC class
>>> sorted(Counter(e.ifc_class for e in m.elements).items())
[('IfcBuildingElementProxy', 1), ('IfcCableCarrierFitting', 4), ('IfcCableCarrierSegment', 5), ('IfcCableSegment', 6), ('IfcCommunicationsAppliance', 3), ('IfcDiscreteAccessory', 10), ('IfcElementAssembly', 8), ('IfcFurniture', 3), ('IfcMember', 24)]
>>> from ictdesign.ifc.view import model_view
>>> # Draw it
>>> d = model_view(m, title="TR 1.01 as an IFC model")
```

<!-- output: d as ifc-post-room.svg -->
![The telecom room as an IFC model: three cabinets under a runway with a branch, trapeze supports, a conduit along the wall and cords between the panels](../images/ifc-post-room.svg)

The cords are swept along the routes [`spaces.routes`](../../reference/spaces/routes.md) finds
for them, up out of one cabinet, along the runway and down into the other, with a port at each
end connected to the panel's port. Each runway segment they run in carries `ICT_PathwayFill`,
the fill and load that [`pathways.components`](../../reference/pathways/components.md) works
out for the cables in it:

```pycon
>>> # One piece of the runway
>>> seg = next(e for e in m.elements if e.name == "Runway A, run 1.1")
>>> # What the model knows about its fill
>>> fill = {k: v for k, (_, v) in dict(seg.psets)["ICT_PathwayFill"]}
>>> # Cables, share filled, and the limit used
>>> fill["CableCount"], fill["Fill"], fill["FillLimit"], fill["Basis"]
(6, 0.0236, 0.5, 'TIA-569 / BICSI practice')
>>> # Weight on it, weight it can hold, and the span
>>> fill["CableLoad"], fill["WorkingLoad"], fill["SupportSpan"]
(0.357, 74.408, 1524.0)
```

## The file

[`to_ifc`](../../reference/ifc/write.md) writes it. Given the date the design is issued, the
same room gives the same bytes every time, and the header credits ictdesign.dev:

```pycon
>>> import ifcopenshell.validate
>>> from ictdesign.ifc.write import to_ifc
>>> # Turn it into an IFC file
>>> f = to_ifc(lay, plant, issued="2026-12-13")
>>> # The version of IFC
>>> f.schema_identifier, f.header.file_description.description[0]
('IFC4X3_ADD2', 'ViewDefinition [ReferenceView]')
>>> # Check it with the IFC rules
>>> log = ifcopenshell.validate.json_logger()
>>> ifcopenshell.validate.validate(f, log, express_rules=True)
>>> # An empty list: the file is valid
>>> log.statements
[]
```

## Re-issue it, and see what changed

Every GlobalId comes from a stable key for its element
([`spaces.keys`](../../reference/spaces/keys.md)): a cabinet's name, a pathway's name and run,
a cord's label. Add a fourth cabinet to the row and issue again, and every element that was
there keeps its GlobalId, so the federated model shows one new cabinet and the waterfall over it rather
than a room deleted and redrawn:

```pycon
>>> # Remember every part's ID
>>> before = {e.global_id for e in m.elements}
>>> # Add a fourth cabinet
>>> extra = parse("rack A04, generic-cabinet-42u-600x1070")
>>> placed = lay.row([extra], (3300, 1500), facing="south", space=tr)
>>> # Make the model again
>>> after = {e.global_id: e for e in ifc_model(lay, plant).elements}
>>> # All the old IDs are still there
>>> before <= set(after)
True
>>> # Only the new parts are new
>>> sorted(after[g].name for g in set(after) - before)
['A04', 'Waterfall over A04']
```

The [floor plan](../../howto/floor-plan.md) names its parts the same way: each rack, space,
keepout and pathway run carries its key as its `Meta` id and its GlobalId as `ifc_guid`, in
the SVG as `data-id` and `data-ifc-guid`. A plan and the model it was issued with can be
linked part by part, and [`draw.diff`](../../reference/draw/diff.md) pairs a plan's revisions
by the same ids:

```pycon
>>> from ictdesign.draw.parts import part_tree
>>> from ictdesign.spaces.floor import floor_plan
>>> # Draw the plan
>>> plan = floor_plan(lay)
>>> # Find a cabinet on it
>>> a01 = next(p for top in part_tree(plan) for p in top.walk() if p.id == "rack:A01")
>>> # It has the same ID as in the model
>>> dict(a01.data)["ifc_guid"] == next(e.global_id for e in m.elements if e.key == "rack:A01")
True
```

<!-- output: plan as ifc-post-plan.svg -->
![The room's floor plan after the re-issue: four cabinets under the runway, each named by the key its GlobalId comes from](../images/ifc-post-plan.svg)

## Read it back, and read the architect's

[`ifc.read`](../../reference/ifc/read.md) reads any IFC4 or IFC4X3 file into the same plain
model, in millimeters whatever units the file uses. A file the library wrote comes back as the
layout and plant it was written from, and writes again to the same bytes:

```pycon
>>> from ictdesign.ifc.read import from_ifc, to_layout
>>> # Read the IFC file back
>>> back, back_plant = to_layout(from_ifc(f))
>>> # The cabinets and the cords came along
>>> [p.rack.name for p in back.racks], [c.label for c in back_plant.cables][:3]
(['A01', 'A02', 'A03'], ['PC-01', 'PC-02', 'PC-03'])
>>> # Written again, it is the same file
>>> to_ifc(back, back_plant, issued="2026-12-13").to_string() == f.to_string()
True
```

An architect's or MEP engineer's model has none of the library's own property sets, but it has
what a layout is planned around. [`ifc.site`](../../reference/ifc/site.md) reads its rooms as
`Space`s (an L-shaped room stays L-shaped), its columns, walls, shafts, ducts and other
services as keepouts with their height ranges, and the cable trays already installed as
pathways. `pack` then finds the rows that fit in the real room, and each element keeps the
architect's GlobalId as its `source_id`, so a room renumbered in the next issue of their model
is still the same room. The [how-to](../../howto/ifc.md#plan-on-an-architects-model) does this
on a model written with plain IfcOpenShell.

## Learn more

- How-to: [Model a telecom room in IFC](../../howto/ifc.md)
- Reference: [`ifc`](../../reference/ifc/index.md), [`ifc.model`](../../reference/ifc/model.md),
  [`ifc.write`](../../reference/ifc/write.md), [`ifc.read`](../../reference/ifc/read.md),
  [`ifc.site`](../../reference/ifc/site.md), [`ifc.view`](../../reference/ifc/view.md)
- Pathway components and fill: [`pathways.components`](../../reference/pathways/components.md)
- The plan and what is next: [issue #354](https://github.com/eronlloyd/ictdesign/issues/354)
