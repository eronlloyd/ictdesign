"""Makers' fiber raceway parts: sizes, adapters, mixed junctions, exits and orders (#1081)."""

import collections
import math
from itertools import pairwise

import pytest

from ictdesign.ifc import ifc_model
from ictdesign.pathways.assemblies import bom
from ictdesign.pathways.components import (
    check_fittings,
    check_supports,
    check_widths,
    components,
    fitting_outline,
    vertical_outline,
)
from ictdesign.pathways.raceway_parts import (
    RacewayPartError,
    adapter_length_mm,
    adapters,
    cut_in,
    fittings,
    junction,
    leg_mm,
    makers,
    order_list,
    part,
    parts,
    piece,
)
from ictdesign.pathways.raceways import check, exit_for, opening_mm, size_of, sizes, usual_exit
from ictdesign.spaces.floor import Floor, Layout, Pathway, PlacedRack, rect
from ictdesign.spaces.racks import Rack, rack_type

EAST, WEST, SOUTH, NORTH = (1.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (0.0, -1.0)


def hall(*ways, racks=()):
    layout = Layout(Floor("Hall", rect(0, 0, 12000, 8000), ceiling_mm=3500))
    for name, size, points, *rest in ways:
        z, fitted = (*rest, 2500, ())[:2] if len(rest) != 1 else (rest[0], ())
        layout.pathways.append(Pathway(name, points, product=f"generic:raceway-{size}",
                                       elevation_mm=z, fitted=fitted))  # fmt: skip
    for i, (x, y) in enumerate(racks, 1):
        rack = Rack(rack_type("generic-cabinet-42u-600x1070"), name=f"A{i}")
        layout.racks.append(PlacedRack(rack, x, y))
    return layout


def pieces(layout):
    return {c.key: c for c in components(layout) if c.kind not in ("segment", "support")}


def modeled(layout, start):
    """The one element of the model whose key starts so, without the parts it is made of."""
    found = [e for e in ifc_model(layout).elements if e.key.startswith(start) and "/" not in e.key]
    assert len(found) == 1
    return found[0]


def ends(layout, pathway):
    runs = [c for c in components(layout) if c.kind == "segment" and c.pathway == pathway]
    return runs[0].points[0], runs[-1].points[1]


def test_the_data_is_whole():
    slugs = {s.slug for s in sizes()}
    for p in parts():
        assert p.size in slugs or p.slug.startswith("tube-"), p.slug  # a tube fits them all
        assert p.piece and p.number
        assert "needs validation" in p.source
    keys = [(p.maker, p.slug) for p in parts()]
    assert len(set(keys)) == len(keys)
    assert {p.maker for p in parts()} == {m.slug for m in makers()}
    for s in sizes():
        assert part(f"{s.slug}-straight")
        assert part(f"{s.slug}-junction")
    with pytest.raises(RacewayPartError, match="fiberguide"):
        parts("acme")


def test_what_each_size_is_made_with():
    assert "bend-90" not in fittings("24x4")
    assert "tee-12x4" in fittings("24x4")
    assert "up-90" not in fittings("12x4")
    assert "up-90" in fittings("6x4")
    assert not fittings("6x2", "fiberrunner")
    assert size_of("generic:raceway-12x4").fittings == fittings("12x4")


def test_adapters_go_through_the_sizes_between():
    assert adapters("6x4", "6x4") == ("6x4",)
    assert adapters("12x4", "2x2") == ("12x4", "6x4", "4x4", "2x2")
    assert adapters("24x4", "6x2")[-2:] == ("6x4", "6x2")
    assert adapters("6x4", "6x2", "fiberrunner") is None
    assert adapter_length_mm("6x4", "12x4") == adapter_length_mm("12x4", "6x4") == 254
    assert adapter_length_mm("24x4", "12x4") == pytest.approx(609.6)  # none published


def test_a_tee_takes_the_smallest_branch_made_for_it():
    tee = junction("tee", (EAST, WEST, SOUTH), ("24x4", "24x4", "4x4"))
    assert tee.mouths == ("24x4", "24x4", "12x4")
    assert tee.chains[2] == ("12x4", "6x4", "4x4")
    # The run gets smaller past the tee: the fitting stays whole and an adapter follows it.
    tee = junction("tee", (EAST, WEST, SOUTH), ("6x4", "12x4", "12x4"))
    assert tee.mouths == ("12x4",) * 3
    assert tee.chains == (("12x4", "6x4"), (), ())
    cross = junction("cross", (EAST, WEST, SOUTH, NORTH), ("6x4", "6x4", "12x4", "12x4"))
    assert cross.mouths == ("6x4", "6x4", "12x4", "12x4")
    bend = junction("bend", (EAST, SOUTH), ("6x4", "4x4"))
    assert (bend.body, bend.chains) == ("4x4", (("4x4", "6x4"), ()))


def test_a_tee_is_as_long_as_the_makers():
    layout = hall(("M", "12x4", ((500, 2000), (9000, 2000))),
                  ("B", "6x4", ((4000, 2000), (4000, 6000))))  # fmt: skip
    [tee] = pieces(layout).values()
    assert piece(tee) == "tee-6x4"
    # 2 x (76.2 + 50.8 + 63.5) = 381 mm along the run, as CommScope gives it for its FGS-MHRT-F.
    assert tee.reach_along(EAST) + tee.reach_along(WEST) == pytest.approx(381)
    assert tee.reach_along(SOUTH) == pytest.approx(152.4 + 50.8 + 63.5)
    runs = [c for c in components(layout) if c.kind == "segment"]
    joints = [p[0] for c in runs for p in c.points if c.pathway == "M"]
    assert any(abs(x - (4000 - 190.5)) < 0.1 for x in joints)
    assert any(abs(x - (4000 + 190.5)) < 0.1 for x in joints)
    assert ends(layout, "B")[0][1] == pytest.approx(2000 + 266.7)


def test_an_elbow_goes_straight_past_its_curve():
    layout = hall(("M", "12x4", ((500, 2000), (6000, 2000), (6000, 7000))))
    [bend] = pieces(layout).values()
    # 440 mm from the outside of one arm, 347 mm wide, to the end of the other, as drawn.
    assert bend.reach_mm + 347 / 2 == pytest.approx(440, abs=0.5)
    outline, edges = fitting_outline(bend)
    outer = max(edges, key=lambda e: max(x - y for x, y in e))
    assert max(x for x, _ in outline) == pytest.approx(6152.4)
    assert min(y for _, y in outline) == pytest.approx(1847.6)
    assert outer[0] != outer[1]


def test_two_sizes_in_line_and_at_a_turn():
    layout = hall(("A", "24x4", ((500, 1000), (4000, 1000))),
                  ("B", "6x4", ((4000, 1000), (8000, 1000), (8000, 4000))),
                  ("C", "4x4", ((8000, 4000), (11000, 4000))))  # fmt: skip
    found = pieces(layout)
    assert [piece(c) for k, c in found.items() if "A:v1" in k] == ["reducer-12x4", "reducer-6x4"]
    total = 609.6 + 254
    assert ends(layout, "A")[1][0] == pytest.approx(4000 - total / 2)
    assert ends(layout, "B")[0][0] == pytest.approx(4000 + total / 2)
    turn = {k: c for k, c in found.items() if "C:v0" in k}
    assert [piece(c) for c in turn.values()] == ["bend-90", "reducer-4x4"]
    assert not check(layout)
    assert not check_widths(layout)
    assert not check_fittings(layout)
    assert not check_supports(layout)


def test_the_adapters_and_their_joints_are_counted():
    layout = hall(("A", "12x4", ((500, 1000), (2000, 1000))),
                  ("B", "4x4", ((2000, 1000), (3500, 1000))))  # fmt: skip
    got = {slug: n for n, _, slug, *_ in bom(layout)}
    assert got["generic:raceway-12x4-reducer-6x4"] == got["generic:raceway-6x4-reducer-4x4"] == 1
    assert got["generic:raceway-junction"] == 3  # raceway, adapter, adapter, raceway
    order = {x.slug: x for x in order_list(layout, "fiberguide")}
    assert [order[f"{s}-junction"].quantity for s in ("12x4", "6x4", "4x4")] == [1, 1, 1]
    assert order["12x4-reducer-6x4"].number == part("12x4-reducer-6x4", "fiberguide").number


@pytest.mark.parametrize(
    ("size", "kind", "angle", "drawn_mm"),
    [("4x4", "tee", None, 330), ("6x2", "tee", None, 343), ("2x2", "tee", None, 203),
     ("24x4", "tee", None, 838)])  # fmt: skip
def test_legs_give_the_lengths_the_maker_draws(size, kind, angle, drawn_mm):
    # Along the run: the branch, and its 2 in curve and leg on both sides.
    wide = int(size.partition("x")[0]) * 25.4
    assert wide + 2 * (50.8 + leg_mm(kind, size, angle)) == pytest.approx(drawn_mm, abs=1.5)


def test_an_elbow_up_and_one_down_take_what_the_maker_draws():
    # Over each other, 4 x 4 in: 218 mm up and 208 mm down, each less half the depth of 112 mm.
    layout = hall(("Low", "4x4", ((1000, 1000), (1000, 6000))),
                  ("High", "4x4", ((1000, 6000), (6000, 6000)), 3200))  # fmt: skip
    bends = [c for c in pieces(layout).values() if c.vertical]
    assert sum(c.reach_mm for c in bends) == pytest.approx(218 + 208 - 112, abs=1)
    for c in bends:
        ring = vertical_outline(c)[0]
        assert min(math.dist(p, (0, c.depth_mm / 2 + (c.reach_mm if c.vertical == "up" else
                                                     -c.reach_mm))) for p in ring) < 60  # fmt: skip
    with pytest.raises(RacewayPartError, match="7x7"):
        leg_mm("tee", "7x7")


def test_a_level_change_between_sizes_has_the_elbows_that_are_made():
    # 6 x 2 in has no 90 degree elbow up, so the riser is 4 x 4 in with the adapter at the top.
    layout = hall(("Low", "4x4", ((1000, 1000), (1000, 6000))),
                  ("High", "6x2", ((1000, 6000), (6000, 6000)), 3200))  # fmt: skip
    found = pieces(layout)
    assert {c.product.slug for c in found.values()} == {"raceway-4x4"}
    [adapter] = [c for c in found.values() if c.kind == "reducer"]
    assert adapter.key.endswith(":top:reducer")
    assert adapter.points[0][2] == 3200
    assert ends(layout, "High")[0][0] == pytest.approx(1000 + 101.6 + 55.5 + 221)
    assert not check(layout)
    # Between 12 x 4 and 6 x 4 in, it is the smaller.
    layout = hall(("Low", "12x4", ((1000, 1000), (1000, 6000))),
                  ("High", "6x4", ((1000, 6000), (6000, 6000)), 3200))  # fmt: skip
    assert not check(layout)
    assert {c.product.slug for c in pieces(layout).values() if c.vertical} == {"raceway-6x4"}


def test_custom_sizes_still_meet():
    layout = Layout(Floor("Hall", rect(0, 0, 9000, 6000), ceiling_mm=3500))
    layout.pathways += [
        Pathway("A", ((500, 1000), (4000, 1000)), 450, 2500, carrier="raceway"),
        Pathway("B", ((4000, 1000), (4000, 5000)), 200, 2500, carrier="raceway"),
    ]
    assert [c.kind for c in pieces(layout).values()] == ["bend", "reducer"]


def test_each_size_has_an_exit():
    for s in sizes():
        slug = usual_exit(s.width_mm, s.depth_mm)
        assert part(f"{s.slug}-{slug}"), s.slug
    assert usual_exit(50.8, 50.8) == "downspout"
    assert usual_exit(152.4, 50.8) == "side-exit-2-low"
    assert opening_mm("downspout", 304.8, 101.6) == pytest.approx((152.4, 101.6))
    from ictdesign.cabling.cables import CableLine

    cords = [CableLine.custom(2.0, 300, label="Cord")]
    assert exit_for(cords, product="generic:raceway-6x2") == ("side-exit-2-low", 1)


def test_a_downspout_is_a_section_with_an_opening_below():
    layout = hall(("S", "2x2", ((500, 1500), (6000, 1500))), racks=((1000, 1200),))
    spouts = [c for c in components(layout) if c.kind == "waterfall"]
    assert {(c.fitted, c.width_mm, c.points[0][1]) for c in spouts} == {
        (("downspout",), 50.8, 1500.0)
    }
    got = {slug: n for n, _, slug, *_ in bom(layout)}
    sections = sum(c.kind == "segment" for c in components(layout))
    assert got["generic:raceway-junction"] == sections - 1 + 2
    spout = modeled(layout, "waterfall:")
    assert max(p[2] for g in spout.geometry for p in g.points) == 0.0


@pytest.mark.parametrize("slug", ["side-exit-12", "side-downspout-12", "side-downspout-24"])
def test_the_wide_exits_are_as_long_as_their_opening(slug):
    layout = hall(("S", "24x4", ((500, 1500), (6000, 1500)), 2500, (slug,)), racks=((1000, 1200),))
    element = modeled(layout, "waterfall:")
    across = [p[1] for g in element.geometry for p in g.points]
    assert max(across) - min(across) == pytest.approx(int(slug[-2:]) * 25.4, abs=10)


def test_what_a_maker_does_not_make():
    layout = hall(("S", "6x4", ((500, 1500), (6000, 1500)), 2500, ("side-exit-12",)),
                  racks=((1000, 1200),))  # fmt: skip
    [said] = check(layout)
    assert "side exit, 12 in over A1, which is not made for generic:raceway-6x4" in said.message
    small = hall(("S", "6x2", ((500, 1500), (6000, 1500))))
    assert not check(small, maker="fiberguide")
    [said] = check(small, maker="fiberrunner")
    assert said.kind == "raceway-size"
    assert "not made by Panduit FiberRunner" in said.message
    order = order_list(small, "fiberrunner")
    assert {x.number for x in order} == {""}


def test_an_order_is_cut_at_the_makers_length():
    layout = hall(("S", "6x4", ((500, 1500), (6500, 1500)), 2500, ("cover",)))  # 6 m
    count = {m.slug: {x.slug: x.quantity for x in order_list(layout, m.slug)} for m in makers()}
    assert count["fiberguide"]["6x4-straight"] == 4  # 6 ft sections
    assert count["fiberrunner"]["6x4-straight"] == 2  # 10 ft
    assert count["fiberguide"]["6x4-cover-straight"] == 4
    layout.pathways[0] = Pathway("S", ((500, 1500), (6500, 1500)), elevation_mm=2500,
                                 product="generic:raceway-6x4", section_mm=3000)  # fmt: skip
    kept = {x.slug: x.quantity for x in order_list(layout, "fiberguide")}
    assert kept["6x4-straight"] == 2
    with pytest.raises(RacewayPartError):
        order_list(layout, "acme")


def test_adapters_in_the_model_are_closed_and_meet_their_raceways():
    layout = hall(("A", "4x4", ((500, 1000), (3000, 1000))),
                  ("B", "2x2", ((3000, 1000), (6000, 1000))))  # fmt: skip
    adapter = modeled(layout, "fitting:")
    walls = [g for g in adapter.geometry if g.kind == "mesh"]
    assert len(walls) == 2
    for g in walls:
        edges = collections.Counter()
        volume = 0.0
        for face, _ in g.faces:
            for i, j in zip(face, (*face[1:], face[0]), strict=True):
                edges[i, j] += 1
            a = g.points[face[0]]
            for i, j in pairwise(face[1:]):
                b, c = g.points[i], g.points[j]
                volume += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0])
                           + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6  # fmt: skip
        assert all(edges[j, i] == n for (i, j), n in edges.items())  # closed
        assert volume > 0  # faces out
    tall = {x: max(p[2] for g in walls for p in g.points if p[0] == x)
            for x in {p[0] for g in walls for p in g.points}}  # fmt: skip
    assert sorted(tall.values()) == [50.8, 101.6]


def test_a_flare_or_an_elbow_goes_on_an_open_end():
    layout = hall(("A", "12x4", ((500, 1000), (5000, 1000)), 2500, ("trumpet-flare",)),
                  ("B", "6x4", ((500, 3000), (5000, 3000)), 2500, ("end-elbow",)),
                  racks=((4700, 5000),))  # fmt: skip
    got = pieces(layout)
    assert [k for k in got if k.startswith("trumpet")] == ["trumpet-flare:A:start",
                                                           "trumpet-flare:A:end"]  # fmt: skip
    assert got["end-elbow:B:end"].arms == (EAST,)
    count = {p.removeprefix("generic:raceway-"): n for n, _, p, *_ in bom(layout)}
    assert count["12x4-trumpet-flare"] == 2
    assert count["6x4-trumpet-flare"] == count["6x4-vertical-outside-bend-90"] == 2
    assert not check(layout)
    flare = modeled(layout, "trumpet-flare:A:end")
    wide = [y for g in flare.geometry for _, y in g.outline]
    assert max(wide) - min(wide) == pytest.approx(304.8 + 2 * 54, abs=1)  # published: 414 mm
    elbow = modeled(layout, "end-elbow:B:end")
    low = min(p[2] for g in elbow.geometry for p in g.points)
    assert low == pytest.approx(-(50.8 + 55.5 + 51), abs=1)  # curve, leg, flare


def test_cords_leave_an_open_end_by_its_flare():
    layout = hall(
        ("A", "4x4", ((500, 1000), (5300, 1000)), 2500, ("end-elbow",)), racks=((5300, 700),)
    )
    layout.racks[0] = PlacedRack(layout.racks[0].rack, 5300, 700, "east")
    [drop] = [c for c in components(layout) if c.kind == "waterfall"]
    assert drop.fitted == ("end-elbow",)
    assert "end-elbow:A:end" not in pieces(layout)
    assert not check(layout)
    assert modeled(layout, "waterfall:")


def test_an_island_tee_is_a_section_with_its_exit():
    layout = hall(("A", "12x4", ((500, 1500), (6000, 1500)), 2500, ("island-tee",)),
                  racks=((1000, 1200),))  # fmt: skip
    assert not check(layout)
    order = {x.slug: x.number for x in order_list(layout, "fiberguide")}
    assert order["12x4-island-tee"] == "FGS-ISLAND-F"
    assert check(layout, maker="fiberrunner")


def test_a_cut_in_tee_leaves_the_run_through_it_whole():
    main = ("M", "12x4", ((500, 1000), (6500, 1000)))
    branch = ("B", "4x4", ((3000, 1000), (3000, 4000)), 2500, ("cut-in-tee",))
    layout = hall(main, branch)
    [tee] = [c for c in components(layout) if c.kind == "tee"]
    assert piece(tee) == "cut-in-tee-4x4"
    assert min(tee.arm_widths_mm) == pytest.approx(101.6)
    assert not [c for c in components(layout) if c.kind == "reducer"]  # the branch's own size
    order = {x.slug: x for x in order_list(layout, "fiberguide")}
    assert order["12x4-cut-in-tee-4x4"].number == "FGS-MHIS-A"
    plain = hall(main, branch[:3])
    kits = {x.slug: x.quantity for x in order_list(plain, "fiberguide")}
    assert order["12x4-junction"].quantity == kits["12x4-junction"] - 2
    assert not check(layout, maker="fiberguide")
    [said] = check(layout, maker="fiberrunner")
    assert "a cut-in tee with a 4 x 4 in branch" in said.message


def test_which_cut_in_tees_are_made():
    assert cut_in("6x4", "4x4").number == "FGS-MHIS-A"
    assert cut_in("4x4", "6x4") is None  # wider than the raceway it is cut into
    assert cut_in("24x4", "6x4").number == "FGS-MHIS-B/H"
    assert cut_in("24x4", "2x2") is None
    assert cut_in("12x4", "4x4", "fiberrunner") is None


def test_a_turn_or_an_end_does_not_take_a_cut_in_tee():
    layout = hall(("M", "6x4", ((500, 1000), (3000, 1000))),
                  ("N", "6x4", ((3000, 1000), (6000, 1000))),
                  ("B", "6x4", ((3000, 1000), (3000, 4000)), 2500, ("cut-in-tee",)))  # fmt: skip
    [tee] = [c for c in components(layout) if c.kind == "tee"]
    assert piece(tee) == "tee"


@pytest.mark.parametrize(("dy", "side"), [(76.2, "right"), (-76.2, "left")])
@pytest.mark.parametrize("flip", [False, True])
def test_an_adapter_keeps_one_side_in_line(dy, side, flip):
    points = ((3000, 1000 + dy), (6000, 1000 + dy))
    layout = hall(("A", "12x4", ((500, 1000), (3000, 1000))),
                  ("B", "6x4", points[::-1] if flip else points))  # fmt: skip
    [got] = pieces(layout).values()
    assert piece(got) == f"reducer-6x4-{side}"
    assert not check(layout) + check_supports(layout) + check_fittings(layout)
    run = [c for c in components(layout) if c.kind == "segment" and c.pathway == "B"]
    assert min(p[0] for c in run for p in c.points) == pytest.approx(3000 + got.reach_mm)
    outline = fitting_outline(got)[0]
    flush = 1000 + (152.4 if dy > 0 else -152.4)
    assert sum(abs(y - flush) < 0.1 for _, y in outline) == 2  # one side is straight
    order = {x.number for x in order_list(layout, "fiberrunner")}
    assert ("FRRF126RLYL" if side == "right" else "FRRF126LLYL") in order


def test_one_adapter_takes_two_raceways_side_by_side_and_cables_through_it():
    from ictdesign.routing.graph import build

    layout = hall(("A", "12x4", ((500, 1000), (3000, 1000))),
                  ("B", "6x4", ((3000, 865), (6000, 865))),
                  ("C", "6x4", ((3000, 1135), (6000, 1135))))  # fmt: skip
    [got] = pieces(layout).values()
    assert piece(got) == "reducer-6x4-dual"
    assert 2 * got.reach_mm == pytest.approx(279)  # as CommScope publishes it
    assert not check(layout)
    graph = build(layout)
    through = [e for e in graph.edges if e.kind == "fitting"]
    assert len(through) == 2  # from the wide one to each narrow one, and not between those
    runs = {n for e in graph.edges if e.kind == "run" for n in (e.a, e.b)}
    assert all({e.a, e.b} <= runs for e in through)
    order = {x.slug: x.quantity for x in order_list(layout, "fiberguide")}
    assert order["12x4-reducer-6x4-dual"] == 1
    assert [round(p[1]) for p in got.mouths()] == [865, 1135, 1000]
    ports = [p for e in ifc_model(layout).elements if e.key == got.key for p in e.ports]
    assert len(ports) == 3


def test_raceways_that_only_pass_near_each_other_are_not_joined():
    layout = hall(
        ("A", "12x4", ((500, 1000), (3000, 1000))),
        ("B", "6x4", ((3000, 1040), (6000, 1040))),  # off by neither side's width
        ("C", "4x4", ((3000, 1101.6), (6000, 1101.6))),
    )  # no such adapter is made
    assert not pieces(layout)


def test_an_expandable_section_closes_a_short_gap():
    layout = hall(("S", "6x4", ((500, 1500), (500 + 1828.8 * 2 + 450, 1500))))
    plain = {x.slug: x.quantity for x in order_list(layout, "fiberguide")}
    closed = {x.slug: x for x in order_list(layout, "fiberguide", expandable=True)}
    assert plain["6x4-straight"] == 3
    assert closed["6x4-straight"].quantity == 2
    assert (closed["6x4-expandable"].quantity, closed["6x4-expandable"].number) == (1, "FGS-MVAR-B")
    kept = {x.slug for x in order_list(layout, "fiberrunner", expandable=True)}
    assert "6x4-expandable" not in kept


def test_the_planner_leaves_room_for_a_raceways_tees():
    from ictdesign.planning.floor.pods import PodTrays

    lengths = {c: PodTrays((12, 4), (24, 4), (24, 4), c).fittings_mm((12, 4), (12, 4))
               for c in ("solid", "raceway")}  # fmt: skip
    tee = junction("tee", (EAST, WEST, SOUTH), ("24x4", "24x4", "24x4"))
    assert tee is not None
    assert lengths["raceway"] == pytest.approx(838.2 + 50)  # two halves of a 24 x 4 in tee


def test_a_raceway_route_is_reviewed():
    from ictdesign.pathways.review import RacewayRoute, route

    layout = hall(("A", "24x4", ((500, 1000), (4000, 1000), (4000, 5000))))
    way = route(layout, "A")
    assert isinstance(way, RacewayRoute)
    assert "raceway-fitting" in {i.problem.kind for i in way.review()}  # no 90 degree elbow
