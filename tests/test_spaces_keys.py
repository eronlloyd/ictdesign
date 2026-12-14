"""Stable element keys (spaces.keys) and the plan-to-3D frame (spaces.frame)."""

import doctest
import random

from ictdesign.spaces import frame, keys
from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, Space, rect
from ictdesign.spaces.frame import heading, plan, world
from ictdesign.spaces.keys import device_key, duplicates, rack_key
from ictdesign.spaces.rackbuild import parse


def _room() -> Layout:
    lay = Layout(Floor("TR 1", rect(0, 0, 6000, 4000), code="1TR",
                       keepouts=[Keepout("Column C1", rect(5600, 3600, 400, 400))]))  # fmt: skip
    lay.spaces.append(Space("telecommunications-room", "TR-1", rect(0, 0, 6000, 4000)))
    rack = parse("rack A01, generic-cabinet-42u-600x1070\nU42 PP-A01, patch-panel-24-1u\n"
                 "U20 server-2u\nU18 server-2u")  # fmt: skip
    lay.place(rack, 1000, 1000)
    lay.place(parse("rack generic-cabinet-42u-600x1070"), 2000, 1000)
    lay.pathways.append(Pathway("Ladder A", ((500, 500), (4000, 500), (4000, 3000))))
    return lay


def test_doctests():
    assert doctest.testmod(keys).failed == 0
    assert doctest.testmod(frame).failed == 0


def test_every_element_has_a_key_and_they_are_stable():
    a, b = keys.keys(_room()), keys.keys(_room())
    assert a == b
    ks = [k for k, _ in a]
    assert ks[:4] == ["rack:A01", "device:PP-A01", "device:A01:U20:front:server-2u",
                      "device:A01:U18:front:server-2u"]  # fmt: skip
    assert ks[4] == "rack:#2"
    assert "keepout:Column C1" in ks and "pathway:Ladder A:2" in ks
    assert len(set(ks)) == len(ks)


def test_facility_id_wins_over_the_name():
    lay = _room()
    p = lay.racks[0]
    assert rack_key(lay, p) == "rack:A01"
    lay.racks[0] = type(p)(p.rack, p.x_mm, p.y_mm, facility_id="1TR.AB02")
    assert rack_key(lay, lay.racks[0]) == "rack:1TR.AB02"
    assert device_key("rack:1TR.AB02", p.rack.devices[1]).startswith("device:1TR.AB02:U20")


def test_duplicate_names_are_reported_by_check():
    lay = _room()
    assert not duplicates(lay)
    lay.pathways.append(Pathway("Ladder A", ((500, 3500), (4000, 3500))))
    found = [p for p in lay.check() if p.kind == "key"]
    assert [p.message for p in found] == [
        "2 elements share the key “pathway:Ladder A”: name them apart.",
        "2 elements share the key “pathway:Ladder A:1”: name them apart.",
    ]


def test_world_and_plan_round_trip():
    fl = Floor("L3", rect(0, 0, 1, 1), elevation_mm=8200.0, level=3)
    r = random.Random(3)
    for _ in range(200):
        p = (r.uniform(-1e5, 1e5), r.uniform(-1e5, 1e5), r.uniform(-3e3, 5e3))
        back = plan(fl, *world(fl, *p))
        assert all(abs(u - v) < 1e-6 for u, v in zip(back, p, strict=True))
    assert world(fl, 0, 0) == (0.0, 0.0, 8200.0)
    assert heading("south") == 270.0
