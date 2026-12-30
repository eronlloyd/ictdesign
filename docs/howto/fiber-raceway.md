---
index: 143
group: "Pathways"
summary: "the closed plastic duct that carries patch cords over cabinets: the size for a count of cords, adapters between sizes, flares and cut-in tees, an exit over each rack and what it takes, brackets, slack sections and tubes down to the racks, the parts list, an order by a maker's part numbers and the 3D model."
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

## Hold it, store slack and reach the racks

A raceway hangs from trapezes unless `held_by` names one of its own brackets: `rod-bracket` on one rod
beside it, `c-bracket` or the lower `c-bracket-low` on one rod over it, or `ladder-rack-bracket` on
cable runway right under it. `slack_at` puts a section with spools in it at a point of the run, where
cords that are too long go round in loops. Here is each of them, with the first over four cabinets:

```pycon
>>> # Four cabinets, then three raceways, each held by a different bracket
>>> store = Layout(Floor("Fiber room", rect(0, 0, 6500, 3600), ceiling_mm=3200))
>>> for i in range(4):
...     store.racks.append(PlacedRack(Rack(cabinet, name=f"C{i + 1}"), 1000 + 800 * i, 800))
>>> for name, size, width_mm, y, z, bracket, slack in (
...     ("Rods", "6x4", 152.4, 700, 2500, "rod-bracket", ((4700, 700),)),
...     ("Hooks", "12x4", 304.8, 2500, 2500, "c-bracket-low", ()),
...     ("On top", "6x4", 152.4, 3100, 2448, "ladder-rack-bracket", ()),
... ):
...     points, made = ((500, y), (5700, y)), f"generic:raceway-{size}"
...     run = Pathway(name, points, width_mm, z, product=made, held_by=bracket, slack_at=slack)
...     store.pathways.append(run)
>>> runway = Pathway("Runway", ((500, 3100), (5700, 3100)), 304.8, 2400, carrier="runway", depth_mm=38)
>>> store.pathways.append(runway)  # 38 mm deep, so its top is 10 mm under the raceway
>>> check(store)
[]
>>> held = model_view(ifc_model(store), azimuth_deg=25, elevation_deg=20, labels=False)
```

<!-- output: held as fiber-raceway-held.svg -->
![A 3D view of three yellow raceways: one on brackets with a rod beside it, whose exits send tubes down to four cabinets and whose last section has a row of spools; one in C-shaped brackets on rods; and one on top of a ladder rack](images/fiber-raceway-held.svg)

The rod goes on the side away from the exits. No maker publishes a load for these brackets, so
[`tray_supports.check`](../reference/pathways/tray_supports.md) says what each one carries, for you to
ask about:

```pycon
>>> from ictdesign.pathways import tray_supports
>>> print(tray_supports.check(store)[1].message)
Each support of Hooks carries up to 35.7 kg, and no load is published for a c-bracket-low: ask its maker.
```

A slack section is made in 6 x 4 and 12 x 4 in. Its longest loop, round all five spools, takes up
this many meters of cord:

```pycon
>>> from ictdesign.pathways.raceways import slack_loop_m, tube_length_ft
>>> slack_loop_m(5)
2.72
```

From each 2 in exit a flexible tube leads the cords to the top of the rack, and from a 4 in one two of
them. Its way is measured, and the parts list takes the shortest length sold that reaches:

```pycon
>>> from math import dist
>>> exits = [part for part in components(store) if part.tubes]
>>> # The length of the tube along its points
>>> way_mm = sum(map(dist, exits[0].tubes[0], exits[0].tubes[0][1:]))
>>> round(way_mm), tube_length_ft(way_mm)
(454, 5)
```

Under a raised floor, `post-bracket` holds a raceway on the pedestals along one side of it. A layout
does not know where the pedestals are, so give the floor to whatever draws or counts it:

```pycon
>>> from ictdesign.pathways.raceway_parts import order_list
>>> from ictdesign.pathways.underfloor import check_underfloor
>>> from ictdesign.spaces.floor import Grid
>>> from ictdesign.spaces.raised_floor import RaisedFloor
>>> floor = RaisedFloor(rect(0, 0, 3600, 2400), Grid(pitch_mm=600), height_mm=600)
>>> below = Layout(Floor("Fiber room", rect(0, 0, 3600, 2400)))
>>> below.pathways.append(
...     Pathway(
...         "Low",
...         ((0, 860), (3600, 860)),
...         152.4,
...         -250,
...         "underfloor",
...         product="generic:raceway-6x4",
...         held_by="post-bracket",
...     )
... )
>>> check_underfloor(floor, below.pathways)
[]
>>> # With the floor given, the order has a bracket for each pedestal the raceway meets
>>> [(line.quantity, line.slug) for line in order_list(below, "fiberguide", raised_floor=floor)]
[(1, '6x4-junction'), (7, '6x4-post-bracket'), (2, '6x4-straight')]
>>> model = ifc_model(below, raised_floor=floor)
>>> under = model_view(model, azimuth_deg=25, elevation_deg=-20, labels=False)
```

<!-- output: under as fiber-raceway-under.svg -->
![A raised floor seen from below: a yellow raceway between two rows of pedestals, on an arm from each pedestal of the nearer row](images/fiber-raceway-under.svg)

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
8 each generic:raceway-4x4-tube-adapter-2
16 each generic:raceway-tube-2in-5ft
```

The parts list names no maker. `order_list` turns it into one maker's part numbers, with the
straight runs cut at that maker's length: 6 ft for CommScope's FiberGuide and 10 ft for Panduit's
FiberRunner. The numbers are in [`raceway_parts.toml`](../reference/data/raceway_parts.md) and need
validation before you order:

```pycon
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
16 (no number) Flexible tube, 2 in, 5 ft long
8 (no number) Adapter from a 4 x 4 in opening to 2 in tubes, 2 of them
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

An adapter with no published length is drawn as long as its wider end is wide, and elbows up and down
are drawn alike, though the makers' differ by about 10 mm. The 24 x 4 in raceway hangs only from
trapezes. The ladder rack's own supports do not count the load of a raceway on top of it.
