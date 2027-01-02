"""Cable managers on a TRACE record's rack sheets (``pathways.trace_managers``)."""

import doctest
from itertools import pairwise

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.cabling.racksheet import SheetManager, rack_sheet
from ictdesign.cabling.trace import Trace
from ictdesign.draw import to_svg
from ictdesign.pathways import trace_managers as module
from ictdesign.pathways.rack_paths import rack_paths
from ictdesign.pathways.routing import cables_from_trace, route_cables
from ictdesign.pathways.trace_managers import landings_from_trace, sheet_managers
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.spaces.racks import Device, Rack, device_type, rack_type, with_managers

CAB = "generic-cabinet-45u-800x1200"
BUNDLE = {"copper": CableLine.of("cat6a", 24)}


def record(side="front"):
    """Three bundles between a panel in each of two cabinets."""
    return Trace.from_dict({
        "trace": "0.1",
        "racks": [{"id": r, "rack_type": CAB, "devices": [
            {"name": f"PP-{r}", "device_type": "patch-panel-24-1u", "position": u},
            {"name": f"HCM-{r}", "device_type": "cable-manager-1u", "position": 39}]}
            for r, u in (("C1", 40), ("C2", 20))],
        "connections": [{"label": f"B{n}", "a": [f"PP-C1 {side} {n}"], "b": [f"PP-C2 {side} {n}"],
                         "type": "cat6a"} for n in (1, 2, 3)],
    })  # fmt: skip


def hall(width_mm=100, face="front"):
    kind = with_managers(rack_type(CAB), width_mm, 150, face=face)
    lay = Layout(Floor("Room", rect(0, 0, 9000, 4000), ceiling_mm=3600))
    for name, x in (("C1", 1000), ("C2", 5000)):
        hcm = Device(device_type("cable-manager-1u"), 39, name="U39 manager")
        lay.place(Rack(kind, [hcm], name=name), x, 1000)
    lay.pathways.append(Pathway("Row", ((500, 2300), (7000, 2300)), 304.8, 2700))
    return lay


def made(doc, lay):
    plan = route_cables(lay, cables_from_trace(doc, lay, lines=BUNDLE))
    return plan, rack_paths(lay, plan, landings_from_trace(doc, lay, plan))


def test_doctests():
    assert doctest.testmod(module).failed == 0


def test_the_record_says_where_each_cable_plugs_in():
    doc, lay = record(), hall()
    plan, _ = made(doc, lay)
    ends = landings_from_trace(doc, lay, plan)
    assert [(x.cable, x.end, x.u) for x in ends][:2] == [("B1", "a", 40), ("B1", "b", 20)]
    assert {x.face for x in ends} == {"front"} and len(ends) == 6


def test_a_tall_device_is_entered_at_its_middle():
    doc = Trace.from_dict({**record().to_dict(), "connections": [
        {"label": "B1", "a": ["FE rear MPO 1"], "b": ["PP-C2 front 1"], "type": "cat6a"}]}
    )  # fmt: skip
    d = doc.to_dict()
    d["racks"][0]["devices"].append(
        {"name": "FE", "device_type": "fiber-enclosure-4u", "position": 10})  # fmt: skip
    doc, lay = Trace.from_dict(d), hall()
    plan, _ = made(doc, lay)
    a = landings_from_trace(doc, lay, plan)[0]
    assert (a.u, a.face) == (11.5, "rear")


def test_an_unmounted_device_gives_no_landing():
    d = record().to_dict()
    del d["racks"][0]["devices"][0]["position"]
    doc, lay = Trace.from_dict(d), hall()
    plan, _ = made(doc, lay)
    assert {x.end for x in landings_from_trace(doc, lay, plan)} == {"b"}


def test_the_fills_are_those_of_the_rack_paths():
    doc, lay = record(), hall()
    _, inside = made(doc, lay)
    found = {m.name: m for m in sheet_managers(doc, lay, inside)["C1"]}
    assert set(found) == {"front left manager", "front right manager", "HCM-C1"}
    for name, theirs in (("front left manager", "front left manager"), ("HCM-C1", "U39 manager")):
        assert found[name].fill_pct == inside.manager("C1", theirs).fill_pct
    assert found["HCM-C1"].over and not found["front left manager"].over
    # no cable passes C2's horizontal manager
    assert {m.name: m.fill_pct for m in sheet_managers(doc, lay, inside)["C2"]}["HCM-C2"] == 0


def test_the_rear_is_seen_from_behind():
    doc, lay = record(), hall(face="rear")
    sides = {m.name: m.side for m in sheet_managers(doc, lay)["C1"] if m.side}
    assert sides == {"rear left manager": "right", "rear right manager": "left"}
    svg = to_svg(rack_sheet(doc, faces=("front",), managers=sheet_managers(doc, lay)).drawing)
    assert "Green bands" not in svg


@pytest.mark.parametrize("width_mm", [100, 250])
def test_a_manager_is_drawn_at_its_width_clear_of_the_rack(width_mm):
    doc, lay = record(), hall(width_mm)
    _, inside = made(doc, lay)
    sheet = rack_sheet(doc, faces=("front",), pitch_mm=1, managers=sheet_managers(doc, lay, inside))
    drawn = [x for x in sheet.drawing.items
             if getattr(getattr(x, "meta", None), "kind", "") == "manager"]  # fmt: skip
    racks = [x for x in sheet.drawing.items
             if getattr(x, "fill", "") == "#f4f4f2"]  # fmt: skip
    assert [m.w for m in drawn] == [width_mm] * 4 and len(racks) == 2
    for m in drawn:
        assert all(m.x + m.w <= r.x or m.x >= r.x + r.w for r in racks)
    spans = sorted((m.x, m.x + m.w) for m in drawn)
    assert all(a[1] <= b[0] for a, b in pairwise(spans))


def test_each_cable_is_drawn_in_its_managers_gutter():
    doc, lay = record(), hall()
    _, inside = made(doc, lay)
    sheet = rack_sheet(doc, faces=("front",), pitch_mm=1, managers=sheet_managers(doc, lay, inside))
    bands = {x.meta.id: x for x in sheet.drawing.items
             if getattr(getattr(x, "meta", None), "kind", "") == "manager"}  # fmt: skip
    for i, pts in sheet.routes.items():
        for end, (x, _) in (("a", pts[1]), ("b", pts[-2])):
            e = inside.end(f"B{i + 1}", end)
            band = bands[f"front-{e.rack}-{e.vertical}"]
            assert band.x <= x <= band.x + band.w


def test_over_its_limit_is_said_in_words_and_red():
    doc = record()
    m = SheetManager("VCM", "front", "left", 100, 42.0, 30.0)
    svg = to_svg(rack_sheet(doc, "C1", faces=("front",), managers={"C1": [m]}).drawing)
    assert "42 % full, over" in svg and "#b3261e" in svg


def test_a_sheet_without_managers_is_as_before():
    doc = record()
    assert to_svg(rack_sheet(doc).drawing) == to_svg(rack_sheet(doc, managers={}).drawing)
