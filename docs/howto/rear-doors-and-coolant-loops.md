---
index: 412
group: "Spaces and data halls"
summary: "put a rear-door cooler behind each hot cabinet of a planned hall, run the building's water over the rows, and see the heat and flow of every pod's coolant loops."
---

# Cool a planned hall with rear doors

Coolant takes most of the heat of a liquid-cooled cabinet, but not all of it. The rest goes into the hall's air, and
along the walls there may be no room for the air handlers that it takes. A **rear-door cooler** takes that heat where it
comes out: it is a coil behind the cabinet, with the building's chilled water in it.

It costs floor. This guide puts rear doors in the file of the hall from
[Power and cool a planned hall](power-and-cool-a-planned-hall.md), so that the search itself says how many pods they cost.
It then runs the building's water over the rows and draws the loops of each pod.

## See what the air has to take

The hall is the same one: GPU cabinets of 60 kW, of which the coolant takes 80 %. The loads are made up, so use your own.

```pycon
>>> from pathlib import Path
>>> from ictdesign.planning.floor.hall_file import example_texts, load
>>> from ictdesign.planning.floor.search import search
>>> # The loads, and the coolant pipes over the rows
>>> power = """[power]
... it_kw = {"GPU*" = 60, "*" = 10}
... liquid_pct = {"GPU*" = 80}
... air_handler_kw = 100
... """
>>> pipes = """
... [[service]]
... kind = "coolant-supply"
... back_mm = 850
... elevation_mm = 2900
... size = "dn150"
...
... [[service]]
... kind = "coolant-return"
... back_mm = 1050
... elevation_mm = 2900
... size = "dn150"
... """
>>> folder = Path("rear-doors")
>>> folder.mkdir()
>>> _ = (folder / "rules.toml").write_text(example_texts()[1])
>>> def planned(text):
...     """The hall with this text in its file, and the best layout for it."""
...     hall_text = example_texts()[0].replace("[search]", text + "\n[search]")
...     _ = (folder / "hall.toml").write_text(hall_text)
...     hall = load(folder / "hall.toml")
...     return hall, search(**hall.request()).best
>>> hall, best = planned(power + pipes)
>>> # The heat left to the air, and the air handlers that have a place for it
>>> air = hall.serve(best.plan, best.layout).air
>>> print(f"{len(best.plan.pods)} pods, {air.heat_kw:,.0f} kW to the air, {air.needed} air handlers")
6 pods, 3,184 kW to the air, 32 air handlers
```

## Put a door behind each hot cabinet

`rear_door` under `[power]` lists the cabinets that have one, by the names that `it_kw` uses:

```pycon
>>> # The same hall, with a rear door behind every GPU cabinet
>>> doors = power + 'rear_door = ["GPU*"]\n'
>>> hall, best = planned(doors + pipes)
>>> served = hall.serve(best.plan, best.layout)
>>> air = served.air
>>> print(f"{len(best.plan.pods)} pods, {air.heat_kw:,.0f} kW to the air, {air.needed} air handlers")
4 pods, 640 kW to the air, 7 air handlers
>>> # The doors, and the floor that every row keeps behind its cabinets, in mm
>>> len(served.doors), hall.power.behind_mm
(128, 427)
```

The air has a fifth of the heat left, and 7 air handlers take it in place of 32. But two pods are gone. Every row keeps
427 mm of floor behind its cabinets, for the door and the gap in front of it, so that an aisle is as wide between two
doors as the rules ask it to be between two cabinets. Every row keeps it, also one that has no doors yet.

How deep the door is decides it, so ask the maker early. With a shallow one the hall keeps its six pods:

```pycon
>>> # A door 200 mm deep that hangs right at the cabinet
>>> shallow = doors + "rear_door_mm = [200, 0]\n"
>>> hall, best = planned(shallow + pipes)
>>> len(best.plan.pods), hall.power.behind_mm
(6, 200)
```

## Say what the door takes

Left out, a door takes all the heat that the coolant leaves in its cabinet. `rear_door_kw` is the most that yours takes,
and the rest goes to the air:

```pycon
>>> # A door that takes 8 kW of the 12 kW behind each cabinet
>>> hall, best = planned(doors + "rear_door_kw = 8\n" + pipes)
>>> pod = hall.serve(best.plan, best.layout).power.pods[-1]
>>> print(f"{pod.name}: {pod.liquid_kw:,.0f} kW to the coolant, {pod.door_kw:,.0f} kW to the doors")
Pod 4: 1,536 kW to the coolant, 256 kW to the doors
```

Each value that you leave out is assumed, and is on the sheet that
[asks the engineers to confirm it](hand-a-hall-plan-over.md):

| Key | Says | Left out |
| --- | --- | --- |
| `rear_door_kw` | The most heat one door takes | All that the coolant leaves |
| `rear_door_rise_c` | How much warmer its water comes back | 6 °C, ours |
| `rear_door_mm` | Its depth, and the gap to the cabinet | 332 and 95 mm, one published design |
| `rear_door_kg` | Its weight with water | 150 kg, the most that one rack specification lets a door weigh |
| `building_rise_c` | How much warmer the cooling units' building water comes back | As much as the coolant does |

## Run the building's water over the rows

The doors and the cooling units both need the building's water. Two more services bring it, `water-supply` and
`water-return`. At 1,250 and 1,450 mm behind the cabinets' fronts they hang over the doors, clear of the trays:

```pycon
>>> from ictdesign.planning.floor.hall_results import finish
>>> from ictdesign.planning.floor.overhead import check_overhead
>>> # The same pipes again, for water and farther back
>>> water = pipes.replace("coolant-", "water-").replace("850", "1250").replace("1050", "1450")
>>> hall, best = planned(doors + pipes + water)
>>> made = finish(hall, [best], joins=False)[0]
>>> # The water that the units and the doors of some rows need
>>> for f in made.served.water_flows()[:3]:
...     print(f.row, f.liquid_kw, "kW,", f.flow_lpm, "L/min in a", f.size)
Row 2 144.0 kW, 345.5 L/min in a dn150
Row 6 144.0 kW, 345.5 L/min in a dn150
Row 5 96.0 kW, 230.4 L/min in a dn150
>>> # Empty lists: every pipe is large enough, and nothing overhead runs into anything
>>> [f.problem() for f in made.served.water_flows() if f.problem()], check_overhead(made.layout)
([], [])
```

With one pair of water pipes, the doors and the cooling units get water of the same temperature. Doors often need it
colder than the units do. Then give them pipes of their own, and say which is which with `name`.

[`power_sheet`](../reference/planning/floor/power_sheet.md) has the doors on the plan, and their heat in its table:

```pycon
>>> from ictdesign.planning.floor.power_sheet import power_sheet
>>> d = power_sheet(made.served, made.layout, hall.name)
```

<!-- output: d as rear-doors.svg -->
![The hall's plan with a green door behind each GPU cabinet, two cooling lines over the doors of each row, eight air handlers along the walls and a table of each pod's load with the heat its rear doors take](images/rear-doors.svg)

## Draw each pod's loops

A pod has up to three loops, and [`coolant_loops`](../reference/planning/floor/coolant_loops.md) gives the heat and the
flow of each. The coolant runs between the cooling units and the cabinets. The building's water cools the units. Water
also goes straight to the doors, past the units:

```pycon
>>> from ictdesign.planning.floor.coolant_loops import coolant_loops, loops_sheet
>>> # The first pod's loops, the smallest pipe for each, and how fast the liquid runs in it
>>> for x in coolant_loops(made.served)[:3]:
...     print(
...         f"{x.kind}: {x.heat_kw:,.0f} kW, {x.flow_lpm:,.0f} L/min, {x.size}, {x.speed_m_per_s} m/s"
...     )
coolant: 1,536 kW, 2,276 L/min, dn150, 1.85 m/s
unit: 1,536 kW, 2,211 L/min, dn150, 1.8 m/s
door: 384 kW, 921 L/min, dn100, 1.67 m/s
>>> d = loops_sheet(made.served, hall.name)
```

<!-- output: d as coolant-loops.svg -->
![A diagram of one pod's loops: the building's water to three cooling units and back, coolant from those to 32 cabinets' cold plates, and the building's water to 32 rear doors, each with its flow, pipe and rise](images/coolant-loops.svg)

A door's water rises less than the coolant, so each kW needs more of it. For a pipe of another size,
[`pipe_limit`](../reference/spaces/cooling.md) says what it carries before the liquid runs faster than 3 m/s:

```pycon
>>> from ictdesign.spaces.cooling import pipe_limit
>>> # A 52.5 mm bore, at 1.5 L/min for each kW
>>> pipe_limit(52.5, lpm_per_kw=1.5)
PipeLimit(flow_lpm=389.7, heat_kw=260)
```

## Check the heat of each row

`densities` gives the heat for each meter of a row's cabinets, by what takes it away:

```pycon
>>> # The row with the most heat in each meter
>>> row = max(made.served.densities(), key=lambda r: r.liquid_kw_per_m)
>>> row.row, row.liquid_kw_per_m, row.door_kw_per_m, row.air_kw_per_m
('Row 5', 64.0, 16.0, 3.3)
```

The check reports `row-density` when a row gives the coolant more heat than any cabinet of its length does today, which
usually means that a load in the file is wrong.

## Get it from the command

`ictutils hall-plan` does all of this from the file:

- `layout-1-power.svg` and `layout-1-loops.svg` are the two drawings above.
- `--json` has the doors under `rear_doors` and the loops under `loops`, with each row's heat for each meter.
- `--model` puts every door in the [building model](hall-ifc.md) as a heat exchanger.
- `--handoff` prints the loops and the doors for the mechanical engineer.

The doors also count in the [hall's structural loads](structural-loads.md) and go in with their pod's phase in
[a hall that opens in phases](open-a-hall-in-phases.md).

Three things aren't planned yet: the hoses from the water pipes to a door or a unit, the way of the building's pipes into the
hall, and the swing of a door that opens. Leave the last one to the aisle, and ask the door's maker for it.
