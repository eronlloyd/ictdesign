"""Enclosures of the physical channel (cabling.enclosures, #571 step 10)."""

import pytest

from ictdesign.cabling.enclosures import (
    Enclosure,
    EnclosureError,
    capacity,
    check,
    enclosure_type,
    enclosure_types,
    schedule,
    schedule_csv,
    schedule_table,
    served_outlets,
    used,
    zda_max_connections,
)
from ictdesign.cabling.horizontal import Jack, Outlet
from ictdesign.cabling.splices import FiberCable, SplicePlan
from ictdesign.draw import to_svg
from ictdesign.spaces.floor import Floor, Layout, Space, floor_plan, rect


def _layout() -> Layout:
    tr = Space("telecommunications-room", "TR-3", rect(16000, 0, 4000, 4000))
    hda = Space("hda", "HDA", rect(8000, 0, 4000, 4000))
    te = Space("telecommunications-enclosure", "TE-1", rect(0, 0, 1000, 600))
    zda = Space("zda", "ZDA-1", rect(4000, 6000, 1200, 1200))
    lay = Layout(Floor("Level 3", rect(0, 0, 20000, 10000)), spaces=[tr, hda, te, zda])
    lay.enclosures += [
        Enclosure("TE-1", 500, 300, "te-wall-6u", served_from="TR-3"),
        Enclosure("ZDA-1", 4600, 6600, "zda-ceiling-24", served_from="HDA"),
        Enclosure("SC-1", 18000, 2000, "wall-splice-48", splices=36, cables=2),
    ]
    lay.outlets += [
        Outlet(f"3-{i:03d}", 2000 + i * 500, 2000, served_from="TE-1",
               jacks=(Jack(link=f"3TE1.A01-01:{i + 1:02d}"),))
        for i in range(20)
    ]  # fmt: skip
    lay.outlets += [Outlet(f"3-Z{i}", 4000 + i * 400, 8000, served_from="ZDA-1") for i in range(6)]
    return lay


def test_clean():
    assert check(_layout()) == []


def test_data():
    assert {t.kind for t in enclosure_types()} == {"splice-closure", "te", "zda"}
    assert [t.slug for t in enclosure_types("zda")] == ["zda-ceiling-24", "zda-floor-48"]
    assert zda_max_connections() == 288
    with pytest.raises(EnclosureError):
        enclosure_type("box")
    with pytest.raises(EnclosureError):
        Enclosure("X", 0, 0, "box")


def test_used_and_capacity():
    lay = _layout()
    te, zda, sc = lay.enclosures
    assert (used(lay, te), capacity(te)) == (20, 48)
    assert (used(lay, zda), capacity(zda)) == (12, 24)
    assert (used(lay, sc), capacity(sc)) == (36, 48)
    assert len(served_outlets(lay, zda)) == 6 and served_outlets(lay, sc) == []


def test_splice_closure_from_a_plan():
    a, b = FiberCable("F1", 96), FiberCable("D1", 96)
    plan = SplicePlan([a], [b, FiberCable("D2", 12), FiberCable("D3", 12), FiberCable("D4", 12)])
    plan.join(a, 1, b, 1, count=60)
    lay = _layout()
    lay.enclosures[2] = Enclosure("SC-1", 18000, 2000, "wall-splice-48", plan=plan)
    assert [(p.kind, p.refs) for p in check(lay)] == [("splices", ("SC-1",)),
                                                      ("entries", ("SC-1",))]  # fmt: skip


def test_problems():
    lay = _layout()
    lay.outlets += [Outlet(f"3-Y{i}", 6000 + i * 300, 9000, faceplate="4-port-floor",
                           served_from="ZDA-1", jacks=(Jack(), Jack(), Jack(), Jack()))
                    for i in range(4)]  # fmt: skip
    lay.enclosures[0] = Enclosure("TE-1", 9000, 1000, "te-wall-6u", served_from="HDA")
    found = {(p.kind, p.warning) for p in check(lay)}
    assert ("ports", False) in found  # 28 jacks on 24 ports
    assert ("space", True) in found  # TE-1 in the HDA
    assert ("served", False) in found  # a TE isn't served from an HDA


def test_zda_limit():
    lay = _layout()
    lay.enclosures[1] = Enclosure("ZDA-1", 4600, 6600, "zda-floor-48")
    lay.outlets += [Outlet(f"Z{i}", 100, 9000, faceplate="4-port-floor", served_from="ZDA-1",
                           jacks=(Jack(),) * 4) for i in range(70)]  # fmt: skip
    kinds = [p.kind for p in check(lay)]
    assert "zda" in kinds and "ports" in kinds


def test_schedule():
    lay = _layout()
    assert schedule(lay)[0] == ("TE-1", "Wall-mount TE cabinet, 6U", "TE", "TE-1", "TR-3", "20",
                                "48 ports")  # fmt: skip
    assert schedule(lay)[2][-1] == "48 splices"
    assert schedule_csv(lay).splitlines()[0] == "Id,Tag,Type,Kind,Space,Served from,Used,Capacity"
    assert len(schedule_table(lay).rows) == 3


def test_floor_plan_draws_enclosures():
    svg = to_svg(floor_plan(_layout()))
    assert ">ZDA-1 12/24<" in svg and ">SC<" in svg
    assert ">SC<" not in to_svg(floor_plan(_layout(), enclosures=False))
