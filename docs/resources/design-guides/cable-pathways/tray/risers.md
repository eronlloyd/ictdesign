# Risers: up a wall and between floors

In a riser the cables hang. The tray no longer carries their weight on its bottom, so everything depends on what
ties them to it and what ties it to the building.

## Up a wall

Run the tray flat to the wall, turn up on a 90° inside bend, climb, and turn away again on a 90° outside bend. The
library finds the wall and fixes the riser to it with struts:

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> # A 3D view, without the room itself or labels
>>> def look(layout, azimuth_deg=30, elevation_deg=35):
...     model = ifc_model(layout, detail="fine")
...     model.spaces = []
...     return model_view(model, azimuth_deg=azimuth_deg, elevation_deg=elevation_deg, labels=False)
>>> from ictdesign.pathways.components import components
>>> from ictdesign.pathways.moves import check_moves
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> ladder = "generic:ladder-12x4"
>>> room = Layout(Floor("Shaft", rect(0, 0, 5000, 3000), ceiling_mm=4500))
>>> # Two trays that meet on two levels: the library adds the riser
>>> room.pathways += [
...     Pathway("Low", ((500, 1500), (4850, 1500)), 304.8, 300, product=ladder),
...     Pathway("High", ((4850, 1500), (7000, 1500)), 304.8, 3600, product=ladder),
... ]
>>> # The height of each support on the riser
>>> sorted(round(p.points[0][2]) for p in components(room) if p.kind == "riser-support")
[1011, 2990]
>>> check_moves(room)
[]
>>> view = look(room, 30, 20)
```

<!-- output: view as riser-wall.svg -->
![A ladder running to a wall, up it on wall struts, and away through it at the top](images/riser-wall.svg)

## Up from the floor of a telecom room

This is the riser you will draw most often. Backbone cables come up through sleeves in the floor against a wall, climb
a ladder, and turn onto the ladder over the racks. The wall behind is covered with plywood, a *backboard*, so the ladder,
the busbar and the wall-mounted equipment have something to be fastened to.

A pathway with a `foot_mm` rises from that height at its first point. This one stops 200 mm over the floor, so the
cables have room to come out of the sleeves and onto the rungs:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.sleeves import choose, place
>>> from ictdesign.spaces.backboards import Backboard, check
>>> # A telecom room with a floor slab and one wall to climb
>>> closet = Layout(
...     Floor(
...         "TR-1",
...         rect(0, 0, 3600, 2400),
...         ceiling_mm=3300,
...         keepouts=[
...             Keepout("Slab", rect(-150, 0, 3750, 2400), "slab", -200, 0),
...             Keepout("West wall", rect(-150, 0, 150, 2400), "wall", 0, 3300),
...         ],
...     )
... )
>>> # Six 20 mm backbone cables, and the floor sleeves for them, with one spare
>>> backbone = CableLine.custom(20, 6, label="Backbone")
>>> sleeves = choose("conduit:emt-103", [backbone], barrier="floor", spare_ways=1)
>>> closet.pathway_items += place(
...     sleeves, "S", (150, 1000), lines=[backbone], barrier_mm=200, elevation_mm=0
... )
>>> # Plywood along the wall, behind the ladder
>>> closet.backboards.append(Backboard("BB-1", (0, 2400), (0, 0)))
>>> closet.pathways.append(
...     Pathway(
...         "Ladder",
...         ((190, 1000), (3400, 1000)),
...         457.2,
...         2540,
...         product="generic:ladder-18x4",
...         # Start 200 mm above the floor, climb the wall, then run level at 2,540 mm
...         foot_mm=200,
...     )
... )
>>> check(closet), check_moves(closet)
([], [])
>>> view = look(closet, 50, 20)
```

<!-- output: view as telecom-room.svg -->
![Two sleeves in a floor, a ladder up a wall of plywood on two struts, and a bend onto the overhead run](images/telecom-room.svg)

What to decide, and to put on the drawing:

- **Sleeves.** Between the rails of the ladder, close to the wall, standing a little over the floor so that water stays
  out. Leave at least one empty.
- **Plywood.** Fire-retardant, or painted with fire-retardant paint. Leave the grade stamp showing for the inspector. The
  bottom commonly starts 6 in (150 mm) over the floor.
- **Struts.** They go through the plywood into the studs or the masonry. Plywood alone doesn't hold a full ladder.
- **The bend at the top.** Its radius is that of the cable that needs the widest.
- **Firestop** in every sleeve of a rated floor, the empty ones too: [Penetrations](penetrations.md).

The parts list, the plan and the checks for the board are in
[Bring cables up the wall of a telecom room](../../../../howto/telecom-room-riser.md).

## Which way do the cables face?

This decides whether anyone can work on the riser, and it is settled by the bends:

- **Coming level and turning up at the wall**, the cables end up on the side away from the wall. They face you.
- **Coming level and turning down at the wall**, they end up against the wall, where no hand reaches.
- **A tray that turns back the way it came** at the top comes out upside down. Its cables are under it.

Going down is common, from an overhead tray to a floor penetration. Then keep the riser off the wall on brackets,
so there is room behind it, or turn the tray before it reaches the wall. A riser also can't twist, so the runs above
and below must leave along the same line:

```pycon
>>> # The tray leaves the riser in another direction than it came
>>> twisted = Layout(Floor("Shaft", rect(0, 0, 5000, 5000), ceiling_mm=4500))
>>> twisted.pathways += [
...     Pathway("Low", ((500, 1500), (4000, 1500)), 304.8, 300, product=ladder),
...     Pathway("High", ((4000, 1500), (4000, 4500)), 304.8, 3600, product=ladder),
... ]
>>> for problem in check_moves(twisted):
...     print(problem.kind, problem.message)
tray-twist Low meets High side on, so the riser between them would have to twist: turn one of them on its own level first.
```

Make that turn on the level, before the riser or after it.

## Between floors

The slab needs an opening for the tray, its cables and the firestop round it. The tray above hangs from the next
slab up, and the riser is fixed at each floor:

```pycon
>>> # The slab above, with an opening for the riser
>>> opening = rect(3700, 150, 600, 500)
>>> slab = Keepout("Level 2 slab", rect(0, 0, 8000, 3000), "slab", 4000, 4200, openings=(opening,))
>>> floors = Layout(Floor("Two levels", rect(0, 0, 8000, 3000), ceiling_mm=4000, keepouts=[slab]))
>>> floors.pathways += [
...     Pathway("Level 1", ((500, 400), (4000, 400)), 304.8, 2700, product=ladder),
...     Pathway("Level 2", ((4000, 400), (7500, 400)), 304.8, 6900, product=ladder),
... ]
>>> check_moves(floors)
[]
>>> view = look(floors, 20, 12)
```

<!-- output: view as between-floors.svg -->
![A ladder rising through an opening in a slab from one level to the next](images/between-floors.svg)

Leave the opening out and the check says where the tray would hit the slab:

```pycon
>>> from dataclasses import replace
>>> # Close the opening, and the check finds the slab
>>> floors.floor.keepouts = [replace(slab, openings=())]
>>> for problem in check_moves(floors):
...     print(problem.message)
The riser of Level 1 and Level 2 passes Level 2 slab where it has no opening that clears the tray.
```

## Hold the cables

- **Tie them to the rungs**, in bundles, at the spacing the cable maker gives. Ladder is the tray for risers, because
  its rungs give something to tie to.
- **Take the weight at the top and on the way.** A cable's own weight adds up over the height. Long risers use grips or
  clamps at intervals, or a level offset every few floors that lets the cables rest.
- **Put power and telecom in risers of their own**, with a barrier or a distance between them.

What one riser weighs:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.tray import calculate
>>> # A riser's supports carry the cable's whole height
>>> cables = [CableLine.of("cat6a", 200)]
>>> per_m = calculate("nec", "ladder", 304.8, 101.6, cables).cable_weight_kg_per_m
>>> for floors_up in (1, 5, 10):
...     print(f"{floors_up} floors of 4.2 m: {per_m * 4.2 * floors_up:.0f} kg of cable")
1 floors of 4.2 m: 50 kg of cable
5 floors of 4.2 m: 250 kg of cable
10 floors of 4.2 m: 500 kg of cable
```

## Covers

Cover a riser where people or carts pass, commonly for the first 6 to 8 ft (1.8 to 2.4 m) above the floor. The code
that covers your building may ask for it.

---

Sources: [`pathways.moves`](../../../../reference/pathways/moves.md) and
[`data/support_rules.toml`](../../../../reference/data/support_rules.md) for riser supports;
ANSI/TIA-569-E for plywood backboards, in [`data/backboards.toml`](../../../../reference/data/backboards.md). The cover height is common
practice.

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
