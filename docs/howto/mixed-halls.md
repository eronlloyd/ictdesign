---
index: 188
group: "Spaces and data halls"
summary: "plan one data hall with GPU pods, storage rows and general compute rows, each kind with its own cabinet, count, power and rules about what stands beside it."
---

# Mix kinds of block in one hall

Few halls hold one kind of pod. GPU pods in deep, liquid-cooled cabinets often share the room with
storage and general compute rows in ordinary ones. The planner calls each kind a **block** and fits them
all at once, so the storage and compute get what they were promised and the GPU pods get the rest.

Pods of one block are all alike. A pod that is made differently is a block of its own with a count of 1.
The blocks are read by [`planning.floor.mixed`](../reference/planning/floor/mixed.md) and fitted by
[`planning.floor.mixed_fit`](../reference/planning/floor/mixed_fit.md).

If you know the kinds and how many you want, and not yet their files,
[start from a short brief](hall-brief.md#put-several-kinds-of-pod-in-one-hall): it writes the file below for
you.

## Name the blocks

In [the hall's file](plan-a-hall.md), leave only the MDAs in `[pods]` and add a `[[block]]` for each kind:

| In a `[[block]]` | What it says |
|---|---|
| `name` | What the plan, the legend and the tables call it |
| `su`, `sus`, `network` | What one is made of, as in `[pods]`. Each kind of cabinet needs a name of its own across the blocks |
| `cabinet` | The cabinet it stands in, when that isn't the hall's: its name in the library, or [its size](hall-brief.md#describe-your-own-cabinets), such as `{width_mm = 750, depth_mm = 1200, height_mm = 2300}` |
| `count` | Exactly how many |
| `at_least` | So many, and more where they fit |
| `aisle_mm` | The narrowest aisle its rows may have beside them, when that is wider than the hall's |
| `su_gpus`, `su_kw` | The GPUs in one SU, 0 for storage, and what its cabinets draw, for [the scorecard](#count-what-each-block-yields) |

A block with neither `count` nor `at_least` takes the room that is left. If several do, the first one
listed goes first.

Here is a small made-up hall. Its GPU pods stand in cabinets 800 mm wide and 1200 mm deep:

```pycon
>>> from ictdesign.planning.floor.hall_file import example_texts, loads
>>> from ictdesign.planning.floor.hall_results import finish, plan
>>> from ictdesign.planning.floor.rules import loads as loads_rules
>>> from ictdesign.planning.floor.search import search
>>> # GPU pods, one storage block and one compute block in a room of 30 by 27 m
>>> TEXT = """
... format = "ictdesign.hall-layout"
... schema = 1
... name = "Mixed hall"
... rules = "rules.toml"
... cabinet = "generic-cabinet-42u-600x1070"
... [room]
... length_mm = 30000
... width_mm = 27000
... ceiling_mm = 4500
... door = [
...     {name = "Way in", x_mm = 0, y_mm = 800, width_mm = 100, depth_mm = 1800},
...     {name = "Exit", x_mm = 29900, y_mm = 24400, width_mm = 100, depth_mm = 1200},
... ]
... [pods]
... mda = 4
... mdas = 1
... [[block]]
... name = "GPU"
... su = ["NET", "GPU1", "GPU2", "GPU3"]
... sus = 6
... network = {SPINE = 2}
... cabinet = "generic-cabinet-45u-800x1200"
... [[block]]
... name = "Storage"
... su = ["DISK"]
... sus = 16
... network = {S-NET = 2}
... count = 1
... [[block]]
... name = "Compute"
... su = ["CPU"]
... sus = 18
... network = {C-NET = 2}
... count = 1
... [[assembly]]
... name = "Cord"
... build = "MPO-12/APC/unpinned -> MPO-12/APC/unpinned, OS2, 30 m"
... od_mm = 3.0
... [[cable]]
... assembly = "Cord"
... a = "GPU*"
... b = "NET"
... quantity = 24
... within = "su"
... [[cable]]
... assembly = "Cord"
... a = "NET"
... b = "SPINE"
... quantity = 48
... [[cable]]
... assembly = "Cord"
... a = "SPINE"
... b = "S-NET"
... quantity = 32
... within = "hall"
... [[cable]]
... assembly = "Cord"
... a = "*-NET"
... b = "MDA-*"
... quantity = 24
... within = "hall"
... [power]
... it_kw = {"GPU*" = 40, "NET" = 10, "SPINE" = 10, "MDA" = 6, "DISK" = 12, "CPU" = 15, "?-NET" = 5}
... liquid_pct = {"GPU*" = 80}
... """
>>> # Find the best layout, and count the pods of each block
>>> hall, rules = loads(TEXT), loads_rules(example_texts()[1])
>>> found = search(**hall.request(rules))
>>> made = finish(hall, found.designs[:1], rules)[0]
>>> for pod in made.design.plan.pods:
...     print(pod.number, pod.block)
1 GPU
2 GPU
3 GPU
4 GPU
5 Compute
6 Storage
>>> # Draw it, with a color for each block
>>> d = plan(hall, found.best, made)
```

<!-- output: d as mixed-hall.svg -->
![A plan of a room of 30 by 27 m with seven lines of rows across one corridor. Four lines of green GPU cabinets are at the north, each with two blue coolant units, then a short row of blue MDA cabinets, a row of pink Compute cabinets and a row of purple Storage cabinets, which are less deep. The legend names GPU, Compute and Storage](images/mixed-hall.svg)

The rows of one cabinet size stand together in a band across the hall, because a row can't mix depths
without its aisle changing width along the way. An aisle between two sizes is measured from cabinet to
cabinet and is as wide as the stricter side needs.

## See what each block needs

[`block_totals`](../reference/planning/floor/block_totals.md) adds up the power, the heat and the cooling
units of each block, and the weight too when the file has [a `[structure]`](structural-loads.md):

```pycon
>>> from ictdesign.planning.floor.block_totals import block_totals
>>> # IT load, heat to the coolant and to the air, and coolant units, block by block
>>> for t in block_totals(made.design.plan, made.served):
...     print(t.block, t.pods, t.cabinets, t.it_kw, t.liquid_kw, t.air_kw, t.cooling_units)
GPU 4 104 3200 2304.0 896.0 8
Storage 1 18 202 0.0 202.0 0
Compute 1 20 280 0.0 280.0 0
MDA 0 4 24 0.0 24.0 0
```

Only the GPU pods keep places for coolant distribution units. The others are cooled by air, so no pipe
or unit goes to their rows. [Power and cool a planned hall](power-and-cool-a-planned-hall.md)
shows the rest.

## Count what each block yields

[The scorecard](compare-hall-layouts.md) gives the SUs, the GPUs and the IT load of each block and of the
hall, and its load density. Say what one SU holds in the block:

```toml
[[block]]
name = "GPU"
su_gpus = 96
su_kw = 130                                 # from [power] when left out
```

`ictutils hall-score` reads that from the file. With no `su_kw`, the load is that of every cabinet in
`[power]`, network cabinets too, as here. Give [`score`](../reference/planning/scorecard.md) the totals
yourself when there is no file:

```pycon
>>> from ictdesign.planning.scorecard import BlockLoad, score
>>> # What the pods of each block hold together; nobody said how many GPUs the Compute block has
>>> gpus = {"GPU": 4 * 6 * 96, "Storage": 0}
>>> held = {
...     t.block: BlockLoad(gpus.get(t.block), t.it_kw, "the hall's file")
...     for t in block_totals(made.design.plan, made.served)
...     if t.block != "MDA"
... }
>>> card = score(made.design, blocks=held)
>>> for id in ("gpus", "gpus:GPU", "gpus:Compute", "it_mw", "it_mw:Storage", "density"):
...     m = card[id]
...     print(f"{m.name}: {m.text} {m.unit} {m.note}".rstrip())
GPUs: 2,304  not counted: Compute, whose SUs nobody described
GPUs in GPU pods: 2,304
GPUs in Compute pods: -  not given: what an SU holds
IT load: 3.7 MW
IT load of Storage pods: 0.2 MW
IT load over the white space: 4.55 kW/m²
```

A block that nobody described is named, and the totals leave it out. Nothing is guessed.

## Ask for more than fits

When the room can't hold what was asked for, there is no layout. The message names the block that falls
short and how many of it do fit:

```pycon
>>> # Ask for twenty storage blocks in the same room
>>> many = loads(TEXT.replace("S-NET = 2}\ncount = 1", "S-NET = 2}\ncount = 20"))
>>> search(**many.request(rules))
Traceback (most recent call last):
ictdesign.planning.floor.rules.RuleError: The room can't hold every block asked for: 6 of the 20 Storage fit beside 1 Compute.
```

## Say what stands together, and what stays apart

A `[[block_rule]]` keeps blocks `"together"`, with no other pod or MDA between them, or `"apart"`, never
in one line of rows. Its `why` is what a person reads when a layout breaks it:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.planning.floor.mixed import check_blocks
>>> # One tenant has the storage and the compute, and wants them in one area
>>> RULE = """
... [[block_rule]]
... keep = "together"
... blocks = ["Storage", "Compute"]
... why = "One tenant has both"
... """
>>> ruled = search(**loads(TEXT + RULE).request(rules)).best.plan
>>> check_blocks(ruled)
[]
>>> # Swap a GPU pod with the storage by hand, and check again
>>> swap = {"GPU": "Storage", "Storage": "GPU"}
>>> pods = [replace(p, block=swap[p.block]) if p.number in (1, 6) else p for p in ruled.pods]
>>> for problem in check_blocks(replace(ruled, pods=tuple(pods))):
...     print(problem.kind, "|", problem.message)
block-cabinet | Pod 1, Storage, stands in rows for cabinets of another size.
block-cabinet | Pod 6, GPU, stands in rows for cabinets of another size.
block-together | Compute and Storage stand together, and GPU stands among them: One tenant has both
```

The search only returns layouts that keep every rule.

## Give a block its rows

Rows have numbers, counted along each line from the room's corner, and a rule can go by them. With
`keep = "rows"`, a block stands only in the `rows` you name. [Rules for areas](area-rules.md) hold in a mixed
hall too, for the MDA and for the network cabinets of every block. Here the MDA has the first two rows to itself,
and the storage stands next to it:

```pycon
>>> # The MDA in the first line of rows, and the storage in the second
>>> ROWS = """
... [distribution]
... racks = {SPINE = "HDA", S-NET = "HDA", C-NET = "HDA"}
... [[distribution.rule]]
... area = "MDA"
... rows = "1-2"
... [[block_rule]]
... keep = "rows"
... rows = "3-4"
... blocks = ["Storage"]
... why = "Its trunks to the MDA stay short"
... """
>>> hall = loads(TEXT + ROWS)
>>> found = search(**hall.request(rules))
>>> # Which rows each block has now
>>> best = found.best.plan
>>> for name in ("GPU", "Storage", "Compute"):
...     mine = {p.number for p in best.pods if p.block == name}
...     cabinets = [c for c in best.cabinets() if c.pod in mine]
...     print(name, len(mine), sorted({best.rows.row_number(c.line, c.row) for c in cabinets}))
GPU 3 [7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18]
Storage 1 [3, 4]
Compute 1 [5, 6]
>>> d = plan(hall, found.best)
```

<!-- output: d as mixed-hall-rows.svg -->
![The same room with rows from north to south: the blue MDA cabinets in the first line at the west, then purple Storage, pink Compute and three green GPU pods](images/mixed-hall-rows.svg)

Other blocks may use rows 3 and 4 as well, where the storage leaves some. When a rule leaves too little room, the
message names the rule and the block that falls short.

## Carry the trays on racking

[Racking that stands on the floor](hall-racking.md) has its posts in gaps in the rows. Cabinets of 800 mm stand in
bays of three where those of 600 mm stand in bays of four, so that both bays are 2,400 mm long. In rows of the
same length the posts then line up, and one frame goes over both sizes. Where they don't line up, the racking
splits between the two sizes, and each part has its own posts:

```pycon
>>> # The first hall again, with its cable trays on racking, and its power and cooling left out
>>> trays = TEXT.partition("[power]")[0]
>>> hall = loads(trays + "[racking]\nbay_cabinets = [4]\nframes = ['corridor']\n")
>>> found = search(**hall.request(rules))
>>> made = finish(hall, found.designs[:1], rules)[0]
>>> for frame in made.racking.layout.racking:
...     print(frame.name, "|", len(frame.posts), "posts")
Corridor 1 racking, part 1 | 88 posts
Corridor 1 racking, part 2 | 66 posts
>>> # Whether it carries every tray at its full rated load, and what still hangs from the building
>>> made.racking.works, made.racking.hung
(True, 1)
>>> d = plan(hall, found.best, made)
```

<!-- output: d as mixed-hall-racking.svg -->
![The plan with square posts at the front and the back of every row, in one frame over the GPU rows and another over the rows of ordinary cabinets, with no beams across the aisle between the two](images/mixed-hall-racking.svg)

The one support left over is that of the backbone tray over the aisle between the two parts, which hangs from the
building. Busways and coolant pipes over the rows hang from it as well. The parts list has the
posts, beams and plates of both.

## What else follows the blocks

| Part of the plan | What it does in a mixed hall |
|---|---|
| Cables | A `[[cable]]` with `within = "hall"` runs from one block to another, such as `SPINE` to `S-NET` above, in the shared trays. [The cables to buy](cable-bom.md) list each kind |
| [Closed aisles](close-the-aisles.md) | An aisle closes where the cabinets on both sides are the same height. Where they aren't, it stays open and the results name both rows |
| [Opening in phases](open-a-hall-in-phases.md) | `blocks = ["Storage"]` in a phase opens one kind before another |
| [Mirroring](mirror-a-hall.md) and [a newer model](building-changes.md) | Each pod keeps its block, and a check names the block of a cabinet that no longer fits |
| [NetBox](hall-netbox.md), [IFC](hall-ifc.md) and the parts list | Each pod, space and cabinet says which block it belongs to |
| [Drawing set](hand-a-hall-plan-over.md#issue-the-hall-as-a-drawing-set) | A table by block, and the block beside each pod |
| [A fixed MDA](area-rules.md#fix-where-one-mda-stands) | A `[[distribution.mda]]` puts an MDA beside a corridor, in rows or in a part of the room, and the blocks take what is left |

`ictutils hall-plan` prints a column for each block and the totals of the best layout.

No room yet? [Size a hall for the mix](size-a-hall.md#size-a-hall-for-a-mix).
