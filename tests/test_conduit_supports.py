"""Conduit supports by load, more conduit types and sizes, expansion and conduit bodies (#1094)."""

import itertools
import math
from dataclasses import replace

import pytest

from ictdesign import data
from ictdesign.cabling.cables import CableLine
from ictdesign.pathways.assemblies import bom
from ictdesign.pathways.components import components, product
from ictdesign.pathways.conduit import CONDUIT_TYPES
from ictdesign.pathways.conduit_parts import elbow, empty_kg_per_m
from ictdesign.pathways.conduit_supports import (
    SupportError,
    check_conduits,
    check_expansion,
    check_support,
    expansion,
    support,
    supports_for,
)
from ictdesign.pathways.drops import DropError, PullBox, check, schedule
from ictdesign.pathways.trapezes import check_trapezes, tributaries_mm
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect

LB = 0.45359237
EVERY = [(k, s) for k, t in CONDUIT_TYPES.items() for s in t.areas_mm2]


def _layout(name="conduit:emt-53", points=((500, 500), (30500, 500)), **kw) -> Layout:
    lay = Layout(Floor("TR", rect(0, 0, 32000, 10000), ceiling_mm=3000))
    lay.pathways.append(Pathway("C-1", points, product=name, elevation_mm=2600, **kw))
    return lay


@pytest.mark.parametrize(("kind", "size"), EVERY)
def test_every_conduit_has_its_figures(kind, size):
    prod = product(f"conduit:{kind}-{size}")
    assert prod.outer_mm > prod.width_mm and prod.span_m > 0
    assert empty_kg_per_m(prod) > 0
    for service in ("telecom", "power"):
        assert elbow(prod, service).radius_mm > prod.outer_mm / 2


def test_weights_go_up_with_size():
    for r in data.rows("conduit_dimensions", "weight"):
        assert len(r["metric"]) == len(r["lb_per_100_ft"])
        assert sorted(r["lb_per_100_ft"]) == r["lb_per_100_ft"]


def test_pvc_weights_agree_with_the_volume_of_the_wall():
    # PVC at 1.42 to 1.6 g/cm3; the weight table's own title is ten times too high
    prod = product("conduit:pvc40-103")
    wall_mm2 = math.pi / 4 * (4.5**2 - 4.026**2) * 25.4**2
    assert empty_kg_per_m(prod) == pytest.approx(wall_mm2 * 1.5e-3, rel=0.1)


def test_a_support_row_gives_one_load_for_each_size():
    for r in data.rows("conduit_supports", "support"):
        assert ("load_lb" in r) != ("loads_lb" in r)
        assert ("od_max_in" in r) != ("metric" in r)
        if "loads_lb" in r:
            assert len(r["loads_lb"]) == len(r["metric"])


def test_a_support_by_hand():
    # 2 in rigid is 3.50 lb/ft; over 10 ft less a hair (3 m) that is 34.4 lb, past a 25 lb clip
    lb = 3.50 * 3 / 0.3048
    c = check_support("conduit:rmc-53", "pedestal-clip")
    assert c.load_kg == pytest.approx(lb * LB, abs=0.01)
    assert c.rated_kg == pytest.approx(25 * LB, abs=0.01)
    assert [p.kind for p in c.problems] == ["support-load"]
    assert not check_support("conduit:rmc-53", "pedestal-clip", spacing_m=2).problems


def test_sizes_read_by_type():
    # the same hanger is listed for 1-1/4 in EMT at 75 lb and 1-1/4 in rigid at 80 lb
    assert support("hanger", "conduit:emt-35").load_kg == pytest.approx(75 * LB, abs=0.01)
    assert support("hanger", "conduit:rmc-35").load_kg == pytest.approx(80 * LB, abs=0.01)


def test_warnings_and_spacing():
    kinds = [p.kind for p in check_support("conduit:emt-21", "push-clip", spacing_m=3.5).problems]
    assert kinds == ["support-span", "support-ultimate"]
    assert [p.kind for p in check_support("conduit:emt-21", "rod-clip").problems] == [
        "support-wire"
    ]


def test_a_cable_with_no_weight_is_said():
    line = CableLine.custom(10.0, 2)
    assert line.weight_kg_per_m is None
    assert [p.kind for p in check_support("conduit:emt-53", lines=[line]).problems] == [
        "cable-weight"
    ]


def test_what_is_not_on_file():
    assert supports_for("conduit:pvc40-129") == ()
    with pytest.raises(SupportError, match="No support for"):
        support("hanger", "conduit:rmc-129")
    with pytest.raises(SupportError, match="could hang from cushion-clamp"):
        support("strut-clamp", "conduit:fmc-53")
    with pytest.raises(SupportError, match="isn't a conduit"):
        supports_for("generic:ladder-12x4")


def test_every_conduit_of_a_layout():
    lay = _layout()
    cables = {"C-1": [CableLine.of("cat6a", 12)]}
    (c,) = check_conduits(lay, cables)
    assert c.name == "C-1" and not c.problems and 2.5 < c.spacing_m <= 3
    alone = check_support("conduit:emt-53", lines=cables["C-1"], spacing_m=c.spacing_m)
    # the conduit runs on over its supports, so one in the middle holds more than its halfway share
    assert alone.load_kg < c.load_kg < 1.25 * alone.load_kg
    cables["C-1"] = [CableLine.of("cat6a", 40)]
    (weak,) = check_conduits(lay, cables, support={"C-1": "pedestal-clip"})
    assert [p.kind for p in weak.problems] == ["support-load"]
    with pytest.raises(SupportError, match="C-9"):
        check_conduits(lay, {"C-9": []})


def test_a_trapeze_carries_the_conduit_itself():
    lay = _layout("conduit:rmc-103")
    empty = check_trapezes(lay)
    assert all("empty conduit" in p.message for _, r in empty for p in r.problems)
    given = check_trapezes(lay, kg_per_m={"C-1": 10.0})
    assert not any(p.kind == "load-unknown" for _, r in given for p in r.problems)
    # each support's rods carry the same length, 15.33 kg/m of conduit, then 25.33 kg/m
    carried = [sum(a.load_kg for a in got[2][1].anchors) for got in (empty, given)]
    m = 10.0 / (1030 / 100 / 0.3048 * LB)
    assert carried[1] - carried[0] == pytest.approx(m * _pipe_kg(lay), rel=0.01)


def _pipe_kg(lay) -> float:
    """The weight of conduit on the third support."""
    parts = components(lay)
    key = [c.key for c in parts if c.kind == "support"][2]
    return empty_kg_per_m(product("conduit:rmc-103")) * tributaries_mm(parts)[key] / 1000


def test_expansion_by_hand():
    # 100 ft over 100 F: 3.38e-5 x 1200 in x 100 = 4.06 in, one 6 in coupling
    e = expansion("conduit:pvc40-53", 30.48, low_c=0, high_c=100 / 1.8)
    assert e.change_mm == pytest.approx(4.056 * 25.4, abs=0.1) and e.fittings == 1
    assert e.opening_mm(0) == e.change_mm and e.opening_mm(100) == 0
    two = expansion("conduit:pvc40-53", 30.48, low_c=0, high_c=100 / 1.8, fitting="two-piece")
    assert two.fittings == 2  # 4 in each


def test_no_expansion_fitting_for_steel_or_a_short_run():
    assert expansion("conduit:emt-53", 100, low_c=-20, high_c=40).fittings == 0
    assert expansion("conduit:pvc40-53", 3, low_c=15, high_c=30).fittings == 0
    with pytest.raises(SupportError, match="No one-piece"):
        expansion("conduit:pvc40-155", 100, low_c=0, high_c=40)
    with pytest.raises(SupportError, match="colder"):
        expansion("conduit:pvc40-53", 100, low_c=10, high_c=0)


def test_expansion_in_a_layout_stops_at_a_pull_box():
    lay = _layout("conduit:pvc40-53")
    (p,) = check_expansion(lay, low_c=10, high_c=35)
    assert p.warning and "30 m of PVC" in p.message
    lay.pathway_items.append(PullBox("PB-1", 15500, 500, "C-1"))
    (p,) = check_expansion(lay, low_c=10, high_c=35)
    assert "15 m of PVC" in p.message
    assert not check_expansion(_layout(), low_c=-20, high_c=50)


TURN = ((500, 500), (6500, 500), (6500, 6500))


@pytest.mark.parametrize(("kind", "bend"), [("ent-27", "r10in"), ("fmc-53", "r14in")])
def test_flexible_conduit_bends_by_hand_and_comes_in_one_piece(kind, bend):
    lay = _layout(f"conduit:{kind}", TURN)
    slugs = {slug: q for q, _, slug, _, _ in bom(lay)}
    assert any(s.startswith(f"conduit:{kind}-bend-90-r") for s in slugs)
    assert slugs[f"conduit:{kind}-straight"] == 2
    assert slugs[f"conduit:{kind}-box-connector"] == 2
    assert not any("elbow" in s or s.endswith("-coupling") for s in slugs)


def test_flexible_metal_conduit_is_held_close_to_its_ends():
    at = [c.points[0][0] for c in components(_layout("conduit:fmc-27")) if c.kind == "support"]
    assert min(at) - 500 <= 12 * 25.4
    assert max(b - a for a, b in itertools.pairwise(at)) <= 4.5 * 304.8 + 0.1


def test_a_conduit_body_takes_the_place_of_the_elbow():
    lay = _layout("conduit:emt-53", TURN)
    lay.pathway_items.append(PullBox("LB-1", 6500, 500, "C-1", body="LB"))
    (p,) = check(lay)
    assert p.kind == "conduit-body" and p.warning
    slugs = [slug for _, _, slug, _, _ in bom(lay)]
    assert "conduit:emt-53-body-lb" in slugs and not any("elbow" in s for s in slugs)
    assert schedule(lay)[0][1] == "LB conduit body on C-1"
    lay.pathways[0] = replace(lay.pathways[0], service="power")
    assert not check(lay)
    with pytest.raises(DropError, match="isn't a conduit body"):
        PullBox("X", 0, 0, "C-1", body="Z")
