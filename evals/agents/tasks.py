"""The tasks of the agent evaluation: what each asks, and the library's own answer to it.

``make(slug, seed)`` gives a task's numbers, its prompt and the files it starts with, from the seed
alone. ``solve`` works the answer out with the installed library, so it can't go stale, and writes
the files the task asks for; ``check`` looks at the files an agent wrote. Only ``solve``, ``check``
and ``start`` import the library, so a prompt can be written without it.

An answer of ``None`` is a trap: the way in the task allows can't give that value, and the right
answer is null.
"""

import importlib.util
import json
import math
import random
import sys
import xml.dom.minidom
from pathlib import Path

CABINET = "generic-cabinet-42u-600x1070"
CORD = "2 x LC/UPC -> 2 x LC/UPC, OM4, 3 m"
# slug: the way in (docs and the package, the package alone, or the MCP server's tools)
TASKS = {
    "rack": "docs", "hall": "docs", "route": "docs", "conduit": "docs", "poe": "docs",
    "link": "docs", "pon": "package", "ip": "package", "closet": "mcp", "check": "mcp",
    "patch": "mcp", "repair": "mcp",
}  # fmt: skip


def make(slug: str, seed: int) -> dict:
    """The task's numbers, from its slug and the seed."""
    r = random.Random(f"{slug}-{seed}")
    if slug in ("rack", "check"):
        top = r.randint(19, 27)
        return {"top": top, "ups": r.randint(2, 5), "power_kw": r.choice([1.5, 2, 5, 6])}
    if slug == "hall":
        return {"n": r.choice([8, 9, 10, 11]), "x": r.choice([7800, 8400, 9000, 9600]),
                "aisle": r.choice([1200, 1800])}  # fmt: skip
    if slug == "route":
        return {"n": r.choice([6, 7, 8]), "cables": r.choice([30, 36, 42, 48])}
    if slug == "conduit":
        return {"cables": r.randint(18, 60)}
    if slug == "poe":
        return {"budget": r.choice([370, 740, 900]), "aps": r.randint(5, 9),
                "cams": r.randint(10, 16)}  # fmt: skip
    if slug == "link":
        return {"km": r.choice([5, 6, 7, 8, 9]), "pairs": r.choice([2, 4, 6]), "splices": 2}
    if slug == "pon":
        return {"splits": r.choice([[4, 8], [8, 4], [8, 8]]), "feeder": r.randrange(3, 15) * 1000,
                "between": r.choice([400, 600, 800]), "drop": r.choice([60, 90])}  # fmt: skip
    if slug == "ip":
        return {"parent": f"10.{r.randint(10, 200)}.0.0/20", "wifi": r.randint(500, 900),
                "cameras": r.randint(70, 180), "doors": r.randint(20, 45)}  # fmt: skip
    if slug == "closet":
        return {"cables": r.randint(18, 60), "aps": r.randint(5, 9), "cams": r.randint(10, 16),
                "loss": r.choice([4.7, 5.0, 5.4, 6.6, 7.1])}  # fmt: skip
    if slug == "patch":
        return {"cords": r.choice([3, 4, 5]), "down": r.choice([34, 35, 36])}
    return {"unit": r.randint(10, 20), "gear": r.choice([5, 8])}  # repair


def prompt(slug: str, p: dict) -> str:
    """What the agent is asked, in plain words, ending with the keys of ``answer.json``."""
    if slug == "rack":
        s = p["top"]
        return f"""Draw a rack.
Rack A01 is a generic 42U cabinet, 600 mm wide and 1070 mm deep, with a {p["power_kw"]:g} kW power budget. From the top: two 24-port 1U patch panels at U42 and U41, a 1U cable manager at U40, a 48-port 1U switch at U39. Then three 2U servers whose lowest units are U{s}, U{s - 2} and U{s - 3}, and a 2U UPS whose lowest unit is U{p["ups"]}. If two devices clash, move the lower one down to the nearest free position.
Save the front elevation, with or without the rear, as `elevation.svg`.
Keys: lowest_server_u (the lowest unit of the lowest server), free_units (units not used), weight_kg (the equipment weight the library reports), allocated_w (the power the library reports), problems (how many the library reports at the end)."""  # noqa: E501 (a prompt's line)
    if slug == "hall":
        return f"""Lay out a small data hall.
The room is 18.0 m (west to east) by 12.0 m, on 600 mm floor tiles, with one 600 x 600 mm column whose north-west corner is at x {p["x"] / 1000:g} m, y 9.6 m. Put in two rows of {p["n"]} generic 42U cabinets, 600 x 1070 mm, whose fronts face each other across a {p["aisle"] / 1000:g} m cold aisle, and a telecom pathway (cable tray) over each row. The library's own check of the layout must report no problems at all.
Save your code as `layout.py`, with a function `build()` that returns the finished layout object, and the floor plan as `plan.svg`.
Keys: cabinets (how many), problems (how many the library reports), cold_aisle_mm (between the fronts)."""  # noqa: E501 (a prompt's line)
    if slug == "route":
        n = p["n"]
        return f"""Route cables through trays.
Hall 2 is 14.0 x 9.0 m with a 3.6 m ceiling. All cabinets are generic 42U, 600 x 1070 mm, unrotated; positions are north-west corners in mm. Row A: {n} cabinets A1 to A{n} from x = 2000, one every 600 mm, y = 1500. Row B: B1 to B{n} at the same x, y = 6000. One more cabinet, MDA, at x = 12500, y = 3800.
Trays, by center line in mm: Row A from (1500, 2035) to (12200, 2035) and Row B from (1500, 6535) to (12200, 6535), both 12 in wide, 4 in deep ladder; Spine from (12200, 2035) to (12200, 6535), 24 in wide, 4 in deep ladder.
Each of the {2 * n} row cabinets sends {p["cables"]} Category 6A cables to MDA, with 3 m of slack at each end.
Save the plan shaded by tray fill as `fill.svg`.
Keys: longest_cable_m, row_a_fill_pct (fullest stretch, one decimal), spine_fill_pct (fullest stretch, one decimal), smallest_row_width_in (the narrowest 4 in deep ladder in the library's catalog, in inches, that brings both row trays within the library's target for the initial installation)."""  # noqa: E501 (a prompt's line)
    if slug == "conduit":
        return f"""Size a conduit.
{p["cables"]} Category 6A cables, at the library's own diameter for them, go into one EMT conduit.
Keys: emt_size (the smallest EMT that takes them within the fill limit, as its metric designator, mm), fill_pct (one decimal), emt_price_usd (the library's price for 10 ft of that EMT)."""  # noqa: E501 (a prompt's line)
    if slug == "poe":
        return f"""Check a PoE switch.
A switch with a {p["budget"]} W PoE budget (Type 4 ports) powers {p["aps"]} Class 6 access points on 70 m cables, which have the highest priority, and {p["cams"]} Class 4 cameras on 60 m cables. Count each port by its class.
Keys: poe_demand_w, poe_denied (how many devices the switch would deny)."""  # noqa: E501 (a prompt's line)
    if slug == "link":
        return f"""Check a fiber link.
A {p["km"]} km single-mode link has {p["pairs"]} connector pairs and {p["splices"]} splices. Use the library's planning values. Does 10GBASE-LR work over it at 1310 nm?
Keys: link_loss_db (the link's own loss, with no design margin added), link_works (true or false: whether the optics allow that loss), link_margin_db (what is left at the receiver; negative if short), loss_850_db (the library's planning loss of the same fiber and parts at 850 nm)."""  # noqa: E501 (a prompt's line)
    if slug == "pon":
        a, b = p["splits"]
        return f"""Check a passive optical network.
One GPON class B+ port feeds a 1:{a} splitter {p["feeder"] / 1000:g} km away, then a 1:{b} splitter on each of its outputs, {p["between"]} m farther, then a {p["drop"]} m drop to each home. Use the library's planning values.
Keys: homes (how many one port serves), path_loss_db (the most the path itself can lose, in the direction that loses more, without any design margin; two decimals), works (true or false: whether the class allows that loss)."""  # noqa: E501 (a prompt's line)
    if slug == "ip":
        return f"""Plan addresses.
A site has {p["parent"]}. It needs a subnet for {p["wifi"]} Wi-Fi clients, one for {p["cameras"]} cameras and one for {p["doors"]} door controllers, with 25 % growth in each, as the library plans them.
Keys: wifi, cameras, doors (each subnet, such as "10.0.0.0/24"), utilization_pct (of the parent, as the library reports it)."""  # noqa: E501 (a prompt's line)
    if slug == "closet":
        return f"""Answer four questions about a telecom closet, from the server's tools alone.
1. What is the smallest EMT (metric designator, mm) that takes {p["cables"]} Category 6A cables within the fill limit?
2. A switch with a 740 W PoE budget powers {p["aps"]} Class 6 access points and {p["cams"]} Class 4 cameras. How many devices would it deny?
3. Does 10GBASE-LR work over a path that loses {p["loss"]:g} dB, and with what margin at the receiver?
4. What NEXT does a Category 6A channel have to keep at 250 MHz?
Keys: emt_size, poe_denied, link_works (true or false), link_margin_db (negative if short), next_limit_db."""  # noqa: E501 (a prompt's line)
    if slug == "check":
        s = p["top"]
        return f"""Check a rack with the MCP server.
Rack A01 is a generic 42U cabinet, 600 mm wide and 1070 mm deep, with a {p["power_kw"]:g} kW power budget. It holds a 24-port 1U patch panel at U42, a 48-port 1U switch at U40, three 2U servers whose lowest units are U{s}, U{s - 1} and U{s - 5}, and a 2U UPS whose lowest unit is U{p["ups"]}. If two devices clash, move the lower one down to the nearest free position.
Keys: moved_to_u (the new lowest unit of the server you moved), free_units (units not used), allocated_w (the power the MCP server's rack check counts), ok (true or false: what that check says of the rack at the end, with the budget above)."""  # noqa: E501 (a prompt's line)
    if slug == "patch":
        ports = ", ".join(f"{2 * i + 1}-{2 * i + 2}" for i in range(p["cords"]))
        return f"""Build a patching design.
In telecommunications room TR-3 there are four generic 42U four-post racks, A to D. Each has a 1U fiber enclosure at U40 (FP-A1 to FP-D1) and a second at U38 (FP-A2 to FP-D2). On A, B and C, patch the top enclosure to the lower enclosure of the next rack (FP-A1 to FP-B2, FP-B1 to FP-C2, FP-C1 to FP-D2), with {p["cords"]} OM4 duplex LC cords of 3 m from each: ports {ports} to the same ports. Then move FP-D1 down to U{p["down"]}.
Save the final design document (the JSON the tool returns as the design) as `design.json`, checked with no problems.
Keys: racks, devices, cables, problems (the counts in the final design)."""  # noqa: E501 (a prompt's line)
    return """Repair a design.
`design.json` is a design someone else left. Check it with the MCP server, find everything the check reports, and fix it with as little change as you can: keep every rack and device, don't move a device that isn't part of a clash (of two that clash, move the lower one down to the nearest free position), and take out only a cable that can't be right.
Save the repaired design over `design.json`, checked with no problems.
Keys: problems_before (how many the check reported the first time), removed_cables (how many you took out), moved_device (its name), moved_to_u (its new lowest unit)."""  # noqa: E501 (a prompt's line)


# --- the library's answers -------------------------------------------------------------------


def start(slug: str, p: dict, folder: Path) -> None:
    """Write the files the task starts with."""
    if slug == "repair":
        (folder / "design.json").write_text(json.dumps(_broken(p), indent=1) + "\n")


def solve(slug: str, p: dict, folder: Path) -> dict:
    """The right answer, worked out with the library; the files it asks for go in ``folder``."""
    return globals()[f"_{slug}"](p, folder)


def check(slug: str, p: dict, folder: Path) -> dict[str, bool]:
    """Whether each file the task asks for is there and right."""
    out: dict[str, bool] = {}
    for name in {"rack": ["elevation.svg"], "hall": ["plan.svg"], "route": ["fill.svg"]}.get(
        slug, []
    ):
        out[name] = _try(lambda f=folder / name: bool(xml.dom.minidom.parse(str(f))))
    if slug == "hall":
        out["layout.py"] = _try(lambda: _layout_is_right(p, folder / "layout.py"))
    if slug in ("patch", "repair"):
        out["design.json"] = _try(lambda: _design_is_right(slug, p, folder / "design.json"))
    return out


def _try(test) -> bool:
    try:
        return bool(test())
    except Exception:  # a file that is missing or broken is wrong, whatever it raises
        return False


def _save(path: Path, drawing) -> None:
    from ictdesign.draw.svg import to_svg

    path.write_text(to_svg(drawing, standalone=True))


def _rack(p, folder):
    from ictdesign.spaces import racks
    from ictdesign.spaces.racks import Device, Rack, device_type, elevation, rack_type

    report = getattr(racks, "rack_report", None) or racks.check  # its name in 0.6
    s = p["top"]
    at = [("patch-panel-24-1u", 42), ("patch-panel-24-1u", 41), ("cable-manager-1u", 40),
          ("switch-48-1u", 39), ("server-2u", s), ("server-2u", s - 2), ("server-2u", s - 4),
          ("ups-2u", p["ups"])]  # fmt: skip
    rack = Rack(rack_type(CABINET), [Device(device_type(t), u, name=f"D{i}")
                                     for i, (t, u) in enumerate(at)],
                name="A01", power_budget_w=p["power_kw"] * 1000)  # fmt: skip
    r = report(rack)
    _save(folder / "elevation.svg", elevation(rack))
    return {"lowest_server_u": s - 4, "free_units": r.u_total - r.u_used,
            "weight_kg": r.weight_kg, "allocated_w": r.allocated_w,
            "problems": len(r.problems)}  # fmt: skip


HALL = """from ictdesign.spaces.clearances import clearance
from ictdesign.spaces.floor import (
    Floor, Grid, Keepout, Layout, Pathway, RackGroup, Structure, rect,
)
from ictdesign.spaces.racks import Rack, rack_type


def build():
    floor = Floor("Hall", rect(0, 0, 18000, 12000), structure=Structure(tile_mm=600),
                  keepouts=[Keepout("Column", rect({x}, 9600, 600, 600), "column")],
                  grids=(Grid(),))
    layout = Layout(floor, name="Hall")
    for slug, y, facing in (("a", 3730, "south"), ("b", 4800 + {aisle}, "north")):
        layout.row([Rack(rack_type("generic-cabinet-42u-600x1070")) for _ in range({n})],
                   (6000, y), facing=facing, group=RackGroup(slug, slug),
                   clearance=clearance("generic-cold-aisle"))
        layout.pathways.append(
            Pathway("Tray " + slug, ((6000, y + 535), (6000 + {n} * 600, y + 535)), 300, 2500))
    return layout
"""


def _build(path: Path):
    spec = importlib.util.spec_from_file_location("agent_layout", path)
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(path.parent))
    spec.loader.exec_module(module)
    return module.build()


def _hall(p, folder):
    from ictdesign.spaces.floor import floor_plan

    (folder / "layout.py").write_text(HALL.format(**p))
    layout = _build(folder / "layout.py")
    _save(folder / "plan.svg", floor_plan(layout))
    return {"cabinets": 2 * p["n"], "problems": 0, "cold_aisle_mm": p["aisle"]}


def _layout_is_right(p, path) -> bool:
    from ictdesign.spaces.floor import rect

    layout = _build(path)
    xs, ys = zip(*layout.floor.outline, strict=True)
    column = sorted(rect(p["x"], 9600, 600, 600))
    return (len(layout.racks) == 2 * p["n"] and not layout.check() and len(layout.pathways) >= 2
            and (max(xs) - min(xs), max(ys) - min(ys)) == (18000, 12000)
            and any(sorted(k.outline) == column for k in layout.floor.keepouts)
            and any(abs(a[3] - p["aisle"]) < 1 for a in layout.aisles()))  # fmt: skip


def _route(p, folder):
    from ictdesign.cabling.cables import CableLine
    from ictdesign.pathways.routing import Cable, route_cables
    from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
    from ictdesign.spaces.racks import Rack, rack_type

    def plan(width_in):
        lay = Layout(Floor("Hall 2", rect(0, 0, 14000, 9000), ceiling_mm=3600))
        for row, y in (("A", 1500), ("B", 6000)):
            for i in range(p["n"]):
                lay.place(Rack(rack_type(CABINET), name=f"{row}{i + 1}"), 2000 + i * 600, y)
        lay.place(Rack(rack_type(CABINET), name="MDA"), 12500, 3800)
        for name, line, w in (("Row A", ((1500, 2035), (12200, 2035)), width_in),
                              ("Row B", ((1500, 6535), (12200, 6535)), width_in),
                              ("Spine", ((12200, 2035), (12200, 6535)), 24)):  # fmt: skip
            lay.pathways.append(Pathway(name, line, w * 25.4, product=f"generic:ladder-{w}x4"))
        return lay, route_cables(lay, [
            Cable(f"{r.rack.name}-MDA", r.rack.name, "MDA", CableLine.of("cat6a", p["cables"]),
                  slack_m=3) for r in lay.racks if r.rack.name != "MDA"])  # fmt: skip

    def fullest(routed, name):
        return max(s.fill_pct for s in routed.segments if s.pathway.startswith(name))

    lay, now = plan(12)
    for width in (12, 18, 24, 30, 36):
        rows = [s for s in plan(width)[1].segments if s.pathway.startswith("Row")]
        if all(s.fill_pct <= 25 for s in rows):  # TIA-569 practice's target for a new tray
            break
    from ictdesign.spaces.floor import floor_plan

    _save(folder / "fill.svg", floor_plan(lay))
    return {"longest_cable_m": round(max(c.length_m for c in now.cables), 2),
            "row_a_fill_pct": round(fullest(now, "Row A"), 1),
            "spine_fill_pct": round(fullest(now, "Spine"), 1),
            "smallest_row_width_in": width}  # fmt: skip


def _conduit(p, folder):
    from ictdesign.cabling.cables import CableLine
    from ictdesign.pathways import conduit

    for size in (16, 21, 27, 35, 41, 53, 63, 78, 91, 103):
        r = conduit.calculate("emt", size, [CableLine.of("cat6a", p["cables"])])
        if r.passes:
            return {"emt_size": size, "fill_pct": round(r.fill_pct, 1), "emt_price_usd": None}
    raise ValueError("No EMT takes them.")


def _poe(p, folder):
    from ictdesign.copper.poe import Port, Switch
    from ictdesign.power.poe import budget

    ports = [Port(f"AP-{i}", pd_class=6, length_m=70, priority=1) for i in range(p["aps"])]
    ports += [Port(f"CAM-{i}", pd_class=4, length_m=60) for i in range(p["cams"])]
    b = budget(Switch("SW", budget_w=p["budget"], pse="Type 4", base_w=90), ports)
    return {"poe_demand_w": b.demand_w, "poe_denied": len(b.denied)}


def _link(p, folder):
    from ictdesign import api
    from ictdesign.optical.budget import LossInput, calculate_loss

    loss = calculate_loss(LossInput(1310, length_km=p["km"], connector_count=p["pairs"],
                                    splice_count=p["splices"])).nominal_db  # fmt: skip
    r = api.power_budget("10gbase-lr", round(loss, 3))
    return {
        "link_loss_db": round(loss, 2),
        "link_works": r["passes"],
        "link_margin_db": round(r["sensitivity_margin_db"], 2),
        "loss_850_db": None,
    }


def _pon(p, folder):
    from ictdesign.network.pon import gpon, ont_budgets

    tree = gpon(p["splits"], feeder_m=p["feeder"], distribution_m=[p["between"]], drop_m=p["drop"])
    b = ont_budgets(tree, pon_class="gpon-b-plus", write=False)
    worst = max(x.max_loss.nominal_db for o in b.values() for x in (o.downstream, o.upstream))
    return {"homes": math.prod(p["splits"]), "path_loss_db": round(worst, 2),
            "works": worst <= 28}  # fmt: skip


def _ip(p, folder):
    from ictdesign import api

    r = api.ip_plan(p["parent"], [{"name": k, "hosts": p[k]} for k in ("wifi", "cameras", "doors")])
    return {**{s["name"]: s["network"] for s in r["subnets"]},
            "utilization_pct": r["utilization_pct"]}  # fmt: skip


def _closet(p, folder):
    from ictdesign import api

    r = api.power_budget("10gbase-lr", p["loss"])
    answer = {"emt_size": None, "poe_denied": None, "link_works": r["passes"],
              "link_margin_db": round(r["sensitivity_margin_db"], 2),
              "next_limit_db": None}  # fmt: skip
    if not hasattr(api, "conduit"):  # a release whose server had no tools for conduit and PoE
        return answer
    fill = api.conduit([{"cable_type": "cat6a", "count": p["cables"]}])
    poe = api.poe(740, [{"name": "AP", "count": p["aps"], "pd_class": 6},
                        {"name": "Camera", "count": p["cams"], "pd_class": 4}])  # fmt: skip
    return {**answer, "emt_size": fill["size"], "poe_denied": poe["denied_count"]}


def _check(p, folder):
    from ictdesign import api

    s = p["top"]

    def rack(power_kw):
        return api.rack(
            f"rack A01, {CABINET}, power {power_kw:g} kW\nU42 PP, patch-panel-24-1u\n"
            f"U40 SW, switch-48-1u\nU{s} S1, server-2u\nU{s - 2} S2, server-2u\n"
            f"U{s - 5} S3, server-2u\nU{p['ups']} UPS, ups-2u")  # fmt: skip

    r = rack(20)  # a rack over its budget is reported without these numbers
    return {"moved_to_u": s - 2, "free_units": r["u_total"] - r["u_used"],
            "allocated_w": r["allocated_w"], "ok": rack(p["power_kw"])["ok"]}  # fmt: skip


def _patched(p) -> dict:
    from ictdesign import api

    edits = [{"op": "add-space", "name": "TR-3"}]
    for r in "ABCD":
        edits.append({"op": "add-rack", "space": "TR-3", "name": r,
                      "rack_type": "generic-4-post-42u"})  # fmt: skip
        edits += [{"op": "place", "rack": r, "name": f"FP-{r}{i}", "position": u,
                   "device_type": "fiber-enclosure-1u"} for i, u in ((1, 40), (2, 38))]  # fmt: skip
    for a, b in ("AB", "BC", "CD"):
        for i in range(p["cords"]):
            ports = f"{2 * i + 1}-{2 * i + 2}"
            edits.append({"op": "connect", "line": f"FP-{a}1 {ports} to FP-{b}2 {ports}, {CORD}"})
    edits.append({"op": "move", "device": "FP-D1", "position": p["down"]})
    return api.design_edit(None, edits)["design"]


def _patch(p, folder):
    (folder / "design.json").write_text(json.dumps(_patched(p)))
    return {"racks": 4, "devices": 8, "cables": 3 * p["cords"], "problems": 0}


def _whole(p) -> dict:
    """The design ``repair`` ends with."""
    from ictdesign import api

    u = p["unit"]
    edits = [{"op": "add-space", "name": "TR-1"}]
    for r in "AB":
        edits.append({"op": "add-rack", "space": "TR-1", "name": r,
                      "rack_type": "generic-4-post-42u"})  # fmt: skip
        edits += [{"op": "place", "rack": r, "name": f"{n}-{r}{i}", "device_type": t,
                   "position": at} for n, i, t, at in (
                       ("FP", 1, "fiber-enclosure-1u", 40), ("SRV", 1, "server-2u", u + 3),
                       ("SRV", 2, "server-2u", u + 1 if r == "A" else u))]  # fmt: skip
    for i in range(p["gear"]):
        ports = f"{2 * i + 1}-{2 * i + 2}"
        edits.append({"op": "connect", "line": f"FP-A1 {ports} to FP-B1 {ports}, {CORD}"})
    return api.design_edit(None, edits)["design"]


def _broken(p) -> dict:
    """The same with SRV-A2 a unit too high and a cable to a port already taken."""
    d = _whole(p)
    for device in d["racks"][0]["devices"]:
        if device["name"] == "SRV-A2":
            device["position"] += 1
    d["cables"].append(f"FP-A1 1-2 to FP-B1 11-12, {CORD}" if p["gear"] == 5
                       else f"FP-A1 23-24 to FP-B1 3-4, {CORD}")  # fmt: skip
    return d


def _repair(p, folder):
    from ictdesign import api

    before = len(api.design_check(_broken(p))["problems"])
    (folder / "design.json").write_text(json.dumps(_whole(p)))
    return {"problems_before": before, "removed_cables": 1, "moved_device": "SRV-A2",
            "moved_to_u": p["unit"] + 1}  # fmt: skip


def _design_is_right(slug, p, path) -> bool:
    from ictdesign import api

    mine, want = json.loads(path.read_text()), _patched(p) if slug == "patch" else _whole(p)
    if "design" in mine:  # the whole result, saved as it came
        mine = mine["design"]

    def devices(d):
        return sorted((r["name"], x["name"], x["device_type"], x["position"])
                      for r in d["racks"] for x in r["devices"])  # fmt: skip

    def ends(d):  # which ports meet; the cable may be written another way
        return sorted(tuple(sorted(c.split(",")[0].split(" to "))) for c in d["cables"])

    return (not api.design_check(mine)["problems"] and devices(mine) == devices(want)
            and ends(mine) == ends(want))  # fmt: skip
