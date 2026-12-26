"""OSP cable placement, slack, reels and closures (cabling.osp, #670 phase 3)."""

import pytest

from ictdesign.cabling.enclosures import enclosure_type
from ictdesign.cabling.osp import (
    SCHEDULE_HEADER,
    Closure,
    Mark,
    OspCableError,
    Placement,
    Slack,
    check,
    length_m,
    marks,
    reels,
    schedule,
    segments,
    splice_plan,
    splices,
)
from ictdesign.pathways.aerial import Span
from ictdesign.pathways.structures import Pole, Structure
from ictdesign.pathways.underground import DuctRoute
from ictdesign.spaces.site import Site

HH = "handhole-30x48x36-t22"


def _site(n=4, spacing_m=200.0, structure=HH) -> Site:
    """Hand holes HH-0 .. HH-n-1 in a line, joined by duct routes D-0 ..; then two poles."""
    xs = [i * spacing_m * 1000 for i in range(n)]
    site = Site("S", structures=[Structure(f"HH-{i}", x, 0, structure) for i, x in enumerate(xs)])
    site.pathways += [DuctRoute(f"D-{i}", ((xs[i], 0), (xs[i + 1], 0)), a=f"HH-{i}",
                                b=f"HH-{i + 1}", elevation_mm=-610)
                      for i in range(n - 1)]  # fmt: skip
    last = xs[-1]
    site.poles += [Pole("P-1", last + 5000, 0, length_m=12.2),
                   Pole("P-2", last + 50000, 0, length_m=12.2)]  # fmt: skip
    site.pathways += [DuctRoute("D-riser", ((last, 0), (last + 5000, 0)), a=f"HH-{n - 1}",
                                b="P-1", elevation_mm=-610),
                      Span("S-1", ((last + 5000, 0), (last + 50000, 0)), a="P-1",
                           b="P-2")]  # fmt: skip
    return site


DUCTS = ("D-0", "D-1", "D-2")


def test_segments_follow_the_path_either_way():
    site = _site()
    p = Placement("F", "loose-tube-144", (*DUCTS, "D-riser", "S-1"))
    segs = segments(site, p)
    assert (segs[0].start, segs[0].end) == ("HH-0", "HH-1")
    assert [s.placement for s in segs] == ["duct"] * 4 + ["lashed"]
    back = Placement("B", "loose-tube-144", ("S-1", "D-riser", "D-2"))
    assert [s.start for s in segments(site, back)] == ["P-2", "P-1", "HH-3"]
    assert segments(site, Placement("A", "micro-288", ("D-0",), a="HH-1"))[0].start == "HH-1"
    assert segments(site, Placement("M", "micro-288", ("D-0",)))[0].placement == "microduct"
    selfs = segments(site, Placement("S", "adss-144", ("S-1",)))[0]
    assert selfs.placement == "self-support"


def test_path_problems():
    site = _site()
    with pytest.raises(OspCableError, match="not a pathway"):
        segments(site, Placement("F", "loose-tube-144", ("D-9",)))
    with pytest.raises(OspCableError, match="not from"):
        segments(site, Placement("F", "loose-tube-144", ("D-0", "D-2")))
    site.cables.append(Placement("F", "loose-tube-144", ("D-0", "D-2")))
    assert [p.kind for p in check(site)] == ["path"]
    with pytest.raises(OspCableError, match="at least one"):
        Placement("F", "loose-tube-144", ())
    with pytest.raises(OspCableError, match="Unknown OSP cable"):
        Placement("F", "nope", ("D-0",))


def test_marks_and_length_count_the_slack():
    site = _site()
    p = Placement("F", "loose-tube-144", DUCTS, start_m=1000,
                  slack=(Slack("HH-1", 15), Slack("HH-1", 5, "closure")))  # fmt: skip
    ms = marks(site, p)
    assert [(m.at, m.arrive_m, m.leave_m) for m in ms] == [
        ("HH-0", 1000, 1000), ("HH-1", 1200, 1220), ("HH-2", 1420, 1420),
        ("HH-3", 1620, 1620)]  # fmt: skip
    assert length_m(site, p) == 620


def test_placement_and_span_checks():
    site = _site()
    site.cables += [Placement("R", "ribbon-864", ("D-riser", "S-1")),
                    Placement("A", "adss-144", ("S-1",)),
                    Placement("D", "drop-flat-12", ("S-1",))]  # fmt: skip
    kinds = [(p.kind, p.refs[0]) for p in check(site)]
    assert ("placement", "R") in kinds  # rollable ribbon may not be lashed
    assert ("placement", "A") not in kinds  # 45 m is within ADSS's span
    assert ("placement", "D") not in kinds


def test_slack_checks():
    site = _site(structure="handhole-13x24x18-t8")
    p = Placement("F", "loose-tube-144", DUCTS, slack=(
        Slack("HH-9", 10), Slack("HH-1", 10, "snowshoe"), Slack("HH-2", 10, coil_diameter_mm=200),
        Slack("HH-3", 10, coil_diameter_mm=400)))  # fmt: skip
    site.cables.append(p)
    msgs = [p.message for p in check(site) if p.kind == "slack"]
    assert any("not on its way" in m for m in msgs)
    assert any("snowshoe" in m for m in msgs)
    assert any("needs at least 270 mm" in m for m in msgs)
    assert any("does not fit in HH-3" in m for m in msgs)
    with pytest.raises(OspCableError, match="Slack kind"):
        Slack("HH-1", 5, "figure-8")
    with pytest.raises(OspCableError, match="longer than 0"):
        Slack("HH-1", 0)


def test_reels_break_at_closures():
    site = _site(n=6)
    p = Placement("F", "loose-tube-144", tuple(f"D-{i}" for i in range(5)), reel_m=450)
    site.cables.append(p)
    # no closure: one long reel, and a problem
    assert [r.length_m for r in reels(site, p)] == [1000]
    assert [x.kind for x in check(site)] == ["reel"]
    site.closures += [Closure("SC-1", "HH-2"), Closure("SC-2", "HH-4")]
    rs = reels(site, p)
    assert [(r.a, r.b, r.length_m) for r in rs] == [("HH-0", "HH-2", 400), ("HH-2", "HH-4", 400),
                                                    ("HH-4", "HH-5", 200)]  # fmt: skip
    assert check(site) == []
    assert splices(site, site.closures[0]) == 144
    one = Placement("G", "loose-tube-72", ("D-0",))
    assert reels(site, one)[0].length_m == 200


def test_closure_checks():
    site = _site(n=6)
    site.structures[2] = Structure("HH-2", 400000, 0, "pull-box-12x12x12-t8")
    site.cables += [Placement(f"F-{i}", "loose-tube-144", tuple(f"D-{k}" for k in range(5)),
                              reel_m=450) for i in range(3)]  # fmt: skip
    site.closures += [
        Closure("SC-1", "HH-2", "dome-closure-144", splices=10),
        Closure("SC-2", "HH-4", "inline-closure-96"),
        Closure("SC-3", "MH-9"),
    ]
    kinds = [(p.kind, p.refs[0]) for p in check(site)]
    assert ("closure", "SC-3") in kinds
    assert ("closure-fit", "SC-1") in kinds  # 560 mm dome in a 12 x 12 in pull box
    assert ("splices", "SC-2") in kinds  # 3 x 144 splices in 96
    with pytest.raises(OspCableError, match="not a splice closure"):
        Closure("X", "HH-1", "te-wall-6u")
    assert enclosure_type("dome-closure-144").length_mm == 560
    assert enclosure_type("te-wall-6u").length_mm == 0


def test_schedule_and_site():
    site = _site(n=6)
    site.cables.append(Placement("F-101", "loose-tube-144", tuple(f"D-{i}" for i in range(5)),
                                 slack=(Slack("HH-2", 10),), reel_m=450))  # fmt: skip
    site.cables.append(Placement("C-1", "filled-copper-25-24awg", ("D-0",)))
    site.closures.append(Closure("SC-1", "HH-2"))
    rows = schedule(site)
    assert all(len(r) == len(SCHEDULE_HEADER) for r in rows)
    assert rows[0][2] == "144F" and rows[0][8] == "410 + 600" and rows[1][2] == "25 pr"
    assert ("cable", "F-101") in site.named() and ("closure", "SC-1") in site.named()
    assert [p.kind for p in site.check()] == ["reel"]


def test_splice_plan_joins_reels_through_and_lists_cables_starting_at_the_closure():
    site = _site(n=3)  # HH-0 to HH-2, 200 m apart
    site.cables += [
        Placement("F", "loose-tube-72", ("D-0", "D-1"), reel_m=250),
        Placement("B", "drop-flat-12", ("D-1",), a="HH-1"),
        Placement("E", "loose-tube-72", ("D-0",), a="HH-1"),  # starts there, toward HH-0
        Placement("X", "loose-tube-72", ("D-0", "D-1")),  # one reel: expressed, left out
    ]
    site.closures.append(Closure("SC", "HH-1", "inline-closure-96"))
    plan = splice_plan(site, site.closures[0])
    assert [c.name for c in plan.a] == ["F reel 1"]
    assert [c.name for c in plan.b] == ["F reel 2", "B", "E"]
    assert plan.name == "SC at HH-1" and plan.tray_capacity == 24
    assert len(plan.splices) == 72 == splices(site, site.closures[0])
    assert {(s.a_fiber, s.b_fiber) for s in plan.splices} == {(k, k) for k in range(1, 73)}
    assert plan.splices[-1].tray == 3


def test_splice_plan_puts_a_cable_ending_at_the_closure_on_the_a_side():
    site = _site(n=2)
    site.cables.append(Placement("E", "loose-tube-72", ("D-0",)))
    site.closures.append(Closure("SC", "HH-1"))
    plan = splice_plan(site, site.closures[0])
    assert [c.name for c in plan.a] == ["E"] and plan.b == [] and plan.splices == []


def _measured() -> Placement:
    """F measured at its sheath marks, as an inventory records it: 15 m coiled at HH-2."""
    return Placement("F", "loose-tube-144", (), reel_m=450, stations=(
        Mark("HH-0", 3000, 3000), Mark("HH-1", 3204, 3204), Mark("HH-2", 3410, 3425),
        Mark("HH-3", 3630, 3630), Mark("P-2", 3700, 3700)))  # fmt: skip


def test_stations_stand_in_for_the_path():
    site = _site()
    p = _measured()
    site.cables.append(p)
    assert marks(site, p) == list(p.stations)
    assert segments(site, p) == []
    assert length_m(site, p) == 700
    assert [(r.a, r.b, r.length_m) for r in reels(site, p)] == [("HH-0", "P-2", 700)]
    assert [x.kind for x in check(site)] == ["reel"]
    site.closures.append(Closure("SC-1", "HH-2"))
    assert [(r.a, r.b, r.length_m) for r in reels(site, p)] == [("HH-0", "HH-2", 425),
                                                                ("HH-2", "P-2", 275)]  # fmt: skip
    assert check(site) == []
    assert splices(site, site.closures[0]) == 144
    row = schedule(site)[0]
    assert row[5] == "measured: HH-0 – HH-1 – HH-2 – HH-3 – P-2"
    assert row[6:] == ("700.0", "15.0", "425 + 275", "3000 to 3700")


def test_stations_from_one_length_and_off_the_site():
    site = _site()
    p = Placement.from_length("F", "loose-tube-72", "HH-0", "HH-9", 120.5, start_m=40)
    assert p.stations == (Mark("HH-0", 40, 40), Mark("HH-9", 160.5, 160.5))
    site.cables.append(p)
    assert length_m(site, p) == 120.5
    assert [(x.kind, x.refs) for x in check(site)] == [("path", ("F", "HH-9"))]


@pytest.mark.parametrize(("stations", "words"), [
    ((Mark("HH-0", 0, 0),), "at least two"),
    ((Mark("HH-0", 0, 0), Mark("HH-1", 0, 0), Mark("HH-1", 5, 5)), "twice in a row"),
    ((Mark("HH-0", 100, 100), Mark("HH-1", 40, 40)), "count up"),
    ((Mark("HH-0", 0, 0), Mark("HH-1", 50, 45)), "count up"),
])  # fmt: skip
def test_stations_must_make_sense(stations, words):
    with pytest.raises(OspCableError, match=words):
        Placement("F", "loose-tube-72", (), stations=stations)


def test_stations_take_no_path_or_slack():
    ends = (Mark("HH-0", 0, 0), Mark("HH-1", 50, 50))
    with pytest.raises(OspCableError, match="no path"):
        Placement("F", "loose-tube-72", ("D-0",), stations=ends)
    with pytest.raises(OspCableError, match="no path"):
        Placement("F", "loose-tube-72", (), slack=(Slack("HH-0", 5),), stations=ends)
    with pytest.raises(OspCableError, match="or gives its stations"):
        Placement("F", "loose-tube-72", ())
    with pytest.raises(OspCableError, match="longer than 0"):
        Placement.from_length("F", "loose-tube-72", "HH-0", "HH-1", 0)
