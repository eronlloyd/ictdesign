---
index: 20
group: "Automation and agents"
summary: "the `ictdesign-mcp` server connected to a client, a design built and checked step by step, the evaluation set and the security notes."
---

# Design with an agent through MCP

`ictdesign-mcp` serves the library to an AI agent over the
[Model Context Protocol](https://modelcontextprotocol.io). The agent proposes a design as
short lines of text or as a design document, and the library checks it against its data and
the standards it cites. Each problem comes back with what to change, so the agent can fix
its own work. This recipe connects a client to the server, shows what the tools return,
builds a design step by step, and tests the server and an agent's results.
The server is [`ictdesign.mcp`](../reference/mcp.md), and every tool is a function of
[`ictdesign.api`](../reference/api.md), so the same calls work from Python too.

## Install and connect a client

The server needs the `mcp` extra, which brings the MCP Python SDK. The core library keeps
no dependencies:

```sh
pip install "ictdesign[mcp]"
```

The server talks over stdio: the client starts `ictdesign-mcp` as a subprocess. In Claude
Code, add it once:

```sh
claude mcp add ictdesign -- ictdesign-mcp
```

A client configured by a JSON file, such as Claude Desktop, takes the same command:

```json
{
  "mcpServers": {
    "ictdesign": {"command": "ictdesign-mcp"}
  }
}
```

The agent then sees the tools below, a guide to the text forms (also sent as the server's
instructions), each data table and JSON Schema as a resource, the identifier and polarity
rules (`ictdesign://rules/identifiers` and `ictdesign://rules/polarity`, from
[`api.rules`](../reference/api.md)), and five prompts.

| Tool | What it does |
| --- | --- |
| `lookup` | finds rows in a data table: rack and device types, assemblies, connectors, joins, cable types, conductors, power presets |
| `check_assembly` | reads a cable assembly from its line, slug or part number |
| `check_channel` | a channel's length and loss, and an equipment preset's budget over it |
| `check_rack` | a rack's units, weight, power and airflow |
| `check_cross_connect` | the ports and plugs of the cables between racks |
| `power_budget` | an optical preset over a path of a given loss |
| `check_conduit`, `check_tray` | the fill of a conduit or a tray, its limit, and the smallest size that takes the cables |
| `check_poe` | a switch's PoE demand, what is left and the devices it would deny |
| `check_ups` | a UPS's load, heat and runtime |
| `find` | the library's Python functions by words, with how to import and call each |
| `plan_ip`, `check_ip` | subnets allocated from a block, or checked |
| `render` | an assembly, channel, rack or cross-connect drawn as SVG |
| `design_edit`, `design_check`, `design_from_text` | a whole design as one document |
| `design_from_drawing` | the design a [smart drawing](smart-drawings.md) carries, from an SVG's text or a PDF, DXF or PNG as base64 |
| `layout_edit`, `layout_check` | a floor with its rooms, racks, trays and outlets as one record |
| `design_from_layout`, `design_into_layout` | a layout's racks as a short design, and the edited design put back |
| `hall_example`, `hall_plan` | the best layouts of a data hall under a rule file, and a floor plan of the best |
| `tray_study_example`, `tray_branches` | how full each tray is as cables branch out from racks or a point, and a drawing of it |
| `campus_example`, `campus_check` | a campus's outside plant held to the [campus rules](outside-plant.md#check-a-data-center-campus), and its plan |
| `pon_town` | fiber to every home of a made-up town: the terminals, hubs, splitters, OLTs and cable it takes, and the worst loss |

The prompts are whole jobs for the agent to do:

- `plan_channel`: plan, check and draw a fiber channel.
- `review_rack`: check a rack and say what to change.
- `hall_study`: lay out a data hall, from a short description, and show the best plan.
- `campus_tsheets`: plan a campus's outside plant, clear every problem, and draw it.
- `pon_town`: design fiber to the home for a town of a given size.

The last three have the agent read the [design conventions](../topics/conventions.md)
(`ictdesign://rules/conventions`) first, and end with the library's checks, not with the agent's
own opinion of its work.

## What a tool returns

Every result carries `ok` and `problems`. A line that does not read is a problem of kind
`line`, with the words it is about and a hint, so the agent's next call can fix it:

```pycon
>>> from ictdesign import api
>>> # A mistake comes back with a hint
>>> r = api.assembly("2 x LC/UPC -> 2 x LC/UPC, OM6, 3 m")
>>> r["ok"], r["problems"][0]["message"], r["problems"][0]["hint"]
(False, '“OM6” is not a cable type.', 'Did you mean OM5?')
>>> # The part of the text that is wrong
>>> p = r["problems"][0]
>>> p["text"][p["span"][0] : p["span"][1]]
'OM6'
>>> # Spelled right, it has a part number
>>> api.assembly("2 x LC/UPC -> 2 x LC/UPC, OS2, 3 m")["part_number"]
'2LCU-2LCU-OS2-3M-B'
```

A call the server can't take at all, such as an unknown table or a text past the input
limit, comes back as an MCP tool error with its message instead.

## Size a conduit, a tray or a power budget

`check_conduit` gives the smallest size that takes the cables, or checks the size you name.
`check_tray` does the same for a tray's width:

```pycon
>>> from ictdesign import api
>>> # The smallest EMT for 42 Category 6A cables
>>> r = api.conduit([{"cable_type": "cat6a", "count": 42}])
>>> r["size"], r["trade_size_in"], r["fill_pct"]
(78, '3', 33.6)
>>> # The same cables in a 2 in EMT
>>> api.conduit([{"cable_type": "cat6a", "count": 42}], size=53)["problems"][0]["message"]
'EMT 53 is 88.5 % full, over the 40 % limit. The smallest that takes them is 78.'
>>> # 200 cables in a 12 in ladder
>>> api.tray([{"cable_type": "cat6a", "count": 200}], width_mm=304.8)["problems"][0]["message"]
'The tray is 29.5 % full: within the 50 % limit, and over the 25 % target for a new installation.'
```

`check_poe` counts each port by its class, and turns down the lowest priority first. `check_ups` needs
the maker's efficiency curve to give the heat, and the maker's discharge table to give the runtime:
without them those values are null, never a guess.

```pycon
>>> # Six access points to keep, and two cameras
>>> r = api.poe(
...     370,
...     [
...         {"name": "AP", "count": 6, "pd_class": 6, "priority": 1},
...         {"name": "Camera", "count": 2, "pd_class": 4},
...     ],
... )
>>> r["demand_w"], r["denied"]
(420.0, ['Camera 2', 'Camera 1'])
>>> # A 10 kW UPS, with no battery data
>>> r = api.ups([6000, 1500], module_kw=10)
>>> r["utilization_pct"], r["heat_w"], r["runtime_min"]
(75.0, None, None)
```

## Find what the server doesn't cover

The server has no tool for copper channel limits, branch circuits, splice plans, a PON of your own,
wireless, sheet sets, or IFC and NetBox files. The library does, from Python. An agent that can run Python finds the
function with `find`, which gives its import line, how it is called and its page in the docs:

```pycon
>>> # The limits of a copper channel
>>> f = api.find("copper channel limits")["found"][0]
>>> f["import"], f["signature"]
('from ictdesign.copper.transmission import limits', "limits(category: str, link: str='channel') -> LinkLimits")
```

An agent that can't run Python should say that the server can't tell. The guide the server sends tells
it so.

## Build a design step by step

A design document ([`ictdesign.design`](../reference/design.md)) holds the spaces, racks,
devices and cables of a design, with a `revision` that goes up with every edit. The agent
starts one with `design_edit` and no design, then passes the design it gets back to its next
call: the server keeps nothing between calls, so every step can be replayed. Edits apply all
or none:

```pycon
>>> from ictdesign import api
>>> # Make a design in one call, with a list of steps
>>> r = api.design_edit(
...     None,
...     [
...         {"op": "add-space", "name": "TR-1"},
...         {"op": "add-rack", "name": "A", "rack_type": "generic-4-post-42u", "space": "TR-1"},
...         {"op": "add-rack", "name": "B", "rack_type": "generic-4-post-42u", "space": "TR-1"},
...         {
...             "op": "place",
...             "rack": "A",
...             "device_type": "fiber-enclosure-1u",
...             "position": 40,
...             "name": "FP-A1",
...         },
...         {
...             "op": "place",
...             "rack": "B",
...             "device_type": "fiber-enclosure-1u",
...             "position": 40,
...             "name": "FP-B1",
...         },
...         {"op": "connect", "line": "FP-A1 1-2 to FP-B1 1-2, lc-lc-duplex-om4-2m"},
...     ],
... )
>>> # How many steps were done, and the design as text
>>> r["ok"], r["applied"], r["design"]["revision"]
(True, 6, 7)
>>> print(r["text"])
rack A, generic-4-post-42u
U40 FP-A1, fiber-enclosure-1u
rack B, generic-4-post-42u
U40 FP-B1, fiber-enclosure-1u
FP-A1 1-2 to FP-B1 1-2, lc-lc-duplex-om4-2m
```

An edit that is not in the form its op takes comes back with a hint that is. The tool's schema lists
the keys of each op, and the server's guide has an example of every one:

```pycon
>>> from ictdesign import api
>>> # An edit with no position
>>> edit = {"op": "place", "rack": "A", "device_type": "server-2u"}
>>> p = api.design_edit(None, [edit])["problems"][0]
>>> p["message"]
'place needs position.'
>>> # The same edit, written out in full
>>> print(p["hint"])
Such as {"op": "place", "rack": "A", "device_type": "server-2u", "position": 40}
```

A problem points at its field in the document by its `path`. Here the next cable lands a
duplex cord on one port:

```pycon
>>> from ictdesign import api
>>> # One plug too many for the ports
>>> d = api.design_edit(
...     None,
...     [
...         {"op": "add-rack", "name": "A", "rack_type": "generic-4-post-42u"},
...         {
...             "op": "place",
...             "rack": "A",
...             "device_type": "fiber-enclosure-1u",
...             "position": 40,
...             "name": "FP-A1",
...         },
...         {"op": "connect", "line": "FP-A1 1 to FP-A1 2, lc-lc-duplex-om4-2m"},
...     ],
... )
>>> # Where the problem is, and what to do
>>> p = d["problems"][0]
>>> p["path"], p["message"], p["hint"]
('cables[0]', 'The cable has 2 plugs on end A but lands on 1 port.', 'Land it on 2 ports, as 1-2.')
```

The `text` of a design is a [cross-connect's text](text.md), so `render("cross-connect",
text)` draws it, and in Python the design draws the same way:

```pycon
>>> from ictdesign import api, design, serialize
>>> # Two panels in two racks, joined
>>> r = api.design_edit(
...     None,
...     [
...         {"op": "add-rack", "name": "A", "rack_type": "generic-4-post-42u"},
...         {"op": "add-rack", "name": "B", "rack_type": "generic-4-post-42u"},
...         {
...             "op": "place",
...             "rack": "A",
...             "device_type": "fiber-enclosure-1u",
...             "position": 40,
...             "name": "FP-A1",
...         },
...         {
...             "op": "place",
...             "rack": "B",
...             "device_type": "fiber-enclosure-1u",
...             "position": 40,
...             "name": "FP-B1",
...         },
...         {"op": "connect", "line": "FP-A1 1-2 to FP-B1 1-2, lc-lc-duplex-om4-2m"},
...     ],
... )
>>> # Draw the design an agent made
>>> d = design.cross_connect(serialize.from_dict(r["design"])).drawing()
```

<!-- output: d as mcp-design.svg -->
![Racks A and B front elevations, each with a fiber enclosure at U40, and a duplex OM4 cord routed from ports 1 and 2 of FP-A1 to ports 1 and 2 of FP-B1](images/mcp-design.svg)

The design document is a model record like any other, so `serialize.dumps` saves it and
its [JSON Schema](../schemas/design-1.schema.json) checks it.

## Lay out a floor

`layout_edit` does the same for what stands on a floor: a room's spaces, racks and the devices in
them, trays, outlets, bonding and the rest. It edits a
[layout's record](../standards/records.md#a-whole-floor), with the functions of
[`spaces.layout_edits`](../reference/spaces/layout_edits.md). Here an agent puts three cabinets too
far to the east:

```pycon
>>> from ictdesign import api
>>> # A room with a ladder rack and a row of cabinets
>>> r = api.layout_edit(
...     None,
...     [
...         {"op": "start", "name": "Level 2", "width_mm": 4800, "depth_mm": 3600},
...         {
...             "op": "add",
...             "part": "space",
...             "kind": "telecommunications-room",
...             "name": "TR-2",
...             "box_mm": [0, 0, 4800, 3600],
...         },
...         {
...             "op": "add",
...             "part": "pathway",
...             "name": "Ladder A",
...             "points": [[300, 1700], [4500, 1700]],
...             "elevation_mm": 2400,
...         },
...         {
...             "op": "add-row",
...             "names": ["A01", "A02", "A03"],
...             "rack_type": "generic-cabinet-42u-600x1070",
...             "x_mm": 3600,
...             "y_mm": 1200,
...             "space": "TR-2",
...         },
...     ],
... )
>>> # What is wrong, and with which parts
>>> for p in r["problems"]:
...     if p["severity"] == "error":
...         print(p["keys"], p["message"])
['rack:A03'] A03 is not wholly on the floor.
['rack:A03', 'space:TR-2'] A03 is not wholly in TR-2.
```

A key such as `rack:A03` names a part for as long as it is in the layout, so the next edit can say
which part it is about. The agent moves the row 2.7 m to the west:

```pycon
>>> from ictdesign import api, serialize
>>> from ictdesign.spaces.floor import floor_plan
>>> # The same room, with the row moved after it was put in
>>> box = [0, 0, 4800, 3600]
>>> room = {"kind": "telecommunications-room", "name": "TR-2", "box_mm": box}
>>> ladder = {"name": "Ladder A", "points": [[300, 1700], [4500, 1700]], "elevation_mm": 2400}
>>> row = {"names": ["A01", "A02", "A03"], "rack_type": "generic-cabinet-42u-600x1070"}
>>> r = api.layout_edit(
...     None,
...     [
...         {"op": "start", "name": "Level 2", "width_mm": 4800, "depth_mm": 3600},
...         {"op": "add", "part": "space", **room},
...         {"op": "add", "part": "pathway", **ladder},
...         {"op": "add-row", **row, "x_mm": 3600, "y_mm": 1200, "space": "TR-2"},
...         {"op": "move", "key": "rack:A01", "by_mm": [-2700, 0]},
...         {"op": "move", "key": "rack:A02", "by_mm": [-2700, 0]},
...         {"op": "move", "key": "rack:A03", "by_mm": [-2700, 0]},
...     ],
... )
>>> r["ok"], r["applied"]
(True, 7)
>>> # Draw the room the agent laid out
>>> d = floor_plan(serialize.from_dict(r["layout"]))
```

<!-- output: d as mcp-layout.svg -->
![Plan of telecommunications room TR-2 with cabinets A01, A02 and A03 side by side near the west wall and Ladder A running over them from west to east](images/mcp-layout.svg)

Any field a layout's record holds can be set with `change`, and a new name is written everywhere the
part is named. A part that others name can't be removed until they are changed. `checked` in the
result lists the checks that ran, and `not_checked` those that need more than the layout, such as the
weight of the cables on a tray.

### Edit what is in its racks

A layout's record is long. To change only the devices in the racks and the cables between them,
`design_from_layout` writes those as a design, which `design_edit` changes, and `design_into_layout`
puts the changes back:

```pycon
>>> # The racks of the room as a short design
>>> layout = r["layout"]
>>> design = api.design_from_layout(layout)["design"]
>>> # Put a panel and a switch in the first cabinet, and patch them
>>> panel = {"device_type": "patch-panel-24-1u", "position": 40, "name": "PP-1"}
>>> switch = {"device_type": "switch-48-1u", "position": 38, "name": "SW-1"}
>>> made = api.design_edit(
...     design,
...     [
...         {"op": "place", "rack": "A01", **panel},
...         {"op": "place", "rack": "A01", **switch},
...         {"op": "connect", "line": "PP-1 1 to SW-1 1, cat6a, 1 m"},
...     ],
... )
>>> print(made["text"])
cross-connect Level 2
rack A01, generic-cabinet-42u-600x1070
U40 PP-1, patch-panel-24-1u
U38 SW-1, switch-48-1u
rack A02, generic-cabinet-42u-600x1070
rack A03, generic-cabinet-42u-600x1070
PP-1 1 to SW-1 1, cat6a, 1 m
>>> # Back into the room: the cabinets and the ladder stay where they were
>>> back = api.design_into_layout(made["design"], layout)["layout"]
>>> back["patch_cables"], back["pathways"] == layout["pathways"]
(['PP-1 1 to SW-1 1, cat6a, 1 m'], True)
```

A design has no places on a floor, so a new rack or room is refused until `layout_edit` has put it in
the layout. In Python, [`design.from_layout`](../reference/design.md) and `design.into_layout` do the
same.

## Plan a data hall

`hall_plan` runs the search behind [`ictutils hall-plan`](plan-a-hall.md). It takes the hall and its
rules as two TOML texts, and `hall_example` gives a made-up pair to change:

```pycon
>>> from ictdesign import api
>>> # Plan the example hall
>>> e = api.hall_example()
>>> r = api.hall_plan(e["hall"], e["rules"], svg=True)
>>> r["ok"], r["finished"], r["most_pods_possible"]
(True, True, 9)
>>> # How well the best layout does
>>> r["layouts"][0]["goals"]
{'pods': 8, 'tray-room': 22.3}
>>> r["svg"].startswith("<svg")
True
>>> # Its aisles and corridors, and what it rests on that nobody confirmed
>>> r["layouts"][0]["aisles_mm"], r["layouts"][0]["corridors_mm"]
([1829.0], [1830.0])
>>> len(r["assumed"]), r["assumed"][0]["name"], r["assumed"][0]["ask"]
(25, 'Row tray, width and depth', 'telecom designer')
```

`assumed` is the list that `ictutils hall-plan --handoff` writes: each value, where it comes from and
who can confirm it. Have the agent show it with the plan.

The rules decide which layout is best, so a person can read and change what the agent optimizes for.
Each call searches for 15 seconds at most, says whether it `finished`, and plans a room up to
`api.MAX_HALL_M` long. It reads no files. For a room from a building model, a larger hall or advice on
which rule to change, have the agent run the command.

## See which tray fills up first

`tray_branches` follows the cables of one or more racks through every tray they branch onto. It takes
the JSON document of a [tray study](tray-study-file.md), and `tray_study_example` gives a small one to
change:

```pycon
>>> study = api.tray_study_example()["study"]
>>> # Follow the cables out from the MDA
>>> r = api.tray_branches(study, start=["MDA"], drawing="diagram")
>>> # Which trays are over, and at what fill?
>>> for b in r["branches"]:
...     if b["status"] == "over":
...         print(b["tray"], b["cables"], max(s["fill_pct"] for s in b["steps"]))
MDA feed 764 30.16
Row A 254 18.12
>>> # Draw it
>>> d = r["svg"]
```

<!-- output: d as mcp-tray-branches.svg -->
![A Sankey diagram of the example hall: the cables leave the MDA on a short feed that is over its limit, split onto the west avenue and Row B, and drop to the cabinets of three rows](images/mcp-tray-branches.svg)

Give it `point={"tray": "West avenue", "x_mm": 3400, "y_mm": 4000}` in place of `start` to see what
passes one place. The guide [Follow cables from one rack through every tray
branch](tray-branches.md) says how the fills are worked out.

## Test the server and an agent's work

The MCP SDK's client connects to the server in-process, which is how the library's tests
drive it:

```pycon
>>> import anyio
>>> from mcp import Client
>>> from ictdesign.mcp import server
>>> # What an agent does when it calls a tool
>>> async def lookup():
...     async with Client(server()) as client:
...         r = await client.call_tool("lookup", {"table": "device-types", "query": "switch 48"})
...         return r.structured_content["rows"][0]["slug"]
>>> anyio.run(lookup)
'switch-48-1u'
```

The evaluation set in
[`evals/mcp-tasks.json`](https://github.com/eronlloyd/ictdesign/blob/main/evals/mcp-tasks.json)
holds design tasks with the prompt an agent gets, a known-good solution as tool calls and
what the result must show: a row of racks patched together, a breakout trunk, a plug count
fault to find, a link budget, an address plan, a hall study, a campus with two of its zero vaults
taken away and a fiber town. The checks grade the last three: a result passes only when no rule or
design convention is broken. `scripts/mcp_eval.py` replays every
solution through the server and grades it; its `grade` function grades an agent's own calls
the same way, so a change to the server or to an agent can be measured against the library's
own checks. To put a whole agent to the test, from the docs or the package as well as through the
server, see [Test how well an AI agent uses the library](test-an-agent.md).

## Security

- **stdio only.** The server runs as a subprocess of the client and listens on no port.
- **No files, no network, no state.** No tool reads or writes a file, opens a connection or
  keeps anything between calls. Drawings come back inline as SVG text. Every tool is
  annotated read-only, idempotent and closed-world.
- **Inputs are capped.** A text is at most `api.MAX_TEXT_CHARS` characters, a list or a
  design at most `api.MAX_ITEMS` rows, a drawing file sent in at most `api.MAX_FILE_CHARS`
  characters (about 3 MB), and a drawing at most `api.MAX_SVG_CHARS` characters
  of SVG; past a limit the call is refused before any work.
- **Calls are timed.** A tool call that runs longer than `api.MAX_SECONDS` (30 s) comes back
  as a tool error asking for a smaller input. The call's work is abandoned, not killed: it
  finishes in the background, bounded by the input caps, and its result is dropped.
- **No code runs.** The tools read text and plain data with the library's own parsers; nothing
  is evaluated.
- **The checks are the library's, not a sign-off.** A design that passes meets the rules the
  library encodes with the sources it cites, many of them marked *needs validation*; an
  engineer still reviews the design.
