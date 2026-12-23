---
index: 102
summary: "the data a tray study needs, the JSON file that holds it, and the command that turns the file into a PDF report."
---

# Report on cable trays from one JSON file

Which trays run out of room, which cables are too short, and which ports are used twice? Put the
hall, its racks, its trays and its cables in one JSON file, and `ictutils tray-study` answers with
a PDF report. The file is read by
[`routing.tray_records`](../reference/routing/tray_records.md) and the report is drawn by
[`routing.tray_report`](../reference/routing/tray_report.md). To set up the same study in Python
and edit it, see
[following cables through every tray branch](tray-branches.md).

## The data to gather

Without these there is no study:

| Data | In the file | Why |
|---|---|---|
| The floor's size | `name`, `width_mm`, `depth_mm` | The plan is drawn on it |
| Each rack: type, place, facing | `racks` | Where cables enter and leave the trays |
| Each tray: centerline and product, or width | `trays` | The graph cables run along, and the area they fill |
| Each cable assembly, as a [builder line](../reference/cabling/build.md) | `assemblies` | Its cable's diameter, its length and its pulling head |
| Each cable: its assembly and the rack at both ends | `cables` | What runs where, and how many |

These can come later. Each adds something to the report:

| Data | In the file | What it adds | When left out |
|---|---|---|---|
| Equipment and its rack unit | `devices` | The length inside the rack, down to the port | Length is counted to the top of the rack |
| Ports at both ends | `ports` of a cable's `a` and `b` | Ports used twice, and a list cable by cable | A row with a `quantity` will do |
| Which way each cable goes | `routes`, and a cable's `route` | The real path | The shortest way through the trays |
| Stacked trays | `tray_tiers`, `tray_tier` | Fill of each tray tier | One tray tier |
| When each cable goes in | `phase` | Fill after each phase | All in phase 1 |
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
>>> from ictdesign.routing.tray_records import example, run
>>> from ictdesign.routing.tray_report import tray_report
>>> case = run(example())
>>> for line in case.problems:
...     print(line)
MDA feed, tray tier 1: 764 cables fill 30.2% and stack 50 mm deep; the limit is 16.1%, so the grip on 144F trunk can pass.
Row A, tray tier 1: 362 cables fill 18.1% and stack 30 mm deep; the limit is 16.1%, so the grip on 144F trunk can pass.
Coils in Row B, tray tier 1. It leaves 49 mm, too little for a 50.8 mm pulling grip to pass.
>>> report = tray_report(case)
>>> [sheet.title for sheet in report.ordered()]
['Summary', 'Cables from MDA', 'Cables from MDA, by distance', 'Slack coils', 'Cable lengths', 'Tray nodes']
>>> pages = report.pages()
>>> d = pages[0]
```

<!-- output: d as tray-study-summary.svg -->
![The report's first sheet: three numbered problems, each tray's fill against its limit with a verdict in words, the assemblies, what was taken for granted, and the fill after each of three phases](images/tray-study-summary.svg)

The next sheets follow the cables from each rack in `starts` over the plan, then by distance:

```pycon
>>> d = pages[1]
```

<!-- output: d as tray-study-plan.svg -->
![The report's second sheet: the hall in plan with the cables' flows along the trays, six numbered cross-sections, and a band of fill from rack to rack](images/tray-study-plan.svg)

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

## When something is wrong

Every mistake is named by its place in the file:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.routing import RoutingError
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
