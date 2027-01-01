---
index: 189
group: "Spaces and data halls"
summary: "feed a planned hall's cabinets 800 V DC from solid state transformers outside it: the settings in the hall's file, the cabinet positions you gain without power racks, where the sources stand, and the single line."
---

# Feed a hall at medium voltage

Cabinets that are fed ±400 V DC need power racks in their rows, and those take positions from cabinets. Cabinets that
take 800 V DC can do without them. A solid state transformer outside the hall turns the utility's medium voltage into
800 V DC, and a busbar over each row brings it to the cabinets. This guide sets that up in a hall's file.

It builds on [Power and cool a planned hall](power-and-cool-a-planned-hall.md), which covers the loads, the cooling
units and the services over the rows. The sources are those of the Open Compute Project's specification, which is
still a draft (0.3.0): see [Feed the DC at medium voltage](power-and-cooling.md#feed-the-dc-at-medium-voltage).

## Name the source in the hall's file

Under `[power]`, `dc` lists the cabinets that are fed DC, and `mv_source` names the source. `sst-34.5kv` takes 34.5 kV
and `sst-13.8kv` takes 13.8 kV. A `dc-busbar` service carries the 800 V DC over the rows. The loads here are made up,
so use your own:

```pycon
>>> from pathlib import Path
>>> from ictdesign.planning.floor.hall_file import example_texts, load
>>> # The power, with its source, and the busbar over the rows
>>> services = """[power]
... it_kw = {"GPU*" = 120, "*" = 10}
... liquid_pct = {"GPU*" = 85}
... rise_c = 12
... dc = ["GPU*"]
... mv_source = "sst-34.5kv"
...
... [[service]]
... kind = "dc-busbar"
... back_mm = 300
... elevation_mm = 3300
...
... [search]"""
>>> folder = Path("medium-voltage")
>>> folder.mkdir()
>>> _ = (folder / "rules.toml").write_text(example_texts()[1])
>>> text = example_texts()[0].replace("[search]", services)
>>> _ = (folder / "hall.toml").write_text(text)
>>> hall = load("medium-voltage/hall.toml")
```

## See what the power racks took

Leave out `mv_source`, and the same cabinets get power racks. Each pod then keeps more positions free of cabinets, and
fewer pods fit:

```pycon
>>> from ictdesign.planning.floor.search import search
>>> # The same hall with power racks in its rows
>>> without = text.replace('mv_source = "sst-34.5kv"\n', "")
>>> _ = (folder / "power-racks.toml").write_text(without)
>>> racks = load("medium-voltage/power-racks.toml")
>>> # Positions each pod keeps for equipment, and the pods found
>>> found = search(**hall.request())
>>> racks.kept_positions(), len(search(**racks.request()).best.plan.pods)
(17, 5)
>>> hall.kept_positions(), len(found.best.plan.pods)
(12, 6)
```

The 12 that are left are for the cooling units.

## Place the sources

The sources stand in a line along the outside of a wall, and each pod is fed whole from one of them:

```pycon
>>> from ictdesign.planning.floor.hall_results import finish, plan
>>> best = finish(hall, found.designs, joins=False)[0]
>>> sources = best.served.sources
>>> # Each source with the pods it feeds, how full it is, and its current at 34.5 kV
>>> for block in sources.feed.blocks:
...     print(block.name, list(block.loads_kw), f"{block.used_pct} %", f"{block.input_a} A")
SST-1 ['Pod 1'] 76.8 % 66.9 A
SST-2 ['Pod 2'] 76.8 % 66.9 A
SST-3 ['Pod 3'] 76.8 % 66.9 A
SST-4 ['Pod 4'] 76.8 % 66.9 A
SST-5 ['Pod 5'] 76.8 % 66.9 A
SST-6 ['Pod 6'] 76.8 % 66.9 A
>>> # The wall they stand outside, and how many there are with the spare
>>> sources.wall, len(sources.units)
('north', 7)
>>> d = plan(hall, best.design, best)
```

<!-- output: d as hall-medium-voltage.svg -->
![The hall's plan with six pods and no power racks: six solid state transformers in a line outside the north wall, and the spare one in a second line behind them](images/hall-medium-voltage.svg)

The planner knows the room and not what is beyond its walls, so **check what is outside that wall**: a yard, a road or
another room. Name the wall yourself once you know. These settings go under `[power]` too:

| Setting | What it says | When left out |
| --- | --- | --- |
| `mv_wall` | `north`, `south`, `east` or `west`, as the plan is drawn | the wall with the fewest doors, and the longest of those |
| `mv_rating_mw` | the DC power of one source: 5, or 10 at 34.5 kV | the smallest that carries the largest pod |
| `mv_spare` | how many stand by | 1 |
| `mv_clear_mm` | the working space round each | 1,829 mm |

Every value left out is listed as assumed, and [Hand a hall plan over](hand-a-hall-plan-over.md) asks the electrical
engineer and the architect to confirm it. Doors keep their way out: no source stands in front of one. Each enclosure is
drawn at the largest size that the specification allows, 6,096 by 2,438 mm.

## Check the rows

A row whose cabinets are fed DC needs a busbar over it, because there is no power rack beside them to run a cable from.
The check names each row that has none:

```pycon
>>> # An empty list: every DC-fed row has its busbar
>>> problems = best.served.check(best.layout, best.design.cabling, joins=False)
>>> [p.message for p in problems if p.kind in ("no-busbar", "mv-place", "mv-source")]
[]
```

`mv-place` is a wall whose doors leave no room for the sources, and `mv-source` a pod that needs more than one source
gives.

## Draw the single line

```pycon
>>> from ictdesign.planning.floor.mv_sources import single_line
>>> # Sources, buses and pods, with what is still assumed listed below
>>> d = single_line(sources, best.served.power.assumptions, hall.name)
```

<!-- output: d as hall-medium-voltage-line.svg -->
![Single line of the hall: a 34.5 kV bus feeding six 5 MW solid state transformers and a spare, a pod on each, a reserve bus tied to each pod's 800 V DC bus by an open switch, and the assumed values below](images/hall-medium-voltage-line.svg)

`ictutils hall-plan` writes it as `layout-1-sources.svg`, draws the sources on the plans, and gives their places under
`power` with `--json`. They are in the bill of materials too.

## What it leaves out

- The run from the sources to the rows, through the wall, and the loss in it.
- The medium-voltage service itself: its switchgear, fault current and protection.
- The sources' weight and cooling, and their own fans and controls, which the specification doesn't give yet. So they
  are not in the floor loads or the building model.
