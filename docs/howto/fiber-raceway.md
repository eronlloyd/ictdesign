---
index: 143
group: "Pathways"
summary: "the closed plastic duct that carries patch cords over cabinets: the size for a count of cords, adapters between sizes, flares and cut-in tees, an exit over each rack and what it takes, the parts list, an order by a maker's part numbers and the 3D model."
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
>>> # All the cords, then the raceway they need
>>> cords = CableLine.custom(2.0, 8 * 144, label="Cord")
>>> size = size_for([cords])
>>> size.name, round(fill_pct(size.name, [cords]), 1)
('generic:raceway-6x4', 23.4)
```

The sizes are in [`raceways.toml`](../reference/data/raceways.md), with the makers' working loads. Each figure comes from a maker's public document and needs validation.

## Run it over the cabinets

A raceway is a [`Pathway`](../reference/spaces/floor.md) with a raceway as its `product`. `fitted`
adds a cover:

```pycon
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, PlacedRack, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # Two rows of four cabinets
>>> hall = Layout(Floor("Fiber room", rect(0, 0, 6500, 5000), ceiling_mm=3300))
>>> cabinet = rack_type("generic-cabinet-42u-600x1070")
>>> for row, y in (("A", 800), ("B", 3000)):
...     for i in range(4):
...         rack = Rack(cabinet, name=f"{row}{i + 1}")
...         hall.racks.append(PlacedRack(rack, 1000 + 800 * i, y))
>>> # A raceway in a loop over them
>>> route = ((900, 1200), (5200, 1200), (5200, 3400), (900, 3400))
>>> hall.pathways.append(
...     Pathway("FR-1", route, size.width_mm, 2500, product=size.name, fitted=("cover",))
... )
>>> from ictdesign.pathways.detail import pathway_plan
>>> plan = pathway_plan(hall, title="Fiber raceway")
```

<!-- output: plan as fiber-raceway-plan.svg -->
![The room from above: a yellow raceway in a U over two rows of four cabinets, with an exit at the front edge over each cabinet and a hanger every 5 ft](images/fiber-raceway-plan.svg)

## Check the exits

Every rack under the raceway gets an exit, the smallest one made for its size unless the pathway's
`fitted` names another. In a 2 x 2 in raceway that is a *downspout*, a section open at the bottom.
Here it is a 2 in side exit, which takes 350 cords of 2 mm. Here cabinet A1 serves the whole of row B, and has too many:

```pycon
>>> from ictdesign.pathways.raceways import check
>>> from ictdesign.pathways.routing import Cable, route_cables
>>> # 144 cords from each cabinet to the one opposite
>>> trunk = CableLine.custom(2.0, 144, label="Cord")
>>> links = [Cable(f"P{i + 1}", "A1", f"B{i + 1}", trunk) for i in range(4)]
>>> routed = route_cables(hall, links)
>>> # They don't all fit through one exit
>>> for problem in check(hall, routed):
...     print(problem.message)
576 cords leave FR-1 for A1 by one exit of 51 mm, 1.6 times what it takes: use 1 of side-exit-4.
```

A 4 in exit takes twice as many:

```pycon
>>> from dataclasses import replace
>>> # Add an exit made for it, and the list is empty
>>> hall.pathways[0] = replace(hall.pathways[0], fitted=("cover", "side-exit-4"))
>>> check(hall, route_cables(hall, links))
[]
```

`check` also finds the fittings no one makes. The widest raceway has no 90 degree elbow, so its turns
take two of 45:

```pycon
>>> # A size with no 90 degree elbow is caught
>>> wide = replace(hall, pathways=[replace(hall.pathways[0], product="generic:raceway-24x4")])
>>> print(check(wide)[0].message)
FR-1 needs a 90 degree flat elbow, which is not made for generic:raceway-24x4: turn in two 45 degree elbows.
```

## Change size

A main run sheds cords as it goes, so it can get smaller, and its branches are smaller still. Sizes
join through adapters. A tee is made with a smaller branch, but not with every size. Here a 4 x 4 in
branch leaves a 12 x 4 in main, and past the last branch the main drops to 6 x 4 in:

```pycon
>>> # Three sizes, each joining the next
>>> room = Layout(Floor("Meet-me room", rect(0, 0, 9000, 4500), ceiling_mm=3300))
>>> for name, size, width_mm, points in (
...     ("Main", "12x4", 304.8, ((500, 800), (5500, 800))),
...     ("End", "6x4", 152.4, ((5500, 800), (8500, 800))),
...     ("Branch", "4x4", 101.6, ((1500, 800), (1500, 3600), (5500, 3600))),
... ):
...     run = Pathway(name, points, width_mm, 2500, product=f"generic:raceway-{size}")
...     room.pathways.append(run)
>>> from ictdesign.pathways.components import components
>>> from ictdesign.pathways.raceway_parts import piece
>>> # The fittings the library chose
>>> for part in components(room):
...     if part.kind not in ("segment", "support"):
...         print(part.product.slug, piece(part))
raceway-12x4 tee-6x4
raceway-6x4 reducer-4x4
raceway-4x4 bend-90
raceway-12x4 reducer-6x4
>>> sizes = pathway_plan(room, title="Three sizes")
```

<!-- output: sizes as fiber-raceway-sizes.svg -->
![A wide yellow raceway from above that tapers to a narrower one, with a tee whose branch tapers again to a 4 x 4 in raceway](images/fiber-raceway-sizes.svg)

No one makes a 12 x 4 in tee with a 4 x 4 in branch, so the library takes the 6 x 4 in one and puts
an adapter after it. [`raceway_parts.adapters`](../reference/pathways/raceway_parts.md) finds the way
between any two sizes.

## Split it, cut into it and end it

Two runs can also meet off each other's centerline. Where a raceway's side lines up with the side of
a wider one that ends there, a left or right adapter joins them, and a dual adapter splits a 12 x 4 in
raceway into two of 6 x 4 in side by side. `fitted` names the rest: `cut-in-tee` on a branch that is cut
into the side of a raceway already in place, and `trumpet-flare` or `end-elbow` on an end that cords
leave by.

```pycon
>>> # A run that splits in two, and a branch added later
>>> split = Layout(Floor("Meet-me room", rect(0, 0, 9000, 4500), ceiling_mm=3300))
>>> for name, size, width_mm, points, fitted in (
...     ("Main", "12x4", 304.8, ((500, 1000), (5000, 1000)), ("trumpet-flare",)),
...     ("North", "6x4", 152.4, ((5000, 865), (8000, 865)), ("end-elbow",)),
...     ("South", "6x4", 152.4, ((5000, 1135), (6500, 1135), (6500, 3400)), ("end-elbow",)),
...     ("Late", "4x4", 101.6, ((2500, 1000), (2500, 3400)), ("cut-in-tee", "trumpet-flare")),
... ):
...     product = f"generic:raceway-{size}"
...     run = Pathway(name, points, width_mm, 2500, product=product, fitted=fitted)
...     split.pathways.append(run)
>>> for part in components(split):
...     if part.kind not in ("segment", "support"):
...         print(part.product.slug, piece(part))
raceway-12x4 cut-in-tee-4x4
raceway-6x4 bend-90
raceway-12x4 reducer-6x4-dual
raceway-12x4 trumpet-flare
raceway-6x4 end-elbow
raceway-6x4 end-elbow
raceway-4x4 trumpet-flare
>>> from ictdesign.ifc import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> # See it from above
>>> parts = model_view(ifc_model(split), azimuth_deg=25, elevation_deg=35, labels=False)
```

<!-- output: parts as fiber-raceway-split.svg -->
![A 3D view of a wide yellow raceway that opens in a flare at one end and splits into two narrower ones at the other, each ending in an elbow down, with a thin branch cut into its side](images/fiber-raceway-split.svg)

The narrow ends of a dual adapter are 270 mm apart, center to center, so each 6 x 4 in raceway is
135 mm off the wide one's centerline. A left or right adapter keeps one side in line, which is half
the difference of the two widths: 76.2 mm between 12 x 4 and 6 x 4 in. A run
through a cut-in tee stays whole, so it takes one junction kit in place of three. Panduit sells no
cut-in tee, and `check(split, maker="fiberrunner")` says so.

## Order and model it

Every joint takes a junction kit, so an elbow takes two:

```pycon
>>> from ictdesign.pathways.assemblies import bom
>>> # Count the parts
>>> for quantity, unit, part, *_ in bom(hall):
...     if "raceway" in part:
...         print(quantity, unit, part)
7 each generic:raceway-6x4-straight
2 each generic:raceway-6x4-bend-90
10.039 m generic:raceway-6x4-cover-straight
8 each generic:raceway-junction
10 each generic:raceway-bracket
2 each generic:raceway-6x4-cover-bend-90
8 each generic:raceway-6x4-side-exit-4
8 each generic:raceway-exit-tube
```

The parts list names no maker. `order_list` turns it into one maker's part numbers, with the
straight runs cut at that maker's length: 6 ft for CommScope's FiberGuide and 10 ft for Panduit's
FiberRunner. The numbers are in [`raceway_parts.toml`](../reference/data/raceway_parts.md) and need
validation before you order:

```pycon
>>> from ictdesign.pathways.raceway_parts import order_list
>>> # One maker's part numbers for them
>>> for line in order_list(hall, "fiberrunner"):
...     print(line.quantity, line.number or "(no number)", line.name)
2 FRRA6X4LYL Horizontal bend 90°
2 FRRASC6LYL Cover, solid, horizontal bend 90°
5 FRHC6YL10 Cover, solid
6 FRBC6X4LYL Raceway junction kit
8 FRSPJ4X4LYL Side exit, 4 in
5 FR6X4YL10 Straight section
10 (no number) Raceway support bracket
8 (no number) Flexible tube from an exit to the rack, 5 ft
```

`check(hall, maker="fiberrunner")` finds what that maker does not make. With `expandable=True`, a run's
last piece is an expandable section where its length allows one and the maker sells it, so no straight
section is cut on site.

```pycon
>>> # The finished raceway in 3D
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

The trays can have different sizes. The planner's rows meet its backbone at tees with a smaller branch,
and where no one makes one that small, an adapter follows it.

## What it leaves out

The hangers are trapezes, as for a tray. Makers also sell brackets for a single rod, a ladder rack
or a raised floor, which are not drawn. The tube from an exit down to its rack is counted at 5 ft
and not drawn. An adapter with no published length is drawn as long as its wider end is wide.

Sections that hold slack are in the data with their part numbers, but a layout cannot place them yet.
Elbows up and down are drawn alike, though the makers' differ by about 10 mm.
