---
index: 132
group: "Pathways"
summary: "the closed plastic duct that carries patch cords over cabinets: the size for a count of cords, its fittings, an exit over each rack and what it takes, the parts list and the 3D model."
---

# Run patch cords in fiber raceway

Patch cords are thin and easily crushed, so over fiber cabinets they often run in a *fiber raceway*
in place of a cable tray. It is a closed plastic duct, usually yellow, sold as a kit: sections, elbows
and tees that snap together, and *exits* that clip over the side wall and let the cords down to a
rack. Nothing in it is bent tighter than 2 in.

[`pathways.raceways`](../reference/pathways/raceways.md) sizes it and checks what is special to it.
The rest works as for a [cable tray](pathway-assemblies.md).

## Pick the size

Eight cabinets each send 144 cords of 2 mm down the raceway. Makers advise filling a new one to a
quarter of its section, so that cords can be added later:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.raceways import fill_pct, size_for
>>> cords = CableLine.custom(2.0, 8 * 144, label="Cord")
>>> size = size_for([cords])
>>> size.name, round(fill_pct(size.name, [cords]), 1)
('generic:raceway-6x4', 23.4)
```

The sizes are in [`raceways.toml`](../reference/data/raceways.md), with the fittings made in each
and the makers' working loads. Each figure comes from a maker's public document and needs validation.

## Run it over the cabinets

A raceway is a [`Pathway`](../reference/spaces/floor.md) with a raceway as its `product`. `fitted`
adds a cover:

```pycon
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, PlacedRack, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> hall = Layout(Floor("Fiber room", rect(0, 0, 6500, 5000), ceiling_mm=3300))
>>> cabinet = rack_type("generic-cabinet-42u-600x1070")
>>> for row, y in (("A", 800), ("B", 3000)):
...     for i in range(4):
...         rack = Rack(cabinet, name=f"{row}{i + 1}")
...         hall.racks.append(PlacedRack(rack, 1000 + 800 * i, y))
>>> route = ((900, 1200), (5200, 1200), (5200, 3400), (900, 3400))
>>> hall.pathways.append(
...     Pathway("FR-1", route, product=size.name, elevation_mm=2500, fitted=("cover",))
... )
>>> from ictdesign.pathways.detail import pathway_plan
>>> plan = pathway_plan(hall, title="Fiber raceway")
```

<!-- output: plan as fiber-raceway-plan.svg -->
![The room from above: a yellow raceway in a U over two rows of four cabinets, with an exit at the front edge over each cabinet and a hanger every 5 ft](images/fiber-raceway-plan.svg)

## Check the exits

Every rack under the raceway gets an exit, a 2 in one unless the pathway's `fitted` names another. It
takes 350 cords of 2 mm. Here cabinet A1 serves the whole of row B, and has too many:

```pycon
>>> from ictdesign.pathways.raceways import check
>>> from ictdesign.pathways.routing import Cable, route_cables
>>> trunk = CableLine.custom(2.0, 144, label="Cord")
>>> links = [Cable(f"P{i + 1}", "A1", f"B{i + 1}", trunk) for i in range(4)]
>>> routed = route_cables(hall, links)
>>> for problem in check(hall, routed):
...     print(problem.message)
576 cords leave FR-1 for A1 by one exit of 51 mm, 1.6 times what it takes: use 1 of side-exit-4.
```

A 4 in exit takes twice as many:

```pycon
>>> from dataclasses import replace
>>> hall.pathways[0] = replace(hall.pathways[0], fitted=("cover", "side-exit-4"))
>>> check(hall, route_cables(hall, links))
[]
```

`check` also finds the fittings no one makes. The widest raceway has no 90 degree elbow, so its turns
take two of 45:

```pycon
>>> wide = replace(hall, pathways=[replace(hall.pathways[0], product="generic:raceway-24x4")])
>>> print(check(wide)[0].message)
FR-1 needs a 90 degree flat elbow, which is not made for generic:raceway-24x4: turn in two 45 degree elbows.
```

## Order and model it

Every joint takes a junction kit, so an elbow takes two:

```pycon
>>> from ictdesign.pathways.assemblies import bom
>>> for quantity, unit, part, *_ in bom(hall):
...     if "raceway" in part:
...         print(quantity, unit, part)
8 each generic:raceway-6x4-straight
2 each generic:raceway-6x4-bend-90
10.292 m generic:raceway-6x4-cover-straight
9 each generic:raceway-junction
10 each generic:raceway-bracket
2 each generic:raceway-6x4-cover-bend-90
8 each generic:raceway-6x4-side-exit-4
8 each generic:raceway-exit-tube
```

```pycon
>>> from ictdesign.ifc import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> view = model_view(ifc_model(hall), azimuth_deg=25, elevation_deg=30, labels=False)
```

<!-- output: view as fiber-raceway-model.svg -->
![A 3D view of two rows of cabinets with a covered yellow raceway over them in a U, hung on trapezes, and a square exit clipped over its side above each cabinet](images/fiber-raceway-model.svg)

## In the hall planner

[The hall planner](plan-a-hall.md) lays fiber raceway in place of wire basket when the hall's file asks
for it, and says which of its elbows are not made:

```toml
[trays]
carrier = "raceway"
row_in = [12, 4]
backbone_in = [24, 4]
cross_in = [24, 4]
```

## What it leaves out

The hangers are trapezes, as for a tray. Makers also sell brackets for a single rod, a ladder rack
or a raised floor, which are not drawn. The tube from an exit down to its rack is counted at 5 ft
and not drawn. Straight sections that hold slack, and exits built into a section, are not in the
data yet.
