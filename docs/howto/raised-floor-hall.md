---
index: 141
group: "Spaces and data halls"
summary: "stand a planned hall on a raised floor: the panels under every cabinet and along the way in, the tiles that need a stronger panel or more pedestals, and racking posts that go through to the slab."
---

# Put a hall plan on a raised floor

[`ictutils hall-plan`](plan-a-hall.md) finds where a hall's cabinets go.
[`planning.floor.raised`](../reference/planning/floor/raised.md) lays a raised floor under that plan and
checks it tile by tile, with the same ratings as
[Frame a raised floor and check its loads](raised-floor.md).

## Add the floor to the hall's file

Give the floor's height, its usual panel, and what each kind of cabinet weighs with everything in it:

```toml
[grid]
tile = 600

[raised_floor]
height = 600
panel = "concrete-1250"
weight_kg = {"GPU*" = 1470, "*" = 900}
```

- The tiles are those of `[grid]`, so [reserved areas](reserve-floor-areas.md) and panels share names. A
  tile's side can be text such as `"2 ft"`.
- `weight_kg` takes a cabinet's kind or name, with `*` for any letters. The first that fits counts. A
  cabinet with no weight counts as an empty one, and the plan says so.
- Every other height in the file, such as the ceiling's and the trays', is then over the panels.
- `stronger` names the panel for tiles that need more than the usual one. Leave it out for the lightest
  that will do.

The weights here are examples. Use your own cabinets', full.

## Plan the hall

Here is the example hall in Python, with that floor, racking for its trays, and a crated cabinet to bring
in:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.planning.floor.equipment import Load
>>> from ictdesign.planning.floor.hall_file import HallEquipment, example
>>> from ictdesign.planning.floor.hall_results import finish, plan, results
>>> from ictdesign.planning.floor.racking import HallRacking
>>> from ictdesign.planning.floor.raised import HallRaisedFloor
>>> from ictdesign.planning.floor.search import search
>>> # The crate that rolls in
>>> crate = Load("Crated cabinet", 1300, 1000, 2200, weight_kg=1700, side_mm=100)
>>> # A hall on a raised floor
>>> hall = replace(
...     example(),
...     raised_floor=HallRaisedFloor(600, weight_kg={"GPU*": 1470, "*": 900}),
...     racking=HallRacking(bay_cabinets=(6,), frames=("corridor",)),
...     equipment=HallEquipment(("Way in",), (crate,)),
... )
>>> # Find the layout, then plan the floor
>>> ask = hall.request()
>>> found = search(**{**ask, "keep": 1})
>>> best = finish(hall, found.designs, ask["rules"])[0]
>>> said = results(hall, ask["rules"], found, [best])
>>> # What it says about the floor
>>> for note in said["notes"][-7:-1]:
...     print("-", note)
- raised floor, 600 mm: 3,696 tiles, 2,296 of “Steel panel filled with concrete, 2,500 lb”, 1,400 of “Steel panel filled with concrete, 1,250 lb”. The heaviest pedestal puts 9.34 kN (2,100 lb) on the slab, at Q46, for the structural engineer to check.
- A stronger panel is laid at 2,296 tiles (E4, E5, E6, E7 and 2,292 more).
- More pedestals are needed under 188 tiles (E3, E8, E13, E16 and 184 more): a cabinet stands on a cut panel, or a corner has no pedestal.
- 42 racking posts stand where a pedestal's base is (Corridor 1 racking post 1-1 first): the floor's maker has to frame around them.
- 33 racking posts stand where a stringer is (Corridor 1 racking post 2-9 first): the floor's maker has to frame around them.
- Crated cabinet rolls over 302 cut panels (E2, E3, E8, E13 and 298 more), which no rating covers. Ask the floor's maker how to support them.
```

Most of the stronger panels are for the way in: half of the crate's weight may be on one wheel, and the
tiles near the door take that wheel for every cabinet. Each load of `[equipment]` is taken to go to every
cabinet it can reach.

## Look at the plan

```pycon
>>> d = plan(hall, best.design, best)
```

<!-- output: d as raised-floor-hall.svg -->
![The example hall in plan, on a grid of floor tiles with letters down the left and numbers along the top. Green tiles, which need a stronger panel, run from the way in along the corridors and the aisles in front of the cabinets; amber outlines beside the racking posts in the rows mark tiles that need more pedestals](images/raised-floor-hall.svg)

`ictutils hall-plan` writes the same plan, and prints the same notes.

## Ask about one tile

`check_floor` returns the floor itself, as [`RaisedFloor`](../reference/spaces/raised_floor.md):

```pycon
>>> # The panel at one place
>>> up = hall.check_floor(best.design.plan, best.layout)
>>> up.floor.tile_at((900, 1700)).name, up.stronger["C2"]
('C2', 'concrete-2500')
>>> # How many panels of each kind
>>> for name, count in up.floor.parts():
...     print(f"{count:,} {name}")
1,400 Steel panel filled with concrete, 1,250 lb
2,296 Steel panel filled with concrete, 2,500 lb
3,825 Pedestal, 600 mm floor
3,659 Stringer, 1219.2 mm
```

Standing still, the cabinets need far fewer of the stronger panels, only where the feet of two neighbors
share one:

```pycon
>>> # Without the crate, far fewer need to be strong
>>> still = replace(hall, equipment=None).check_floor(best.design.plan, best.layout)
>>> print(f"{len(still.stronger):,} of {len(up.stronger):,}")
602 of 2,296
```

## Racking stands on the slab

Racking posts go through the panels to the slab. The planner makes them longer by the floor's height when
it chooses their steel, and checks nothing of theirs against the panels. Each post still needs a hole,
and some land where a pedestal or a stringer is. The notes count those: move the tile grid's `start`, or
have the floor's maker frame around them.

Some older sites don't allow that: the slab can't be drilled, or the floor may not be cut. There, `footing`
puts the posts on the panels:

```pycon
>>> # Racking that stands on the panels instead
>>> legacy = replace(hall, racking=replace(hall.racking, footing="panels"))
>>> found = search(**{**legacy.request(), "keep": 1})
>>> on_panels = finish(legacy, found.designs, legacy.request()["rules"])[0]
>>> # What each post puts on them
>>> for note in results(legacy, legacy.request()["rules"], found, [on_panels])["notes"]:
...     if "racking post" in note:
...         print("-", note)
- 200 racking posts on the panels, each a load on them, 6.85 kN (1,541 lb) at most (Corridor 1 racking post 4-5). Ask the floor's maker how to fix them, and what the floor takes sideways.
- Z38: the feet of P06-SU02-GPU3, P06-SU02-GPU4 and Corridor 2 racking post 2-10 may put 13.35 kN (3,000 lb) on a panel that may fail at 11.12 kN (2,500 lb). So for 1 more.
- Corridor 1 racking post 4-4: a push of 0.20 kN (44 lb) at the top of a 600 mm pedestal turns its base with 117 N·m, over the 113 N·m it is made for, if one pedestal takes it all. Ask the floor's maker, or stand it on the slab. So for 9 more.
```

In the file that is `footing = "panels"` under `[racking]`. Each post is then one load on one panel, with
what its trays, the closed aisles and its own steel weigh, and the panel under it is made stronger where it
has to be. The second note is about two panels where a post and the feet of cabinets come together: no
panel listed here is strong enough, so stand those posts on the slab or keep the cabinets off that panel. The
last note compares the sideways push that the racking is braced for with what the maker
says turns a pedestal's base. It takes one pedestal to hold the whole push, because makers don't say how
a floor shares it, so it is a question for them and not an error. The push is 2 % of the load and holds
no earthquake. How the posts are fixed to the panels isn't checked.

## What this doesn't check

- The slab under the pedestals. The notes give the heaviest load for the structural engineer.
- What runs under the floor. Trays, airflow panels and the bonding grid come with `[underfloor]`: see
  [Plan what runs under a hall's raised floor](plan-underfloor.md).
- Earthquake bracing of the floor.

## Learn more

- [Bring racks in over a raised floor](raised-floor-access.md): ramps, and the grid's best start.
- [Stand a whole hall's trays on racking](hall-racking.md).
- [Check a hall's structural loads](structural-loads.md): the slab under it, and what hangs above.
- [Bond a raised floor](raised-floor-bonding.md).
