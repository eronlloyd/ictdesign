---
index: 148
group: "Spaces and data halls"
summary: "what a planned hall puts on its floor and roof: cabinets at rest, a rack rolling in, and full trays overhead, checked against the structural engineer's ratings or assumed ones."
---

# Check a hall's structural loads

A rack of GPUs can weigh a tonne and a half, and it has to roll to its place on a few wheels.
[`planning.structural_loads`](../reference/planning/structural_loads.md) takes a layout from
[the hall planner](plan-a-hall.md) and works out what it puts on the floor and hangs from the structure
above. It gives the structural engineer the loads, and checks them against the ratings they give back.

It doesn't design a slab or a roof. That stays with the engineer.

## What it needs

| Data | Where it goes | When left out |
|---|---|---|
| What each kind of cabinet weighs, full | `RackWeight` | All that its type is rated to hold |
| What the floor and the structure above carry | `FloorRatings` | [Assumed ratings](../reference/data/structural_loads.md), and a load over one only warns |
| The cables in the trays | `cabling` | Each tray counts with its full rated load |
| What rolls in, and its way | `routes` | Nothing is checked on the move |

## Work out the loads

Here is the planner's example hall, with its GPU cabinets taken as GB200 NVL72 racks. A rack on its mover
and a scissor lift come in by the door. The mover's 100 kg and the lift are examples: use your own.

```pycon
>>> from ictdesign.planning.floor.equipment import Load, equipment_routes
>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.search import search
>>> from ictdesign.planning.structural_loads import RackWeight, structural_loads
>>> # Start from the example hall
>>> best = search(**example().request()).best
>>> # How much one GPU rack weighs
>>> gpu = RackWeight.of_system("*-GPU*", "dgx-gb200")
>>> # What has to be moved in
>>> rack = Load("GB200 rack on its mover", 1300, 1000, 2300, gpu.weight_kg + 100, side_mm=100)
>>> lift = Load("Scissor lift", 1880, 810, 1990, 1500, side_mm=100)
>>> # The way in for each
>>> routes = [equipment_routes(best.layout, load, "Way in") for load in (rack, lift)]
>>> # Check every load on the floor
>>> found = structural_loads(best.layout, [gpu], cabling=best.cabling, routes=routes)
>>> # Each load, the floor's rating, and how much is used
>>> for c in found.checks:
...     print(f"{c.name}: {c.load_value} of {c.rating_value} {c.unit}, {c.used_pct} %")
Cabinet and half its aisles: 8.3 of 7.18 kN/m², 115.6 %
One foot of a cabinet: 3.61 of 8.9 kN, 40.6 %
One wheel on the way in: 9.63 of 8.9 kN, 108.2 %
Hung load where there is the most: 1.04 of 1.2 kN/m², 86.7 %
```

Every rating here is assumed, because nobody has given one. So what is over it is a warning, not an error:

```pycon
>>> # What is over, or wasn't known
>>> for problem in found.problems:
...     print(problem)
warning (tray): 28 trays would carry more cable than they are rated for if filled to the limit, Corridor 1 backbone tray the most: 76 kg/m in a tray rated for 45. Choose stronger trays, closer supports or a lower limit.
warning (distributed): Cabinet and half its aisles, P02-SU01-GPU1: 8.3 kN/m² is over the 7.18 kN/m² assumed for the floor. Ask the structural engineer for its rating.
warning (rolling): One wheel on the way in, GB200 rack on its mover: 9.63 kN is over the 8.9 kN assumed for the floor. Ask the structural engineer for its rating.
```

Read those as questions for the structural engineer. The first is about the trays themselves: at the
fill limit, these cables weigh more than a light basket tray is rated for.

## At rest

```pycon
>>> # The heaviest cabinet
>>> top = found.heaviest
>>> # Its weight, and how hard it presses on the floor
>>> top.weight_kg, top.footprint_kn_m2, top.with_aisles_kn_m2, top.foot_kn, found.average_kn_m2
(1471.9, 22.48, 8.3, 3.61, 3.69)
```

| Load | What it is for |
|---|---|
| On its footprint | The most a small piece of floor carries |
| With half of its aisles | A slab that spans under the rows. This is the one checked as a spread load |
| On one foot | The point load on a slab or a panel, with four level feet |
| Average over the hall | Columns and foundations, never the slab under a row |

A row beside a wall has all of the floor up to it, and no cabinet counts more than 1.5 m on either side.

## On the move

One wheel may carry half of a load as it crosses a joint, unless `wheel_share` says less. On top of that
comes the impact, 1.25 unless you give another:

```pycon
>>> # What the wheels press on the way in
>>> for m in found.moves:
...     print(f"{m.name}: {m.wheel_kn} kN on a wheel, {m.design_kn} with impact, {m.route_m} m in")
GB200 rack on its mover: 7.71 kN on a wheel, 9.63 with impact, 63.26 m in
Scissor lift: 7.35 kN on a wheel, 9.19 with impact, 63.73 m in
```

For a lift, give its weight with its rated load on the platform.

## Overhead

Trays are hung for what they may hold one day, not for the cables of the first day:

```pycon
>>> # The tray that is heaviest when full
>>> tray = max(found.overhead, key=lambda o: o.full_kg_per_m)
>>> # Its weight per meter, and the pull on each support
>>> tray.name, tray.tray_tiers, tray.cables_kg_per_m, tray.full_kg_per_m, tray.support_kn
('Corridor 1 backbone tray', 2, 39.4, 189.1, 4.89)
>>> # Everything that hangs from the ceiling
>>> found.hanging.weight_kg, found.hanging.most_kn_m2
(44423.6, 1.04)
```

The hung load is averaged over squares of 3 m, and the heaviest one is checked. The busways
of [a power plan](power-and-cooling.md) bring their own weight; give that of any other, such as
`kg_per_m={"* busway *": 15}`. Trays that stand on
[racking](hall-racking.md) hang from nothing: pass `posts=fit.posts` to check what each post puts on the
floor.

## See it on the plan

```pycon
>>> from ictdesign.planning.structural_loads import add_loads
>>> from ictdesign.spaces.floor import floor_plan
>>> # Draw the loads on the plan
>>> d = add_loads(floor_plan(best.layout, clearances=False, problems=False), found)
```

<!-- output: d as structural-loads.svg -->
![The example hall in plan, its cabinets shaded in blues by their load with half of their aisles, red lines where the rack on its mover rolls in, a purple square where the most hangs, and each load against its assumed rating below the plan](images/structural-loads.svg)

## Put the engineer's ratings in

```pycon
>>> from ictdesign.planning.structural_loads import FloorRatings
>>> # Use the engineer's own ratings
>>> ratings = FloorRatings(
...     "suspended-slab",
...     distributed_kn_m2=12,
...     concentrated_kn=9,
...     rolling_kn=9,
...     hanging_kn_m2=1.5,
...     source="Drawing S-001",
... )
>>> # Check again with them
>>> checked = structural_loads(
...     best.layout, [gpu], ratings, cabling=best.cabling, routes=routes, impact_factor=1.25
... )
>>> # Now one wheel is too heavy
>>> checked.ok, [str(p) for p in checked.problems if p.is_error]
(False, ['error (rolling): One wheel on the way in, GB200 rack on its mover: 9.63 kN is over the 9 kN the floor is rated for.'])
```

These numbers are made up. The type of floor decides which ratings govern:

| Floor | What governs |
|---|---|
| `slab-on-grade` | A foot, a post or a wheel. The ground carries the spread load, so that is advice |
| `suspended-slab` | The spread load, a foot, a post and a wheel |
| `raised-floor` | The panels under every foot and wheel, then the slab under the pedestals |

For a raised floor, pass what [`check_raised`](raised-floor-hall.md) found as `raised`. It has checked
the panels one by one, and the ratings here are then the slab's.

## Check them from the hall's file

[`ictutils hall-plan`](plan-a-hall.md) checks the best layout when the hall's file has a `[structure]`
table. Everything in it can be left out:

```toml
[room]
# with the room's size, columns and doors
distributed_kn_m2 = 12                      # spread evenly
rolling_kn = 9                              # on one wheel

[structure]
floor = "suspended-slab"                    # or "slab-on-grade"
above = "steel"                             # what everything hangs from: or "concrete", or a metal "deck"
concentrated_kn = 9                         # on one foot or post
hanging_kn_m2 = 1.5
source = "Drawing S-001"
rack_systems = {"GPU*" = "dgx-gb200"}       # cabinets that are a known system, for its weight
weight_kg = {"*" = 900}                     # the others, full
impact_factor = 1.25
loads = {snow = "0.96 kN/m²"}               # what the engineers gave for the other loads
```

`above` picks the anchors of every rod: clamps on steel beams, inserts cast in concrete or in a metal deck.
A clamp named for a slab is an error.

What rolls in comes from [`[equipment]`](equipment-routes.md), the racking's posts from
[`[racking]`](hall-racking.md), and the panels from [`[raised_floor]`](raised-floor-hall.md), where `floor`
is the slab under them. The command notes what is over a rating and what is still assumed, and writes the
plan above as `layout-1-loads.svg`. From Python, the same table is a
[`HallStructure`](../reference/planning/floor/structure.md):

```pycon
>>> from dataclasses import replace
>>> from ictdesign.planning.floor.structure import HallStructure
>>> # The same from a hall's file
>>> table = HallStructure(rack_systems={"GPU*": "dgx-gb200"}, weight_kg={"*": 900})
>>> hall = replace(example(), structure=table)
>>> # Run the check
>>> filed = hall.check_loads(best.plan, best.layout, cabling=best.cabling)
>>> # The heaviest cabinet, and the checks that fail
>>> filed.heaviest.with_aisles_kn_m2, [c.name for c in filed.checks if not c.ok]
(8.3, ['Cabinet and half its aisles'])
```

## List what is still assumed

```pycon
>>> # What it had to assume, and who should confirm it
>>> for a in checked.assumptions.values():
...     print(f"- {a.note} ({a.owner})")
- *-GPU* 1,471.9 kg (owner)
- 112 other cabinets as full as they may be, up to 1,000 kg (owner)
- weight of MPO cord, MPO trunk from its diameter (telecom)
- trays of 25 kg/m² (telecom)
```

The loads that don't come from the hall depend on the site. `load_types` lists every type with its chapter
in ASCE 7-22 and who supplies it, and has no value until they do:

```pycon
>>> from ictdesign.planning.structural_loads import load_types
>>> # The loads the engineer will ask for, and who supplies each
>>> for t in load_types({"snow": "0.96 kN/m², drawing S-001"}):
...     print(f"{t.name} (chapter {t.chapter}), {t.supplier}: {t.value or 'to come'}")
Dead (chapter 3), ICT designer and structural engineer: to come
Soil and hydrostatic pressure (chapter 3), geotechnical engineer: to come
Live (chapter 4), ICT designer and structural engineer: to come
Flood (chapter 5), civil engineer: to come
Snow (chapter 7), structural engineer: 0.96 kN/m², drawing S-001
Rain (chapter 8), structural engineer: to come
Ice (chapter 10), structural engineer: to come
Seismic (chapter 11 to 23), structural engineer: to come
Wind (chapter 26 to 31), structural engineer: to come
```

## What this doesn't check

- The slab, its soil, the beams and the roof themselves, and loads added together with load factors.
- Vibration, and how a raised floor or a row of racks stands an earthquake.
- The way in before the hall's door: the dock, the lift and the corridors.

## Learn more

- [Hand a hall plan over](hand-a-hall-plan-over.md): a sheet for the structural engineer, with a blank for
  each rating.
- [Put a hall plan on a raised floor](raised-floor-hall.md).
- [Check equipment routes](equipment-routes.md): what stops a load on its way.
- [Compare hall layouts](compare-hall-layouts.md): floor load beside fill, walks and yield.
- [Estimate a column grid](column-grid.md).
