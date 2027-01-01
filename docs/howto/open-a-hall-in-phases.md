---
index: 159
group: "Spaces and data halls"
summary: "say which pods of a planned hall go in when, then get the tray fills, the cables to buy, the power and the way in for each phase, and one plan of each side by side."
---

# Open a hall in phases

A large hall seldom opens at once. The first pods go live while the rest of the floor is empty, and later
cabinets, trays and cables go in beside them. [Plan a hall](plan-a-hall.md) finds the layout of the finished
hall. This guide says in what order it fills, and checks how it stands at the end of each phase.

## Say which pods go in when

`[buildout]` in the hall's file lists the phases in order, and each lists its pods by their number on the
plan. `rest = true` takes the pods that no other phase lists. Here the example hall opens in three
phases, and its second MDA and one of its doors open with the second:

```pycon
>>> from pathlib import Path
>>> from ictdesign.planning.floor.hall_file import example_texts, load
>>> # What each phase opens
>>> phases = """[structure]
... rack_systems = {"GPU*" = "dgx-gb200"}
... weight_kg = {"*" = 900}
...
... [buildout]
... it_kw = {"*" = 5}
...
... [[buildout.phase]]
... pods = [1, 2, 3]
... name = "Day one"
... date = "2027-06"
...
... [[buildout.phase]]
... pods = [4, 5]
... mdas = ["B"]
... doors = ["Exit"]
...
... [[buildout.phase]]
... rest = true
...
... [equipment]
... doors = ["Way in"]
...
... [[equipment.load]]
... name = "Crated cabinet"
... length_mm = 1300
... width_mm = 1000
... height_mm = 2150
... weight_kg = 1600
... side_mm = 100
...
... [search]"""
>>> folder = Path("phases")
>>> folder.mkdir()
>>> _ = (folder / "hall.toml").write_text(example_texts()[0].replace("[search]", phases))
>>> _ = (folder / "rules.toml").write_text(example_texts()[1])
>>> # The pods in each phase; the last one takes the rest
>>> hall = load("phases/hall.toml")
>>> [(p.pods, p.rest) for p in hall.buildout.phase]
[((1, 2, 3), False), ((4, 5), False), ((), True)]
```

An MDA or a door that no phase lists is open from phase 1. The crate's size and weight are made up: use your
supplier's. A pod in two phases, or in none, is an error that names it.

## See each phase

[`planning.floor.phases`](../reference/planning/floor/phases.md) says how the hall stands at the end of
each phase:

```pycon
>>> from ictdesign.planning.floor.hall_results import finish
>>> from ictdesign.planning.floor.search import search
>>> # Lay out the whole hall, then open it phase by phase
>>> made = finish(hall, search(**hall.request()).designs)
>>> buildout = made[0].buildout
>>> # How the hall stands at the end of each phase
>>> for end in buildout.ends:
...     print(
...         f"Phase {end.number}: {len(end.pods)} pods, {end.cabinets} cabinets, {end.cables:,} cables"
...     )
...     print(f"  {end.fullest.pathway}, tray tier {end.fullest.tier}: {end.fullest.fill_pct} % full")
...     print(f"  {end.power.it_kw:,.0f} kW, {end.power.air_kw:,.0f} kW of it to the air")
Phase 1: 3 pods, 140 cabinets, 21,024 cables
  Row 3 tray, tray tier 1: 19.72 % full
  11,740 kW, 1,948 kW of it to the air
Phase 2: 5 pods, 236 cabinets, 35,040 cables
  Corridor 2 backbone tray, tray tier 2: 22.3 % full
  19,580 kW, 3,260 kW of it to the air
Phase 3: 8 pods, 368 cabinets, 56,064 cables
  Corridor 2 backbone tray, tray tier 2: 22.3 % full
  31,280 kW, 5,168 kW of it to the air
```

The layout itself is the finished hall's. The search doesn't know of the phases, and each cable is laid at
once in the way and the tray tier it keeps, so nothing is moved over live cabinets later:

- A cable goes in with the later of the two pods it joins. A pod's trunks to an MDA go in with the pod.
- A tray goes in whole, with its supports, with the first phase that uses it. `trays = "phase-1"` under
  `[buildout]` lays them all before the hall goes live.
- Racking, a raised floor, cameras, access points and lights go in with phase 1. Trays under that floor
  follow the rule for trays, and then [the panels are lifted in a live room](raised-floor-work.md).

## Fix what a phase lacks

The finished hall can meet every rule while an early phase doesn't:

```pycon
>>> # What a phase needs that isn't there yet
>>> for problem in buildout.problems:
...     print(problem.message)
Phase 1: 144 of its cables run to MDA B, which opens in phase 2.
Phase 1: Longest walk to a door is 73.4 m, over 45 m: it needs Exit, which opens in phase 2.
```

Here both MDAs have to open with the first pods, and so does the exit:

```pycon
>>> # Open everything it needs in the first phase
>>> fixed = (folder / "hall.toml").read_text()
>>> fixed = fixed.replace('mdas = ["B"]\n', "").replace('doors = ["Exit"]\n', "")
>>> _ = (folder / "hall.toml").write_text(fixed)
>>> hall = load("phases/hall.toml")
>>> buildout = finish(hall, search(**hall.request()).designs)[0].buildout
>>> # An empty result: each phase works by itself
>>> buildout.problems
()
```

## Draw the phases side by side

```pycon
>>> from ictdesign.planning.floor.phase_sheet import phase_sheet
>>> d = phase_sheet(buildout)
```

<!-- output: d as hall-phases.svg -->
![Three plans of one hall at the same scale: live cabinets in gray, those going in now in blue, places still empty as dashed outlines, with the trays laid in each phase and the longest way in for a crate](images/hall-phases.svg)

The violet dashed line is the longest way in for a crated cabinet. It is found with every cabinet of the finished
hall in place, so it keeps to the corridors and aisles, and the text under each plan names the live pods it
passes. If a temporary wall goes up during a phase, give that phase a `partition` with a name, a corner
and a size in mm: a way in that it closes off is then a problem that names the wall.

## Buy for each phase

Each phase has its own bill of cables, and `materials` its own list of trays and supports. Together they
are the finished hall's, line by line. Here are the cables to buy, and how many trays each phase lays:

```pycon
>>> # What to buy for each phase
>>> for n in (1, 2, 3):
...     for line in buildout.bill(n).summary():
...         print(f"Phase {n}: {line}")
Phase 1: 20,736 × MPO cord: no stock lengths given, runs of 2.5 m to 18.1 m
Phase 1: 288 × MPO trunk: no stock lengths given, runs of 8.1 m to 36.7 m
Phase 2: 13,824 × MPO cord: no stock lengths given, runs of 2.5 m to 18.1 m
Phase 2: 192 × MPO trunk: no stock lengths given, runs of 7.5 m to 34.8 m
Phase 3: 20,736 × MPO cord: no stock lengths given, runs of 2.5 m to 18.1 m
Phase 3: 288 × MPO trunk: no stock lengths given, runs of 8.1 m to 37.4 m
>>> # How many trays go up in each
>>> [len(end.trays) for end in buildout.ends]
[18, 4, 6]
```

[Count the cables to buy](cable-bom.md) says how to give the stock lengths.

## Get it from the command

`ictutils hall-plan` does all of this for the best layout when the file has `[buildout]`. The drawing is
`layout-1-phases.svg`, and `layout-1-phases-bom.csv` is the bill with a phase on each line. `--model` adds
the parts of each phase as `layout-1-phases-parts.csv`:

```console
$ ictutils hall-plan phases/hall.toml -o phases/layouts --study 'P01-*' --quiet
Layout  Pods  Fullest tray (%)  Longest walk to a door (m)  Pods left out
------  ----  ----------------  --------------------------  -------------
1       8     22.3              37.693                      0
2       8     22.3              37.693                      0
3       7     19.72             37.693                      0
4       7     19.72             37.693                      0
5       7     22.3              37.693                      0

No layout under these rules can hold more than 9 pods.

Cables to buy for layout 1:
Assembly   Listed by  Stock (m)  Longest run (m)  Quantity
---------  ---------  ---------  ---------------  --------
MPO cord   routed                18.09            55296
MPO trunk  routed                37.39            768

Layout 1 at the end of each phase:
Phase  Pods  Cabinets  Cables  Tray nearest its limit    Tray tier  Fill (%)  Limit (%)  IT load (kW)
-----  ----  --------  ------  ------------------------  ---------  --------  ---------  ------------
1      3     148       21024   Row 3 tray                1          19.72     50         11,780
2      5     236       35040   Corridor 2 backbone tray  2          22.3      50         19,580
3      8     368       56064   Corridor 2 backbone tray  2          22.3      50         31,280
Note: the room is made up: give a building model (ifc) before relying on it.
Note: no stock lengths were given for MPO cord, MPO trunk: the bill lists the routed lengths.
Note: the trunks of MDA A and MDA B share main corridors 1 and 2 and 99.6 m of tray. Losing one tray or fitting can take a pod off both: Pod 1, Pod 3, Pod 4, Pod 5, Pod 6, Pod 7 and Pod 8. Diverse paths are preferred; the hall's availability requirement says whether they are required.
Note: Crated cabinet: the longest route is 63.3 m, from Way in to P07-SU08-GPU4; its tightest place is 1800 mm wide.
Note: Way in has no height: Crated cabinet needs 2150 mm.
Note: The floor has no rolling load: Crated cabinet puts up to 7.8 kN on one wheel.
Note: structural loads: 2 of 4 checks pass.
Note: 28 trays would carry more cable than they are rated for if filled to the limit, Corridor 1 backbone tray the most: 76 kg/m in a tray rated for 45. Choose stronger trays, closer supports or a lower limit.
Note: Cabinet and half its aisles, P02-SU01-GPU1: 8.3 kN/m² is over the 7.18 kN/m² assumed for the floor. Ask the structural engineer for its rating.
Note: One wheel on the way in, Crated cabinet: 9.81 kN is over the 8.9 kN assumed for the floor. Ask the structural engineer for its rating.
Note: the structural loads still assume spread load up to 7.18 kN/m²; load on one foot, post or pedestal up to 8.9 kN; load on one wheel up to 8.9 kN; hung load up to 1.2 kN/m²; moving loads times 1.25; GPU* 1,471.9 kg; weight of MPO cord, MPO trunk from its diameter; trays of 25 kg/m².
Note: these limits are design choices. Where the adopted code or the authority having jurisdiction asks for more, that wins.
Written: phases/layouts/layout-1.json, phases/layouts/layout-2.json, phases/layouts/layout-3.json, phases/layouts/layout-4.json, phases/layouts/layout-5.json, phases/layouts/layouts.csv, phases/layouts/layout-1.svg, phases/layouts/layout-1-loads.svg, phases/layouts/layout-1-phases.svg, phases/layouts/layout-1-bom.csv, phases/layouts/layout-1-phases-bom.csv, phases/layouts/layout-1-overhead.svg, phases/layouts/layout-1-study.json
```

With `--study`, each cable in the file has its phase, so [the density report](tray-study-file.md) can show
the trays at the end of each one. Only what a phase itself pulls in needs room for its pulling heads, over
the cables that already lie there. [Check a hall's structural loads](structural-loads.md) explains the
ratings behind the load checks, which here are assumed.

A tray that goes over [an expansion joint of the building](building-expansion-joints.md) gets its splice and
jumpers in the phase it is laid in.

In a hall that [mixes kinds of block](mixed-halls.md), `blocks = ["Storage"]` in a phase opens every pod of that
kind, in place of the pods' numbers.
