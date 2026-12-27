"""Conduit runs as built: elbows by radius, their parts, and pull boxes (#519, phase 4)."""

import itertools
import math
from collections import Counter

import pytest

from ictdesign import data
from ictdesign.pathways.assemblies import bom, occurrences
from ictdesign.pathways.components import centerline, components, product, sweep_radius
from ictdesign.pathways.conduit import CONDUIT_TYPES
from ictdesign.pathways.conduit_parts import (
    box_length_mm,
    box_size_mm,
    elbow,
    elbows,
    least_radius_mm,
    part_lines,
)
from ictdesign.pathways.drops import PullBox, box_side_mm, check
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect

IN = 25.4
L_RUN = ((500, 500), (12500, 500), (12500, 8500))


def _layout(name="conduit:emt-53", points=L_RUN, **kw) -> Layout:
    lay = Layout(Floor("TR", rect(0, 0, 14000, 10000), ceiling_mm=3000))
    lay.pathways.append(Pathway("C-1", points, product=name, elevation_mm=2600, **kw))
    return lay


def _counts(lay) -> dict:
    return {slug: q for q, _, slug, _, _ in bom(lay)}


@pytest.mark.parametrize("kind", ["emt", "rmc", "pvc40", "pvc80"])
def test_every_size_turns_wide_enough_for_telecom(kind):
    for size in (s for s in CONDUIT_TYPES[kind].areas_mm2 if s <= 103):
        prod = product(f"conduit:{kind}-{size}")
        e = elbow(prod)
        assert e.radius_mm - prod.outer_mm / 2 >= least_radius_mm(prod) - 1e-6
        assert elbow(prod, "power") == elbows(kind, size)[0]


def test_a_4_in_elbow_by_hand():
    # 4 in EMT is 4.334 in inside: 10 times that, plus half of 4.5 in, is 45.6 in to the
    # centerline, so 48 in is the first listed radius that is wide enough
    e = elbow(product("conduit:emt-103"))
    assert e.kind == "large" and e.radius_mm / IN == pytest.approx(48)
    made = elbow(product("conduit:rmc-103"))  # 4.05 in inside, 42.8 in: made to order at 43
    assert made.kind == "made" and made.radius_mm / IN == pytest.approx(43)


def test_a_pathway_sets_its_own_radius_and_a_plain_conduit_has_none():
    w = Pathway("A", ((0, 0), (1000, 0)), product="conduit:emt-53", bend_radius_mm=900)
    assert sweep_radius(w) == (900, "the pathway A")
    assert sweep_radius(Pathway("B", ((0, 0), (1000, 0)), 53, carrier="conduit")) == (0.0, "")


def test_lengths_meet_the_elbow_where_it_ends():
    parts = components(_layout())
    bend = next(c for c in parts if c.kind == "bend")
    assert bend.radius_mm + bend.product.outer_mm / 2 == pytest.approx(15 * IN, abs=0.01)
    line = centerline(bend)
    segments = [c for c in parts if c.kind == "segment"]
    assert max(c.length_mm for c in segments) <= 3048.001
    ends = [p[:2] for c in segments for p in c.points]
    for mouth in (line[0], line[-1]):
        assert min(math.dist(mouth, p) for p in ends) < 0.01


@pytest.mark.parametrize(
    ("name", "couplings", "at_ends"),
    [
        ("emt-53", 7, {"box-connector": 2, "bushing": 2}),
        ("rmc-53", 1, {"locknut": 4, "bushing": 2}),
        ("pvc40-53", 1, {"terminal-adapter": 2, "locknut": 2, "bushing": 2}),
    ],
)
def test_joints_and_ends_by_type(name, couplings, at_ends):
    lay = _layout(f"conduit:{name}")
    got = _counts(lay)
    lengths = Counter(c.kind for c in components(lay))["segment"]
    assert got[f"conduit:{name}-straight"] == lengths == 7
    assert got[f"conduit:{name}-coupling"] == couplings  # EMT: 5 joints and 2 on the elbow
    for part, n in at_ends.items():
        assert got[f"conduit:{name}-{part}"] == n
    supports = sum(c.kind == "support" for c in components(lay))
    assert got[f"conduit:{name}-conduit-clamp"] == got["generic:beam-clamp-3-8"] / 2 == supports


def test_a_pull_box_adds_an_end_on_each_side():
    lay = _layout()
    before = _counts(lay)
    lay.pathway_items.append(PullBox("PB-1", 6000, 500, "C-1"))
    after = _counts(lay)
    assert after["generic:pull-box-16in"] == 1
    assert after["conduit:emt-53-bushing"] == before["conduit:emt-53-bushing"] + 2
    keys = [o.key for o in occurrences(lay)]
    assert keys[-3:] == ["conduit-end:C-1:start", "conduit-end:C-1:end", "pull-box:PB-1"]
    assert len(set(keys)) == len(keys)


def test_two_runs_in_line_have_no_ends_where_they_meet():
    lay = _layout(points=((500, 500), (5000, 500)))
    lay.pathways.append(Pathway("C-2", ((5000, 500), (9000, 500)), product="conduit:emt-53",
                                elevation_mm=2600))  # fmt: skip
    ends = [o.key for o in occurrences(lay) if o.key.startswith("conduit-end:")]
    assert ends == ["conduit-end:C-1:start", "conduit-end:C-2:end"]


def test_only_the_parts_asked_for_are_counted():
    lay = _layout()
    supports = [c for c in components(lay) if c.kind == "support"]
    assert len(occurrences(lay, supports)) == len(supports)


def test_a_conduit_with_no_product_takes_no_sized_parts():
    assert part_lines("end", product("generic:ladder-12x4")) == []
    lay = Layout(Floor("TR", rect(0, 0, 9000, 6000), ceiling_mm=3000))
    lay.pathways.append(Pathway("C", ((500, 500), (8500, 500)), 53, carrier="conduit"))
    assert not any(o.key.startswith("conduit-end") for o in occurrences(lay))


def test_pull_boxes_are_sized_from_the_conduit():
    assert box_length_mm(53) == pytest.approx(16 * IN)  # 8 x 2 in
    assert box_size_mm(63) == pytest.approx(24 * IN)  # 20 in long: 24 in is the next stock size
    assert box_size_mm(103, "campus-telecom") == pytest.approx(60 * IN)  # longer than any stock
    assert box_length_mm(16, "campus-telecom") == pytest.approx(12 * IN)
    with pytest.raises(data.DataError, match="not a pull box rule"):
        box_length_mm(53, "nope")
    lay = _layout()
    assert box_side_mm(lay, PullBox("PB", 0, 0, "C-1", 300)) == 300
    assert box_side_mm(lay, PullBox("PB", 0, 0, "elsewhere")) == 300


def test_small_boxes_and_boxes_on_a_corner_are_warned_about():
    lay = _layout()
    lay.pathway_items.append(PullBox("PB-1", 6000, 500, "C-1", 300))
    [p] = check(lay)
    assert p.kind == "pull-box" and p.warning and "at least 406 mm" in p.message
    lay.pathway_items[0] = PullBox("PB-1", 12500, 500, "C-1")
    [p] = check(lay)
    assert p.kind == "pull-box" and p.warning and "keep the elbow" in p.message
    lay.pathway_items[0] = PullBox("PB-1", 6000, 500, "C-1")
    assert check(lay) == []


def test_power_conduit_may_turn_360_degrees():
    zigzag = ((0, 0), (3000, 0), (3000, 3000), (6000, 3000), (6000, 6000))
    telecom, power = _layout(points=zigzag), _layout(points=zigzag, service="power")
    assert [p.kind for p in check(telecom)] == ["pull"]
    assert check(power) == []
    more = (*zigzag, (9000, 6000), (9000, 9000))
    assert ["450°" in p.message for p in check(_layout(points=more, service="power"))] == [True]


def test_the_ifc_elbow_is_a_closed_tube_that_meets_the_lengths():
    from ictdesign.ifc.model import _fitting_shape

    bend = next(c for c in components(_layout()) if c.kind == "bend")
    [g] = _fitting_shape(bend)
    edges = Counter()
    for outer, holes in g.faces:
        for ring in (outer, *holes):
            edges.update(zip(ring, (*ring[1:], ring[0]), strict=True))
    assert all(n == 1 and edges[b, a] == 1 for (a, b), n in edges.items())
    r = bend.product.outer_mm / 2
    assert max(p[0] for p in g.points) == pytest.approx(bend.reach_mm, abs=0.01)
    assert min(p[2] for p in g.points) == pytest.approx(0, abs=0.01)
    assert max(p[2] for p in g.points) == pytest.approx(2 * r, abs=0.01)
    # faces look outward: the signed volume is that of the metal, by Pappus
    volume = 0.0
    for outer, holes in g.faces:
        for ring in (outer, *holes):
            a = g.points[ring[0]]
            for i, j in itertools.pairwise(ring[1:]):
                b, c = g.points[i], g.points[j]
                volume += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0])
                           + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6  # fmt: skip
    bore = bend.product.width_mm / 2
    exact = math.pi * (r**2 - bore**2) * math.pi / 2 * (bend.radius_mm + r)
    assert volume == pytest.approx(exact, rel=0.05)
