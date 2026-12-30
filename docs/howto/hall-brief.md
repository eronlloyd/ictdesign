---
index: 153
group: "Spaces and data halls"
summary: "the size of a room, its doors and a GPU system turned into the two files the hall planner reads, with every value nobody gave listed, its reason and who should confirm it."
---

# Start a hall from a short brief

[The hall planner](plan-a-hall.md) reads a file that names every cabinet, cable and rule. At the start of
a job you know less than that. `ictutils hall-brief` takes the room, its doors and the GPU system, works
out or recommends the rest, and writes the file for you. In Python it is
[`planning.floor.hall_brief`](../reference/planning/floor/hall_brief.md).

This is a work in progress, and it is for the first look at a hall:

| It gives you | It leaves out |
|---|---|
| Early layouts of one hall, ranked: rows, pods, distribution areas and overhead trays | Construction documents, or a check against a building code |
| The GPUs, the power and the heat of each layout | The storage, management and out-of-band networks |
| The cords and trunks of the compute fabric, with their lengths and how full the trays are | Floor loads, raised floors and the way in for equipment |
| Room in the rows for the cooling units, when they stand there | Power feeds and the cooling plant |
| Every value nobody gave, with its reason and who should confirm it | A room read from a building model |
| Two files to change by hand and plan again | Prices |

Most of what it leaves out can be added to the files afterward, as
[the planner's guide](plan-a-hall.md#start-from-the-example) lists.

If the room has no size yet, [size it for your pods](size-a-hall.md) first.

## Write the brief

Here is a hall of 50 by 26 m, with one row of columns down its middle and a door at each end:

```console
$ ictutils hall-brief hall-1 --length "50 m" --width "26 m" --column-rows 1 --door "west 0.8 m" --door "east 23.4 m"
How          What                              Value                            Confirm with  Rule
-----------  --------------------------------  -------------------------------  ------------  ------------
inferred     Cabinets of a scalable unit       8 GPU and 2 network              network
inferred     Cabinets a pod shares             2 CORE                           network
inferred     GPUs in a pod                     2,304                            network
inferred     Power of a GPU cabinet            120 kW                           electrical
inferred     Heat the coolant takes            85%                              mechanical
inferred     Cords from a GPU cabinet          72 MPO-12                        network
inferred     Longest cord allowed              50 m                             network
recommended  Trunks to the distribution areas  24 to each, from each of 2 CORE  network
recommended  Distribution areas                2 of 8 cabinets                  owner
recommended  Positions kept for cooling units  16 in each pod                   mechanical
recommended  Narrowest aisle                   1,829 mm                         owner         aisle-min
recommended  Widest aisle                      2,440 mm                         owner         aisle-max
recommended  Narrowest corridor                1,830 mm                         owner         corridor-min
recommended  Widest corridor                   3,050 mm                         owner         corridor-max
recommended  Shortest row                      10 cabinets                      owner         row-min
recommended  Longest row                       26 cabinets                      owner         row-max
recommended  Fullest tray                      50 %                             owner         tray-fill
recommended  Longest walk to a door            45 m                             architect     walk

Written: hall-1/hall.toml, hall-1/rules.toml
Next: ictutils hall-plan hall-1/hall.toml -o hall-1/layouts
An early plan. It leaves out:
- Construction documents, or a check against a building code
- The storage, management and out-of-band networks
- Floor loads, raised floors and the way in for equipment
- Power feeds and the cooling plant
- A room read from a building model
- Prices
```

A door is its wall and how far along it starts, from the west or the north end. Sizes can be in feet and
inches too, such as `"164 ft"`. The other options are:

| Option | What it says | When left out |
|---|---|---|
| `--system` | `dgx-gb200`, `dgx-gb300` or `dgx-vera-rubin-nvl72` | `dgx-gb200` |
| `--pod-sus` | The scalable units in a pod | 4 |
| `--cooling` | Whether the cooling units stand in the `rows` or `outside` them | `rows` |
| `--mda` | The cabinets in each of the two distribution areas | 8 |
| `--ceiling`, `--column-bay`, `--column-size` | The clear height and the columns | 4 m, 12.5 m, 400 mm |
| `--rule walk=60` | Your own value for a rule, by the id in the last column | The value listed |

## Read what it assumed

What the reference architecture settles is **inferred**: how many cabinets a scalable unit has, which
switches fill the pod's own cabinets, and every cord between them. What it leaves open is
**recommended**. Nobody has confirmed either, so take the list to the people in its fourth column.

The one that surprises most is the positions for cooling units. They stand in the same rows as the
cabinets, and a hall planned without them holds pods that
[can't be cooled](power-and-cooling.md#see-whether-the-layout-can-be-cooled).

## Find the layouts

```pycon
>>> from ictdesign.planning.floor.hall_brief import BriefDoor, HallBrief
>>> from ictdesign.planning.floor.hall_results import plan
>>> # Describe the hall: its size, columns and doors
>>> doors = (BriefDoor.read("west 0.8 m"), BriefDoor.read("east 23.4 m"))
>>> brief = HallBrief(length_mm=50_000, width_mm=26_000, column_rows=1, doors=doors)
>>> # Try layouts, and keep the best
>>> found = brief.search()
>>> pods = found.best.goals["pods"]
>>> pods, f"{pods * brief.pod_gpus:,} GPUs"
(6, '13,824 GPUs')
>>> d = plan(brief.hall(), found.best)
```

<!-- output: d as hall-brief.svg -->
![The hall with six pods either side of its corridors, each keeping sixteen positions for cooling units, two distribution areas, and trays shaded by how full they are](images/hall-brief.svg)

`ictutils hall-plan hall-1/hall.toml -o hall-1/layouts` finds the same layouts and writes them. Each pod
found a place for its cooling units:

```pycon
>>> # Add cooling units, with one to spare in each pod
>>> cooled = brief.cool(found.best)
>>> [(p.name, p.cdus, p.cdus_needed) for p in cooled.pods if p.cdus_needed][:2]
[('Pod 1', 4, 3), ('Pod 2', 4, 3)]
>>> all(p.cdus > p.cdus_needed for p in cooled.pods if p.cdus_needed)
True
```

Three units carry a pod, and the fourth is its spare.

## When nothing fits

A long hall with one door often has no layout, because the far cabinets are too long a walk from it.
`another_door` tries one more in the middle of each wall:

```pycon
>>> # A narrow hall with one door
>>> narrow = HallBrief(50_000, 18_000, doors=(BriefDoor("west", 800),), pod_sus=2)
>>> tried = narrow.search()
>>> # Every layout is too long a walk
>>> tried.designs, dict(tried.broken)
((), {'walk': 27})
>>> # A second door that fixes it, and how many layouts it allows
>>> narrow.another_door()
(BriefDoor(wall='north', at_mm=24100.0, width_mm=1800), 8)
```

Every plan broke the longest walk, and a door in the middle of the north wall gives eight pods.

`ictutils hall-brief` does the same with `--another-door`. To see which rule would fit more, ask the
planner [for a target](plan-a-hall.md#ask-for-more).
