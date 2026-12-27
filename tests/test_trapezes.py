"""Trapezes as strut frames: what shares one, where its rods are, and the load on it."""

import doctest
import math
from dataclasses import replace

import pytest

from ictdesign.parts.assembly import Placement
from ictdesign.pathways import trapezes as module
from ictdesign.pathways.assemblies import bom, occurrences
from ictdesign.pathways.components import ComponentError, check_supports, components, rods
from ictdesign.pathways.trapezes import (
    TrapezeParts,
    check_trapezes,
    rated_kg_per_m,
    trapezes,
    tributaries_mm,
)
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.supports.checks import anchor_schedule

LADDER = "generic:ladder-12x4"


def hall(*ways, turn=False):
    """Pathways of (name, offset across, height, product), 8 m long, east or, turned, south."""
    lay = Layout(Floor("Hall", rect(0, 0, 10000, 10000), ceiling_mm=4000))
    for name, side, z, prod in ways:
        pts = ((500, side), (8500, side))
        if turn:
            pts = tuple((y, x) for x, y in pts)
        lay.pathways.append(Pathway(name, pts, product=prod, elevation_mm=z))
    return lay


def test_the_example_runs():
    r = doctest.testmod(module)
    assert r.attempted and not r.failed


@pytest.mark.parametrize("turn", [False, True])
def test_a_trapeze_of_its_own_has_its_rods_where_the_plan_draws_them(turn):
    lay = hall(("A", 2000, 3000, LADDER), turn=turn)
    parts = components(lay)
    supports = [c for c in parts if c.kind == "support"]
    found = trapezes(lay, parts)
    assert len(found) == len(supports)
    for t, c in zip(found, supports, strict=True):
        for p, q in zip(sorted(t.rods), sorted(rods(c)), strict=True):
            assert p == pytest.approx(q, abs=0.1)


@pytest.mark.parametrize("turn", [False, True])
def test_stacked_and_side_by_side_trays_share(turn):
    lay = hall(("Top", 2000, 3400, LADDER), ("Side", 2500, 3400, LADDER),
               ("Low", 2000, 3000, LADDER), ("Far", 5000, 3400, LADDER), turn=turn)  # fmt: skip
    parts = components(lay)
    found = trapezes(lay, parts, share=True)
    supports = [c for c in parts if c.kind == "support"]
    assert sorted(h.key for t in found for h in t.holds) == sorted(c.key for c in supports)
    assert {tuple(h.pathway for h in t.holds) for t in found} == {("Top", "Side", "Low"), ("Far",)}
    t = found[0]
    assert [m.z_mm for m in t.frame.members] == [3400, 3000]
    assert t.frame.members[0].length_mm == pytest.approx(500 + 304.8 + 254)
    # Each tray sits on the strut where it is in plan.
    for h in t.holds:
        c = next(c for c in supports if c.key == h.key)
        half = t.frame.members[0].length_mm / 2
        assert t.at.point((h.start_mm + h.end_mm) / 2 - half, 0) == pytest.approx(
            c.points[0][:2], abs=0.1)  # fmt: skip


def test_runs_that_cross_or_do_not_line_up_do_not_share():
    lay = hall(("A", 2000, 3400, LADDER))
    lay.pathways.append(Pathway("Cross", ((2000, 500), (2000, 8500)), product=LADDER,
                                elevation_mm=3000))  # fmt: skip
    lay.pathways.append(Pathway("Late", ((900, 2000), (8900, 2000)), product=LADDER,
                                elevation_mm=2600))  # fmt: skip
    assert all(len(t.holds) == 1 for t in trapezes(lay, share=True))


def test_sharing_clears_the_rods_that_ran_through_the_tray_above():
    # The top tray is wider, so the rods of the one under it run through it.
    lay = hall(("Top", 2000, 3400, "generic:ladder-24x4"), ("Low", 2000, 3000, LADDER))
    lay.pathways[0] = replace(lay.pathways[0], width_mm=609.6)
    assert "support-clash" in {p.kind for p in check_supports(lay)}
    assert "support-clash" not in {p.kind for p in check_supports(lay, share=True)}


def test_every_support_carries_its_share_of_the_run():
    lay = hall(("A", 2000, 3000, LADDER))
    parts = components(lay)
    assert sum(tributaries_mm(parts).values()) == pytest.approx(8000, abs=1)
    lay.pathways[0] = Pathway("A", ((500, 2000), (8500, 2000), (8500, 8000)), product=LADDER,
                              elevation_mm=3000)  # fmt: skip
    # Round a bend, both runs carry on to the corner.
    assert sum(tributaries_mm(components(lay)).values()) == pytest.approx(14000, abs=1)


def test_the_load_is_the_trays_full_rating_and_reaches_the_anchors():
    lay = hall(("A", 2000, 3400, LADDER), ("B", 2000, 3000, LADDER))
    parts = components(lay)
    seg = next(c for c in parts if c.kind == "segment")
    found = check_trapezes(lay, parts, share=True)
    total = sum(a.load_kg for _, r in found for a in r.anchors)
    steel = sum(
        m.length_mm / 1000 * m.section.weight_kg_per_m for t, _ in found for m in t.frame.members
    )
    steel += sum(h.length_mm / 1000 * 0.432 for t, _ in found for h in t.frame.hangers)
    assert total == pytest.approx(rated_kg_per_m(seg) * 16 + steel, rel=0.002)
    assert any(p.kind == "anchor-load" for _, r in found for p in r.problems)
    # Bigger rods in cast-in channel inserts hold it.
    strong = check_trapezes(lay, parts, share=True,
                            made_of=TrapezeParts(size="1/2", anchor="channel-insert"))  # fmt: skip
    assert not [p for _, r in strong for p in r.problems]


def test_a_conduits_weight_has_to_be_given():
    lay = hall(("C", 2000, 3000, "conduit:emt-53"))
    assert {p.kind for _, r in check_trapezes(lay) for p in r.problems} == {"load-unknown"}
    found = check_trapezes(lay, kg_per_m={"C": 5})
    assert not [p for _, r in found for p in r.problems]
    assert sum(a.load_kg for _, r in found for a in r.anchors) > 40
    with pytest.raises(ComponentError, match="No pathway named D"):
        check_trapezes(lay, kg_per_m={"D": 5})


def test_a_shared_trapeze_saves_rods_and_counts_every_clip():
    lay = hall(("Top", 2000, 3400, LADDER), ("Low", 2000, 3000, LADDER))
    alone = {slug: q for q, _, slug, _, _ in bom(lay)}
    shared = {slug: q for q, _, slug, _, _ in bom(lay, share=True)}
    assert shared["generic:beam-clamp-3-8"] * 2 == alone["generic:beam-clamp-3-8"]
    assert shared["generic:rod-3-8"] < alone["generic:rod-3-8"]
    for same in ("generic:hold-down-clip", "generic:hex-nut-3-8", "generic:ladder-12x4-straight"):
        assert shared[same] == alone[same]
    keys = [o.key for o in occurrences(lay, share=True)]
    assert len(keys) == len(set(keys))


def test_the_schedule_puts_anchors_over_the_rods():
    lay = hall(("A", 2000, 3000, LADDER), turn=True)
    found = check_trapezes(lay)
    rows = anchor_schedule((r, t.at) for t, r in found)
    assert len(rows) == 2 * len(found) and all(row[5] == 4000 for row in rows)
    t = found[0][0]
    assert isinstance(t.at, Placement)
    assert math.dist(rows[0][3:5], t.rods[0]) < 1


def test_floor_stands_are_not_trapezes():
    lay = Layout(Floor("TR", rect(0, 0, 8000, 6000), ceiling_mm=3000))
    lay.pathways.append(Pathway("U", ((500, 500), (7500, 500)), product=LADDER, kind="underfloor",
                                elevation_mm=300))  # fmt: skip
    assert trapezes(lay) == []
