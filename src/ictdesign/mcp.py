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
  ``hall_plan`` to lay out a data hall (``ictdesign.planning.floor``).
- Resources: each data table as JSON (``ictdesign://tables/{table}``), each model's JSON
  Schema (``ictdesign://schemas/{model}``), the identifier and polarity rules
  (``ictdesign://rules/{topic}``) and a guide to the text forms (``ictdesign://guide``).
- Prompts: ``plan_channel`` and ``review_rack``.

``server()`` builds the server, for a test or an embedding app to connect to in-process.
"""

import functools
import inspect
import json
from typing import Any

from . import api

__all__ = ["GUIDE", "NAME", "TOOLS", "main", "server"]

NAME = "ictdesign"

GUIDE = """\
ictdesign checks ICT designs written as short lines of text. Each tool returns ok and
problems; a line that does not read is a problem of kind "line" with its line number, the
span of the words it is about and a hint. Fix the text and call again.

Assembly (check_assembly, render "assembly"): one line, end -> end, cable, length.
    2 x LC/UPC -> 2 x LC/UPC, OS2, 3 m
    or a slug such as lc-lc-duplex-os2-3m, or a part number such as 2LCU-2LCU-OS2-3M-B.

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
Start with design_edit(design=null, edits=[...]); pass the design it returns to the next
call. Ops: add-space, add-rack, place, move, connect, disconnect, remove-space,
remove-rack, remove-device, swap-device, add-basis, remove-basis. swap-device gives a device
another type and takes out the cables that no longer fit. add-basis pins the edition of a code
or standard the design is held to (reference "nfpa-70", edition "2023", reason). Problems carry
the path of the field they are about.

Have a drawing instead? design_from_drawing(data) gives the design an SVG (its text) or a PDF,
DXF or PNG (base64) carries, when it was drawn with its design inside. For a large file, run
the command `ictutils design FILE -o design.json` where you can, rather than send it.

Floor layout (layout_edit, layout_check): a JSON record of a floor with what stands on it, in mm,
x to the east and y to the south from the north-west corner. Start with layout_edit(layout=null,
edits=[{"op": "start", "name": "Level 2", "width_mm": 12000, "depth_mm": 9000}, ...]) and pass the
layout it returns to the next call. Ops: start, add (part, then its fields), add-row (names,
rack_type, x_mm, y_mm), change (key, then fields; null puts one back to its default), move (key,
by_mm [east, south] or to_mm), remove (key). A key is the part and its name: rack:A01,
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

Name things as the identifier rules say (resource ictdesign://rules/identifiers, the
TIA-606 forms such as 1DC.AD02-35:01), and see ictdesign://rules/polarity for the TIA-568.3
polarity methods.

Find slugs with lookup: rack-types, device-types, assemblies, connectors, joins,
cable-types, conductor-sizes, conductor-materials, power-presets.
"""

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
    "plan_ip": (api.ip_plan, "Allocate subnets from a parent block for named needs (hosts "
                "or a prefix length, optional VLAN and site), with growth and gateways."),
    "check_ip": (api.ip_check, "Check subnets you bring: overlaps, outside the parent, "
                 "gateways, VLANs and fill."),
    "render": (api.render, "Draw an assembly, channel, rack or cross-connect from its text; "
               "returns the drawing as SVG text."),
    "design_edit": (api.design_edit, "Apply edits to a design document (null to start one) "
                    "and check it: returns the new design, its cross-connect text and its "
                    "problems. Edits apply all or none."),
    "design_check": (api.design_check, "Check a design document: every problem at its path "
                     "in the document."),
    "layout_edit": (api.layout_edit, "Apply edits to a floor layout (null to begin one) and check "
                    "it: spaces, racks and their devices, pathways, outlets and the rest, each "
                    "named by its key, such as rack:A01. Edits apply all or none."),
    "layout_check": (api.layout_check, "Check a floor layout with every check that applies to "
                     "what is on it: each problem, with the keys of the parts it concerns."),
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
}  # fmt: skip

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


def _refusing(fn, error: type[Exception]):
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
    call.__signature__ = inspect.signature(fn).replace(  # type: ignore[attr-defined]
        return_annotation=dict[str, Any]
    )
    call.__annotations__ = {**fn.__annotations__, "return": dict[str, Any]}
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
    for name, (fn, description) in TOOLS.items():
        hints = ToolAnnotations(title=name.replace("_", " ").capitalize(), read_only_hint=True,
                                idempotent_hint=True, open_world_hint=False)  # fmt: skip
        out.tool(name, description=description, annotations=hints, structured_output=True)(
            _refusing(fn, ToolError)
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

    return out


def main() -> None:
    """Serve over stdio: the ``ictdesign-mcp`` command."""
    server().run("stdio")


if __name__ == "__main__":  # pragma: no cover
    main()
