---
index: 102
group: "Pathways"
summary: "the data a tray study needs, the JSON file that holds it, and the command that turns the file into a PDF report."
---

# Report on cable trays from one JSON file

Which trays run out of room, which cables are too short, and which ports are used twice? Put the
hall, its racks, its trays and its cables in one JSON file, and `ictutils tray-study` answers with
a PDF report. An IFC model of the hall can stand in for the racks and trays. The file is read by
[`routing.tray_records`](../reference/routing/tray_records.md), and the report is drawn by
[`routing.density_report`](../reference/routing/density_report.md). To set up the same study in Python
and edit it, see
[following cables through every tray branch](tray-branches.md). To compare several designs, see
[judging them by a rule file](layout-rules.md).

## The data to gather

Without these there is no study:

| Data | In the file | Why |
|---|---|---|
| The floor's size | `name`, `width_mm`, `depth_mm` | The plan is drawn on it |
| Each rack: type, place, facing | `racks` | Where cables enter and leave the trays |
| Each tray: centerline and product, or width | `trays` | The graph cables run along, and the area they fill |
| Each cable assembly, as a [builder line](../reference/cabling/build.md) | `assemblies` | Its cable's diameter, its length and its pulling head |
| Each cable: its assembly and the rack at both ends | `cables` | What runs where, and how many |

The first three can come from an [IFC model of the hall](#take-the-racks-and-trays-from-an-ifc-model)
instead.

A hall [planned by `ictutils hall-plan`](tray-tier-sizes.md#study-the-trays) writes the whole file.

These can come later. Each adds something to the report:

| Data | In the file | What it adds | When left out |
|---|---|---|---|
| Equipment and its rack unit | `devices` | The length inside the rack, down to the port | Length is counted to the top of the rack |
| Ports at both ends | `ports` of a cable's `a` and `b` | Ports used twice, and a list cable by cable | A row with a `quantity` will do |
| Which way each cable goes | `routes`, and a cable's `route` | The real path | The shortest way through the trays |
| Stacked trays | `tray_tiers`, `tray_tier`, and `tray_tiers_mm` of a tray for sizes of their own | Fill of each tray tier | One tray tier, or all of one size |
| When each cable goes in | `phase` | Fill after each phase | All in phase 1 |
| Cables planned, decommissioned or removed | `status` of a cable | [The trays as they stand](#keep-the-file-current) | All `active` |
| Slack coiled in a tray | `coils` | Its fill and height, and grips it blocks | None |
| Slack at the ends | `slack_mm` | A longer reach | 0, and the report says so |
| Cable diameter, pulling grip, bend radius | `od_mm`, `grip_od_mm`, `min_bend_radius_mm` of an assembly | The maker's values | What the builder line or cable type gives |
| Tray height and loading depth | `elevation_mm`, `depth_mm` of a tray | Rise from the racks; stacking height | 2,700 mm and 100 mm |
| The fill rule | `standard`, `fill_limit_pct` | The project's own limit | TIA: 50% limit, 25% target |

Ports alone don't change a tray's fill. That comes from the racks, the assemblies and how many
there are, so a study can start before anyone has assigned a port.

## The file

Print an example and edit it:

```console
$ ictutils tray-study --example > hall.json
```

It describes the hall of the [tray branch guide](tray-branches.md), with a row for each record.
All lengths are in millimeters, measured from the floor's north-west corner, except a cable's,
in meters. Shortened, it reads:

```json
{
  "format": "ictdesign.tray-study",
  "schema": 1,
  "name": "Hall 1",
  "width_mm": 13600,
  "depth_mm": 12600,
  "slack_mm": 1000,
  "starts": ["MDA"],
  "racks": [
    {"name": "MDA", "type": "generic-cabinet-42u-600x1070", "x_mm": 1900, "y_mm": 5530.2, "facing": "north"},
    {"name": "B6", "type": "generic-cabinet-42u-600x1070", "x_mm": 9600, "y_mm": 5530.2, "facing": "north"}
  ],
  "trays": [
    {"name": "MDA feed", "points_mm": [[1500, 5935], [3400, 5935]], "product": "generic:ladder-24x4"},
    {"name": "Row B", "points_mm": [[3400, 5935], [11700, 5935]], "product": "generic:ladder-24x4"}
  ],
  "devices": [
    {"name": "MDA-SW1", "rack": "MDA", "u": 40},
    {"name": "B6-SW1", "rack": "B6", "u": 40}
  ],
  "assemblies": [
    {"name": "Cat 6A cord", "build": "8P8C → 8P8C, Cat6A, 20 m"},
    {"name": "OS2 cord", "build": "2 × LC/UPC → 2 × LC/UPC, OS2, 50 m, od 3 mm", "min_bend_radius_mm": 50}
  ],
  "routes": [
    {"name": "MDA to B6", "a": "MDA", "b": "B6"}
  ],
  "cables": [
    {"id": "F-001", "assembly": "OS2 cord", "a": {"device": "MDA-SW1", "ports": ["Eth1/1"]}, "b": {"device": "B6-SW1", "ports": ["Eth1/49"]}},
    {"assembly": "Cat 6A cord", "a": {"rack": "MDA"}, "b": {"rack": "B6"}, "quantity": 18}
  ],
  "coils": [
    {"assembly": "OS2 cord", "route": "MDA to B6", "at_m": 3.2, "length_m": 35}
  ]
}
```

A cable's end names a `device` and its `ports`, or only a `rack`. One row can stand for many
cables alike with a `quantity`, as long as it names no ports. Rows with the same assembly, route,
tray tier and phase are counted together, so an export with a row for each cable works as it is.

The [JSON Schema](../schemas/tray-study-1.schema.json) lists every field, for an editor to
complete or another program to check. It is a [model record](../standards/records.md) like the
library's others.

## Take the racks and trays from an IFC model

Give the architect's or MEP engineer's model with `--ifc`, and leave `width_mm`, `depth_mm`,
`racks` and `trays` out of the file:

```console
$ ictutils tray-study cables.json --ifc hall.ifc -o report.pdf
Tray         Tray tier  Cables  Fill   Limit  Verdict
...
```

Cables then name the model's cabinets, by their `Mark` where they have one. To see which names and
trays were read, draw the model with its tray nodes; this needs no study file:

```console
$ ictutils tray-study --ifc hall.ifc --nodes nodes.svg
47 tray nodes drawn in nodes.svg
```

Racks and trays in the file are added to the model's, so a tray that is not in the model yet can be
tried out. With no `--ifc`, the file has to hold them all, and the command says so when they are
missing. [`ifc.site`](../reference/ifc/site.md) says what is read from a model. In Python, `run`
takes any [`Layout`](../reference/spaces/floor.md), so a hall drawn with the library works as well:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.routing.tray_records import example, layout_of, run
>>> # The room without cables, read from the example file
>>> hall = layout_of(example())  # or ictdesign.ifc.site_from_ifc("hall.ifc", racks=True)
>>> # The cables without a room
>>> cables = replace(example(), width_mm=0, depth_mm=0, racks=(), trays=())
>>> # Together they give the same result
>>> run(cables, hall).problems == run(example()).problems
True
```

## The report

```console
$ ictutils tray-study hall.json -o report.pdf
Tray         Tray tier  Cables  Fill   Limit  Verdict
...
872 cables on 24 routes, 0 too short; 3 problems; report written to report.pdf
...
```

The command exits with 1 when it finds a problem and 2 when the file can't be used, so it can run
in a pipeline ([exit codes](../reference/commands.md)). `--json` prints every result as data
instead. The same from Python:

```pycon
>>> from ictdesign.routing.density_report import density_pages
>>> # Run the example
>>> case = run(example())
>>> # What is over its limit
>>> for line in case.problems:
...     print(line)
MDA feed, tray tier 1: 764 cables fill 30.2% and stack 50 mm deep; the limit is 16.1%, so the grip on 144F trunk can pass.
Row A, tray tier 1: 362 cables fill 18.1% and stack 30 mm deep; the limit is 16.1%, so the grip on 144F trunk can pass.
Coils in Row B, tray tier 1. It leaves 49 mm, too little for a 50.8 mm pulling grip to pass.
>>> # Every page of the report
>>> pages = density_pages(case)
>>> d = pages[0]
```

<!-- output: d as tray-density-limit.svg -->
![The report's first page: a tray drawn to scale at 25%, 50% and 65% fill, and four reasons the limit matters](images/tray-density-limit.svg)

It opens with what the fill limit is, for readers who have never had to think about one, drawn with
the study's own tray and cable. The next page is the answer:

```pycon
>>> d = pages[1]
```

<!-- output: d as tray-density-summary.svg -->
![The report's second page: two of five trays are over their limit, with a bar for each tray by phase](images/tray-density-summary.svg)

Every page measures the *share of the limit*: a tray's fill divided by its own limit. A tray whose
limit is 50% and one held to 16% so a pulling grip can pass are both full at 100%.

The map shows where the trouble is, with a plan for each tray tier:

```pycon
>>> d = pages[2]
```

<!-- output: d as tray-density-map.svg -->
![The report's third page: the floor plan with each stretch of tray colored by the share of its limit in use, two of them red](images/tray-density-map.svg)

The next page follows the cables out from each rack in `starts`, one chart to a row:

```pycon
>>> d = pages[3]
```

<!-- output: d as tray-density-profile.svg -->
![The report's fourth page: three charts of fill along the way from the MDA to the end of rows A, B and C, all starting with the same overfull tray](images/tray-density-profile.svg)

The next says whose cables fill the two fullest trays. When one is over, it tries changes that could
clear it and runs the study again with each:

```pycon
>>> d = pages[4]
```

<!-- output: d as tray-density-who.svg -->
![The report's fifth page: the two overfull trays divided by the cabinet each cable goes to, and a table of four changes that would clear the first](images/tray-density-who.svg)

Four more pages help a hall that is built and run in parts. Name its pods, or its rows or a tenant's
cage, in the file with the racks of each, `*` standing for any letters:

```json
"pods": [
  {"name": "Row A", "racks": ["A*"]},
  {"name": "Row B", "racks": ["B*"]}
]
```

The first is a seating chart ([`routing.density_maps`](../reference/routing/density_maps.md)): every
rack as one square, set out as on the floor, with the number of cables that land in it:

```pycon
>>> # Every rack and the cables that land in it
>>> d = pages[5]
```

<!-- output: d as tray-density-seating.svg -->
![The report's sixth page: a square for each rack of rows A, B and C, the HDA and the MDA, with its cables counted, and the fill of the tray over each row](images/tray-density-seating.svg)

Each pod's tray is then cut where it is fullest over its own racks, with every cable to scale
([`routing.density_pods`](../reference/routing/density_pods.md)):

```pycon
>>> # The tray at each pod's door, cut
>>> d = pages[6]
```

<!-- output: d as tray-density-doors.svg -->
![The report's seventh page: the trays over rows A, B and C cut open with every cable drawn to scale, row A past the line where its limit is](images/tray-density-doors.svg)

The trays from each start rack are also drawn as a subway map. A line is as wide as the number of
cables in it, its color is the share of the tray's limit in use, and each stop is where a pod takes
its cables. Distances aren't to scale:

```pycon
>>> # The trays from the MDA, a stop for each pod
>>> d = pages[7]
```

<!-- output: d as tray-density-subway.svg -->
![The report's eighth page: a wide red line from the MDA, 187% of its limit, that splits into row A, over its limit, row B and row C](images/tray-density-subway.svg)

With more than one `phase`, the last page shows when the fullest tray runs out, and what there is to
decide before that phase goes in:

```pycon
>>> # The buildout, phase by phase
>>> d = pages[8]
```

<!-- output: d as tray-density-phases.svg -->
![The report's ninth page: three bars that climb from 60% to 187% of the MDA feed's limit, what to decide before phase 2, and a row of figures for each phase](images/tray-density-phases.svg)

A file that [`study_files`](../reference/planning/floor/study_file.md) writes for a planned hall
names its pods already.

### The drawing set

For the people who design and pull the cables, `--sheets drawings.pdf` also writes a set of numbered
sheets ([`routing.tray_report`](../reference/routing/tray_report.md)): every problem and tray in
tables, the cables over the plan with cross-sections, the coils, each cable's length against its
route, and the tray nodes.

```pycon
>>> from ictdesign.routing.tray_report import tray_report
>>> # The same as a set of sheets
>>> sheets = tray_report(case)
>>> # The title of each
>>> [sheet.title for sheet in sheets.ordered()]
['Summary', 'Cables from MDA', 'Cables from MDA, by distance', 'Slack coils', 'Cable lengths', 'Tray nodes']
>>> # Draw the second one
>>> d = sheets.pages()[1]
```

<!-- output: d as tray-study-plan.svg -->
![The drawing set's second sheet: the hall in plan with the cables' flows along the trays, six numbered cross-sections, and a band of fill from rack to rack](images/tray-study-plan.svg)

## Say which way cables go

A route passes tray nodes in the order you give. Draw the hall with its nodes numbered, then
list them in a route's `via`. The cables may still be missing (`"cables": []`):

```console
$ ictutils tray-study hall.json --nodes nodes.svg
47 tray nodes drawn in nodes.svg
```

The example sends A6's cables by nodes 13, 10 and 5. Moving a tray renumbers the nodes, so check
the routes again after one, or give the nodes' ids, which `--json` lists.

A route named by a cable must join the racks its ends are in. When two routes join the same racks,
each cable between them has to name the one it takes.

## Keep the file current

Trays drift from the design with every ticket that is closed. Export the closed tickets as CSV, one
change a row, and apply them
([`routing.tray_changes`](../reference/routing/tray_changes.md)):

```text
date,ticket,action,assembly,route,quantity,cable
2027-02-01,OPS-101,decommission,Cat 6A cord,MDA to B1,18,
2027-02-03,OPS-102,decommission,,,,T-003
2027-02-09,OPS-107,remove,Cat 6A cord,MDA to B1,10,
2027-02-09,OPS-108,remove,Cat 6A cord,MDA to Z9,8,
```

```console
$ ictutils tray-study hall.json --changes closed.csv --save hall-now.json
Tray         Tray tier  Cables  Fill   Limit  Verdict
...
3 changes applied, 1 refused, 0 already in the file; up to date to 2027-02-09; saved to hall-now.json
MDA feed, tray tier 1, could give back points of fill: 0.8 from decommissioned cables
...
closed.csv: Row 5, ticket OPS-108: there is no route MDA to Z9; did you mean MDA to C6?
...
```

| Action | What it does |
|---|---|
| `install` | Puts cables in: those `planned` there first, then any more as new rows |
| `decommission` | Unplugs them. They still fill the tray, and their ports are free |
| `remove` | Pulls them out: decommissioned ones first, then active ones |
| `move` | Takes them `to_route`, `to_tray_tier` or both |

A row names cables by `assembly`, `route` and `quantity` (and `tray_tier` above the first), or one
cable by its id in `cable`. A route left out of the file is named by its racks: `MDA to B1`. A row
that doesn't fit is left out whole and reported; nothing is guessed. When your ticketing system calls
a column something else, say so: `--column "ticket=Change number"`.

The report then shows the trays as they stand, without the cables still `planned`, and adds the
fill you would gain by pulling the decommissioned cables. `--through 2027-02-05` stops at a date, for
the trays as they stood that day. `--standing` gives the same report with no log.

The saved file records the last day applied (`as_of`), and skips rows of that day or earlier. So you
can apply the whole export again next week, as long as a day's tickets are all closed when you apply it.

In Python, the fill of the fullest tray on each day something changed:

```pycon
>>> from ictdesign.routing.tray_changes import history, read_changes
>>> log = read_changes("""date,ticket,action,assembly,route,quantity,cable
... 2027-02-01,OPS-101,decommission,Cat 6A cord,MDA to B1,18,
... 2027-02-09,OPS-107,remove,Cat 6A cord,MDA to B1,10,
... """)
>>> for row in history(example(), log):
...     if row["pathway"] == "MDA feed":
...         print(row["date"], row["cables"], row["fill_pct"])
2027-02-01 764 30.16
2027-02-09 754 29.41
```

During a move, the new cables go in before the old ones come out, so both fill the trays for a
while. Check that before the work starts:

```pycon
>>> from ictdesign.routing.tray_changes import TrayChange, move_steps
>>> # Move A6's 18 cords up to a second tray tier
>>> move = TrayChange(
...     "2027-03-01", "move", "Cat 6A cord", "A6 by the west", quantity=18, to_tray_tier=2
... )
>>> for row in move_steps(example(), move):
...     if row["pathway"] == "MDA feed":
...         print(row["tray_tier"], row["before_pct"], row["both_pct"], row["after_pct"])
1 30.16 30.16 28.81
2 0.0 1.35 1.35
```

## When something is wrong

Every mistake is named by its place in the file:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.routing import RoutingError
>>> # Name a cable that isn't in the file
>>> first, *rest = example().cables
>>> try:
...     run(replace(example(), cables=(replace(first, assembly="Cat 6 cord"), *rest)))
... except RoutingError as e:
...     print(e)
cables[0].assembly: there is no Cat 6 cord; did you mean Cat 6A cord?
```

## Learn more

- [Follow cables from one rack through every tray branch](tray-branches.md): add tray tiers, move
  quantities and compare cases in Python.
- [Command line: `ictutils`](../reference/commands.md): every option.
