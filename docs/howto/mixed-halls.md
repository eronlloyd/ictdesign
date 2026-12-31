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

## What else follows the blocks

| Part of the plan | What it does in a mixed hall |
|---|---|
| Cables | A `[[cable]]` with `within = "hall"` runs from one block to another, such as `SPINE` to `S-NET` above, in the shared trays. [The cables to buy](cable-bom.md) list each kind |
| [Closed aisles](close-the-aisles.md) | An aisle closes where the cabinets on both sides are the same height. Where they aren't, it stays open and the results name both rows |
| [Opening in phases](open-a-hall-in-phases.md) | `blocks = ["Storage"]` in a phase opens one kind before another |
| [Mirroring](mirror-a-hall.md) and [a newer model](building-changes.md) | Each pod keeps its block, and a check names the block of a cabinet that no longer fits |
| [NetBox](hall-netbox.md), [IFC](hall-ifc.md) and the parts list | Each pod, space and cabinet says which block it belongs to |
| [Drawing set](hand-a-hall-plan-over.md#issue-the-hall-as-a-drawing-set) | A table by block, and the block beside each pod |

`ictutils hall-plan` prints a column for each block and the totals of the best layout.

## What it doesn't do yet

- [Area rules](area-rules.md) for rows, and [racking on the floor](hall-racking.md) under blocks with
  different cabinets, stop with a message.
- [`ictutils hall-size`](size-a-hall.md) sizes a hall for one kind of pod.
- [The scorecard](compare-hall-layouts.md) counts scalable units for the first block only.
