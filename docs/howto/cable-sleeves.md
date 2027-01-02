---
index: 120
group: "Pathways"
summary: "conduit sleeves and firestop devices where cables go through a wall or a floor: how many a count of cables takes with room to grow, a row of them in the wall, the openings to cut, the parts to order and the 3D model."
---

# Take cables through a wall

A cable tray or a line of J-hooks stops at a wall, and the cables go on through it in sleeves. A
sleeve is a short piece of conduit with a bushing on each end, sealed with firestop where the wall
is rated. A *firestop device* is a sleeve with the seal inside it: it closes round the cables by
itself, so a cable can be added without sealing the hole again. Some makers put several side by side
behind one plate.

[`pathways.sleeves`](../reference/pathways/sleeves.md) works out how many a count of cables takes,
places them, and lists what to order.

## How many it takes

Here 260 Cat 6A cables, 7.5 mm across, go through a wall 150 mm thick. `choose` says how many of a
product they take:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.sleeves import choose
>>> # 260 cables, 7.5 mm across
>>> cat6a = CableLine.custom(7.5, 260, label="Cat 6A")
>>> # How many each device holds, and how many devices that takes
>>> for product in ("conduit:emt-103", "sti-ez-path-33", "sti-ez-path-44", "hilti-cp-653-4in"):
...     c = choose(product, [cat6a])
...     print(f"{product:18}{c.each_holds[0]:4} each{c.ways:4} in {len(c.openings_mm)} openings")
conduit:emt-103     86 each   4 in 4 openings
sti-ez-path-33      35 each   8 in 2 openings
sti-ez-path-44      90 each   3 in 1 openings
hilti-cp-653-4in    58 each   5 in 5 openings
```

A conduit holds what its fill limit lets it, 40 % of its area for three cables or more. A device
holds what its maker's table says for that size of cable or the next one up. Where a maker gives one
count only, the count for other sizes goes by the cables' area, so ask the maker. The devices and
their sources are in [`sleeves.toml`](../reference/data/sleeves.md), and every row there needs
validation.

Leave room for the cables to come with `spare_ways`:

```pycon
>>> # Two spare for later, with the plates to hold them all
>>> grown = choose("sti-ez-path-44", [cat6a], spare_ways=2)
>>> grown.ways, grown.spare_ways, [p.part_number for p in grown.plates]
(5, 2, ['EZP544W'])
```

## Put them in the wall

`place` makes a row of sleeves, centered on a point in the wall. `facing_deg` is the way the cables
go through, `elevation_mm` the middle of the row above the floor, and `barrier_mm` the wall's
thickness:

```pycon
>>> from ictdesign.pathways.sleeves import place
>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> # Two ways through one wall, 300 mm apart in height
>>> room = Layout(Floor("Room", rect(0, 0, 4000, 3000), ceiling_mm=3000))
>>> device = choose("sti-ez-path-44", [cat6a], spare_ways=2)
>>> pipes = choose("conduit:emt-103", [cat6a], spare_ways=1)
>>> where = dict(lines=[cat6a], facing_deg=90, barrier_mm=150)
>>> room.pathway_items += place(device, "FS-1", (2000, 1500), elevation_mm=2600, **where)
>>> room.pathway_items += place(pipes, "SL-1", (2000, 1500), elevation_mm=2300, **where)
>>> from ictdesign.pathways.drops import check
>>> # An empty list: the cables fit and nothing overlaps
>>> check(room)
[]
```

`check` compares the cables in each sleeve with what it holds, and asks for a listed firestop system
in a rated wall. The openings to cut, seen square to the wall, with the plates that cover them
dashed:

```pycon
>>> from ictdesign.pathways.sleeves import openings_drawing
>>> openings = openings_drawing(room.pathway_items)
```

<!-- output: openings as sleeve-openings.svg -->
![The openings in the wall: one plate over three firestop devices side by side, and a row of round holes for the conduit sleeves](images/sleeve-openings.svg)

## Stop a tray at the wall

You don't have to work out the point and the height. `through_sleeves` cuts a tray, or a line of J-hooks, where it meets
a wall. It sizes a row of sleeves from the cables, stands it in the wall level with the tray, and starts the tray again
on the far side:

```pycon
>>> from ictdesign.pathways.transitions import through_sleeves
>>> from ictdesign.spaces.floor import Keepout, Pathway
>>> # A tray that crosses a wall between two rooms
>>> wall = Keepout("Wall", rect(3000, 0, 150, 2000), "wall", 0, 3000)
>>> rooms = Layout(Floor("Two rooms", rect(0, 0, 6000, 2000), ceiling_mm=3000, keepouts=[wall]))
>>> tray = Pathway("T-1", ((300, 1000), (5700, 1000)), 304.8, 2500, product="generic:ladder-12x4")
>>> crossing = through_sleeves(tray, wall.outline, [cat6a], "conduit:emt-103", spare_ways=1, tag="S")
>>> rooms.pathways += crossing.pathways
>>> rooms.pathway_items += crossing.sleeves
>>> for sleeve in crossing.sleeves:
...     print(sleeve.tag, sum(line.count for line in sleeve.extra), "cables")
S-1 52 cables
S-2 52 cables
S-3 52 cables
S-4 52 cables
S-5 52 cables
```

```pycon
>>> from dataclasses import replace
>>> from ictdesign.ifc import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> # Leave the rooms out, and look along the wall from above
>>> model = ifc_model(rooms)
>>> stopped = model_view(replace(model, spaces=[]), azimuth_deg=35, elevation_deg=35, labels=False)
```

<!-- output: stopped as sleeves-at-wall.svg -->
![A tray that stops short of a wall, a row of sleeves through the wall, and the tray again on the other side](images/sleeves-at-wall.svg)

The tray is in two pieces now, so it needs a bonding jumper across the gap. `check_joints` finds it:

```pycon
>>> from ictdesign.pathways.joints import check_joints
>>> for problem in check_joints(rooms):
...     print(problem.message)
T-1 and T-1 after stop short of each other: bond across the gap with a jumper.
```

## Order and model them

The sleeves are in the bill of materials. Conduit is counted by its length: the wall and 75 mm out of
each side.

```pycon
>>> from ictdesign.pathways.assemblies import bom
>>> for quantity, unit, part, *_ in bom(room):
...     print(quantity, unit, part)
5 each firestop:sti-ez-path-44
1.5 m conduit:emt-103-sleeve
1 each firestop:ezp544w
10 each conduit:emt-103-bushing
```

And they are in the building model, hollow, with their bushings and plates:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.ifc import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> # Keep only the sleeves and devices, for a close look
>>> model = ifc_model(room)
>>> parts = [e for e in model.elements if e.key.startswith("sleeve:")]
>>> closeup = model_view(
...     replace(model, spaces=[], elements=parts), azimuth_deg=25, elevation_deg=20, labels=False
... )
```

<!-- output: closeup as sleeve-model.svg -->
![A 3D view of a row of conduit sleeves with a bushing on each end, under firestop devices held between plates on both faces of the wall](images/sleeve-model.svg)

## In a rated wall

A device or a sealed sleeve keeps a wall's fire rating only as a listed system shows it: that wall,
that opening, those cables and that count of them. The listing decides, not the count here. Give
`place` `rated=True`, and `check` asks for the system until the sleeve names one. See
[`pathways.firestop`](../reference/pathways/firestop.md) for picking a system, and
[Count what a room's trays are made of](pathway-assemblies.md) for the parts of trays and conduit.
