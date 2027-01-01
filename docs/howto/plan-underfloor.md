---
index: 156
group: "Spaces and data halls"
summary: "plan a hall with some or all of its cables under the raised floor: trays between the pedestals, an opening at every cabinet, airflow panels for its heat, and the bonding grid."
---

# Plan what runs under a hall's raised floor

[`ictutils hall-plan`](plan-a-hall.md) lays its trays overhead unless you say otherwise. One table in the
hall's file puts some or all of the cables under [the raised floor](raised-floor-hall.md) instead, and adds
the airflow panels and the bonding grid.

[`planning.floor.underfloor`](../reference/planning/floor/underfloor.md) does the work.

## Say what goes below

`[underfloor]` needs a `[raised_floor]` in the same file:

```toml
[raised_floor]
height = 600
weight_kg = {"GPU*" = 1470, "*" = 900}

[underfloor]
cables = ["MPO trunk"]
heat_kw = {"GPU*" = 10, "*" = 5}
busbar_mm = [300, 300]
```

- `cables` names assemblies or fabrics, with `*` for any letters. `["*"]` puts every cable below and lays
  no trays overhead. `[]` leaves them all overhead, and still lays the airflow panels and the grid.
- `heat_kw` is what each kind of cabinet gives to the air. Leave out what liquid takes. Leave the line out
  and no airflow panels are laid.
- `busbar_mm` is where the room's bonding busbar is. The grid gets two ties to it.
- `row_in`, `backbone_in` and `cross_in` are the trays' widths and depths. They are 18 by 6 in when left
  out, because a 24 in tray doesn't fit between two pedestals 600 mm apart.

The heat here is an example. Use your own cabinets'.

## Plan the hall

Here is the example hall in Python, with its trunks below and its cords overhead:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.hall_results import finish, plan, results
>>> from ictdesign.planning.floor.raised import HallRaisedFloor
>>> from ictdesign.planning.floor.search import search
>>> from ictdesign.planning.floor.underfloor import HallUnderfloor
>>> # Put the trunks and the busbars under the floor
>>> hall = replace(
...     example(),
...     raised_floor=HallRaisedFloor(600, weight_kg={"GPU*": 1470, "*": 900}),
...     underfloor=HallUnderfloor(
...         cables=("MPO trunk",), heat_kw={"GPU*": 10, "*": 5}, busbar_mm=(300, 300)
...     ),
... )
>>> # Find the layout, then plan the underfloor
>>> ask = hall.request()
>>> found = search(**{**ask, "keep": 1})
>>> best = finish(hall, found.designs, ask["rules"])[0]
>>> said = results(hall, ask["rules"], found, [best])
>>> # What it says about the space down there
>>> for note in said["notes"][-5:-1]:
...     print("-", note)
- under the floor, 348 m of tray between the pedestals, and 48 openings for cables. Brackets on the pedestals would carry up to 0.59 kN (132 lb) each, with every tray at its rated load.
- airflow panels: 265 of “Directional aluminum grate, 60% open, 1,500 lb”. At 12.5 Pa the cooling units supply 933,338 m³/h, 48,238 of it through the joints and openings.
- bonding grid: 1,172 m of 6 AWG copper on 264 clamps.
- Air along x has the room of a clear height of 420 mm under the floor: Corridor 2 underfloor backbone tray, Row 3 underfloor tray, Row 4 underfloor tray, Row 7 underfloor tray and 13 more take up 19.9 % of it at x = 29700 mm. The advice is 610 mm. So for 1 more.
```

Every tray runs down the middle of a line of tiles, so it passes between the pedestals. The search counts
its fill and the length of its cables as it does overhead.

The last note is a warning. Trays and air share the space under the floor, and this floor is lower than
the [24 in of clear height](raised-floor-airflow.md) that the advice asks for.

## Look at the plan

```pycon
>>> d = plan(hall, best.design, best)
```

<!-- output: d as plan-underfloor.svg -->
![The example hall in plan. Trays, shaded blue by how full they are, run over and under each row of cabinets and join along two corridors, green lines of the bonding grid cross the whole room, and airflow panels, drawn as blue slots, lie in front of the cabinets in the cold aisles](images/plan-underfloor.svg)

Blue slots are airflow panels, and green lines the bonding grid. No airflow panel lies over a tray. A row
that faces no other row has its panels in the two tiles in front of it.

`ictutils hall-plan` draws the same plan, and adds what it found to `results.json`:

```pycon
>>> import json
>>> # The same as numbers
>>> print(json.dumps(said["underfloor"], indent=2))
{
  "trays": 28,
  "tray_m": 347.8,
  "openings": 48,
  "bracket_kn": 0.588,
  "airflow": {
    "pressure_pa": 12.5,
    "panels": 265,
    "supply_m3_per_h": 933338,
    "short": []
  },
  "bonding_grid": {
    "size": "6 AWG",
    "length_m": 1172.0,
    "clamps": 264
  },
  "ok": true
}
```

## Leave room for the racking's posts

[Racking](hall-racking.md) stands on the slab, so its posts go down through the same tiles as the trays.
Some rows have no room for both:

```pycon
>>> from ictdesign.planning.floor.racking import HallRacking
>>> # Posts for the overhead trays go through the floor too
>>> racked = replace(hall, racking=HallRacking(bay_cabinets=(6,), frames=("corridor",)))
>>> up = finish(racked, search(**{**racked.request(), "keep": 1}).designs, ask["rules"])[0]
>>> # Some of them hit the underfloor trays
>>> wrong = [p.message for p in up.under.problems if p.severity == "error"]
>>> len(wrong), wrong[0]
(8, 'Row 13 underfloor tray: Corridor 1 racking post 1-6, Corridor 1 racking post 2-6 and 1 more go through it to the slab. Try a narrower tray.')
```

A narrower row tray fits beside the posts, and still holds the trunks:

```pycon
>>> # Two smaller trays leave room for the posts
>>> narrow = replace(racked, underfloor=replace(racked.underfloor, row_in=(12, 6)))
>>> up = finish(narrow, search(**{**narrow.request(), "keep": 1}).designs, ask["rules"])[0]
>>> up.under.ok, len(up.design.plan.pods)
(True, 8)
```

## List the parts

The bill of materials has the floor, the trays and the grid. `ictutils hall-plan --model` writes it with
the building model, which has them too:

```pycon
>>> from ictdesign.planning.floor.hall_parts import materials
>>> # Some of the parts to order
>>> for quantity, unit, _, name, *_ in materials(best):
...     if any(word in name for word in ("Pedestal", "aluminum", "18 x 6 in", "copper")):
...         print(f"{quantity:,} {unit}: {name}")
145 each: Straight section, basket tray 18 x 6 in
265 each: Directional aluminum grate, 60% open, 1,500 lb
3,825 each: Pedestal, 600 mm floor
1,584.6 m: Conductor, 6 AWG copper
4.6 m: Conductor, 1/0 AWG copper
264 each: Pedestal clamp for two conductors
```

## What this doesn't check

- Whether the pedestals take the trays as well as the cabinets. The notes give the heaviest load on a
  bracket: ask the floor's maker.
- How the air moves. Each airflow panel gives its rated air for the pressure under the floor, and nothing
  is simulated.

## Learn more

- [Power and cool a hall from under its floor](power-and-cool-from-below.md): pipes, busways and power trays there
  too, with a hose or whip up to each cabinet.
- [Run trays under a raised floor](underfloor-pathways.md): the same trays laid by hand.
- [Put a hall plan on a raised floor](raised-floor-hall.md): the panels under the cabinets and the way in.
- [Cool a room through a raised floor](raised-floor-airflow.md).
- [Bond a raised floor](raised-floor-bonding.md).
- [Work on a raised floor in a live room](raised-floor-work.md): the order of work for a later phase.
- [Fit a cage onto an existing raised floor](raised-floor-retrofit.md).
