---
index: 111
group: "Spaces and data halls"
summary: "from one TOML file and a building model to ranked data hall layouts, a plan of the best and advice on what would fit more, with one command."
---

# Plan a hall from one command

Say what a hall is made of in one file, and `ictutils hall-plan` finds its best layouts: rows clear of
the columns, pods, MDAs and trays in place, the cables laid and every rule checked. It is
[the search](search-a-hall.md) and [the advice](reach-a-goal.md) of the other guides, with no Python to
write. The file is read by
[`planning.floor.hall_file`](../reference/planning/floor/hall_file.md).

## Start from the example

```console
$ ictutils hall-plan --example hall-1
written: hall-1/hall.toml, hall-1/rules.toml
```

`rules.toml` is [a rule file](layout-rules.md): the sizes to work within, what every layout must meet
and what makes one better. `hall.toml` says the rest:

| Data | In `hall.toml` | Notes |
|---|---|---|
| The room | `[room]` | `ifc`, and `space` for one room of a building. Or [`saved`](one-hall.md#plan-the-hall-without-the-whole-model), that room read before. Without a model, its size, `column`s and `door`s. For [an L-shaped room, or columns nobody knows yet](room-shapes.md), its `outline` and a `column_grid` |
| An expansion joint | `[[joint]]` | [Where a joint of the building goes through the room, and how far it moves](building-expansion-joints.md). One the model names is found without it |
| What a pod is made of | `[pods]` | The cabinets of a scalable unit in order from the corridor, how many units, the racks they share, the MDAs |
| Several kinds of pod | `[[block]]`, `[[block_rule]]` | [GPU pods beside storage and compute](mixed-halls.md), each kind with its own cabinet and count, and which stand together. All pods are alike when they are left out |
| Each cable assembly | `[[assembly]]` | A name and [the line that describes it](../reference/cabling/build.md). `od_mm`, the maker's cable diameter, wins over the line's. `lengths_m`, the stock lengths it comes in, is for [the cables to buy](cable-bom.md) |
| Which cabinets send how many cables to which | `[[cable]]` | `*` stands for any letters. `within` an `su`, a `pod` or the `hall` |
| The cabinet and the trays | `cabinet`, `[trays]` | A 600 by 1070 mm cabinet, and 24 and 30 in basket trays, when left out. `cabinet` is a name from the rack catalog, or a size: `{ width_mm = 800, depth_mm = 1200, height_mm = 2200 }`. `held_by = "center-hanger"` hangs the trays [by one rod](tray-supports.md#in-the-hall-planner) where they are narrow enough. `[[trays.tier]]` gives [a stacked tray tier its own size](tray-tier-sizes.md). `backbone_trays = 2` lays [a second backbone tray](diverse-trunks.md#lay-a-second-backbone-tray) over each main corridor |
| Closed aisles | `[containment]` | [Hot or cold aisles to close](close-the-aisles.md). None are when it is left out |
| What the doors are for | `[doors]` | [Check-in, emergency exits and equipment](hall-doors.md), and who may use them. Every door is only a way out when it is left out. `[doors.check_in]` lets the search pick the check-in door |
| What is on the doors | `[security]` | [Locks, readers, alarms and the controller](secure-hall-doors.md). Nothing says how the doors are secured when it is left out |
| What has to move | `[equipment]` | [Cabinets, lifts and the doors they use](equipment-routes.md). No routes are checked when it is left out |
| The way in | `[way_in]` | [From the dock to the hall](way-in-from-the-dock.md): the dock's doors, and what lifts, ramps and floors on the way allow. For a room from an IFC file |
| Several fabrics, and which are on | `fabric` on each `[[cable]]`, `fabric_maps`, `[[scenario]]` | [Production, storage and management](fabric-maps.md) over one hall. One fabric, when left out |
| Which rows each area may use | `[distribution]` | [The MDA in the first rows of a pod](area-rules.md), and the like. Any row, when it is left out |
| What to keep free | `[grid]`, `[[area]]` | The floor's tiles, and [areas reserved](reserve-floor-areas.md) for a lift, staging or later growth. None are when it is left out |
| Racking on the floor | `[racking]` | [Posts and beams that carry the trays](hall-racking.md). They hang from the building when it is left out |
| Ceiling grids | `[ceiling]` | The [makers' ceiling grids](ceiling-grid.md#compare-the-makers-ceilings) that hold the hung trays at their full rated load, the fewest hangers first |
| A raised floor | `[raised_floor]` | [Its height and panel, and what each cabinet weighs full](raised-floor-hall.md). The cabinets stand on the slab when it is left out |
| What runs under it | `[underfloor]` | [Which cables go below, the heat to cool and the bonding grid](plan-underfloor.md). Every tray is overhead when it is left out |
| What carries the hall | `[structure]` | [The slab, the structural engineer's ratings and what the cabinets weigh](structural-loads.md#check-them-from-the-halls-file). The structural loads aren't checked when it is left out |
| Cameras, Wi-Fi and lights | `[cameras]`, `[wireless]`, `[lights]` | [What each must do](hall-devices.md); the best layout then gets them. None are placed when they are left out |
| What the title blocks say | `[sheets]` | The project, the client, the firm, the dates and the revisions on [the drawing set](hand-a-hall-plan-over.md#issue-the-hall-as-a-drawing-set). The set is in the hall's name on A1 when it is left out |
| A layout to keep | `[template]` | [A saved layout](layout-as-a-template.md) whose rows and pods stay, or its rows alone. The hall is searched when it is left out |
| How to search | `[search]` | Which way the rows run, slack at the cable ends, how many layouts to keep |

Every number in the example is made up. Replace them with your project's, and give the building model
as soon as there is one. [One hall of a building](one-hall.md) shows how a space is found in it:

```toml
[room]
ifc = "building.ifc"
space = "Data hall 1"
```

## Find the layouts

```console
$ ictutils hall-plan hall-1/hall.toml -o hall-1/layouts --quiet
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
Note: the room is made up: give a building model (ifc) before relying on it.
Note: no stock lengths were given for MPO cord, MPO trunk: the bill lists the routed lengths.
Note: the trunks of MDA A and MDA B share main corridors 1 and 2 and 99.6 m of tray. Losing one tray or fitting can take a pod off both: Pod 1, Pod 3, Pod 4, Pod 5, Pod 6, Pod 7 and Pod 8. Diverse paths are preferred; the hall's availability requirement says whether they are required.
Note: these limits are design choices. Where the adopted code or the authority having jurisdiction asks for more, that wins.
Written: hall-1/layouts/layout-1.json, hall-1/layouts/layout-2.json, hall-1/layouts/layout-3.json, hall-1/layouts/layout-4.json, hall-1/layouts/layout-5.json, hall-1/layouts/layouts.csv, hall-1/layouts/layout-1.svg, hall-1/layouts/layout-1-bom.csv, hall-1/layouts/layout-1-overhead.svg
```

Without `--quiet`, it says how far it is on standard error. `--workers 4` shares a large hall between four
processors and finds the same layouts. The folder then holds:

- `layout-1.json` and so on: each layout as [a record](../standards/records.md), best first, to open in
  Python with `ictdesign.serialize.load`, check, change, [count and load into NetBox](hall-netbox.md) or
  [give back to the architect as IFC](hall-ifc.md), and to
  [check again when the building changes](building-changes.md);
- `layouts.csv`: how many pods each layout has and how full its fullest tray is, for
  [`hall-check`](building-changes.md#list-the-layouts-of-a-building) to list;
- `layout-1.svg`: a plan of the best, its trays shaded by how much of their fill limit is used;
- `layout-1-bom.csv`: [the cables to buy](cable-bom.md) for the best, by assembly and length;
- `layout-1-overhead.svg`: [a section](overhead-section.md) through the row with the most over it, with the
  clear height over the cabinets and in the aisles;
- `layout-1-assemblies.pdf`, with `--assemblies`: [the schedule of cable assemblies](cable-bom.md#print-the-assembly-schedule);
- `layout-1-study.json`, with `--study`: the cables as [a tray study](tray-tier-sizes.md#study-the-trays) reads
  them;
- `layout-1-handoff.pdf` and `layout-1-assumptions.csv`, with `--handoff`: [a sheet for each
  person](hand-a-hall-plan-over.md) who has to agree to the plan, and every value it assumes;
- `layout-1-sheets.pdf`, with `--sheets`: all of it as [one numbered drawing
  set](hand-a-hall-plan-over.md#issue-the-hall-as-a-drawing-set), with a title block on every sheet;
- `layout-1-explained.svg`, with `--explain`: [an animation](explain-in-steps.md#let-the-planner-explain-its-result)
  of the result, what limits it, its rules and its problems, to open in a browser;
- `searched`: what was tried, so that the same question is answered at once the next time.

[Compare two hall layouts](compare-hall-layouts.md) scores any of them: its GPUs and megawatts, its
cables, its walks and its floor load, on its own or beside another.
[Check a hall against an OCP platform](check-a-hall-against-ocp.md) grades one against a platform's
requirements.

The notes at the end are what to look at before you rely on a layout: a made-up room, an assembly
shorter than its longest run, or [MDAs whose trunks don't run apart](diverse-trunks.md).

## Ask for more

`--target` asks what it would take to bring the first goal to a number, here nine pods:

```console
$ ictutils hall-plan hall-1/hall.toml -o hall-1/layouts --target 9 --quiet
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

Pods: 8 under the rules as they are; 9 asked for.
- Narrowest aisle from 1829 to 1676 mm: reaches 9. Ask: owner.
- Narrowest corridor from 1830 to 1524 mm: no layout found reaches it, and none can pass 9.
- Widest corridor from 3050 to 3660 mm: no layout found reaches it, and none can pass 9.
- Widest aisle from 2440 to 3050 mm: no layout found reaches it, and none can pass 9.
Note: the room is made up: give a building model (ifc) before relying on it.
Note: no stock lengths were given for MPO cord, MPO trunk: the bill lists the routed lengths.
Note: the trunks of MDA A and MDA B share main corridors 1 and 2 and 99.6 m of tray. Losing one tray or fitting can take a pod off both: Pod 1, Pod 3, Pod 4, Pod 5, Pod 6, Pod 7 and Pod 8. Diverse paths are preferred; the hall's availability requirement says whether they are required.
Note: these limits are design choices. Where the adopted code or the authority having jurisdiction asks for more, that wins.
Written: hall-1/layouts/layout-1.json, hall-1/layouts/layout-2.json, hall-1/layouts/layout-3.json, hall-1/layouts/layout-4.json, hall-1/layouts/layout-5.json, hall-1/layouts/layouts.csv, hall-1/layouts/layout-1.svg, hall-1/layouts/layout-1-bom.csv, hall-1/layouts/layout-1-overhead.svg
```

Only the changes that `rules.toml` lists under `try` are tested, and `ask` says who has to agree.
`--together 2` tries them two at a time when no single one is enough.

## Use it in a script

`--json` prints the same as data. The exit code is 0 when a layout meets every limit, and the target if
there is one; 1 when none does; and 2 when a file can't be used, with a message that names the field. In
Python, the same file gives the arguments of a search:

```pycon
>>> from ictdesign.planning.floor.hall_file import load, write_example
>>> from ictdesign.planning.floor.hall_results import plan
>>> from ictdesign.planning.floor.search import search
>>> # Write the example files, then read them
>>> files = write_example("hall-2")
>>> hall = load("hall-2/hall.toml")
>>> # Find the best layout
>>> found = search(**hall.request())
>>> found.best.goals
{'pods': 8, 'tray-room': 22.3}
>>> # Draw it
>>> d = plan(hall, found.best)
```

<!-- output: d as plan-a-hall.svg -->
![The example hall with eight pods either side of two main corridors, the two MDAs in blue, rows clear of the three columns, and every tray shaded by how much of its fill limit is used](images/plan-a-hall.svg)

This is the drawing the command writes to `layout-1.svg`. In the file it also has a line under it,
"© 2026 ictdesign.dev · CC BY 4.0", with the year of the release. Every drawing and PDF the command writes
says so, and so does its metadata. For a file of your own, [`credited`](../reference/refsheets/layout.md)
adds the line to any drawing.
[Put power and cooling on a hall plan](power-and-cooling.md) says whether those pods can be fed and
cooled, and [Check a hall's structural loads](structural-loads.md) what they put on the floor and hang
overhead. [Open a hall in phases](open-a-hall-in-phases.md) says what to buy and how full the trays are
as its pods go in. [Plan a large GB200 hall](plan-a-large-hall.md) does it for a hall of 19 pods. An agent can plan a hall too, with [the `hall_plan` tool](mcp-server.md#plan-a-data-hall).

## Let your editor check the file

The hall's file has [a JSON Schema](../schemas/hall-layout-1.schema.json). An editor that reads TOML schemas, such as
VS Code with the Even Better TOML extension, then lists the fields as you type and marks a wrong name. Put this
line at the top of the file:

```toml
#:schema https://www.ictdesign.dev/schemas/hall-layout-1.schema.json
```

Without such an editor, the command says where a mistake is:

```pycon
>>> from pathlib import Path
>>> from ictdesign.planning.floor.rules import RuleError
>>> # The example with the number of scalable units misspelled
>>> text = Path("hall-2/hall.toml").read_text()
>>> _ = Path("hall-2/typo.toml").write_text(text.replace("\nsus = ", "\nsuz = "))
>>> # The file, the line and the field
>>> try:
...     load("hall-2/typo.toml")
... except RuleError as e:
...     print(e)
hall-2/typo.toml, line 36: pods: unknown field(s) suz for a HallPods.
```

## Keep a variation in a file of its own

To try a change, or to plan a second hall like the first, name the other file under `extends` and write only what
differs:

```pycon
>>> # The same hall with one scalable unit a pod
>>> _ = Path("hall-2/small-pods.toml").write_text("""
... format = "ictdesign.hall-layout"
... schema = 1
... extends = "hall.toml"
... name = "Hall 1, one unit a pod"
...
... [pods]
... sus = 1
... """)
>>> variation = load("hall-2/small-pods.toml")
>>> hall.pods.sus, variation.pods.sus
(8, 1)
>>> # The rest is as in the file it extends
>>> variation.cable == hall.cable
True
>>> [Path(name).name for name in variation.files]
['small-pods.toml', 'hall.toml']
```

`ictutils hall-plan` takes such a file as any other, and its results name both. What a variation gives is laid over the
other file:

- a table, such as `[pods]`, changes only the fields it gives;
- in a list of things with names, such as `[[assembly]]` or a room's columns, an entry with the same name changes
  that one, and a new name adds one;
- any other list, such as `[[cable]]`, takes the place of the whole list;
- `leave_out = ["racking", "area.Lift parking"]` drops what the variation doesn't want.

A variation may extend another one. To keep a layout you already have and change the rest, [use it as a
template](layout-as-a-template.md).
[`planning.floor.hall_source`](../reference/planning/floor/hall_source.md) reads them.
