"""Trapezes as strut frames: what shares one, where its rods are, and the load on it."""

import doctest
import math
from collections import Counter
from dataclasses import replace
from itertools import pairwise

import pytest

from ictdesign.parts.assembly import Placement
from ictdesign.pathways import trapezes as module
from ictdesign.pathways.assemblies import bom, bom_table, occurrences
from ictdesign.pathways.components import (
    ComponentError,
    check_supports,
    components,
    product,
    rods,
)
from ictdesign.pathways.trapezes import (
    TrapezeParts,
    carried_mm,
    check_trapezes,
    fit_trapezes,
    is_over,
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


def busway(name, side, z=3300, start=300, wide=100):
    """A busway along x whose supports don't line up with those of ``hall``."""
    return Pathway(name, ((start, side), (8500, side)), wide, z, service="power", depth_mm=230)


def turned(way):
    return replace(way, points=tuple((y, x) for x, y in way.points))


def of_tray(lay, **kw):
    """The shared trapezes that hold the tray alone, and their checks."""
    return [(t, r) for t, r in check_trapezes(lay, share=True, **kw)
            if {h.pathway for h in t.holds} == {"A"}]  # fmt: skip


@pytest.mark.parametrize("turn", [False, True])
@pytest.mark.parametrize("sides", [(2250,), (1750,), (1750, 2250), (2250, 2380), (2200, 2350)])
def test_a_rod_passes_outside_a_busway_over_its_tray(sides, turn):
    lay = hall(("A", 2000, 3000, LADDER), turn=turn)
    bars = [busway(f"B{i}", s) for i, s in enumerate(sides)]
    lay.pathways += [turned(b) for b in bars] if turn else bars
    assert "support-clash" in {p.kind for p in check_supports(lay)}
    assert "support-clash" not in {p.kind for p in check_supports(lay, share=True)}
    found = of_tray(lay)
    assert found
    strut = 304.8 + 2 * 127
    for t, r in found:
        across = [p[0] if turn else p[1] for p in t.rods]
        for s in sides:  # room for the rod and its nuts beside each
            assert all(abs(q - s) >= 50 + module.ROD_GAP_MM / 2 for q in across)
        # Only the side with a busway goes out, and the tray stays where it is in plan.
        assert (min(across) == pytest.approx(1750.6)) == (min(sides) > 2000)
        assert (max(across) == pytest.approx(2249.4)) == (max(sides) < 2000)
        [bar], [h] = t.frame.members, t.holds
        assert bar.length_mm > strut
        x, y = t.at.point((h.start_mm + h.end_mm - bar.length_mm) / 2, 0)
        assert (x if turn else y) == pytest.approx(2000, abs=0.01)
        assert not [c for c in r.checks if c.value > c.limit]


@pytest.mark.parametrize("other", [
    busway("Clear", 2000),  # over the middle of the tray, between its rods
    busway("Under", 2250, z=2500),  # below the ends of the rods
    Pathway("Under floor", ((300, 2250), (8500, 2250)), 100, 0, kind="underfloor"),
    Pathway("Across", ((4000, 300), (4000, 8500)), 100, 3300),
], ids=lambda w: w.name)  # fmt: skip
def test_a_trapeze_is_no_wider_than_it_has_to_be(other):
    lay = hall(("A", 2000, 3000, LADDER))
    lay.pathways.append(other)
    found = of_tray(lay)
    assert found
    assert all(t.frame.members[0].length_mm == pytest.approx(558.8) for t, _ in found)


def test_only_the_trapezes_a_busway_passes_are_wider():
    lay = hall(("A", 2000, 3000, LADDER))
    lay.pathways.append(busway("Late", 2250, start=5100))
    wide = {t.at.x_mm: t.frame.members[0].length_mm > 559 for t, _ in of_tray(lay)}
    assert set(wide.values()) == {False, True}
    assert all(w == (x > 5000) for x, w in wide.items())


def test_a_rod_between_trays_stays_out_of_a_busway_over_the_gap():
    lay = hall(("A", 2000, 3000, LADDER), ("B", 2400, 3000, LADDER))
    parts = TrapezeParts(gap_rods=True)
    assert {len(t.rods) for t in trapezes(lay, share=True, made_of=parts)} == {3}
    lay.pathways.append(busway("Over the gap", 2200))
    assert {len(t.rods) for t in trapezes(lay, share=True, made_of=parts)
            if {h.pathway for h in t.holds} == {"A", "B"}} == {2}  # fmt: skip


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
    # Each tray weighs 25 kg/m2 by itself, and the supports hold a little more than its 8 m.
    meter = rated_kg_per_m(seg) + 25 * seg.width_mm / 1000
    long = sum(carried_mm(parts).values()) / 1000
    assert 16 < long < 19
    assert total == pytest.approx(meter * long + steel, rel=0.002)
    assert any(p.kind == "anchor-load" for _, r in found for p in r.problems)
    # Bigger rods in cast-in channel inserts hold it.
    strong = check_trapezes(lay, parts, share=True,
                            made_of=TrapezeParts(size="1/2", anchor="channel-insert"))  # fmt: skip
    assert not [p for _, r in strong for p in r.problems]


@pytest.mark.parametrize(("long_mm", "each_kg"), [(3700, 168.7), (4500, 214)])
def test_what_an_anchor_passed_without_the_trays_weight(long_mm, each_kg):
    """Two 24 in ladder trays on shared trapezes passed at 141 and 148 kg an anchor (#1266): with
    the trays' own weight, and the middle support's share, every clamp there is over its 149.7."""
    lay = Layout(Floor("R", rect(0, 0, 8000, 5000), ceiling_mm=4000))
    for name, z in (("A", 3400), ("B", 3000)):
        lay.pathways.append(Pathway(name, ((500, 2000), (500 + long_mm, 2000)),
                                    product="generic:ladder-24x4", elevation_mm=z))  # fmt: skip
    found = check_trapezes(lay, share=True)
    worst = max(a.load_kg for _, r in found for a in r.anchors)
    assert worst == pytest.approx(each_kg, rel=0.03)
    assert any(p.kind == "anchor-load" for _, r in found for p in r.problems)
    assert not any(is_over(r) for _, r in fit_trapezes(lay, share=True))


def test_the_result_says_which_rating_it_took():
    lay = hall(("A", 2000, 3000, LADDER))
    typical = check_trapezes(lay)
    [r] = typical[0][1].ratings
    assert (r.pathway, r.kg_per_m, r.given, r.own_kg_per_m) == ("A", 74.4, False, 7.6)
    strong = check_trapezes(lay, rated_kg_per_m={"A": 148.8})
    [r] = strong[0][1].ratings
    assert (r.kg_per_m, r.given) == (148.8, True)
    assert strong[0][1].anchors[0].load_kg > 1.8 * typical[0][1].anchors[0].load_kg
    with pytest.raises(ComponentError):
        check_trapezes(lay, rated_kg_per_m={"Z": 100})


def test_what_a_run_puts_on_its_supports_adds_up():
    parts = components(hall(("A", 2000, 3000, LADDER)))
    halves, most = tributaries_mm(parts), carried_mm(parts)
    assert sum(halves.values()) == pytest.approx(8000, abs=1)
    assert all(most[k] >= halves[k] for k in halves) and sum(most.values()) < 1.2 * 8000


def test_a_busway_knows_its_own_weight():
    track = product("busway:track-1000a")
    assert track.kg_per_m == pytest.approx(18.62 * 0.45359237 / 0.3048, abs=0.01)
    lay = hall(("B", 2000, 3000, track.name))
    lay.pathways[0] = replace(lay.pathways[0], service="power")
    parts = components(lay)
    found = check_trapezes(lay, parts)
    assert not [p for _, r in found for p in r.problems]
    long = sum(carried_mm(parts).values()) / 1000
    assert 8 < long < 9
    # The busway, the struts and the rods, by hand.
    steel = sum(m.length_mm / 1000 * m.section.weight_kg_per_m for t, _ in found
                for m in t.frame.members)  # fmt: skip
    steel += sum(h.length_mm / 1000 * 0.432 for t, _ in found for h in t.frame.hangers)
    total = sum(a.load_kg for _, r in found for a in r.anchors)
    assert total == pytest.approx(long * track.kg_per_m + steel, rel=0.002)
    # Tap boxes can be put on it, over the same length.
    more = check_trapezes(lay, parts, kg_per_m={"B": 5})
    assert sum(a.load_kg for _, r in more for a in r.anchors) == pytest.approx(
        total + 5 * long, abs=1.5
    )
    at = sorted(c.points[0][0] for c in parts if c.kind == "support")
    assert max(b - a for a, b in pairwise(at)) <= 1524
    with pytest.raises(ComponentError, match="track-250a"):
        product("busway:track-9a")


def test_each_trapeze_gets_the_lightest_parts_that_hold_it():
    lay = hall(("A", 2000, 3400, LADDER), ("B", 2000, 3000, LADDER), ("C", 5000, 3000, LADDER))
    lay.pathways[2] = replace(lay.pathways[2], product="", carrier="basket", width_mm=100)
    before = check_trapezes(lay, share=True)
    after = fit_trapezes(lay, share=True)
    assert [t.at for t, _ in before] == [t.at for t, _ in after]
    assert any(is_over(r) for _, r in before)
    assert not any(is_over(r) for _, r in after)
    for (_, r), (t, _) in zip(before, after, strict=True):
        assert (t.frame.hangers[0].size != "3/8") == is_over(r)


def test_what_nothing_holds_keeps_its_problems():
    lay = hall(("A", 2000, 3400, LADDER))
    [*found] = fit_trapezes(lay, kg_per_m={"A": 5000})
    assert all(is_over(r) for _, r in found)
    assert {(t.frame.hangers[0].size, t.frame.members[0].profile) for t, _ in found} == {
        ("3/4", "41x41-12ga-double")
    }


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


def test_the_parts_list_counts_the_trapezes_it_is_given():
    lay = hall(("Top", 2000, 3400, LADDER), ("Low", 2000, 3000, LADDER))
    held = [t for t, _ in fit_trapezes(lay, share=True)]
    rods = Counter(h.size for t in held for h in t.frame.hangers)
    assert len(rods) > 1
    parts = {slug: q for q, _, slug, _, _ in bom(lay, hung=held)}
    for size, n in rods.items():
        assert parts[f"generic:beam-clamp-{size.replace('/', '-')}"] == n
    usual = {slug: q for q, _, slug, _, _ in bom(lay, share=True)}
    assert parts["generic:hold-down-clip"] == usual["generic:hold-down-clip"]
    listed = bom_table(lay, hung=held).csv()
    assert all(f"generic:rod-{size.replace('/', '-')}" in listed for size in rods)


def test_trapezes_that_hold_other_supports_are_refused():
    lay = hall(("Top", 2000, 3400, LADDER), ("Low", 2000, 3000, LADDER))
    held = trapezes(lay, share=True)
    assert bom(lay, hung=held) == bom(lay, share=True)
    assert sorted(bom(lay, hung=trapezes(lay))) == sorted(bom(lay))
    with pytest.raises(ComponentError, match="leave out 2, such as pathway:Top"):
        bom(lay, hung=held[1:])
    with pytest.raises(ComponentError, match=r"hold pathway:\S+ twice"):
        bom(lay, hung=[*held, held[0]])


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


def over(lay, above):
    lay.floor.structure = replace(lay.floor.structure, above=above)
    return lay


@pytest.mark.parametrize(("above", "slug"), [
    ("steel", "beam-clamp"), ("concrete", "spot-insert"), ("deck", "deck-insert")])  # fmt: skip
def test_the_anchors_suit_what_is_overhead(above, slug):
    lay = over(hall(("A", 2000, 3000, LADDER)), above)
    found = check_trapezes(lay)
    assert {a.anchor for _, r in found for a in r.anchors} == {slug}
    assert not [p for _, r in found for p in r.problems if p.kind == "anchor-structure"]
    for more in ({}, {"share": True}, {"hung": [t for t, _ in fit_trapezes(lay)]}):
        counted = [s for _, _, s, *_ in bom(lay, **more) if "insert" in s or "clamp" in s]
        assert counted and all(s.startswith(f"generic:{slug}-") for s in counted)


def test_a_clamp_under_concrete_is_an_error_that_no_larger_rod_puts_right():
    lay = over(hall(("A", 2000, 3000, LADDER)), "concrete")
    clamps = TrapezeParts(anchor="beam-clamp")
    for _, r in check_trapezes(lay, made_of=clamps):
        assert "anchor-structure" in {p.kind for p in r.problems} and not is_over(r)
    assert {t.frame.hangers[0].size for t, _ in fit_trapezes(lay, made_of=clamps)} == {"3/8"}


def test_steel_nobody_confirmed_is_said():
    lay = hall(("A", 2000, 3000, LADDER))
    assert any("steel overhead" in s for s in check_trapezes(lay)[0][1].unchecked)
    over(lay, "steel")
    assert not any("steel overhead" in s for s in check_trapezes(lay)[0][1].unchecked)
