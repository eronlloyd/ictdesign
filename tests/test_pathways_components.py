"""Pathway components: segments, fittings, supports, J-hooks and waterfalls from centerlines."""

import doctest
import math
from itertools import pairwise

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.pathways import components as comp
from ictdesign.pathways.components import ComponentError, carrier_of, components, fill, product
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.spaces.rackbuild import parse


def _room() -> Layout:
    lay = Layout(Floor("TR", rect(0, 0, 8000, 6000), ceiling_mm=3200, code="1TR"))
    racks = [parse(f"rack A0{i}, generic-cabinet-42u-600x1070") for i in (1, 2, 3)]
    lay.row(racks, (2000, 2000), facing="south")
    lay.pathways += [
        Pathway("Runway A", ((1000, 2535), (7000, 2535)), product="generic:runway-12",
                elevation_mm=2400),
        Pathway("Runway B", ((4000, 2535), (4000, 5500)), product="generic:runway-12",
                elevation_mm=2400),
        Pathway("Runway C", ((1500, 1000), (1500, 5000)), product="generic:runway-12",
                elevation_mm=2400),
        Pathway("Hooks", ((7000, 2535), (7000, 5500), (7900, 5500)), product="generic:jhook-2",
                elevation_mm=2700),
        Pathway("Feed", ((100, 100), (100, 5900)), product="conduit:emt-27", elevation_mm=2900,
                service="power"),
    ]  # fmt: skip
    return lay


def test_doctests():
    assert doctest.testmod(comp).failed == 0


def test_the_same_layout_gives_the_same_components():
    assert components(_room()) == components(_room())


def test_fittings_where_runs_meet():
    fits = {c.key: c for c in components(_room()) if c.kind in ("bend", "tee", "cross")}
    assert fits["fitting:Runway A:r1+Runway B:v0"].kind == "tee"
    assert fits["fitting:Runway A:r1+Runway C:r1"].kind == "cross"
    assert len(fits) == 2  # the J-hooks and the power conduit join nothing


def test_segments_stop_short_of_fittings_and_add_up():
    parts = components(_room())
    a = [c for c in parts if c.kind == "segment" and c.pathway == "Runway A"]
    assert [c.key for c in a] == ["pathway:Runway A:1:1", "pathway:Runway A:1:2",
                                  "pathway:Runway A:1:3"]  # fmt: skip
    w = product("generic:runway-12").width_mm
    assert sum(c.length_mm for c in a) == pytest.approx(6000 - 2 * w)


def test_supports_are_at_most_one_span_apart():
    parts = components(_room())
    for seg in (c for c in parts if c.kind == "segment"):
        held = [c for c in parts if c.kind == "support" and c.key.startswith(seg.key + ":")]
        assert held
        assert seg.length_mm / len(held) <= seg.product.span_m * 1000 + 1e-6
        for s in held:
            (_, _, top), (_, _, bottom) = s.points
            assert (top, bottom) == (3200.0, seg.points[0][2])


def test_jhooks_at_their_spacing_and_at_turns():
    hooks = [c for c in components(_room()) if c.kind == "jhook"]
    pts = [c.points[0][:2] for c in hooks]
    assert (7000.0, 5500.0) in pts and pts[0] == (7000.0, 2535.0) and pts[-1] == (7900.0, 5500.0)
    spacing = product("generic:jhook-2").spacing_m * 1000
    assert all(math.dist(p, q) <= spacing + 1e-6 for p, q in pairwise(pts))
    assert len({c.key for c in hooks}) == len(hooks)


def test_waterfalls_over_each_rack_on_the_front_side():
    falls = [c for c in components(_room()) if c.kind == "waterfall"]
    assert [c.key for c in falls] == ["waterfall:A01:Runway A", "waterfall:A02:Runway A",
                                      "waterfall:A03:Runway A"]  # fmt: skip
    assert all(c.points[0][1] > 2535 for c in falls)  # the racks face south


def test_conduit_products_come_from_nec_table_4():
    p = product("conduit:emt-27")
    assert p.carrier == "conduit" and p.size == 27 and p.span_m == 3.0
    assert p.width_mm == pytest.approx(math.sqrt(4 * 0.864 * 645.16 / math.pi), abs=0.05)
    with pytest.raises(ComponentError):
        product("conduit:emt-30")
    with pytest.raises(ComponentError, match="not a pathway product"):
        product("generic:ladder-99x9")


def test_a_pathway_without_a_product_takes_its_own_size():
    carrier, p = carrier_of(Pathway("T", ((0, 0), (1, 0)), 450, depth_mm=150, carrier="basket"))
    assert (carrier, p.width_mm, p.depth_mm) == ("basket", 450, 150)
    assert carrier_of(Pathway("T", ((0, 0), (1, 0))))[0] == "ladder"
    with pytest.raises(ComponentError):
        carrier_of(Pathway("T", ((0, 0), (1, 0)), carrier="gutter"))


def test_every_catalog_row_has_a_source():
    found = comp.products()
    assert "generic:ladder-12x4" in found and all(p.source.strip() for p in found.values())
    assert {p.carrier for p in found.values()} >= {"ladder", "basket", "runway", "jhook"}


def test_fill_of_a_segment():
    seg = next(c for c in components(_room()) if c.kind == "segment")
    result = fill(seg, [CableLine.of("cat6a", 24)])
    assert result.total_count == 24 and 0 < result.fill_pct < result.limit_pct
    conduit = next(c for c in components(_room()) if c.carrier == "conduit")
    assert fill(conduit, [CableLine.of("cat6a", 2)]).passes
    assert fill(seg, []) is None
