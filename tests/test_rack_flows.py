"""Tests for ictdesign.spaces.rack_flows, and for a two-post rack's base."""

from dataclasses import replace

import pytest

from ictdesign.draw import Polygon, to_svg
from ictdesign.ifc.racks import rack_model
from ictdesign.spaces.fitted_racks import FittedRack, Placed, fitted_rack, fitted_views
from ictdesign.spaces.rack_cabling import cabling_elevation
from ictdesign.spaces.rack_equipment import equipment
from ictdesign.spaces.rack_flows import cable_flows, rack_blocks, rack_flows
from ictdesign.spaces.rack_products import product_side, rack_frame, rack_product
from ictdesign.spaces.racks import RackError


@pytest.fixture(scope="module")
def cabled():
    return fitted_rack("mgx-1.2-cabled")


def test_every_cable_is_in_one_flow(cabled):
    flows = rack_flows(cabled)
    assert sum(f.count for f in flows) == len(cabled.links) == 131
    assert sum(f.count for f in flows if f.leaves) == 74
    assert sum(f.count for f in flows if f.to == "leaf switches") == 72


def test_pieces_that_touch_are_one_block(cabled):
    blocks = rack_blocks(cabled)
    assert [(b.count, b.low, b.high) for b in blocks] == [
        (2, 45, 46), (6, 38, 43), (10, 27, 36), (9, 18, 26), (8, 10, 17), (6, 3, 8)]  # fmt: skip


def test_a_band_is_as_wide_as_its_count(cabled):
    d = cable_flows(cabled)
    bands = [i for i in d.items if isinstance(i, Polygon) and i.style.startswith("flow-")]
    each = {round((b.points[-1][1] - b.points[0][1]) / int(b.title.split(" ")[0]), 6)
            for b in bands}  # fmt: skip
    assert len(bands) == len(rack_flows(cabled)) and len(each) == 1


def test_a_rack_with_no_cables_and_a_cable_to_nowhere(cabled):
    assert "0 cables" in to_svg(cable_flows(fitted_rack("mgx-1.2-example")))
    with pytest.raises(RackError, match="nothing at one"):
        rack_flows(replace(cabled, links=(replace(cabled.links[0], b="48/1"),)))


def test_the_cabling_elevation_keeps_the_busbar_s_color(cabled):
    styles = cabling_elevation(cabled).styles
    assert styles["copper"].fill and styles["cable-copper"].fill is None


def test_a_two_post_base_is_two_flat_angles():
    """By hand: 6 in + 3 in + 6 in = 15 in (381 mm), with 3/8 in on the floor."""
    f = rack_frame("two-post-45u")
    boxes = f.two_post_boxes()
    legs = [(at[1], size[1], size[2]) for name, at, size in boxes
            if name == "base angle" and size[1] > 100]  # fmt: skip
    assert legs == [(381 - 152.4, 152.4, 9.525), (0, 152.4, 9.525)]
    ups = [size[1] for name, _, size in boxes if name == "upright"]
    assert ups == pytest.approx([76.2, 76.2])
    assert f.first_unit_mm == 88.9 and f.first_unit_mm + 45 * 44.45 < f.outer_height_mm
    assert not rack_frame("orv3").two_post_boxes()
    assert "Base angles as typical" in to_svg(product_side(rack_product("two-post-45u")))


def test_equipment_hangs_from_a_two_post_channel():
    switch = Placed(40, equipment("management-switch-1ru"))
    rack = FittedRack(rack_product("two-post-45u"), (switch,))
    assert rack.at_mm(switch)[1] == 152.4
    assert "depth" not in {p.kind for p in rack.check()}  # it is open at the rear
    svg = to_svg(fitted_views(rack))
    assert "base angle" in svg and "top angle" in svg
    assert (
        sum(len(e.geometry) for e in rack_model(rack).elements if e.ifc_class == "IfcMember") == 8
    )
