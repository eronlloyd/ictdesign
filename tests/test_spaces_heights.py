"""Rack and space heights (#224): one helper for each, used by the views, the checks, Topologic
cells and the IFC export, with a warning where a 3D export would use a derived height."""

import doctest

import pytest

from ictdesign.spaces import racks
from ictdesign.spaces.floor import Floor, Layout, Space, rect
from ictdesign.spaces.hall import check_heights, top_mm
from ictdesign.spaces.rack_views import frame
from ictdesign.spaces.racks import FRAME_ALLOWANCE_MM, Rack, rack_height, rack_type, rack_types


def test_doctests():
    assert doctest.testmod(racks).failed == 0


def test_every_rack_type_has_a_height_published_or_derived():
    for slug, rt in rack_types().items():
        h = rack_height(rt)
        assert h.mm > rt.u_height * racks.RACK_UNIT_MM, slug
        assert h.source, slug
        if h.basis == "derived":  # only the generic open frames, on purpose (racks.toml)
            assert rt.form_factor.endswith("frame"), slug
            assert h.mm == pytest.approx(rt.u_height * 44.45 + FRAME_ALLOWANCE_MM)
        else:
            assert h.mm == rt.outer_height_mm
        assert frame(rt).height_mm == h.mm  # the views take it from the helper


def _layout(slug: str, ceiling=None) -> tuple[Layout, Space]:
    lay = Layout(Floor("TR", rect(0, 0, 6000, 4000), ceiling_mm=3000))
    sp = Space("telecommunications-room", "TR-1", rect(0, 0, 6000, 4000), ceiling_mm=ceiling)
    lay.spaces.append(sp)
    lay.row([Rack(rack_type(slug), name=f"R{i}") for i in range(3)], (1000, 1000), space=sp)
    return lay, sp


def test_check_warns_once_per_rack_type_with_a_derived_height():
    lay, _ = _layout("generic-2-post-45u")
    (p,) = [p for p in lay.check() if p.kind == "derived-height"]
    assert p.warning and p.refs == (0, 1, 2)
    assert p.message.startswith("3 racks (generic-2-post-45u): height 2100.25 mm is derived")
    lay, _ = _layout("generic-cabinet-42u-600x1070")
    assert not [p for p in lay.check() if p.kind == "derived-height"]


def test_a_space_with_no_ceiling_takes_the_floor_s():
    lay, sp = _layout("generic-cabinet-42u-600x1070")
    assert lay.ceiling(sp) == lay.ceiling() == 3000
    low, low_sp = _layout("generic-cabinet-42u-600x1070", ceiling=1900)
    assert low.ceiling(low_sp) == 1900
    assert top_mm(low.racks[0]) == 2000
    msgs = [p.message for p in check_heights(low) if p.kind == "height"]
    assert "R0 is 2000 mm tall, over the 1900 mm clear height." in msgs  # the space's ceiling


def test_ifc_spaces_take_the_helper_s_ceiling():
    from ictdesign.ifc.model import ifc_model

    low, _ = _layout("generic-cabinet-42u-600x1070", ceiling=2600)
    (space,) = ifc_model(low).spaces
    qto = {name: (kind, v) for name, kind, v in dict(space.quantities)["Qto_SpaceBaseQuantities"]}
    assert qto["Height"] == ("IfcQuantityLength", 2600.0)
