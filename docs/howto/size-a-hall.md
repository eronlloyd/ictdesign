---
index: 410
group: "Spaces and data halls"
summary: "how big a data hall must be for a number of pods: room sizes side by side, the least floor first, with what each leaves over and how much longer it must be for one more pod."
---

# Size a hall for a number of pods

How big does the room have to be? An architect asks it before there is a room, when moving a wall is still
free. `ictutils hall-size` answers with several rooms, long ones and square ones, and what you trade when you
pick one over another. In Python it is
[`planning.floor.hall_size`](../reference/planning/floor/hall_size.md).

It is a first answer. Read [what it doesn't count](#what-isnt-counted) before you draw a wall from it.

## Ask for the pods

Eight pods of four scalable units each, of NVIDIA GB200 cabinets:

```console
$ ictutils hall-size 8
8 pods of 58 cabinets: 18,432 GPUs, 30.7 MW in the compute racks

   Along the rows x across  Floor     Shape  Pods  Cabinets  Left over  More pods
-  -----------------------  --------  -----  ----  --------  ---------  --------------
1  43 x 27 m                1,161 m²  1.6    8     27 %      42         10 m longer: 9
2  59 x 21 m                1,239 m²  2.8    8     25 %      66         5 m longer: 9
3  32 x 39 m                1,248 m²  1.2    8     25 %      40         6 m longer: 10
4  38 x 33 m                1,254 m²  1.2    8     25 %      59         5 m longer: 10
5  53 x 24 m                1,272 m²  2.2    8     24 %      72         6 m longer: 9
6  75 x 18 m                1,350 m²  4.2    8     23 %      108        5 m longer: 9

The least floor first, 6 of 7 sizes that hold 8 pods.
Shape: the longer side over the shorter one. Cabinets: the share of the floor under them.
Left over: places in the rows that no pod uses.
Not counted:
- Doors and the ways out: a door that faces a row takes its places, and can cost pods
- Cables: their lengths, their reach and how full the trays get
- Power and cooling equipment, but for the places a pod keeps for it in the rows
- Floor loads, and the space above and below the rows
- Cost: a longer wall or a wider span may cost more than the floor it saves
Next, with a door at each end corridor: ictutils hall-brief hall-1 --length '43 m' --width '27 m' --door 'north 7.215 m' --door 'south 28.275 m'
```

Any of these rooms holds eight pods: each one was planned, with its rows, distribution areas and trays.
Read across a line to see the trade:

- **Floor** and **shape.** The least floor comes first. A long, narrow room can take little more floor than a
  square one, and suit the site better.
- **Cabinets.** The share of the floor under cabinets, with the places each pod keeps for its cooling units. The
  rest is aisles, corridors and the way round.
- **Left over.** Places in the rows that no pod uses, for storage, management or spares.
- **More pods.** How much longer the room must be for the next pod. Growing the second room by 5 m gives a
  ninth pod. The first needs 10 m for the same.

The last line starts [the hall's file](hall-brief.md) for the first room.

## Say what you know

| Option | What it says | When left out |
|---|---|---|
| `--system`, `--pod-sus`, `--mda`, `--cooling` | What a pod is made of, as [for a brief](hall-brief.md#write-the-brief) | Four units of `dgx-gb200`, cooled from the rows |
| `--block "GPU=dgx-gb200, count=8"` | One kind of pod [of a mix](#size-a-hall-for-a-mix); repeat it for each | One kind |
| `--hall hall.toml` | Take the pod, the trays and the rules from [a hall's file](plan-a-hall.md) | |
| `--rule aisle-min=2400` | Your own aisle, corridor or row length, by the rule's id | The values a brief recommends |
| `--column-span "12 m"`, `--column-size` | The longest span between columns, and their size | No columns |
| `--longest`, `--widest` | The longest and the widest room the site can take | 100 m and 60 m |
| `--step "500 mm"` | How far apart the sizes tried are | 1 m |
| `-o sizes.svg` | Draw the rooms side by side, as SVG, PDF, PNG or DXF | |

## Add the columns

Columns take places from the rows, so a hall with columns needs more floor. Give the longest span the
structure may have, and each room is planned around an even grid that keeps to it:

```console
$ ictutils hall-size 8 --column-span "12 m" --longest "60 m" --keep 3
8 pods of 58 cabinets: 18,432 GPUs, 30.7 MW in the compute racks

   Along the rows x across  Floor     Shape  Pods  Cabinets  Left over  More pods
-  -----------------------  --------  -----  ----  --------  ---------  -------------
1  32 x 40 m                1,280 m²  1.2    8     24 %      32         6 m longer: 9
2  39 x 34 m                1,326 m²  1.1    8     23 %      69         7 m longer: 9
3  46 x 29 m                1,334 m²  1.6    8     23 %      42         7 m longer: 9

The least floor first, 3 of 6 sizes that hold 8 pods.
Shape: the longer side over the shorter one. Cabinets: the share of the floor under them.
Left over: places in the rows that no pod uses.
The columns are assumed, and a room no wider than the span has none: the structural engineer has to confirm them.
Not counted:
- Doors and the ways out: a door that faces a row takes its places, and can cost pods
- Cables: their lengths, their reach and how full the trays get
- Power and cooling equipment, but for the places a pod keeps for it in the rows
- Floor loads, and the space above and below the rows
- Cost: a longer wall or a wider span may cost more than the floor it saves
Next, with a door at each end corridor: ictutils hall-brief hall-1 --length '32 m' --width '40 m' --door 'north 7.215 m' --door 'south 22.875 m' --column-rows 3 --column-bay '10.6667 m' --column-size '0.6 m'
```

The least floor went from 1,161 to 1,280 m², a tenth more. The next command now gives the brief the same
columns. This takes longer, since every room has to be planned around its own grid.

## See the rooms

The same in Python, with the rooms drawn at one scale. `HallBrief` gives the pod; the size it asks for doesn't
matter here:

```pycon
>>> from ictdesign.planning.floor.columns import HallColumnGrid
>>> from ictdesign.planning.floor.hall_brief import HallBrief
>>> from ictdesign.planning.floor.hall_size import hall_sizes
>>> from ictdesign.planning.floor.rows import Spacing
>>> # What a pod is made of, and the sizes of the aisles and rows
>>> brief = HallBrief(50_000, 26_000, system="dgx-gb200", pod_sus=4)
>>> ask = brief.hall().request(brief.ruleset())
>>> sizes, pod = Spacing.of(ask["rules"]), ask["racks"]
>>> # Rooms up to 60 m long for eight pods, around columns no more than 12 m apart
>>> found = hall_sizes(sizes, pod, 8, columns=HallColumnGrid(12_000), most_length_mm=60_000, keep=4)
>>> for o in found.options:
...     print(
...         f"{o.length_mm / 1000:g} x {o.width_mm / 1000:g} m, {o.area_m2:,.0f} m², {o.open} left over"
...     )
32 x 40 m, 1,280 m², 32 left over
39 x 34 m, 1,326 m², 69 left over
46 x 29 m, 1,334 m², 42 left over
55 x 25 m, 1,375 m², 68 left over
>>> d = found.drawing()
```

<!-- output: d as size-a-hall.svg -->
![Four rooms at one scale, 32 by 40 m to 55 by 25 m, each with eight numbered pods, its two distribution areas and its assumed columns, and under each what is left over and how much longer it must be for a ninth pod.](images/size-a-hall.svg)

You can describe any other pod, as [for the most pods in a room](pods-and-trays.md#say-what-a-pod-is-made-of),
and pass it in place of the brief's.

## Size a hall for a mix

A hall can hold [several kinds of pod](mixed-halls.md), such as GPU pods beside storage. Give a `--block` for each,
as [for a brief](hall-brief.md#put-several-kinds-of-pod-in-one-hall), with how many. The storage here is described
in Python first:

```pycon
>>> from ictdesign.planning.floor.hall_cabinets import ComputeCabinet, HallCabinets, NetworkCabinet
>>> # Twelve storage cabinets to a pair of leaf cabinets
>>> disk = ComputeCabinet("DISK", it_kw=12, weight_kg=1100, cables={"LEAF": 8})
>>> path = HallCabinets(disk, (NetworkCabinet("LEAF", count=2, serves=12),)).save("storage.toml")
```

```console
$ ictutils hall-size --block "GPU=dgx-gb200, count=8" --block "Storage=storage.toml, count=1, sus=2" --keep 3
8 GPU, 1 Storage: 18,432 GPUs, 32.4 MW in the compute racks

   Along the rows x across  Floor     Shape  Pods              Cabinets  Left over  More pods
-  -----------------------  --------  -----  ----------------  --------  ---------  -------------------
1  59 x 21 m                1,239 m²  2.8    8 GPU, 1 Storage  26 %      38         5 m longer: 9 GPU
2  43 x 30 m                1,290 m²  1.4    8 GPU, 1 Storage  25 %      72         10 m longer: 10 GPU
3  75 x 18 m                1,350 m²  4.2    8 GPU, 1 Storage  24 %      80         5 m longer: 9 GPU

The least floor first, 3 of 9 sizes that hold 8 GPU, 1 Storage.
Shape: the longer side over the shorter one. Cabinets: the share of the floor under them.
Left over: places in the rows that no pod uses.
Not counted:
- Doors and the ways out: a door that faces a row takes its places, and can cost pods
- Cables: their lengths, their reach and how full the trays get
- Power and cooling equipment, but for the places a pod keeps for it in the rows
- Floor loads, and the space above and below the rows
- Cost: a longer wall or a wider span may cost more than the floor it saves
Next, with a door at each end corridor: ictutils hall-brief hall-1 --length '59 m' --width '21 m' --door 'north 7.215 m' --door 'south 46.335 m' --block 'GPU=dgx-gb200, count=8' --block 'Storage=storage.toml, count=1, sus=2'
```

Every room holds the whole mix. **More pods** is how much longer it must be for one more of the first kind, with the
others as they are. In Python, say how many of each:

```pycon
>>> from ictdesign.planning.floor.brief_blocks import BriefBlock
>>> # The two kinds of pod
>>> blocks = (
...     BriefBlock.read("GPU=dgx-gb200"),
...     BriefBlock.read("Storage=storage.toml, sus=2"),
... )
>>> brief = HallBrief(50_000, 26_000, blocks=blocks)
>>> ask = brief.hall().request(brief.ruleset())
>>> # Rooms for eight of one and two of the other
>>> found = hall_sizes(
...     Spacing.of(ask["rules"]), ask["racks"], {"GPU": 8, "Storage": 2}, ask["trays"], keep=2
... )
>>> for o in found.options:
...     print(f"{o.length_mm / 1000:g} x {o.width_mm / 1000:g} m, {o.kinds}")
43 x 30 m, {'GPU': 8, 'Storage': 2}
64 x 21 m, {'GPU': 8, 'Storage': 2}
>>> d = found.drawing()
```

<!-- output: d as size-a-mixed-hall.svg -->
![Two rooms at one scale, each with eight green GPU pods, two purple storage pods and two distribution areas, and under each what is left over and how much longer it must be for more GPU pods](images/size-a-mixed-hall.svg)

## Put the doors in line with the corridors

A door in line with a corridor takes no places from the rows. One that faces a row takes every place in its
way, and that can cost pods. Here is the first room of the first table, 43 by 27 m, with its doors in two different
places:

```pycon
>>> from ictdesign.planning.floor.hall_brief import BriefDoor
>>> room = hall_sizes(sizes, pod, 8, keep=1).options[0]
>>> # Where its corridors start and end, along the walls beside the rows
>>> room.corridors_mm
((7200, 9030), (20430, 22260), (28260, 30090))
>>> def pods_with(*doors):
...     """The pods the hall planner fits in this room, cables and all."""
...     return len(HallBrief(room.length_mm, room.width_mm, doors=doors).search().best.plan.pods)
>>> # In line with the first corridor and the last
>>> pods_with(BriefDoor("north", 7215), BriefDoor("south", 28_275))
8
>>> # In the end walls, each facing a row
>>> pods_with(BriefDoor("west", 1000), BriefDoor("east", 24_000))
6
```

So `hall-size` puts the doors of its next command in line with the corridors at either end.

## What isn't counted

- **Doors and the ways out.** See above. The planner checks the walk to a door once the hall has some.
- **Cables.** Their lengths, how far they may reach, and how full the trays get.
- **Power and cooling equipment**, but for the places each pod keeps for it in the rows. Units along the walls
  need floor of their own.
- **Floor loads**, and the space above and below the rows.
- **Cost.** A longer wall or a wider span may cost more than the floor it saves.

The columns are assumed too: the structural engineer has to confirm where they stand and their size. The
rooms are rectangles, and the rows run along the first of the two sizes.

## Learn more

- [Start a hall from a short brief](hall-brief.md): the next step, once you have a size and its doors.
- [Choose a room size for your pods](choose-a-room-size.md): the lengths that suit a pod, whatever the number,
  and why there is no golden ratio.
- [Mix kinds of block in one hall](mixed-halls.md): what stands beside what, once you have the room.
- [Compare two hall layouts](compare-hall-layouts.md): when two sizes are both planned.
