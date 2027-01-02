---
index: 70
group: "Spaces and data halls"
summary: "cabinets, panels, a cable runway with its supports and cords connected port to port, written as an IFC4X3 file that validates, and read back."
---

# Model a telecom room in IFC

This recipe turns a telecom room into an IFC model that BIM tools open: the cabinets with their
patch panels, the cable runway and its supports, a power conduit, and patch cords connected
port to port. It writes the model as an IFC4X3 file and checks it. Then it reads the file back
into the library, reads a file from another tool and plans on an architect's model. The writer
and reader are in [`ifc`](../reference/ifc/index.md); the plan they follow is
[issue #354](https://github.com/eronlloyd/ictdesign/issues/354). Why each part maps the way it does is in the topic guide
[How the library maps to IFC](../topics/ifc.md).

IFC needs the `ifc` extra, which installs [IfcOpenShell](https://ifcopenshell.org/):

```sh
pip install "ictdesign[ifc]"
```

IfcOpenShell is LGPL-3.0-or-later. The library imports it only when it reads or writes a file
and does not ship it.

## The room

The room is a [`Layout`](../reference/spaces/floor.md) like the one in
[Lay out a data hall](floor-plan.md): a floor with a column, one telecommunications room, two
cabinets in a row and two pathways. A pathway's `product` says what is installed: here a
12 in cable runway and a 1 in EMT conduit from
[`data/pathway_components.toml`](../reference/data/index.md). The cords go in a `Plant`, from
[`cabling.connections`](../reference/cabling/connections.md).

```pycon
>>> from ictdesign.cabling.connections import Plant
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, Space, rect
>>> from ictdesign.spaces.rackbuild import parse
>>> # The room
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
>>> tr = Space("telecommunications-room", "TR-1", rect(0, 0, 6000, 4500))
>>> lay.spaces.append(tr)
>>> # Two racks, written as text
>>> a = parse(
...     "rack A01, generic-cabinet-42u-600x1070\n"
...     "U42 PP-A01-1, patch-panel-24-1u\nU41 CM-A01-1, cable-manager-1u"
... )
>>> b = parse("rack A02, generic-cabinet-42u-600x1070\nU42 PP-A02-1, patch-panel-24-1u")
>>> placed = lay.row([a, b], (1500, 1500), facing="south", space=tr)
>>> # A runway over them, and the feed to it
>>> lay.pathways += [
...     Pathway(
...         "Runway A", ((800, 2035), (4500, 2035)), product="generic:runway-12", elevation_mm=2450
...     ),
...     Pathway(
...         "Feed",
...         ((200, 300), (200, 4200)),
...         product="conduit:emt-27",
...         elevation_mm=2900,
...         service="power",
...     ),
... ]
>>> # Four cords between the two panels
>>> plant = Plant.from_racks([p.rack for p in lay.racks])
>>> for i in range(1, 5):
...     cord = plant.connect(
...         [("PP-A01-1", "front", str(i))],
...         [("PP-A02-1", "front", str(i))],
...         type="cat6a",
...         label=f"PC-{i:02d}",
...     )
```

## What is installed

A pathway on a plan is a line. [`pathways.components`](../reference/pathways/components.md)
works out the parts that go up: straight segments cut at fittings and into stock-length
sections (10 ft for cable runway), trapeze supports at most one support span apart, and a
waterfall where cables drop out of the runway into each cabinet.

```pycon
>>> from collections import Counter
>>> from ictdesign.pathways.components import components
>>> # How many parts of each kind there are
>>> sorted(Counter(c.kind for c in components(lay)).items())
[('segment', 4), ('support', 6), ('waterfall', 2)]
```

## The IFC model

[`ifc_model`](../reference/ifc/model.md) makes every decision of the export as plain data,
with no dependency. Each element has an IFC class and predefined type, a placement, a shape,
property sets and ports. Its GlobalId comes from a stable key
([`spaces.keys`](../reference/spaces/keys.md)), so the same room gets the same GlobalIds on
every run.

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> # The same design as building elements
>>> m = ifc_model(lay, plant)
>>> sorted(Counter(e.ifc_class for e in m.elements).items())
[('IfcBuildingElementProxy', 1), ('IfcCableCarrierFitting', 2), ('IfcCableCarrierSegment', 5), ('IfcCableSegment', 4), ('IfcCommunicationsAppliance', 2), ('IfcDiscreteAccessory', 9), ('IfcElementAssembly', 6), ('IfcFurniture', 2), ('IfcMember', 18)]
>>> # One piece of the runway
>>> seg = m.elements[0]
>>> seg.name, seg.predefined, seg.object_type, seg.global_id
('Runway A, run 1, section 1', 'CABLELADDERSEGMENT', 'RUNWAY', '0EHzRrEe5NUgWKdOkBs7oc')
>>> # Its systems, and how many parts are joined
>>> [s.name for s in m.systems], len(m.connections)
(['Telecommunications', 'Electrical'], 10)
```

The cabinets are `IfcFurniture` (TECHNICALCABINET) with their panels as parts, and patch panels
are `IfcCommunicationsAppliance`. The cable manager is a USERDEFINED `IfcCableCarrierSegment`
and the runway an `IfcCableCarrierSegment` (CABLELADDERSEGMENT). The supports are assemblies of
rods and a strut. Every piece also carries what it is made of
([`pathways.assemblies`](../reference/pathways/assemblies.md)): the butt splices where the
runway's two sections meet are `IfcDiscreteAccessory` parts aggregated under the second
section, and each support's nuts and anchors are counted in its `ICT_Hardware` property set.
Each cord is an `IfcCableSegment` swept along its route, with a port at each
end connected to a panel's port. Of the 9 connections, 8 are those cord ends and one joins the
runway's two sections.

Each segment the cords run in carries `ICT_PathwayFill`: how many cables, the fill against its
limit and the basis for it, and the cables' load per meter against the tray's working load at
its support span (from [`pathways.components.fill`](../reference/pathways/components.md)):

```pycon
>>> # How full the runway is, kept with the part
>>> fill = dict(dict(seg.psets)["ICT_PathwayFill"])
>>> fill["CableCount"], fill["Fill"], fill["FillLimit"], fill["Basis"]
(('IfcInteger', 4), ('IfcRatioMeasure', 0.0157), ('IfcRatioMeasure', 0.5), ('IfcLabel', 'TIA-569 / BICSI practice'))
```

[`ifc.view`](../reference/ifc/view.md) draws the model as a viewer shows it:

```pycon
>>> from ictdesign.ifc.view import model_view
>>> # See it in 3D
>>> d = model_view(m)
```

<!-- output: d as ifc-room.svg -->
![The telecom room in IFC: two cabinets, the runway on trapeze supports, the conduit and the cords](images/ifc-room.svg)

A design planned in an architect's model goes back to them as a file of its own, with none of their parts
in it: see [Give a hall's layout back to the architect](hall-ifc.md).

A raised floor and its bonding grid go in with `raised_floor` and `bonding_grid`: see
[Fit a cage onto an existing raised floor](raised-floor-retrofit.md#hand-over-a-model).

Named pathway systems (`layout.systems`) are written as `IfcDistributionSystem`s of their
own, beside these service systems: see [Work with a pathway system](pathway-systems.md#write-the-systems-to-ifc).

## The same ids on the floor plan

The [floor plan](floor-plan.md) names each rack, space, keepout and pathway run by the same key,
and carries its GlobalId as `ifc_guid` data. The model has the key itself too, in the
property set `ICT_Id`, as do [a hall's NetBox records and its list of
parts](hall-netbox.md#find-a-part-in-every-output). In the SVG they are `data-id` and `data-ifc-guid`,
so a click on a cabinet in the plan can select it in a BIM viewer, and
[`draw.diff`](../reference/draw/diff.md) groups a revision's changes by them. A run lists the
segments it is cut into, at fittings and into its sections (two here, the first one above):

```pycon
>>> from ictdesign.draw.parts import part_tree
>>> from ictdesign.spaces.floor import floor_plan
>>> # A part on the drawing knows its element in the model
>>> by_id = {p.id: dict(p.data) for top in part_tree(floor_plan(lay)) for p in top.walk()}
>>> by_id["rack:A01"]["ifc_guid"] == next(e.global_id for e in m.elements if e.key == "rack:A01")
True
>>> seg.global_id in by_id["pathway:Runway A:1"]["ifc_guid"].split()
True
```

What belongs together is in one group in every file: a rack in its row
(`PlacedRack.group`) and its room, and a pathway's runs, fittings and supports in the pathway. An
IFC file has an `IfcGroup` for each row and each pathway, and an IngeTrazo document a group with
the same name:

```pycon
>>> # Each pathway is a group of its parts
>>> [(g.name, g.object_type, len(g.members)) for g in m.groups]
[('Runway A', 'PATHWAY', 8), ('Feed', 'PATHWAY', 4)]
```

A rack with no facility ID or name is keyed by its grid location, so it gets a new GlobalId
when it moves; give it a facility ID to keep one.

## Write the file

[`to_ifc`](../reference/ifc/write.md) writes the model through IfcOpenShell as IFC4X3 (or
IFC4 with `schema="IFC4"`). Give it the date the design is issued and the file is the same,
byte for byte, every time. The header credits ictdesign.dev, and `notice` adds your own line.

```pycon
>>> from ictdesign.ifc.write import to_ifc
>>> # Make the IFC file
>>> f = to_ifc(lay, plant, issued="2026-12-13", notice="© 2026 Example Co.")
>>> f.schema_identifier
'IFC4X3_ADD2'
>>> # What the file says about itself
>>> view, credit, notice = f.header.file_description.description
>>> view, credit.rsplit(" ", 1)[0], notice
('ViewDefinition [ReferenceView]', 'Generated by ictdesign.dev', '© 2026 Example Co.')
>>> # The same design always gives the same file
>>> f.to_string() == to_ifc(lay, plant, issued="2026-12-13", notice="© 2026 Example Co.").to_string()
True
```

`write_ifc(lay, "room.ifc", plant, issued=...)` writes it to a file.

The shapes are triangle meshes and swept disks, which the IFC4.3 Reference View allows, so the
file is for coordination rather than for editing shapes. IfcOpenShell's validator checks it
against the schema and its rules:

```pycon
>>> import ifcopenshell.validate
>>> # An empty list: the file is valid
>>> log = ifcopenshell.validate.json_logger()
>>> ifcopenshell.validate.validate(f, log, express_rules=True)
>>> log.statements
[]
```

The library's own tests write a larger room and check it the same way in both schemas.
buildingSMART's validation rules and IFC Lite also pass on that room's file.

## Read it back

[`ifc.read`](../reference/ifc/read.md) reads the file back. `to_layout` rebuilds the layout and
the plant from what the writer recorded, and writing them again gives the same file:

```pycon
>>> from ictdesign.ifc.read import from_ifc, to_layout
>>> # Read it back as a design
>>> back, back_plant = to_layout(from_ifc(f))
>>> [p.rack.name for p in back.racks], [w.name for w in back.pathways]
(['A01', 'A02'], ['Runway A', 'Feed'])
>>> [c.label for c in back_plant.cables]
['PC-01', 'PC-02', 'PC-03', 'PC-04']
>>> # And write it again: nothing was lost
>>> to_ifc(
...     back, back_plant, issued="2026-12-13", notice="© 2026 Example Co."
... ).to_string() == f.to_string()
True
```

`layout_from_ifc("room.ifc")` does the same from a file on disk.

## Read a file from another tool

`from_ifc` (or `read_ifc` for a path) reads any IFC4, IFC4X3 or IFC2X3 file into the same plain
model. IFC2X3 is what Revit exports unless it is told otherwise. It reads one story, in millimeters
whatever units the file uses. It keeps each object's GlobalId as its key, so writing the model again
keeps those GlobalIds. Here is the read model of the file just written, as another tool would see it:

```pycon
>>> # Or read any file as plain elements
>>> r = from_ifc(f)
>>> r.story, r.elevation_mm, len(r.elements)
('TR 1.01', 0.0, 49)
>>> # One element, with its id and place
>>> runway = next(e for e in r.elements if e.name == "Runway A, run 1, section 1")
>>> runway.key, runway.origin
('ifc:0EHzRrEe5NUgWKdOkBs7oc', (800.0, -2035.0, 2450.0))
>>> dict(runway.psets)["ICT_Pathway"][0]
('Carrier', ('IfcLabel', 'runway'))
```

The story's frame has y running north, so a plan point 2035 mm south of the origin is at
y = −2035. Shapes come back as meshes and swept disks, and extrusions (the spaces, walls and
columns of architects' models, the trays and ducts of MEP ones) as meshes whose first face is
the profile. `read_ifc(path, kernel=True)` reads every other shape too, through IfcOpenShell's
geometry kernel.

With `whole=True` it reads every site, building and story, and what stands on each. Use it for a
building that is yours to change, such as a hut you drew yourself. Add your parts to the model and
write it again. Here a second story has a mast on it, and a cabinet is added to the first:

```pycon
>>> import ifcopenshell.api as api
>>> from ictdesign.ifc.model import Element, Geometry
>>> from ictdesign.ifc.write import model_to_ifc
>>> # A roof story with a mast, as another tool would add them
>>> roof = api.run("root.create_entity", f, ifc_class="IfcBuildingStorey", name="Roof")
>>> house = f.by_type("IfcBuilding")
>>> _ = api.run("aggregate.assign_object", f, products=[roof], relating_object=house[0])
>>> mast = api.run("root.create_entity", f, ifc_class="IfcMember", name="Mast")
>>> _ = api.run("spatial.assign_container", f, products=[mast], relating_structure=roof)
>>> # Read all of it, add a cabinet to the first story, and write it
>>> everything = from_ifc(f, whole=True)
>>> box = Geometry("box", box=(0, 0, 0, 600, 300, 900))
>>> cabinet = Element(
...     "cabinet:1", "IfcFurniture", "NOTDEFINED", "", "Tool cabinet", (100, -2900, 0), geometry=(box,)
... )
>>> everything.elements.append(cabinet)
>>> both = model_to_ifc(everything, issued="2027-01-01")
>>> [story.Name for story in both.by_type("IfcBuildingStorey")]
['TR 1.01', 'Roof']
>>> both.by_guid(mast.GlobalId).Name
'Mast'
```

The building's own objects keep their class, GlobalId, place, properties, and the openings cut
through them with the doors in those. Materials, layers, colors, grids, annotations and terrain are
not read, so they are not written either. For an architect's model, write
[your parts to a file of their own](hall-ifc.md) instead: theirs stays as it is.

## Plan on an architect's model

An architect's model has the rooms and the columns, and an MEP model the ducts and the trays
already there, but none of the library's own property sets.
[`ifc.site`](../reference/ifc/site.md) turns one into the site a layout is planned on. Here is a
small one, written with plain IfcOpenShell as another tool would write it: a telecom room 6 m
by 4 m with a column in it, in millimeters.

```pycon
>>> import ifcopenshell
>>> import ifcopenshell.api
>>> import numpy as np
>>> # A small file, as an architect's program might write it
>>> a = ifcopenshell.file(schema="IFC4X3_ADD2")
>>> def run(command, **kw):
...     return ifcopenshell.api.run(command, a, **kw)
>>> project = run("root.create_entity", ifc_class="IfcProject", name="Office")
>>> _ = run("unit.assign_unit")
>>> model = run("context.add_context", context_type="Model")
>>> body = run(
...     "context.add_context",
...     context_type="Model",
...     context_identifier="Body",
...     target_view="MODEL_VIEW",
...     parent=model,
... )
>>> level = run("root.create_entity", ifc_class="IfcBuildingStorey", name="Level 2")
>>> _ = run("aggregate.assign_object", products=[level], relating_object=project)
>>> # Adds one element with an outline and a height
>>> def add(ifc_class, name, outline, height, at_m=(0.0, 0.0, 0.0)):
...     e = run("root.create_entity", ifc_class=ifc_class, name=name)
...     m = np.identity(4)
...     m[:3, 3] = at_m
...     run("geometry.edit_object_placement", product=e, matrix=m)
...     pts = [a.create_entity("IfcCartesianPoint", p) for p in outline]
...     profile = a.create_entity(
...         "IfcArbitraryClosedProfileDef", "AREA", None, a.create_entity("IfcPolyline", pts + pts[:1])
...     )
...     rep = run(
...         "geometry.add_profile_representation", context=body, profile=profile, depth=height / 1000
...     )
...     run("geometry.assign_representation", product=e, representation=rep)
...     return e
>>> # One room, with a column in it
>>> room = add("IfcSpace", "101", [(0.0, 0.0), (6000.0, 0.0), (6000.0, 4000.0), (0.0, 4000.0)], 3000)
>>> room.LongName = "Telecom Room"
>>> _ = run("aggregate.assign_object", products=[room], relating_object=level)
>>> column = add(
...     "IfcColumn",
...     "C2",
...     [(-200.0, -200.0), (200.0, -200.0), (200.0, 200.0), (-200.0, 200.0)],
...     3000,
...     at_m=(3.0, 2.0, 0.0),
... )
>>> _ = run("spatial.assign_container", products=[column], relating_structure=level)
>>> import ifcopenshell.guid
>>> for n, e in enumerate(a.by_type("IfcRoot")):  # fixed GlobalIds, as a saved file has
...     e.GlobalId = ifcopenshell.guid.compress(f"{n + 1:032x}")
```

`site_layout` reads it into a `Layout` with no racks. The room's kind is guessed from its
names (pass `kinds={"Telecom Room": "mda"}` to say it), and the column is a keepout:

```pycon
>>> from ictdesign.ifc.site import site_layout
>>> # Read it as a room to plan in
>>> site = site_layout(from_ifc(a))
>>> [(s.kind, s.name, s.area_m2) for s in site.spaces]
[('telecommunications-room', '101', 24.0)]
>>> # The column is something to stay clear of
>>> [(k.kind, k.name, k.outline[0]) for k in site.floor.keepouts]
[('column', 'C2', (2800.0, -1800.0))]
```

The site works with the rest of the library. [`pack`](floor-plan.md) finds the rows that fit
in the real room, two runs of four cabinets either side of its column, and `planning.fit.drift` compares its rooms with a
capacity plan (`drift(plan, site, rooms={"MDA-1": site.spaces[0]})`):

```pycon
>>> from ictdesign.spaces.clearances import clearance
>>> from ictdesign.spaces.floor import pack
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # Fit rows of cabinets around it
>>> cabinet = Rack(rack_type("generic-cabinet-42u-600x1070"))
>>> rows = pack(site, cabinet, clearance=clearance("generic-cold-aisle"), space=site.spaces[0])
>>> [(r.facing, r.x0_mm, r.count) for r in rows]
[('south', 0.0, 4), ('south', 3200.0, 4)]
>>> d = floor_plan(site, candidates=rows, title="Level 2, telecom room 101")
```

<!-- output: d as ifc-site.svg -->
![The architect's telecom room as a site: two runs of four cabinet positions either side of the column](images/ifc-site.svg)

`site_from_ifc("office.ifc")` reads a file on disk with the geometry kernel on, and `space="101"`
takes [one room out of the building](one-hall.md). `building_from_ifc` reads
[every floor, with room uses and tenants](mixed-use-building.md). An existing
`IfcCableCarrierSegment` comes back as a `Pathway` along its long side, with its width, depth,
underside elevation, carrier and service, so new routes can join it. Furniture and existing
racks are left out, as the layout plans its own.

### Route cables through a hall drawn in another tool

Pass `racks=True` to read the cabinets too: each comes with its size, and its front is its shape's
own -y side, the front of a Revit family. Tray sections run on to the middle of the fittings
between them, so the trays join and
the [routing engine](tray-routing.md) can run on them. A cabinet or tray with a `Mark`
property takes it as its name. Here a row of two cabinets stands under two stacked tray tiers:

```pycon
>>> from ictdesign.ifc.write import to_ifc
>>> from ictdesign.routing import build, shortest
>>> from ictdesign.spaces.floor import Pathway
>>> from ictdesign.spaces.keys import find_rack
>>> # Two cabinets with two trays above them
>>> row = Layout(Floor("Hall 1", rect(0, 0, 9000, 5000), ceiling_mm=4000))
>>> for name, x_mm in (("MDA", 1000), ("A6", 7000)):
...     _ = row.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name=name), x_mm, 1200)
>>> for tier, z_mm in ((1, 2500), (2, 2850)):
...     tray = Pathway(f"Row A T{tier}", ((800, 1865), (8000, 1865)), 610, z_mm, carrier="ladder")
...     row.pathways.append(tray)
>>> # Read back what was written
>>> hall = site_layout(from_ifc(to_ifc(row)), racks=True)  # as if another tool had written it
>>> [(p.rack.name, p.x_mm, p.y_mm, p.facing) for p in hall.racks]
[('MDA', 1000.0, 1200.0, 'south'), ('A6', 7000.0, 1200.0, 'south')]
>>> [(w.points, w.elevation_mm) for w in hall.pathways]
[(((800.0, 1865.0), (8000.0, 1865.0)), 2500.0), (((800.0, 1865.0), (8000.0, 1865.0)), 2850.0)]
>>> # The way by each tray
>>> graph = build(hall)
>>> a, b = find_rack(hall, "MDA"), find_rack(hall, "A6")
>>> low = shortest(graph, a, b)
>>> up = shortest(graph, a, b, avoid=frozenset(e.key for e in low.edges if e.kind == "run"))
>>> f"{low.length_mm / 1000:.2f} m by tray tier 1, {up.length_mm / 1000:.2f} m by tray tier 2"
'7.47 m by tray tier 1, 8.17 m by tray tier 2'
>>> from ictdesign.routing.views import iso
>>> d = iso(graph, [low, up], title="Hall 1: MDA to A6 by each tray tier")
```

<!-- output: d as ifc-two-tiers.svg -->
![Two cabinets under two stacked trays, with one route from the MDA to A6 along the lower tray and one along the upper](images/ifc-two-tiers.svg)

Cables leave an upper tray over its edge, past the tray below, when it is as wide as that one or
wider. `find_rack` gives an imported cabinet's key, its GlobalId, from its name.
[`routing.tray_study`](tray-branches.md) and `branch_plan` take the name itself.

Trays at two levels join as well. A riser between them, or a sloping section, is no pathway of its
own: [`ifc.tray_joins`](../reference/ifc/tray_joins.md) takes the trays at its two ends on to where
it stands, and a tray that climbs at an angle keeps it as its `climb_deg`. Here a feed near the
ceiling comes down to the tray over the row:

```pycon
>>> # A feed 3.3 m up that ends over the row's tray, 2.5 m up
>>> feed = Pathway("Feed", ((5000, 4500), (5000, 1865)), 450, 3300, carrier="ladder")
>>> low = Pathway("Row A", ((800, 1865), (8000, 1865)), 610, 2500, carrier="ladder")
>>> row.pathways = [feed, low]
>>> _ = row.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name="B1"), 4700, 3300)
>>> model = from_ifc(to_ifc(row))
>>> [e.name for e in model.elements if e.name.startswith(("Riser", "Vertical"))]
['Riser, Feed and Row A', 'Vertical outside bend, Feed and Row A', 'Vertical tee, Feed and Row A']
>>> # The two trays meet in plan, where the riser was
>>> hall = site_layout(model, racks=True)
>>> [(w.points, w.elevation_mm) for w in hall.pathways]
[(((5000.0, 4500.0), (5000.0, 1865.0)), 3300.0), (((800.0, 1865.0), (8000.0, 1865.0)), 2500.0)]
>>> graph = build(hall)
>>> route = shortest(graph, find_rack(hall, "B1"), find_rack(hall, "A6"))
>>> d = iso(graph, [route], title="Hall 1: B1 to A6, down the riser")
```

<!-- output: d as ifc-tray-levels.svg -->
![A route from cabinet B1 up to the feed tray, along it, down the riser to the tray over row A and into cabinet A6](images/ifc-tray-levels.svg)

A riser that goes up to another story is left out, and one that comes up from the floor to the end
of a tray is where that tray starts (`foot_mm`).

## Re-issue after a change

A design changes after it is issued, and the coordinator reloads the new file over the old one.
Because every GlobalId comes from an element's key, an element that is still there keeps its
GlobalId, and the reload shows only what changed. Keep the model of the issued design, change
the layout, and compare the two by key. Here a third cabinet joins the row:

```pycon
>>> # Add a rack, and see what changes
>>> issued = {e.key: e for e in ifc_model(lay, plant).elements}
>>> extra = parse("rack A03, generic-cabinet-42u-600x1070\nU42 PP-A03-1, patch-panel-24-1u")
>>> placed = lay.row([extra], (2700, 1500), facing="south", space=tr)
>>> revised = {e.key: e for e in ifc_model(lay, plant).elements}
>>> # What was added, and what was removed
>>> sorted(set(revised) - set(issued)), sorted(set(issued) - set(revised))
(['device:PP-A03-1', 'rack:A03', 'waterfall:A03:Runway A'], [])
>>> # Everything else keeps its id
>>> all(revised[k].global_id == e.global_id for k, e in issued.items())
True
```

The new cabinet brings its panel and a waterfall from the runway, and nothing was removed.
Every element that was there keeps its GlobalId. One of them did change: the runway's third
support moved 10 mm along the run to clear the new waterfall, so the reload shows it moved,
not deleted and redrawn.

```pycon
>>> # The parts that changed: one support moved
>>> [k for k, e in issued.items() if k in revised and revised[k] != e]
['pathway:Runway A:1:support:3', 'pathway:Runway A:1:support:3:strut', 'pathway:Runway A:1:support:3:rod:1', 'pathway:Runway A:1:support:3:rod:2']
>>> issued["pathway:Runway A:1:support:3"].origin, revised["pathway:Runway A:1:support:3"].origin
((3165.067, -2035.0, 2450.0), (3175.0, -2035.0, 2450.0))
```

The same comparison is a revision list for the transmittal: what was added, what was removed
and what moved. Issue the revised file with its own date. For a tool that reads only IFC4, pass
`schema="IFC4"`: the GlobalIds are the same, and a predefined type that IFC4 lacks is written
as USERDEFINED with the IFC4.3 name in `ObjectType`
([`ifc.mapping`](../reference/ifc/mapping.md)):

```pycon
>>> import ifcopenshell.util.element
>>> # The same design for programs that read IFC4
>>> f4 = to_ifc(lay, plant, issued="2026-12-20", schema="IFC4")
>>> f4.schema_identifier
'IFC4'
>>> # Ids are the same in both
>>> cab = next(e for e in f4.by_type("IfcFurniture") if e.Name == "A01")
>>> cab.GlobalId == revised["rack:A01"].global_id
True
>>> # IFC4 has no cabinet type, so it is named in words
>>> cabinet_type = ifcopenshell.util.element.get_type(cab)
>>> cabinet_type.PredefinedType, cabinet_type.ElementType
('USERDEFINED', 'TECHNICALCABINET')
```

Why each part maps to the class it does, in either schema, is in
[How the library maps to IFC](../topics/ifc.md).

## Check it and discuss it

Two companion formats of IFC are in the library too. An owner's requirements for a model come as an IDS file:
[Check an IFC model against an owner's requirements](ids.md). Remarks on a model go back and forth as BCF
files: [Exchange issues about a building model](bcf.md).
