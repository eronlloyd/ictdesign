---
index: 169
group: "Pathways"
summary: "the common telecom room entrance: cables come through sleeves in the floor, up a ladder fixed through a plywood backboard, and onto the overhead ladder: the sleeves, the board, the ladder, the checks, the plan, the 3D model and the parts."
---

# Bring cables up the wall of a telecom room

In many telecom rooms the backbone cables come from below. They rise through sleeves in the floor, go up the wall
on a ladder, and turn onto the ladder over the racks. The wall behind is covered with plywood, so the ladder, the
busbar and the wall-mounted equipment have something to be fastened to.

This guide builds that corner of a room: [`pathways.sleeves`](../reference/pathways/sleeves.md) for the holes in the
floor, [`spaces.backboards`](../reference/spaces/backboards.md) for the plywood and a
[`Pathway`](../reference/spaces/floor.md) that starts at the floor.

## Start with the room and its sleeves

The slab and the west wall are keepouts, so they show in the 3D model. Six backbone cables, 20 mm across, come up
through the floor against that wall:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.sleeves import choose, place
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, rect
>>> # The floor slab and the wall
>>> slab = Keepout("Slab", rect(-150, 0, 3750, 2400), "slab", -200, 0)
>>> wall = Keepout("West wall", rect(-150, 0, 150, 2400), "wall", 0, 3300)
>>> # The room
>>> room = Layout(Floor("TR-1", rect(0, 0, 3600, 2400), ceiling_mm=3300, keepouts=[slab, wall]))
>>> # The cables that come up from below
>>> backbone = CableLine.custom(20, 6, label="Backbone")
>>> # How many sleeves do they need?
>>> choice = choose("conduit:emt-103", [backbone], barrier="floor", spare_ways=1)
>>> # Two, one of them spare
>>> choice.ways, choice.each_holds
(2, (12,))
>>> # Put the sleeves in the floor
>>> room.pathway_items += place(
...     choice, "S", (150, 1000), lines=[backbone], barrier_mm=200, elevation_mm=0
... )
```

One sleeve would do, and a second waits for the cables to come.

## Put up the plywood

A board runs along a wall from one point to another, with the room on the right as you walk. It starts 6 in over the
floor and stands one sheet high unless you say otherwise:

```pycon
>>> from ictdesign.spaces.backboards import Backboard
>>> # Plywood on the wall
>>> board = Backboard("BB-1", (0, 2400), (0, 0))
>>> room.backboards.append(board)
>>> # Two sheets, from 152 mm to 2,591 mm up
>>> board.sheets, round(board.low_mm), round(board.low_mm + board.high_mm)
(2, 152, 2591)
```

The plywood is fire-retardant unless you say it isn't. `painted=True` says it gets two coats of fire-retardant paint,
and `stamp_visible=False` that the paint covers the grade stamp.

## Bring the ladder up from the floor

A pathway with a `foot_mm` rises at its first point: from that height, up the wall, round a vertical bend and onto its
run. This one stops 200 mm over the floor, which leaves the cables room to come out of the sleeves and onto the rungs:

```pycon
>>> from ictdesign.spaces.floor import Pathway
>>> # A ladder from the sleeves, up the wall and over the room
>>> room.pathways.append(
...     Pathway(
...         "Ladder",
...         ((190, 1000), (3400, 1000)),
...         457.2,
...         2540,
...         product="generic:ladder-18x4",
...         foot_mm=200,
...     )
... )
>>> from ictdesign.pathways.components import components
>>> # The parts it is made of
>>> for part in components(room):
...     print(part.kind, *[round(v) for v in part.points[0]])
segment 546 1000 2540
support 850 1000 3300
support 3095 1000 3300
riser 190 1000 200
vertical-outside-bend 190 1000 2540
riser-support 190 1000 505
riser-support 190 1000 1930
```

The riser has its own supports: struts fixed to the wall through the board.

## See it

```pycon
>>> from ictdesign.ifc import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> # Make a 3D model
>>> model = ifc_model(room, detail="fine")
>>> # Leave the room's shape out, to see inside
>>> model.spaces.clear()
>>> corner = model_view(model, azimuth_deg=50, elevation_deg=20, labels=False)
```

<!-- output: corner as telecom-room-riser.svg -->
![Two sleeves in a floor, a ladder up a wall of plywood on two struts, and a bend onto the overhead run](images/telecom-room-riser.svg)

On the plan the riser is a crossed box against the wall, with the board behind it:

```pycon
>>> from ictdesign.spaces.floor_plan import floor_plan
>>> # Draw the plan
>>> plan = floor_plan(room)
```

<!-- output: plan as telecom-room-riser-plan.svg -->
![The room's plan: the board along the west wall, two sleeves, and the ladder from its riser across the room](images/telecom-room-riser-plan.svg)

## Check it

[`backboards.check`](../reference/spaces/backboards.md) looks at the boards, and
[`check_moves`](../reference/pathways/moves.md) at the ladder:

```pycon
>>> from ictdesign.pathways.moves import check_moves
>>> from ictdesign.spaces.backboards import check
>>> # Two empty lists: nothing wrong, and it can be put in
>>> check(room), check_moves(room)
([], [])
```

Stop the board short of the ladder and leave the plywood untreated, and it says so:

```pycon
>>> from dataclasses import replace
>>> # A board that is too narrow and may burn
>>> short = replace(room, backboards=[Backboard("BB-1", (0, 2400), (0, 1200), fire_retardant=False)])
>>> for problem in check(short):
...     print(problem.kind, "·", problem.message)
backboard-fire · BB-1 is neither fire-retardant plywood nor painted with fire-retardant paint: use one or the other.
backboard-riser · The riser of Ladder is fixed to the wall at 504.8 mm, where BB-1 doesn't reach: make the board longer or higher, or move the riser onto it.
backboard-riser · The riser of Ladder is fixed to the wall at 1930.4 mm, where BB-1 doesn't reach: make the board longer or higher, or move the riser onto it.
```

## Order the parts

```pycon
>>> from ictdesign.planning.floor.quantities import quantities
>>> # What to order
>>> for line in quantities(room).lines:
...     print(f"{line.quantity:>6g} {line.unit:<5}{line.description}")
     2 each Straight section, generic:ladder-18x4
     1 each Vertical outside bend 90°, generic:ladder-18x4
   0.7 m    Conduit cut for a sleeve, conduit:emt-103
     8 each Hold-down clip (tray to support)
     1 each Splice plate kit (two plates)
     2 each Wall strut for a riser, with its anchors
 1.422 m    Strut channel, 1-5/8 x 1-5/8 in, 12 gauge, slotted
 3.405 m    Threaded rod, 3/8 in
     4 each Insulating conduit bushing, conduit:emt-103
     8 each Splice bolt, nut and washer
     4 each Beam clamp, 3/8 in rod
     8 each Hex nut, 3/8 in
     8 each Square washer, 3/8 in
     2 each Plywood, 3/4 in, fire-retardant
```

## What to confirm

- The board's thickness, height over the floor and fire treatment come from the telecommunications spaces standard,
  ANSI/TIA-569-E. Those rows of [`backboards.toml`](../reference/data/backboards.md) need validation by a person, and
  your local authority may ask for more.
- Sleeves through a rated floor need a listed firestop system. See
  [Take cables through a wall](cable-sleeves.md).
- The strut goes through the plywood into the studs or the masonry. The plywood alone doesn't hold a ladder full of
  cable. See [Hang and support cable trays](tray-supports.md).
