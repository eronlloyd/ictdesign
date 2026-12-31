---
index: 153
group: "Spaces and data halls"
summary: "the size of a room, its doors and a GPU system turned into the two files the hall planner reads, with every value nobody gave listed, its reason and who should confirm it."
---

# Start a hall from a short brief

[The hall planner](plan-a-hall.md) reads a file that names every cabinet, cable and rule. At the start of
a job you know less than that. `ictutils hall-brief` takes the room, its doors and the GPU system, works
out or recommends the rest, and writes the file for you. It also takes
[your own cabinets](#describe-your-own-cabinets). In Python it is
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
| `--system` | `dgx-gb200`, `dgx-gb300`, `dgx-vera-rubin-nvl72` or `amd-helios` | `dgx-gb200` |
| `--cabinets` | A file with [your own cabinets](#describe-your-own-cabinets), in place of `--system` | None |
| `--block` | One of [several kinds of pod](#put-several-kinds-of-pod-in-one-hall), in place of `--system`; repeat it for each | None |
| `--pod-sus` | The scalable units in a pod | 4 |
| `--cooling` | Whether the cooling units stand in the `rows` or `outside` them | `rows` |
| `--mda` | The cabinets in each of the two distribution areas | 8 |
| `--ceiling`, `--column-bay`, `--column-size` | The clear height and the columns | 4 m, 12.5 m, 400 mm |
| `--rule walk=60` | Your own value for a rule, by the id in the last column | The value listed |

## Read what it assumed

What the reference architecture settles is **inferred**: how many cabinets a scalable unit has, which
switches fill the pod's own cabinets, and every cord between them. What it leaves open is
**recommended**. Nobody has confirmed either, so take the list to the people in its fourth column.

For `amd-helios` the fabric is recommended too, because no reference architecture is published for it. Its
power, size and weight come from a maker's product sheet.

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

## Describe your own cabinets

A hall for other equipment needs four things about each kind of cabinet: how many there are, what one draws,
how many cables leave it, and where they go. Here are render nodes in cabinets of 800 by 1200 mm. Every eight
share a leaf cabinet, and every 32 share a pair of core cabinets. In Python they are described with
[`planning.floor.hall_cabinets`](../reference/planning/floor/hall_cabinets.md):

```pycon
>>> from ictdesign.planning.floor.hall_cabinets import ComputeCabinet, HallCabinets, NetworkCabinet
>>> # The cabinet the hall is for, and how many cables go from it to each kind of network cabinet
>>> render = ComputeCabinet(
...     "RENDER",
...     it_kw=40,
...     liquid_pct=70,
...     weight_kg=1400,
...     size_mm=(800, 1200, 2200),
...     cables={"LEAF": 16},
... )
>>> # The network cabinets: how many, for how many of those
>>> leaf = NetworkCabinet("LEAF", count=1, serves=8, it_kw=12, cables={"CORE": 64})
>>> core = NetworkCabinet("CORE", count=2, serves=32)
>>> own = HallCabinets(render, (leaf, core))
>>> # Keep the description for this hall and the next
>>> path = own.save("render.toml")
```

The file says the same, so you can also write it by hand:

```toml
format = "ictdesign.hall-cabinets"
schema = 1

[compute]
name = "RENDER"
it_kw = 40
cables = { LEAF = 16 }
liquid_pct = 70
weight_kg = 1400
size_mm = [800, 1200, 2200]

[[network]]
name = "LEAF"
count = 1
serves = 8
cables = { CORE = 64 }
it_kw = 12

[[network]]
name = "CORE"
count = 2
serves = 32
```

- **The scalable unit** is what the smallest network cabinet serves: here eight render cabinets and their leaf.
- **Cables** count from one cabinet to all of a kind. The 64 from a leaf cabinet are 32 to each core cabinet.
- **The size** is that of every place in the hall, so the network cabinets get it too.
- **Left out**, the weight isn't checked, and the size, the cable and a network cabinet's power are
  recommended and listed. `cord` names another cable, such as `"LC/UPC -> LC/UPC, OS2, 20 m"`.

Give the file in place of a GPU system:

```console
$ ictutils hall-brief render-hall --length "50 m" --width "26 m" --column-rows 1 --door "west 0.8 m" --door "east 23.4 m" --cabinets render.toml
How          What                              Value                            Confirm with  Rule
-----------  --------------------------------  -------------------------------  ------------  ------------
inferred     Cabinets of a scalable unit       8 RENDER and 1 LEAF              network
inferred     Cabinets a pod shares             2 CORE                           network
recommended  Cables between the cabinets       MPO-12 cords of OS2 fiber        network
recommended  Power of a CORE cabinet           16 kW                            electrical
recommended  Trunks to the distribution areas  24 to each, from each of 2 CORE  network
recommended  Distribution areas                2 of 8 cabinets                  owner
recommended  Positions kept for cooling units  10 in each pod                   mechanical
recommended  Narrowest aisle                   1,829 mm                         owner         aisle-min
recommended  Widest aisle                      2,440 mm                         owner         aisle-max
recommended  Narrowest corridor                1,830 mm                         owner         corridor-min
recommended  Widest corridor                   3,050 mm                         owner         corridor-max
recommended  Shortest row                      8 cabinets                       owner         row-min
recommended  Longest row                       19 cabinets                      owner         row-max
recommended  Fullest tray                      50 %                             owner         tray-fill
recommended  Longest walk to a door            45 m                             architect     walk

Written: render-hall/hall.toml, render-hall/rules.toml
Next: ictutils hall-plan render-hall/hall.toml -o render-hall/layouts
An early plan. It leaves out:
- Construction documents, or a check against a building code
- The storage, management and out-of-band networks
- Raised floors and the way in for equipment
- Power feeds and the cooling plant
- A room read from a building model
- Prices
```

The longest row is 19 cabinets here and not 26, because these are wider: the row is as long as before.
`hall.toml` also has the power of the cabinets and the weights you gave, so `ictutils hall-plan` checks the
cooling and the floor with them.

```pycon
>>> # The same hall, with these cabinets in place of a GPU system
>>> brief = HallBrief(length_mm=50_000, width_mm=26_000, column_rows=1, doors=doors, cabinets=own)
>>> found = brief.search()
>>> # The pods it holds, and the places each one needs for its cooling units
>>> found.best.goals["pods"], brief.cooling_positions
(5, 6)
>>> d = plan(brief.hall(), found.best)
```

<!-- output: d as hall-brief-own-cabinets.svg -->
![The hall with five pods of wider cabinets either side of its corridors, their network cabinets and cooling units, and two distribution areas](images/hall-brief-own-cabinets.svg)

One hall can have several kinds of pod, [each with its own cabinets](#put-several-kinds-of-pod-in-one-hall).

### Fill a cabinet from the device library

You may know which servers and switches stand in a cabinet, and not what it draws. Give its `devices` then, by
their names in the library's [device types](../reference/spaces/racks.md), and leave out the power, the weight
and the GPUs. This suits servers cooled by air that share a cabinet, such as four DGX B200:

```pycon
>>> # Four servers to a cabinet, with eight fabric cables from each one
>>> dgx = ComputeCabinet(
...     "DGX", devices={"nvidia-dgx-b200": 4}, size_mm=(600, 1200, 2000), cables={"LEAF": 32}
... )
>>> # What they come to
>>> print(f"{dgx.power_kw} kW, {dgx.full_kg:g} kg, {dgx.gpu_count} GPUs")
57.2 kW, 733 kg, 32 GPUs
>>> # Eight switches in each network cabinet
>>> switches = {"nvidia-qm9700": 8}
>>> leaf = NetworkCabinet("LEAF", count=1, serves=8, devices=switches, cables={"CORE": 256})
>>> core = NetworkCabinet("CORE", count=2, serves=32, devices=switches)
>>> own = HallCabinets(dgx, (leaf, core))
>>> brief = HallBrief(length_mm=50_000, width_mm=26_000, column_rows=1, doors=doors, cabinets=own)
>>> # What was added up, for someone to confirm
>>> for a in brief.assumptions():
...     if a.name.startswith(("Power", "Weight", "Ports")):
...         print(f"{a.name}: {a.value}")
Power of a DGX cabinet: 57.2 kW
Weight of a DGX cabinet: 733 kg
Ports of a DGX cabinet: 48 for 32 cables
Power of a LEAF cabinet: 16 kW
Weight of a LEAF cabinet: Not known
Ports of a LEAF cabinet: 512 for 512 cables
Power of a CORE cabinet: 16 kW
Weight of a CORE cabinet: Not known
Ports of a CORE cabinet: 512 for 512 cables
>>> # Find the layouts
>>> found = brief.search()
>>> found.best.goals["pods"], f"{found.best.goals['pods'] * brief.pod_gpus:,} GPUs"
(9, '9,216 GPUs')
>>> d = plan(brief.hall(), found.best)
```

<!-- output: d as hall-brief-devices.svg -->
![The hall with nine pods of air-cooled server cabinets either side of its corridors, each with its leaf and core cabinets, and two distribution areas](images/hall-brief-devices.svg)

All the heat of these cabinets goes into the room's air, 57 kW from each server cabinet. The brief leaves out
the cooling plant, so ask a mechanical engineer whether the room can take that away.

In the file it is one line under `[compute]` or `[[network]]`, such as `devices = { nvidia-dgx-b200 = 4 }`.

- **Power** is the most that each device draws. A switch whose draw the library doesn't know counts as 2 kW, and
  the list says so. For any other device without one, give `it_kw`.
- **Weight** is the devices and 165 kg for the empty cabinet. When a device's weight isn't known, nor is the
  cabinet's: give `weight_kg`.
- **Ports** leave out those for management, and the cables leave out the trunks to the distribution areas. A
  cabinet with too few is listed and not refused, as one port can take several cables.
- **Your own value** counts first: with `it_kw` or `weight_kg`, that one isn't added up.

## Put several kinds of pod in one hall

GPU pods often share a hall with storage and general compute. Give a `--block` for each kind: a name, then a GPU
system or the file with your own cabinets, and how many. Describe the cabinets that aren't in a reference
architecture first:

```pycon
>>> # Twelve storage cabinets to a pair of leaf cabinets
>>> disk = ComputeCabinet("DISK", it_kw=12, weight_kg=1100, cables={"LEAF": 8})
>>> path = HallCabinets(disk, (NetworkCabinet("LEAF", count=2, serves=12),)).save("storage.toml")
>>> # Ten compute cabinets to a leaf cabinet, and two core cabinets for the pod
>>> cpu = ComputeCabinet("CPU", it_kw=15, cables={"LEAF": 8})
>>> leaf = NetworkCabinet("LEAF", count=1, serves=10, cables={"CORE": 32})
>>> core = NetworkCabinet("CORE", count=2, serves=40)
>>> path = HallCabinets(cpu, (leaf, core)).save("compute.toml")
```

```console
$ ictutils hall-brief mixed-hall --length "50 m" --width "36 m" --door "west 0.8 m" --door "east 33.4 m" --block "GPU=dgx-gb200" --block "Storage=storage.toml, count=1, sus=2" --block "Compute=compute.toml, count=1, sus=2"
Kind of pod  How many        Cabinets in each  Kept for cooling  GPUs   IT load
-----------  --------------  ----------------  ----------------  -----  --------
GPU          As many as fit  42                16                2,304  4,000 kW
Storage      1               28                0                 0      352 kW
Compute      1               24                0                 0      364 kW

Kind of pod  How          What                                           Value                                       Confirm with  Rule
-----------  -----------  ---------------------------------------------  ------------------------------------------  ------------  ------------
GPU          inferred     Cabinets of a scalable unit                    8 GPU and 2 network                         network
GPU          inferred     Cabinets a pod shares                          2 CORE                                      network
GPU          inferred     GPUs in a pod                                  2,304                                       network
GPU          inferred     Power of a GPU cabinet                         120 kW                                      electrical
GPU          inferred     Heat the coolant takes                         85%                                         mechanical
GPU          inferred     Cords from a GPU cabinet                       72 MPO-12                                   network
GPU          inferred     Longest cord allowed                           50 m                                        network
GPU          recommended  Scalable units in a pod                        4                                           owner
GPU          recommended  How many pods                                  As many as fit                              owner
GPU          recommended  Trunks to the distribution areas               24 to each, from each of 2 CORE             network
GPU          recommended  Positions kept for cooling units               16 in each pod                              mechanical
Storage      inferred     Cabinets of a scalable unit                    12 DISK and 2 STORAGELEAF                   network
Storage      recommended  Size of every cabinet                          600 by 1070 mm, 2,000 mm high               owner
Storage      recommended  Cables between the cabinets                    MPO-12 cords of OS2 fiber                   network
Storage      recommended  Power of a STORAGELEAF cabinet                 16 kW                                       electrical
Storage      recommended  Cabinets with another name                     STORAGELEAF for LEAF                        network
Storage      recommended  Trunks to the distribution areas               24 to each, from each of STORAGELEAF        network
Compute      inferred     Cabinets of a scalable unit                    10 CPU and 1 COMPUTELEAF                    network
Compute      inferred     Cabinets a pod shares                          2 COMPUTECORE                               network
Compute      recommended  Size of every cabinet                          600 by 1070 mm, 2,000 mm high               owner
Compute      recommended  Cables between the cabinets                    MPO-12 cords of OS2 fiber                   network
Compute      recommended  Power of a COMPUTELEAF or COMPUTECORE cabinet  16 kW                                       electrical
Compute      recommended  Cabinets with another name                     COMPUTELEAF for LEAF, COMPUTECORE for CORE  network
Compute      recommended  Trunks to the distribution areas               24 to each, from each of 2 COMPUTECORE      network
The hall     recommended  Distribution areas                             2 of 8 cabinets                             owner
The hall     recommended  Narrowest aisle                                1,829 mm                                    owner         aisle-min
The hall     recommended  Widest aisle                                   2,440 mm                                    owner         aisle-max
The hall     recommended  Narrowest corridor                             1,830 mm                                    owner         corridor-min
The hall     recommended  Widest corridor                                3,050 mm                                    owner         corridor-max
The hall     recommended  Shortest row                                   10 cabinets                                 owner         row-min
The hall     recommended  Longest row                                    26 cabinets                                 owner         row-max
The hall     recommended  Fullest tray                                   50 %                                        owner         tray-fill
The hall     recommended  Longest walk to a door                         45 m                                        architect     walk

Written: mixed-hall/hall.toml, mixed-hall/rules.toml
Next: ictutils hall-plan mixed-hall/hall.toml -o mixed-hall/layouts
An early plan. It leaves out:
- Construction documents, or a check against a building code
- The storage, management and out-of-band networks
- Raised floors and the way in for equipment
- Power feeds and the cooling plant
- A room read from a building model
- Prices
```

The list has a column for the kind of pod, so each value still goes to the person who can confirm it. After the
name, a `--block` can have:

| Key | What it says | When left out |
|---|---|---|
| `count` | Exactly how many | As many as fit |
| `at-least` | So many, and more where they fit | |
| `sus` | The scalable units in one | 4 |
| `trunks` | How many go from each of its top network cabinets to each distribution area | Recommended, and listed |
| `aisle` | The narrowest aisle beside its rows, such as `"2.4 m"` | The hall's |

Storage and compute both have a LEAF cabinet here. The first kind keeps the name, and the next gets its own with
the block's name before it, so that no cable goes to the wrong one.

```pycon
>>> from ictdesign.planning.floor.brief_blocks import BriefBlock
>>> # The same three kinds
>>> kinds = (
...     BriefBlock.read("GPU=dgx-gb200"),
...     BriefBlock.read("Storage=storage.toml, count=1, sus=2"),
...     BriefBlock.read("Compute=compute.toml, count=1, sus=2"),
... )
>>> doors = (BriefDoor.read("west 0.8 m"), BriefDoor.read("east 33.4 m"))
>>> brief = HallBrief(length_mm=50_000, width_mm=36_000, doors=doors, blocks=kinds)
>>> found = brief.search()
>>> [sum(p.block == k.name for p in found.best.plan.pods) for k in kinds]
[9, 1, 1]
>>> d = plan(brief.hall(), found.best)
```

<!-- output: d as hall-brief-mixed.svg -->
![The hall with green GPU pods, a purple storage block and a pink compute block, two distribution areas, and trays shaded by how full they are](images/hall-brief-mixed.svg)

[Mix kinds of block in one hall](mixed-halls.md) goes on from there: which stand together or apart, which rows
they may use, and what each one needs.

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
