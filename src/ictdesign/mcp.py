"""The MCP server: the library's checks, data and drawings as tools an agent can call.

``ictdesign-mcp`` runs a Model Context Protocol server over stdio, for a desktop agent or an
IDE to start as a subprocess. Install it with the ``mcp`` extra::

    pip install "ictdesign[mcp]"
    ictdesign-mcp

Every tool is a function of ``ictdesign.api``: it takes text, numbers and plain data, returns
plain data with ``ok`` and ``problems``, and reads nothing but the library's own data. No tool
writes a file, opens a connection or keeps state between calls, so every tool is marked
read-only and idempotent: a design goes in and the checked (or edited) design comes back, and
the agent keeps it. Inputs are capped as ``ictdesign.api`` caps them, and a call that runs
longer than ``api.MAX_SECONDS`` comes back as a tool error.

- Tools: ``lookup``; ``check_assembly``, ``check_channel``, ``check_rack``,
  ``check_cross_connect``; ``power_budget``; ``plan_ip`` and ``check_ip``; ``render``; and
  ``design_edit``, ``design_check``, ``design_from_text`` and
  ``design_from_drawing`` for a whole design (``ictdesign.design``); ``layout_edit`` and
  ``layout_check`` for a floor (``ictdesign.spaces.layout_edits``); and ``hall_example`` and
  ``hall_plan`` to lay out a data hall (``ictdesign.planning.floor``); ``campus_example`` and
  ``campus_check`` for a campus's outside plant; and ``pon_town`` for fiber to a town's homes.
- Resources: each data table as JSON (``ictdesign://tables/{table}``), each model's JSON
  Schema (``ictdesign://schemas/{model}``), the identifier and polarity rules
  (``ictdesign://rules/{topic}``) and a guide to the text forms (``ictdesign://guide``).
- Prompts: ``plan_channel``, ``review_rack``, ``hall_study``, ``campus_tsheets`` and ``pon_town``.
  The last three say which tools to call and in what order, and to read the design conventions
  first.

``server()`` builds the server, for a test or an embedding app to connect to in-process.
"""

import functools
import inspect
import json
from typing import Any

from . import api
from ._edit_forms import DESIGN, LAYOUT, NUMBER, TEXT, examples
from ._edit_forms import schema as edit_schema

__all__ = ["GUIDE", "NAME", "TOOLS", "main", "server"]

NAME = "ictdesign"

GUIDE = """\
ictdesign checks ICT designs written as short lines of text. Each tool returns ok and
problems; a line that does not read is a problem of kind "line" with its line number, the
span of the words it is about and a hint. Fix the text and call again.

Assembly (check_assembly, render "assembly"): one line, end -> end, cable, length.
    2 x LC/UPC -> 2 x LC/UPC, OS2, 3 m
    or a slug such as lc-lc-duplex-os2-3m, or a part number such as 2LCU-2LCU-OS2-3M-B.
    Any length can be written as a line; lookup lists only the lengths that have a slug.

Channel (check_channel, render "channel"): one item a line, or items joined by |.
    equipment Switch, 2 x LC/UPC | lc-lc-duplex-os2-3m | equipment AP, 2 x LC/UPC

Rack (check_rack, render "rack"): the rack line, then a device a line.
    rack A01, generic-cabinet-42u-600x1070, power 5 kW
    U42 PP-A01-1, patch-panel-24-1u
    U40 SW-A01-1, switch-48-1u
    0U PDU-A01-L, pdu-1u

Cross-connect (check_cross_connect, render "cross-connect"): racks, then a cable a line.
    rack A, generic-4-post-42u
    U40 FP-A1, fiber-enclosure-1u
    U38 FP-A2, fiber-enclosure-1u
    FP-A1 1-2 to FP-A2 1-2, lc-lc-duplex-om4-2m

Design (design_edit, design_check): a JSON document of spaces, racks, devices and cables.
Start with design_edit(design=null, edits=[...]). The result holds the new document under design:
pass that, and only that, as the design of the next call, to design_check too. An edit for each op:
{design_edits}
add-basis pins the edition of a code or standard the design is held to. An edit that doesn't fit
comes back with a hint: a line that does. Problems carry the path of the field they are about.

Have a drawing instead? design_from_drawing(data) gives the design an SVG (its text) or a PDF,
DXF or PNG (base64) carries, when it was drawn with its design inside. For a large file, run
the command `ictutils design FILE -o design.json` where you can, rather than send it.

Conduit, tray, PoE and UPS (check_conduit, check_tray, check_poe, check_ups): plain arguments.
    check_conduit(cables=[{"cable_type": "cat6a", "count": 42}]) gives the smallest EMT
    check_tray(cables=[{"od_mm": 7.5, "count": 200}], width_mm=304.8)
    check_poe(budget_w=740, devices=[{"name": "AP", "count": 6, "pd_class": 6, "priority": 1},
        {"name": "Camera", "count": 12, "pd_class": 4}])
    check_ups(loads_w=[6000, 1500], module_kw=10)

Floor layout (layout_edit, layout_check): a JSON record of a floor with what stands on it, in mm,
x to the east and y to the south from the north-west corner. Start with layout_edit(layout=null,
edits=[...]) and pass what the result holds under layout to the next call. An edit for each op:
{layout_edits}
In change, null puts a field back to its default. A key is the part and its name: rack:A01,
space:TR-2, pathway:Ladder A, outlet:2-101; the floor itself is floor. Parts include space, rack,
device (in a rack), keepout, pathway, pathway-system, outlet, served-device, access-point, sleeve,
barrier, busbar and bond; a wrong part or field is refused with the ones there are, and
ictdesign://schemas/layout has every field. Problems on the floor carry the keys they concern.

To change only what is in a layout's racks, or its patch cables, use the short form:
design_from_layout(layout), design_edit on the design it returns, then design_into_layout(design,
layout). A new rack or room needs a place on the floor: add it with layout_edit first.

Hall plan (hall_example, hall_plan): two TOML texts, the hall (room, columns, doors, pods,
cables, trays) and its rules (settings, limits, goals). Start from hall_example(), change the
numbers and call hall_plan(hall, rules). Every value in the example is made up: say so, and ask
the person for theirs. A room from a building model, a large hall, or advice on which rule to
change needs the command `ictutils hall-plan`.

Tray study (tray_study_example, tray_branches): a JSON document of racks, trays, assemblies and
the cables between racks. Start from tray_study_example(), put in the person's own, and call
tray_branches(study, start=["MDA"]) for how full each tray is as the cables branch out, or with
point={"tray": ..., "x_mm": ..., "y_mm": ...} for what passes one place. The fill limits it uses
await validation: say so.

Campus (campus_example, campus_check): a JSON record of a campus's buildings, yards, streets,
vaults, ducts and cables, in mm, x to the east and y to the south. Start from campus_example(),
put in the person's own, and call campus_check(campus) until problems is empty. What breaks a
design convention is a warning, so ok can be true with problems left: read them.

Town (pon_town): fiber to every home of a made-up town, routed along its streets.

Not here: copper channel limits, branch circuits, IFC and NetBox files, sheet sets, splice plans,
wireless, and a PON of your own. Don't work them out yourself. Where you can run Python,
find("words") gives the library's own function for them, with its import line, how it is called
and its docs page; otherwise say that the server can't tell. https://www.ictdesign.dev/llms.txt
lists the docs.

Name things as the identifier rules say (resource ictdesign://rules/identifiers, the
TIA-606 forms such as 1DC.AD02-35:01), and see ictdesign://rules/polarity for the TIA-568.3
polarity methods.

Find slugs with lookup: rack-types, device-types, assemblies, connectors, joins,
cable-types, conductor-sizes, conductor-materials, power-presets.
""".replace("{design_edits}", examples(DESIGN)).replace("{layout_edits}", examples(LAYOUT))

# Each tool: its name, the api function and what an agent is told it does.
TOOLS: dict[str, tuple[Any, str]] = {
    "lookup": (api.lookup, "Find rows in a data table by words in their slug or name: "
               "rack-types, device-types, assemblies, connectors, joins, cable-types, "
               "conductor-sizes, conductor-materials or power-presets. Use it for the slugs "
               "the other tools take."),
    "check_assembly": (api.assembly, "Read and check a cable assembly from its line "
                       "(2 x LC/UPC -> 2 x LC/UPC, OS2, 3 m), slug or part number: its "
                       "canonical line, part number, spec rows and NetBox fields."),
    "check_channel": (api.channel, "Check a fiber channel (items joined by | or a line "
                      "each): length and loss at each wavelength by TIA-568.3 maxima, and the "
                      "power budget of an equipment preset over it."),
    "check_rack": (api.rack, "Check a rack from its text (rack line, then a device a line): "
                   "units used and free, weight, power and airflow."),
    "check_cross_connect": (api.cross_connect, "Check a cross-connect from its text (racks, "
                            "then a cable a line between device ports): every port and plug "
                            "problem, and each cable's NetBox fields."),
    "power_budget": (api.power_budget, "Whether an optical equipment preset works over a "
                     "path with a given loss, with its margin."),
    "check_conduit": (api.conduit, "The fill of a conduit with the cables you give, its limit, and "
                      "the smallest size that takes them. Leave size out to get that one."),
    "check_tray": (api.tray, "The fill of a cable tray with the cables you give, against the limit "
                   "and the target for a new installation, the narrowest width that takes them, "
                   "and their weight."),
    "check_poe": (api.poe, "A switch's PoE budget against its powered devices: the demand, what is "
                  "left, and the devices it would deny."),
    "check_ups": (api.ups, "A UPS against its loads: how full it is with its spare modules out, "
                  "its heat, and its runtime from the battery's own table."),
    "find": (api.find, "Search the library's public Python functions by words: each one's import "
             "line, arguments, stability and docs page. For an agent that can run Python too, and "
             "for what no other tool here does."),
    "plan_ip": (api.ip_plan, "Allocate subnets from a parent block for named needs (hosts "
                "or a prefix length, optional VLAN and site), with growth and gateways."),
    "check_ip": (api.ip_check, "Check subnets you bring: overlaps, outside the parent, "
                 "gateways, VLANs and fill."),
    "render": (api.render, "Draw an assembly, channel, rack or cross-connect from its text; "
               "returns the drawing as SVG text."),
    "design_edit": (api.design_edit, "Apply edits to a design document (null to start one) "
                    "and check it: returns the new design, its cross-connect text and its "
                    "problems. Edits apply all or none."),
    "design_check": (api.design_check, 'Check a design document, given as {"design": the '
                     "document}: every problem at its path in the document."),
    "layout_edit": (api.layout_edit, "Apply edits to a floor layout (null to begin one) and check "
                    "it: spaces, racks and their devices, pathways, outlets and the rest, each "
                    "named by its key, such as rack:A01. Edits apply all or none."),
    "layout_check": (api.layout_check, 'Check a floor layout, given as {"layout": the record}, '
                     "with every check that applies to what is on it: each problem, with the keys "
                     "of the parts it concerns."),
    "design_from_layout": (api.design_from_layout, "The racks, devices and patch cables of a floor "
                           "layout as a short design document, to edit with design_edit."),
    "design_into_layout": (api.design_into_layout, "Put an edited design's racks, devices and "
                           "patch cables back into the floor layout it came from, and check it."),
    "design_from_text": (api.design_from_text, "Start a design document from a "
                         "cross-connect's text."),
    "design_from_drawing": (api.design_from_drawing, "Get back the design document a PDF, "
                            "SVG, DXF or PNG carries, if it was drawn with its design inside: "
                            "the SVG's text, or another file as base64. Says whether the "
                            "drawing was edited since."),
    "hall_example": (api.hall_example, "A small made-up data hall and its rules, as two TOML "
                     "texts to change and give to hall_plan. Comments say what each part is."),
    "hall_plan": (api.hall_plan, "Fit pods, MDAs, trays and corridors around a data hall's "
                  "columns and doors: the best layouts under the rules, what each goal and limit "
                  "measures, the most pods the room could hold, notes on cable lengths, "
                  "containment and equipment routes, and a floor plan as SVG when svg is true."),
    "tray_study_example": (api.tray_study_example, "A small made-up hall's racks, trays and "
                           "cables, as a JSON tray study to change and give to tray_branches."),
    "tray_branches": (api.tray_branches, "Follow cables from racks, or from a point on a tray, "
                      "through every tray they branch onto: each branch's cables by type, its fill "
                      "step by step against the limit, where cables join and leave, and what is "
                      "over. Draws it as SVG too, over the floor plan or as a Sankey diagram."),
    "campus_example": (api.campus_example, "A small made-up campus that keeps every rule, as a "
                       "JSON record to change and give to campus_check."),
    "campus_check": (api.campus_check, "Check a campus's outside plant: zero vaults in the street, "
                     "diverse laterals into each building, entrances away from generator yards and "
                     "tanks, ducts clear of yards, diverse rings, and its ducts, vaults and "
                     "cables. Draws the plan as SVG when svg is true."),
    "pon_town": (api.pon_town, "Design fiber to every home of a made-up town along its streets: "
                 "the terminals, hubs, splitters, OLTs and cable it takes, the worst loss, and "
                 "its problems."),
}  # fmt: skip

_LOSS = "without a design margin: the preset's budget is compared with the link's own loss"
_XC = ("The racks and their devices, a line each, then a cable a line: 'rack A, "
       "generic-4-post-42u', 'U40 FP-A1, fiber-enclosure-1u', 'FP-A1 1-2 to FP-A1 3-4, "
       "lc-lc-duplex-om4-2m'.")  # fmt: skip
_CABLES = ("The cables, each an object with a count and either a cable_type, a slug from "
           "lookup('cable-types') such as cat6a, or its own od_mm.")  # fmt: skip
_DESIGN = ("The document itself: what a result of design_edit, design_from_text or "
           "design_from_drawing holds under design, not the whole result.")  # fmt: skip
_LAYOUT = ("The record itself: what a result of layout_edit holds under layout, not the whole "
           "result.")  # fmt: skip

# What each argument of each tool is. A tool's schema has these, and a test fails without one.
ARGS: dict[str, dict[str, str]] = {
    "lookup": {
        "table": "The table to search.",
        "query": "Words that must all be in a row's slug or name, such as '42u 600x1070'. "
                 "Empty for every row.",
        "limit": "The most rows to return. count in the result says how many matched.",
    },
    "check_assembly": {
        "line": "An assembly's line, such as '2 x LC/UPC -> 2 x LC/UPC, OS2, 3 m' (any length), "
                "its slug or its part number.",
    },
    "check_channel": {
        "text": "What the light passes, in order, an item a line or joined by |: 'equipment "
                "Switch, 2 x LC/UPC | lc-lc-duplex-os2-3m | equipment AP, 2 x LC/UPC'.",
        "wavelengths_nm": "The wavelengths to give the loss at, such as [1310, 1550]. Null for "
                          "the usual ones of the channel's fiber.",
        "preset": "An optic, to check its power budget over the channel too: a slug from "
                  "lookup('power-presets'), such as 10gbase-lr. Empty for none.",
    },
    "check_rack": {
        "text": "The rack's line, then a line for each device: 'rack A01, "
                "generic-cabinet-42u-600x1070, power 5 kW', then 'U40 SW-A01-1, switch-48-1u'. "
                "U40 is the unit the device's bottom sits in.",
    },
    "check_cross_connect": {"text": _XC},
    "power_budget": {
        "preset": "The optic, by its slug.",
        "loss_db": f"The path's loss in dB, {_LOSS}.",
        "margin_db": "A margin to hold back from the budget, in dB. Null for the preset's own.",
        "penalty_db": "A path penalty to add, in dB. Null for the preset's own.",
    },
    "check_conduit": {
        "cables": _CABLES,
        "conduit": "The type of conduit.",
        "size": "Its size as a metric designator, such as 53 for 2 in. Null for the smallest that "
                "takes the cables.",
    },
    "check_tray": {
        "cables": _CABLES,
        "width_mm": "The tray's inside width, such as 304.8 for 12 in.",
        "depth_mm": "Its usable depth, such as 101.6 for 4 in.",
        "tray": "The type of tray.",
        "standard": "Whose fill limit: tia, with a target for a new installation too, or nec.",
    },
    "check_poe": {
        "budget_w": "The switch's PoE budget, from its data sheet.",
        "devices": "The powered devices, each an object with a pd_class or a draw_w. Give devices "
                   "that are alike as one row with a count.",
        "pse": "The type of the switch's ports: Type 1 (15.4 W) to Type 4 (90 W).",
        "method": "class to reserve each port what its class may take, as a switch does by "
                  "default; draw for what its device takes.",
        "base_w": "What the switch itself draws with no PoE, for its supply, UPS and heat.",
    },
    "check_ups": {
        "loads_w": "The loads in watts, such as [6000, 1500].",
        "module_kw": "What one power module carries, in kW. A rack UPS is one module.",
        "module_kva": "The same in kVA. Null when it is the same as module_kw.",
        "modules": "How many power modules it has, the spares too.",
        "redundancy": "How many of its modules are spares.",
        "power_factor": "The loads' power factor. Null for the library's planning value.",
        "efficiency": "The maker's efficiency curve, as pairs of the share of the load and the "
                      "efficiency there: [[0.5, 0.945], [1, 0.95]]. Null if unknown: then no heat.",
        "battery": "The maker's discharge table. Null if unknown: then there is no runtime. Don't "
                   "make one up.",
        "runtime_target_min": "The minutes the design needs at the battery's end of life. Null for "
                              "no target.",
    },
    "find": {
        "query": "A few words for what it does, such as 'splice plan' or 'duct bank section'.",
        "limit": "The most to return, up to 50.",
    },
    "plan_ip": {
        "parent": "The block to divide, such as 10.20.0.0/22.",
        "needs": "The subnets wanted, each an object with a name and its hosts.",
        "growth_pct": "Room to grow in each subnet, as a percentage of its hosts.",
        "gateway": "Which usable address of each subnet is its gateway.",
    },
    "check_ip": {
        "subnets": "The subnets to check, each an object with a name and its network.",
        "parent": "The block they should all fall in, such as 10.20.0.0/22. Empty for none.",
    },
    "render": {
        "kind": "What the text describes.",
        "text": "The text the check tool for that kind takes.",
        "detail": "How much of an assembly to draw. The other kinds ignore it.",
    },
    "design_edit": {
        "design": f"The design to edit, or null to start one. {_DESIGN}",
        "edits": "The edits, applied in order, all or none. Each is an object with an op and "
                 "that op's keys.",
    },
    "design_check": {"design": _DESIGN},
    "layout_edit": {
        "layout": f"The layout to edit, or null to begin one with a start edit. {_LAYOUT}",
        "edits": "The edits, applied in order, all or none. Each is an object with an op and "
                 "that op's keys.",
    },
    "layout_check": {"layout": _LAYOUT},
    "design_from_layout": {"layout": _LAYOUT},
    "design_into_layout": {
        "design": f"The design made from that layout, edited. {_DESIGN}",
        "layout": f"The layout it came from. {_LAYOUT}",
    },
    "design_from_text": {
        "text": _XC,
        "name": "The design's name. Empty for the one in the text.",
    },
    "design_from_drawing": {
        "data": "The file's content: an SVG as its text, a PDF, DXF or PNG as base64.",
    },
    "hall_example": {},
    "hall_plan": {
        "hall": "The hall as TOML: hall in hall_example's result, with your own numbers.",
        "rules": "What a layout must meet and what makes one better, as TOML: rules in "
                 "hall_example's result, changed as you need.",
        "svg": "Whether to draw the best layout too.",
    },
    "tray_study_example": {},
    "tray_branches": {
        "study": "The tray study: what tray_study_example's result holds under study, with your "
                 "own racks, trays and cables.",
        "start": "The racks to follow cables from, by name, such as ['MDA']. Null for the "
                 "study's own starts. Give start or point, not both.",
        "point": "A place on a tray to start from instead, such as {'tray': 'Row A', 'x_mm': "
                 "4000, 'y_mm': 1935}.",
        "phase": "The trays as they are after this phase of the build. Null for all of them.",
        "drawing": "plan to draw the flows over the floor plan, diagram to draw them by "
                   "distance. Empty for none.",
    },
    "campus_example": {},
    "campus_check": {
        "campus": "The campus record: what campus_example's result holds under campus, with your "
                  "own buildings, yards, streets, vaults, ducts and cables.",
        "svg": "Whether to draw the plan too.",
    },
    "pon_town": {
        "homes": "How many lots to serve, from about 250 to 2,000.",
        "seed": "Which town: the same seed gives the same one.",
        "pon_class": "The optical path loss class, such as xgs-pon-n1 or gpon-b-plus.",
        "spare_pct": "The share of every stage kept spare, in percent.",
    },
}  # fmt: skip

_SUBNET = {
    "name": {**TEXT, "description": "What it is for, such as Staff Wi-Fi."},
    "network": {**TEXT, "description": "Its network, such as 10.20.0.0/24."},
    "hosts": {"type": "integer", "description": "How many addresses its devices need."},
    "vlan": {"type": "integer", "description": "Its VLAN id."},
    "site": {**TEXT, "description": "The site it belongs to."},
    "reserved": {"type": "integer", "description": "Addresses its routers take: 1 for a gateway, "
                 "3 for a redundant pair, 0 for none."},
}  # fmt: skip
_CABLE = {
    "cable_type": {**TEXT, "description": "A typical cable, by its slug."},
    "od_mm": {**NUMBER, "description": "Its own outside diameter, in place of a cable_type."},
    "count": {"type": "integer", "description": "How many of them. 1 when left out."},
    "weight_kg_per_m": {**NUMBER, "description": "The weight of one, in place of the typical one."},
}  # fmt: skip
_POWERED = {
    "name": {**TEXT, "description": "What to call it, such as AP. A number is added to each of "
             "several alike."},
    "count": {"type": "integer", "description": "How many alike. 1 when left out."},
    "pd_class": {"type": "integer", "description": "Its power class, 0 to 8."},
    "draw_w": {**NUMBER, "description": "What it draws. Its class is worked out if not given."},
    "length_m": {**NUMBER, "description": "Its horizontal cable's length. 90 when left out."},
    "awg": {"type": "integer", "description": "Its cable's conductor size. 24 when left out."},
    "priority": {"type": "integer", "description": "Higher for those to keep when power is short. "
                 "0 when left out."},
}  # fmt: skip
_BATTERY = {
    "cells": {"type": "integer", "description": "Cells in series in a string."},
    "strings": {"type": "integer", "description": "Strings in parallel. 1 when left out."},
    "minutes": {"type": "array", "items": NUMBER, "description": "The table's times, rising."},
    "watts_per_cell": {"type": "array", "items": NUMBER,
                       "description": "The watts per cell at each of the times, falling."},
    "end_v_per_cell": {**NUMBER, "description": "The voltage per cell the table ends at."},
}  # fmt: skip
_NEED = {
    **_SUBNET,
    "network": {**TEXT, "description": "An existing network to keep, in place of a new one."},
    "growth_pct": {**NUMBER, "description": "Its own room to grow, in place of the plan's."},
    "prefixlen": {"type": "integer", "description": "Its exact size, such as 24, in place of one "
                  "worked out from hosts."},
}  # fmt: skip


def _shapes() -> dict[tuple[str, str], dict[str, Any]]:
    """What an argument takes beyond its type: a fixed list of values, or its items' keys."""
    from .optical.budget import POWER_PRESETS
    from .pathways.conduit import CONDUIT_TYPES
    from .pathways.tray import STANDARDS, TRAY_TYPES
    from .power.poe import METHODS
    from .power.ups import REDUNDANCY
    from .spaces.floor import SPACE_KINDS
    from .spaces.layout_edits import PARTS

    def rows(fields: dict, *needs: str) -> dict[str, Any]:
        return {"items": {"type": "object", "properties": fields, "required": [*needs]}}

    spaces, parts = {("add-space", "kind"): SPACE_KINDS}, {("add", "part"): PARTS}
    return {
        ("lookup", "table"): {"enum": list(api.TABLES)},
        ("power_budget", "preset"): {"enum": list(POWER_PRESETS)},
        ("check_conduit", "cables"): rows(_CABLE),
        ("check_conduit", "conduit"): {"enum": list(CONDUIT_TYPES)},
        ("check_tray", "cables"): rows(_CABLE),
        ("check_tray", "tray"): {"enum": list(TRAY_TYPES)},
        ("check_tray", "standard"): {"enum": list(STANDARDS)},
        ("check_poe", "devices"): rows(_POWERED),
        ("check_poe", "pse"): {"enum": [f"Type {n}" for n in range(1, 5)]},
        ("check_poe", "method"): {"enum": list(METHODS)},
        ("check_ups", "redundancy"): {"enum": list(REDUNDANCY)},
        ("check_ups", "battery"): {"properties": _BATTERY},
        ("plan_ip", "gateway"): {"enum": ["first", "last"]},
        ("plan_ip", "needs"): rows(_NEED, "name"),
        ("check_ip", "subnets"): rows(
            {**_SUBNET, "gateway": {**TEXT, "description": "Its gateway's address."}},
            "name", "network"),
        ("render", "kind"): {"enum": list(api.RENDERS)},
        ("render", "detail"): {"enum": ["detailed", "simple"]},
        ("design_edit", "edits"): {"items": edit_schema(DESIGN, spaces)},
        ("layout_edit", "edits"): {"items": edit_schema(LAYOUT, parts)},
    }  # fmt: skip


def _described(tool: str, fn: Any, shapes: dict) -> inspect.Signature:
    """``fn``'s signature with each argument's description and shape, for the tool's schema. They
    only describe: the function itself refuses a wrong value, with what it takes."""
    from typing import Annotated

    from pydantic import Field

    sig = inspect.signature(fn)
    return sig.replace(parameters=[
        p.replace(annotation=Annotated[Any if p.annotation is p.empty else p.annotation, Field(
            description=ARGS[tool][name], json_schema_extra=shapes.get((tool, name)))])
        for name, p in sig.parameters.items()
    ], return_annotation=dict[str, Any])  # fmt: skip


_PLAN_CHANNEL = """\
Plan a fiber channel from {a} to {b}{reach}{preset}.
1. Use lookup("assemblies") and lookup("power-presets") to find the cords and the optics.
2. Write the channel as text, one item a line (equipment, cords, panels, trunks), and call
   check_channel with it{preset_arg}.
3. Fix each problem by its hint and check again until ok is true.
4. Call render("channel", text) and show the drawing with the loss at each wavelength."""

_REVIEW_RACK = """\
Review this rack and say what to change:

{text}

Call check_rack with the text. For each problem, give the line, what is wrong and the fix.
Then report units used and free, weight and power against their limits, and call
render("rack", text) to show the elevation."""

_CONVENTIONS = """\
1. Read ictdesign://rules/conventions{areas}. Keep to these rules, or say which one you set aside
   and why."""

_HALL_STUDY = (
    "Study the layout of a data hall{brief}.\n"
    + _CONVENTIONS.format(areas=" (the pathways, spaces and drawings areas)")
    + """
2. Call hall_example() for a hall file and a rule file. Put in the person's room, columns, doors,
   pods and cables. Ask for what you don't know, and say which values are still made up.
3. Call hall_plan(hall, rules). If no layout is found, the notes say which limit stopped it:
   change one thing at a time and call again.
4. Read each problem and note on the best layout: tray fill, cable lengths, containment and the
   ways in for equipment.
5. Call hall_plan(hall, rules, svg=true) and show the plan, with the pods it holds, the most the
   room could hold, and what each goal measures."""
)  # fmt: skip

_CAMPUS_TSHEETS = (
    "Plan the outside plant of a campus{brief} and draw it.\n"
    + _CONVENTIONS.format(areas=" (the outside-plant and drawings areas)")
    + """
2. Call campus_example() for a record to start from. Put in the person's buildings, yards, streets
   and boundary. Ask for what you don't know, and say which values are still made up.
3. Put three zero vaults or more in the streets, a duct bank round the buildings, and two laterals
   or more into each building. Each lateral has its own vault and its own entrance, on a side with
   no generator yard or tanks.
4. Call campus_check(campus) and fix each problem by its message. Warnings count: stop when
   problems is empty, or say why one stays.
5. Call campus_check(campus, svg=true) and show the plan, with each building's laterals. For a
   set of sheets, give the site (ictdesign.spaces.campus.Campus.site) to
   ictdesign.spaces.site_plan and ictdesign.draw.sheets in Python."""
)  # fmt: skip

_PON_TOWN = (
    "Design fiber to the home for a town of {homes} homes.\n"
    + _CONVENTIONS.format(areas=" (the outside-plant area)")
    + """
2. Call pon_town(homes={homes}). The town is made up, from rules for how towns grow: say so. For
   a real place, its streets and parcels go to ictdesign.network.pon.ftth.design in Python.
3. If a problem is of kind pattern, try another seed. If one is a budget problem, try a class
   with more loss, such as xgs-pon-n2.
4. Report the terminals, hubs, splitters and OLTs, the cable by level, the worst loss to a home
   and the spare kept."""
)  # fmt: skip


def _refusing(fn, error: type[Exception], signature: inspect.Signature):
    """``fn`` as an MCP tool: run in a worker thread for at most ``api.MAX_SECONDS``, with an
    ``ApiError`` (an input past a limit, an unknown table) or a call that runs past the limit
    raised as the MCP tool error, so the agent reads its message.

    A call past the limit is abandoned, not stopped: its thread finishes in the background and
    its result is dropped. The input caps keep that work bounded."""
    import anyio
    import anyio.to_thread

    @functools.wraps(fn)
    async def call(*args, **kwargs):
        try:
            with anyio.fail_after(api.MAX_SECONDS):
                return await anyio.to_thread.run_sync(
                    functools.partial(fn, *args, **kwargs), abandon_on_cancel=True
                )
        except api.ApiError as e:
            raise error(str(e)) from None
        except TimeoutError:
            raise error(f"The call took longer than {api.MAX_SECONDS:g} s and was stopped; "
                        "send a smaller input.") from None  # fmt: skip

    # Plain JSON objects, so the tool returns structured content as well as text.
    call.__signature__ = signature  # type: ignore[attr-defined]
    call.__annotations__ = {n: p.annotation for n, p in signature.parameters.items()}
    call.__annotations__["return"] = dict[str, Any]
    return call


def server() -> Any:
    """The MCP server, with every tool, resource and prompt registered; ``run()`` serves it
    over stdio. Raises ImportError without the ``mcp`` extra."""
    try:
        from mcp.server.mcpserver import MCPServer
        from mcp.server.mcpserver.exceptions import ToolError
        from mcp_types import ToolAnnotations
    except ImportError as e:  # pragma: no cover - the extra is installed for the tests
        raise ImportError('The MCP server needs the mcp extra: pip install "ictdesign[mcp]"') \
            from e  # fmt: skip
    from . import __version__, serialize

    out = MCPServer(NAME, title="ictdesign", version=__version__, instructions=GUIDE,
                    website_url="https://www.ictdesign.dev", log_level="WARNING")  # fmt: skip
    shapes = _shapes()
    for name, (fn, description) in TOOLS.items():
        hints = ToolAnnotations(title=name.replace("_", " ").capitalize(), read_only_hint=True,
                                idempotent_hint=True, open_world_hint=False)  # fmt: skip
        out.tool(name, description=description, annotations=hints, structured_output=True)(
            _refusing(fn, ToolError, _described(name, fn, shapes))
        )

    @out.resource("ictdesign://guide", name="guide", mime_type="text/plain",
                  description="The text forms the tools read, with examples.")  # fmt: skip
    def guide() -> str:
        return GUIDE

    @out.resource("ictdesign://tables/{table}", name="table", mime_type="application/json",
                  description="A data table's rows, by slug: " + ", ".join(api.TABLES))  # fmt: skip
    def table(table: str) -> str:
        return json.dumps(api.lookup(table, limit=api.MAX_ITEMS), ensure_ascii=False)

    @out.resource("ictdesign://schemas/{model}", name="schema", mime_type="application/json",
                  description="A model's JSON Schema: " + ", ".join(serialize.MODELS))  # fmt: skip
    def schema(model: str) -> str:
        return json.dumps(serialize.json_schema(model), ensure_ascii=False)

    @out.resource("ictdesign://rules/{topic}", name="rules", mime_type="application/json",
                  description="The rules the checks apply: " + ", ".join(api.RULES))  # fmt: skip
    def rules(topic: str) -> str:
        return json.dumps(api.rules(topic), ensure_ascii=False)

    @out.prompt("plan_channel", description="Plan and check a fiber channel between two "
                "pieces of equipment, then draw it.")  # fmt: skip
    def plan_channel(a: str, b: str, reach_m: str = "", preset: str = "") -> str:
        reach = f" about {reach_m} m apart" if reach_m else ""
        arg = f' and preset="{preset}"' if preset else ""
        return _PLAN_CHANNEL.format(a=a, b=b, reach=reach, preset_arg=arg,
                                    preset=f" for {preset}" if preset else "")  # fmt: skip

    @out.prompt("review_rack", description="Review a rack's text: problems, space, weight "
                "and power, and its elevation.")  # fmt: skip
    def review_rack(text: str) -> str:
        return _REVIEW_RACK.format(text=text)

    @out.prompt("hall_study", description="Lay out a data hall under the design conventions, "
                "and show the best plan.")  # fmt: skip
    def hall_study(brief: str = "") -> str:
        return _HALL_STUDY.format(brief=f": {brief}" if brief else "")

    @out.prompt("campus_tsheets", description="Plan and check a campus's outside plant under the "
                "design conventions, and draw it.")  # fmt: skip
    def campus_tsheets(brief: str = "") -> str:
        return _CAMPUS_TSHEETS.format(brief=f" ({brief})" if brief else "")

    @out.prompt("pon_town", description="Design fiber to the home for a made-up town, and report "
                "what it takes.")  # fmt: skip
    def pon_town(homes: str = "500") -> str:
        return _PON_TOWN.format(homes=homes)

    return out


def main() -> None:
    """Serve over stdio: the ``ictdesign-mcp`` command."""
    server().run("stdio")


if __name__ == "__main__":  # pragma: no cover
    main()
