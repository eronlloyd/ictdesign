"""spaces.rack_products: racks as products, their parts, checks and front elevation."""

import pytest

from ictdesign.data import rows
from ictdesign.draw import Rect, to_svg
from ictdesign.parts.assembly import AssemblyType, Composite, Occurrence, explode
from ictdesign.spaces.rack_products import (
    check,
    product_elevation,
    product_side,
    product_views,
    rack_frame,
    rack_frames,
    rack_parts,
    rack_product,
)
from ictdesign.spaces.racks import Device, Rack, RackError, device_type, rack_report, rack_type


def _kinds(problems):
    return [(p.kind, p.severity) for p in problems]


def test_rows_refer_to_each_other():
    frames = {r["slug"] for r in rows("assemblies_racks", "frame")}
    parts = {r["slug"]: r for r in rows("assemblies_racks", "part")}
    assert all(set(p["frames"]) <= frames for p in parts.values())
    assert all(p["frame"] in frames for p in rows("assemblies_racks", "pitch"))
    for ln in rows("assemblies_racks", "line"):
        assert ln["frame"] in parts[ln["part"]]["frames"]
    for f in frames:  # a kind names one part of a frame
        made_for = [p for p in parts.values() if f in p["frames"]]
        assert len(rack_parts(f)) == len(made_for)


@pytest.mark.parametrize("slug", list(rack_frames()))
def test_units_fit_inside_the_frame(slug):
    f = rack_frame(slug)
    assert f.pitches and f.lines
    for p in f.pitches:
        assert p.height_mm < f.outer_height_mm


def test_orv3_unit_one_is_at_the_same_height_in_ou_and_ru():
    # Figures 6.1.2.1 and 6.1.3 dimension the second boundary: 99.79 and 92.69 mm.
    ou, ru = rack_frame("orv3").pitches
    assert ou.above_base_mm + 2 * 48 == pytest.approx(99.79)
    assert ru.above_base_mm + 2 * 44.45 == pytest.approx(92.69)


def test_units_for_a_height():
    ou, ru = rack_frame("orv3").pitches
    assert [ou.units_for(h) for h in (1, 48, 48.1, 96)] == [1, 1, 2, 2]
    assert [ru.units_for(n * 44.45) for n in range(1, 48)] == list(range(1, 48))
    with pytest.raises(RackError, match="more than 0"):
        ou.units_for(0)
    with pytest.raises(RackError, match="use OU, RU"):
        rack_frame("orv3").pitch("HU")


def test_a_product_is_an_assembly():
    p = rack_product("two-post-45u", {"vertical-manager": 2, "anchor-kit": 1})
    assert isinstance(p, Composite)
    keys = [o.key for o in explode(Occurrence("rack:R1", p.assembly_type()))]
    assert "rack:R1/vertical-manager:2" in keys and "rack:R1/anchor-kit:1" in keys
    counts = {slug: q for q, _, slug, _, _ in p.bom(racks=4)}
    assert counts["generic:rack-upright-3in"] == 8
    assert counts["generic:rack-assembly-bolt"] == 48
    assert counts["generic:rack-vertical-manager"] == 8
    t = p.assembly_type()
    assert AssemblyType.from_dict(t.to_dict()) == t


def test_options_are_checked_and_order_does_not_matter():
    a = rack_product("orv3", {"busbar": 1, "side-panel": 2})
    b = rack_product("orv3", {"side-panel": 2, "busbar": 1})
    assert a.slug == b.slug
    with pytest.raises(RackError, match="takes no “vertical-manager”"):
        rack_product("orv3", {"vertical-manager": 1})
    with pytest.raises(RackError, match="whole number"):
        rack_product("orv3", {"busbar": 0})
    with pytest.raises(RackError, match="No rack frame “orv4”"):
        rack_product("orv4")


def test_a_product_is_a_rack_type_to_mount_devices_in():
    rt = rack_product("two-post-45u").rack_type()
    panel = device_type("patch-panel-24-1u")
    report = rack_report(Rack(rt, devices=[Device(panel, 45)]))
    assert not report.problems
    assert rack_product("orv3").rack_type() == rack_type("ocp-orv3-44ou")
    rails = {s: rack_product(s).rack_type().width for s in rack_frames()}
    assert rails == {"two-post-45u": 19, "cabinet-42u": 19, "cabinet-45u": 19, "orv3": 21,
                     "mgx": 19, "orw": 23}  # fmt: skip
    ru = rack_product("orv3").rack_type("RU")
    assert (ru.u_height, ru.unit_mm, ru.slug) == (47, 44.45, "orv3-ru")


@pytest.mark.parametrize("frame", [f for f in rack_frames().values() if f.catalog_type])
def test_a_frame_agrees_with_its_rack_type(frame):
    rt, pitch = rack_type(frame.catalog_type), frame.pitch()
    assert (rt.u_height, rt.unit_mm) == (pitch.count, pitch.unit_mm)
    assert (rt.outer_width_mm, rt.outer_height_mm, rt.outer_depth_mm) == (
        frame.outer_width_mm, frame.outer_height_mm, frame.outer_depth_mm)  # fmt: skip
    assert (rt.form_factor, rt.max_weight_kg) == (frame.form_factor, frame.load_kg)


def test_a_cabinet_has_its_managers_inside():
    d = product_elevation(rack_product("cabinet-45u", {"vertical-manager": 2}))
    at = [(i.x, i.x + i.w) for i in d.items if getattr(i, "title", "") == "vertical manager"]
    assert at == [(12.5, 162.5), (637.5, 787.5)]  # beside the 450 mm opening
    with pytest.raises(RackError, match="takes no “vertical-manager”"):
        rack_product("cabinet-42u", {"vertical-manager": 2})


def test_load_counts_accessories():
    p = rack_product("two-post-45u", {"vertical-manager": 2})
    assert check(p, gear_kg=433, weights_kg={"vertical-manager": 10}) == []
    assert _kinds(check(p, gear_kg=434, weights_kg={"vertical-manager": 10})) == [("load", "error")]
    assert _kinds(check(p)) == [("weight", "warning")]


def test_the_cross_brace():
    plain, braced = rack_product("orv3"), rack_product("orv3", {"cross-brace": 1})
    w = {"cross-brace": 5}
    assert check(plain, gear_kg=800) == []
    assert _kinds(check(plain, gear_kg=801)) == [("brace", "error")]
    assert check(braced, gear_kg=1395, weights_kg=w) == []
    assert _kinds(check(braced, gear_kg=1396, weights_kg=w)) == [("load", "error")]
    for ou, found in ((17, [("brace", "error")]), (18, []), (27, []), (28, [("brace", "error")])):
        assert _kinds(check(braced, weights_kg=w, brace_unit=ou)) == found


def test_units_left_in_either_pitch():
    braced = rack_product("orv3", {"cross-brace": 1})
    w = {"cross-brace": 5}
    assert check(rack_product("orv3"), units=44) == []
    assert check(rack_product("orv3"), units=47, unit="RU") == []
    assert check(braced, units=43, weights_kg=w) == []
    assert _kinds(check(braced, units=44, weights_kg=w)) == [("units", "error")]
    # 43 OU of 48 mm hold 46 RU of 44.45 mm.
    assert check(braced, units=46, unit="RU", weights_kg=w) == []
    assert _kinds(check(braced, units=47, unit="RU", weights_kg=w)) == [("units", "error")]


def test_brackets_and_the_rear_door():
    p = rack_product("orv3", {"it-bracket": 2, "rear-door": 1})
    w = {"it-bracket": 2, "rear-door": 150}
    assert check(p, bracket_loads_kg=(80, 80), weights_kg=w) == []
    found = check(p, bracket_loads_kg=(81, 40, 40), weights_kg={**w, "rear-door": 151})
    assert _kinds(found) == [("bracket", "error"), ("bracket", "error"), ("weight", "error")]
    with pytest.raises(RackError, match="which the product does not"):
        check(p, weights_kg={"busbar": 1})
    with pytest.raises(RackError, match="negative"):
        check(p, gear_kg=-1)


def test_elevation_draws_what_the_product_has():
    def titles(p, **kw):
        return [i.title for i in product_elevation(p, **kw).items if isinstance(i, Rect)]

    plain = titles(rack_product("orv3"))
    full = titles(rack_product("orv3", {"busbar": 1, "cross-brace": 1}))
    assert "busbar" not in plain and "cross brace" not in plain
    assert "busbar" in full and "cross brace" in full
    managers = titles(rack_product("two-post-45u", {"vertical-manager": 2}))
    assert managers.count("vertical manager") == 2
    svg = to_svg(product_elevation(rack_product("orv3"), unit="RU"))
    assert "47 RU × 44.45 = 2089.15" in svg


def test_side_view_shows_the_depth():
    for slug in rack_frames():
        p = rack_product(slug)
        parts = [i for i in product_side(p).items if isinstance(i, Rect)]
        assert [i.title for i in parts].count("upright") == 2
        assert max(i.x + i.w for i in parts) - min(i.x for i in parts) == p.frame.outer_depth_mm
        assert max(i.y + i.h for i in parts) == p.frame.outer_height_mm
        svg = to_svg(product_views(p))
        assert f">{p.frame.outer_depth_mm:g}<" in svg and ">Right side<" in svg
    # The side stands clear of the front and its managers.
    d = product_views(rack_product("two-post-45u", {"vertical-manager": 2}))
    manager = max(i.x + i.w for i in d.items if getattr(i, "title", "") == "vertical manager")
    foot = [i.x for i in d.items if getattr(i, "title", "") == "base angle"]
    assert min(foot) - manager > 300


def test_ocp_documents_link_to_ocp_once_each():
    docs = rows("ocp_documents", "document")
    urls = [d["url"] for d in docs]
    assert len(set(urls)) == len(urls)
    assert all(u.startswith("https://www.opencompute.org/") for u in urls)
    assert {d["topic"] for d in docs} == {"rack", "power", "cooling", "facility"}
    assert all(d["license"] for d in docs)
