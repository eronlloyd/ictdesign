---
index: 112
group: "Pathways"
summary: "name a room's trays as systems, pick their sections like a list, color the plan by system, keep routes inside one, write them to IFC as distribution systems, name their branches and edit them in place, down to one stretch."
---

# Work with a pathway system

A designer thinks of a room's trays as systems: the overhead telecom ladder, the underfloor
basket, the power tray. This recipe groups a telecom room's pathways into named systems with
[`pathways.systems`](../reference/pathways/systems.md), picks parts of a system like items of
a Python list, colors the plan by system, keeps routes inside one system, writes the systems
to IFC and edits a system in place. It builds on [Lay out a data hall](floor-plan.md), which
places the racks and pathways, and links to [Route cables through a data hall's
trays](tray-routing.md) for the cables.

## The room

Four cabinets in a row and an MDA, an overhead ladder (`Main`, with a branch `Row A`), a
basket under the raised floor and a power tray:

```pycon
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, floor_plan, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # Five racks, and trays that reach them
>>> lay = Layout(Floor("TR-2", rect(0, 0, 12000, 8000), ceiling_mm=3600))
>>> cab = rack_type("generic-cabinet-42u-600x1070")
>>> for i in range(4):
...     _ = lay.place(Rack(cab, name=f"A{i + 1}"), 3000 + i * 600, 1600)
>>> _ = lay.place(Rack(cab, name="MDA"), 9600, 5600)
>>> ladder = "generic:ladder-12x4"
>>> lay.pathways += [
...     Pathway(
...         "Main", ((1000, 2135), (9600, 2135), (9600, 6135)), 304.8, product=ladder, elevation_mm=2700
...     ),
...     Pathway("Row A", ((5000, 2135), (5000, 5000)), 304.8, product=ladder, elevation_mm=2700),
...     Pathway(
...         "Underfloor",
...         ((2000, 2450), (10050, 2450), (10050, 6135)),
...         300,
...         depth_mm=100,
...         elevation_mm=-300,
...         kind="underfloor",
...         carrier="basket",
...     ),
...     Pathway("Power", ((1000, 7400), (11000, 7400)), 304.8, elevation_mm=2700, service="power"),
... ]
```

## Make the systems

`create` names a system and its member pathways, given by name or, with `connected_to`, as
every pathway joined to one. `discover` makes a system of each connected network not yet in
one, and `check` finds members that are missing, shared by two systems, of another service or
not joined to the rest:

```pycon
>>> from ictdesign.draw import Style
>>> from ictdesign.pathways import systems as ps
>>> # Everything joined to the main tray is one system
>>> t1 = ps.create(
...     lay,
...     "T-1",
...     connected_to="Main",
...     style=Style(fill="#a5d8ff", stroke="#1971c2", width=25, opacity=0.7),
... )
>>> t1.pathway_names
('Main', 'Row A')
>>> # A second system, by the names of its pathways
>>> u1 = ps.create(
...     lay, "U-1", ["Underfloor"], style=Style(fill="#b2f2bb", stroke="#2f9e44", width=25, opacity=0.7)
... )
>>> # What belongs to no system yet
>>> [(s.name, s.pathway_names) for s in ps.discover(lay, prefix="P")]
[('P1', ('Power',))]
>>> ps.check(lay)
[]
```

## Pick sections like a list

A system is a sequence of **sections**, one for each straight run, keyed as drawings, IFC and
NetBox key them. Index, slice, key, `where` and `on` pick them; picks combine with `|`, `&`
and `-`:

```pycon
>>> # The pieces of a system, and their lengths
>>> [(s.key, round(s.length_mm)) for s in t1]
[('pathway:Main:1', 8600), ('pathway:Main:2', 4000), ('pathway:Row A:1', 2865)]
>>> # Pick the long ones, or the first and the last
>>> long = t1.where("length_mm > 4000")
>>> [s.key for s in long], [s.key for s in t1[0] | t1[-1]]
(['pathway:Main:1'], ['pathway:Main:1', 'pathway:Row A:1'])
>>> # Everything but one tray
>>> [s.key for s in t1[:] - t1.on("Main")]
['pathway:Row A:1']
```

## Color the plan by system

`style_sheet` gives a [style file](style-files.md) that draws each system in its style and any
picks highlighted over it, for `draw.styles.apply_style`. Each drawn pathway also carries
`system` and `service` in its data, so any style file can pick a system by name:

```pycon
>>> from ictdesign.draw.styles import apply_style
>>> # Color the systems, and mark the long pieces
>>> sheet = ps.style_sheet(
...     lay,
...     highlight={"long runs": (long, Style(fill="#ffc9c9", stroke="#e03131", width=50, opacity=0.7))},
... )
>>> d = apply_style(floor_plan(lay), sheet)
```

<!-- output: d as pathway-systems-plan.svg -->
![The telecom room with the overhead system T-1 in blue, its long run along the cabinets highlighted red, the underfloor system U-1 in green and the power tray as drawn by default](images/pathway-systems-plan.svg)

## Keep routes inside a system

The routing engine's graph can be limited to one system with `build(layout, system=...)`
([`routing.graph`](../reference/routing/graph.md)), so a cable that must stay on the overhead ladder
does, even where the underfloor basket is shorter:

```pycon
>>> from ictdesign.routing import build, shortest
>>> # Route in one system, then in the other, then in any
>>> for name in ("T-1", "U-1", None):
...     r = shortest(build(lay, system=name), "rack:A1", "rack:MDA")
...     print(name, sorted({e.pathway for e in r.edges}), r.length_mm)
T-1 ['Main'] 11708
U-1 ['Underfloor'] 10648
None ['Underfloor'] 10648
```

## Write the systems to IFC

Each named system is written as an `IfcDistributionSystem` that groups its segments and
fittings, beside the service systems every carrier is already in. Its `PredefinedType` comes
from its service (`COMMUNICATION` for telecom, `ELECTRICAL` for power):

```pycon
>>> from ictdesign.ifc import to_ifc
>>> # In the IFC file each one is a system too
>>> f = to_ifc(lay)
>>> for s in f.by_type("IfcDistributionSystem"):
...     print(s.Name, s.PredefinedType, sum(len(r.RelatedObjects) for r in s.IsGroupedBy))
Telecommunications COMMUNICATION 23
Electrical ELECTRICAL 3
T-1 COMMUNICATION 12
U-1 COMMUNICATION 6
P1 ELECTRICAL 3
```

See [Model a telecom room in IFC](ifc.md) for the rest of the model.

## Edit a system in place

A pick can be moved, raised, rotated, mirrored, offset, resized, copied or deleted. Pathways
that meet a moved end follow it, and raising part of a pathway splits it off (`Main~2`), so
the change of level becomes vertical bends:

```pycon
>>> # Move one tray 1.2 m
>>> _ = t1.on("Row A").move(dx_mm=1200)
>>> lay.pathways[1].points
((6200, 2135), (6200, 5000))
>>> # Lower one piece, and the tray becomes two
>>> _ = t1[1].elevate(z_mm=2400)
>>> [(w.name, w.elevation_mm) for w in lay.pathways[:3]], t1.pathway_names
([('Main', 2700), ('Main~2', 2400), ('Row A', 2700)], ('Main', 'Main~2', 'Row A'))
>>> from ictdesign.pathways.components import components
>>> # The library adds the bends to go down
>>> sorted({c.kind for c in components(lay) if "Main~2" in (c.pathway, *c.pathways)})
['segment', 'support', 'vertical-inside-bend', 'vertical-outside-bend', 'waterfall']
>>> d = apply_style(floor_plan(lay), ps.style_sheet(lay))
```

<!-- output: d as pathway-systems-edited.svg -->
![The same room after the edits: the Row A branch moved 1.2 m east and the Main drop to the MDA lowered to 2400 mm as its own piece, still blue as part of T-1](images/pathway-systems-edited.svg)

## Name the branches

Pathways often come out of an import or a sketch with names like *Tray 12*. `branch_names` suggests a name for each branch
after the pathway it leaves, numbered in the order they leave it, so `Main-B2-B1` is the first branch of the second
branch. It renames nothing. Look the names over, change any you like, and give them to `rename_pathways`:

```pycon
>>> # A main tray with branches
>>> hall = Layout(Floor("Hall", rect(0, 0, 12000, 8000)))
>>> hall.pathways += [
...     Pathway("Main", ((500, 1000), (11000, 1000)), 304.8, product=ladder),
...     Pathway("Tray 12", ((8000, 1000), (8000, 6000)), 304.8, product=ladder),
...     Pathway("Tray 9", ((3000, 1000), (3000, 6000)), 304.8, product=ladder),
...     Pathway("Tray 13", ((8000, 4000), (10500, 4000)), 304.8, product=ladder),
... ]
>>> # Name each branch by its place in the system
>>> t2 = ps.create(hall, "T-2", connected_to="Main")
>>> names = t2.branch_names()
>>> names
{'Tray 9': 'Main-B1', 'Tray 12': 'Main-B2', 'Tray 13': 'Main-B2-B1'}
>>> t2.rename_pathways(names).pathway_names
('Main', 'Main-B2', 'Main-B1', 'Main-B2-B1')
```

Everything on the layout that names one of them follows: the system, its pull boxes, the drops that come off it. All the
names change at once, so two pathways can also swap theirs. Branches are counted from the first point of the main, so
`t2.reverse("Main")` first counts them from its other end.

## Edit one stretch

A section goes from corner to corner, which in a crowded ceiling is often too much. `between` picks the stretch between any
two places on a pathway. Here the main dips for two meters, and the rest of it stays where it was:

```pycon
>>> # Lower only the part between two points
>>> _ = t2.between((4500, 1000), (6500, 1000)).elevate(2400)
>>> [(s.pathway, s.start[0], s.end[0], s.elevation_mm) for s in t2.where("elevation_mm < 2700")]
[('Main~2', 4500, 6500, 2400)]
>>> from ictdesign.ifc import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> # See the dip in 3D
>>> model = ifc_model(hall, detail="fine")
>>> model.spaces = []
>>> dipped = model_view(model, azimuth_deg=30, elevation_deg=30, labels=False)
```

<!-- output: dipped as pathway-systems-stretch.svg -->
![The tray system in 3D: the main dips 300 mm between its two branches, on vertical bends at each side](images/pathway-systems-stretch.svg)

Pull boxes on a stretch go with it.

A system with no branches can also say how many degrees its bends add up to:
[Add up the bends of a conduit run](total-bend.md).
