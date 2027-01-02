"""Vertical cable managers as products (``spaces.cable_managers``)."""

import doctest
from dataclasses import replace

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.draw import to_svg
from ictdesign.errors import UnknownNameError
from ictdesign.pathways.rack_paths import Landing, rack_paths, vertical_managers
from ictdesign.pathways.routing import Cable, route_cables
from ictdesign.spaces import cable_managers
from ictdesign.spaces.cable_managers import fit_managers, manager_product, manager_products
from ictdesign.spaces.floor import Floor, Layout, Pathway, PlacedRack, rect
from ictdesign.spaces.rack_views import rack_face, rack_plan, rack_side, rack_views
from ictdesign.spaces.racks import Rack, RackError, RackType, VerticalManager, rack_type

TWO_POST = "generic-2-post-45u"  # drawn 520 x 380 mm


def drawn(drawing, style):
    return [x for x in drawing.items if getattr(x, "style", "") == style]


def test_doctests():
    assert doctest.testmod(cable_managers).failed == 0


def test_every_product_is_whole():
    for p in manager_products().values():
        assert p.sides in (1, 2) and p.source
        area = p.width_mm * p.channel_depth_mm
        assert p.usable_mm2 is None or p.usable_mm2 <= area


def test_a_double_sided_one_is_centered_with_a_channel_on_each_face():
    kind = fit_managers(rack_type(TWO_POST), "panduit-pr2vd10")
    front, rear = kind.managers[:2]
    assert (front.left_mm, rear.left_mm) == (-127, -127)
    assert (front.back_mm + rear.back_mm) / 2 == pytest.approx(380 / 2)
    assert rear.back_mm - front.back_mm == pytest.approx(526 / 2)
    placed = PlacedRack(Rack(kind), 0, 0)
    assert len(vertical_managers(placed, "front")) == len(vertical_managers(placed, "rear")) == 2


def test_a_single_sided_one_is_flush_with_the_front():
    kind = fit_managers(rack_type(TWO_POST), "panduit-pr2vfd06", sides=["right"])
    (m,) = kind.managers
    assert (m.name, m.left_mm, m.back_mm) == ("front right manager", 520 + 76, 152.5)


def test_what_it_refuses():
    kind = rack_type(TWO_POST)
    with pytest.raises(UnknownNameError, match="panduit-pr2vd06"):
        manager_product("nothing")
    with pytest.raises(RackError, match="sides are left and right"):
        fit_managers(kind, "panduit-pr2vd10", sides=["top"])
    tall = replace(kind, u_height=52)
    with pytest.raises(RackError, match="use a taller one"):
        fit_managers(tall, "panduit-pr2vd10")
    with pytest.raises(RackError, match="usable area"):
        VerticalManager("x", 0, 50, 100, 100, usable_mm2=10_001)


def test_the_type_survives_json():
    kind = fit_managers(rack_type(TWO_POST), "leviton-8980l-vfo")
    assert RackType.from_dict(kind.to_dict()) == kind


def test_the_plan_and_faces_draw_it_to_size():
    rack = Rack(fit_managers(rack_type(TWO_POST), "panduit-pr2vd10"), name="R1")
    plan = drawn(rack_plan(rack), "manager")
    assert {(r.w, r.h) for r in plan} == {(254, 263)} and len(plan) == 4
    for face in ("front", "rear"):
        found = drawn(rack_face(rack, face), "manager")
        assert sorted(r.x for r in found) == [-254, 520]
        assert len(drawn(rack_face(rack, face), "manager-finger")) == 2 * 2 * 46
    assert len(drawn(rack_side(rack), "manager-side")) == 2
    assert "1028" in to_svg(rack_views(rack))  # the width over both


def test_a_rear_face_is_seen_from_behind():
    kind = fit_managers(rack_type(TWO_POST), "panduit-pr2vd10", sides=["left"])
    rack = Rack(kind, name="R1")
    assert [r.x for r in drawn(rack_face(rack, "front"), "manager")] == [-254]
    assert [r.x for r in drawn(rack_face(rack, "rear"), "manager")] == [520]


def test_a_rack_without_managers_is_drawn_as_before():
    d = rack_views(Rack(rack_type(TWO_POST), name="R1"))
    assert "manager" not in to_svg(d)


def test_the_fill_counts_the_makers_usable_area():
    kind = fit_managers(rack_type(TWO_POST), "leviton-8980l-vfo")
    lay = Layout(Floor("Room", rect(0, 0, 9000, 4000), ceiling_mm=3600))
    for name, x in (("A1", 1000), ("A2", 5000)):
        lay.place(Rack(kind, name=name), x, 1000)
    lay.pathways.append(Pathway("Row", ((500, 1190), (7000, 1190)), 304.8, 2700))
    line = CableLine.of("cat6a", 24)
    plan = route_cables(lay, [Cable("C1", "A1", "A2", line)])
    inside = rack_paths(lay, plan, [Landing("C1", "a", 40)])
    (m,) = inside.managers
    assert m.inside_mm2 == 38710
    assert m.fill_pct == pytest.approx(100 * line.area_total_mm2 / 38710)
