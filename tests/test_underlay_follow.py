"""Duct banks laid out along a civil line: ``underlay.follow``."""

import math

import pytest

pytest.importorskip("pypdf")
pytest.importorskip("pypdfium2")
pytest.importorskip("reportlab")

import itertools

from ictdesign.audit import checklist
from ictdesign.geometry.plan import line_length
from ictdesign.pathways import underground
from ictdesign.precision import COINCIDENT_MM
from ictdesign.underlay import calibrate, linework, synth
from ictdesign.underlay.ductbank import read_ductbank
from ictdesign.underlay.features import read_civil
from ictdesign.underlay.follow import FollowError, _chains, _turns, follow, inside_row
from ictdesign.underlay.overlay import overlay_pdf
from ictdesign.underlay.review import review
from ictdesign.underlay.synth import MAIN_S, OAK_W, RETURN_MM

START, END = (20_000.0, 106_000.0), (194_000.0, 160_000.0)  # south curb of Main, round to Oak


@pytest.fixture(scope="module")
def civil():
    s = synth(5)
    cal = calibrate.from_scale(calibrate.read_scale(linework.read_words(s.pdf)),
                               s.to_page((0, 0)), (0, 0))  # fmt: skip
    return s, cal, read_civil(s.pdf, cal)


def test_the_route_keeps_behind_the_curb_at_the_offset(civil):
    _, _, c = civil
    f = follow(c, START, END, offset_mm=1500)
    assert f.side == "right"  # south of an eastbound curb: away from the road
    assert f.path[0] == pytest.approx((20_000, MAIN_S + 1500))
    assert f.path[-1] == pytest.approx((OAK_W - 1500, 160_000))
    # By hand: 174 m along Main less the return, the return's quarter circle at 9 - 1.5 m
    # radius, then 54 m down Oak less the return.
    r = RETURN_MM - 1500
    by_hand = (OAK_W - RETURN_MM - 20_000) + math.pi * r / 2 + (160_000 - MAIN_S - RETURN_MM)
    assert line_length(f.path) == pytest.approx(by_hand, rel=2e-3)


def test_a_structure_stands_at_each_turn_and_end_and_spacing_is_kept(civil):
    _, _, c = civil
    f = follow(c, START, END, spacing_m=60)
    assert len(f.turns) == 1 and f.turns[0][1] == pytest.approx(90, abs=0.5)
    assert all(r.length_m <= 60 + COINCIDENT_MM for r in f.site.pathways)
    corner = next(s for s in f.site.structures if s.tag == "MH-" + str(len(f.structures) - 1))
    assert corner.x_mm > OAK_W - RETURN_MM and corner.y_mm > MAIN_S  # in the curb return
    ends = [(r.a, r.b) for r in f.site.pathways]
    assert all(x[1] == y[0] for x, y in itertools.pairwise(ends))  # one chain


def test_the_layout_passes_the_owner_and_underground_checks(civil):
    _, _, c = civil
    f = follow(c, START, END)
    assert not [p for p in underground.check(f.site) if p.is_error]
    rv = review(f.site, checklist("osp-ductbank"), civil=c)
    assert not [x for x in rv.findings if x.outcome == "missed"]


def test_a_crossing_at_an_assumed_depth_is_a_warning(civil):
    _, _, c = civil
    f = follow(c, START, END)
    assert [(p.kind, p.severity) for p in f.problems] == [("separation", "warning")]
    assert "pothole" in f.problems[0].message


def test_a_utility_alongside_is_an_error():
    s = synth(5)  # gas planted along the north strip
    cal = calibrate.from_scale(calibrate.read_scale(linework.read_words(s.pdf)),
                               s.to_page((0, 0)), (0, 0))  # fmt: skip
    f = follow(read_civil(s.pdf, cal), (20_000, 94_000), (150_000, 94_000))
    assert any(p.kind == "separation" and p.is_error for p in f.problems)


def test_too_far_behind_the_curb_leaves_the_right_of_way(civil):
    _, _, c = civil
    f = follow(c, START, END, offset_mm=8000)  # the right-of-way is 6 m behind the curb
    assert {p.kind for p in f.problems} >= {"right-of-way"}
    assert inside_row(c, (50_000, MAIN_S + 3000)) is True
    assert inside_row(c, (50_000, MAIN_S + 8000)) is False


def test_the_wrong_side_is_in_the_roadway(civil):
    _, _, c = civil
    f = follow(c, START, END, side="left")
    assert "roadway" in {p.kind for p in f.problems}


def test_ends_can_meet_what_is_there_and_numbers_carry_on(civil):
    _, _, c = civil
    site = read_ductbank(c).site
    f = follow(c, START, END, a="MH-1", site=site)
    assert f.site is site
    assert f.structures[0] == "MH-5" and f.runs[0] == "D-6"
    assert site.pathways[-len(f.runs)].a == "MH-1"


def test_bad_requests_are_refused(civil):
    _, _, c = civil
    with pytest.raises(FollowError, match="no hedge"):
        follow(c, START, END, kind="hedge")
    with pytest.raises(FollowError, match="within"):
        follow(c, START, (230_000, 20_000))  # on another corner's curb
    with pytest.raises(FollowError, match="side"):
        follow(c, START, END, side="up")
    with pytest.raises(FollowError, match="trade size"):
        follow(c, START, END, size_in=7)


def test_pieces_join_end_to_end_and_arcs_make_one_turn():
    pieces = [((0, 0), (10_000, 0)), ((20_000, 0), (10_200, 0)), ((0, 5000), (9000, 5000))]
    assert _chains(pieces) == [((0, 0), (10_000, 0), (20_000, 0)), ((0, 5000), (9000, 5000))]
    arc = [(0, 0), *[(10 * math.sin(math.radians(a)), 10 - 10 * math.cos(math.radians(a)))
                     for a in range(10, 91, 10)]]  # fmt: skip
    path = ((-50_000, 0), *[(x * 100, y * 100) for x, y in arc], (1000, 50_000))
    turns = _turns(path, 30)
    assert len(turns) == 1 and turns[0][1] == pytest.approx(90)


def test_the_overlay_draws_runs_without_cables(civil):
    s, cal, c = civil
    f = follow(c, START, END, prefix="MH-S", name="S")
    rv = review(f.site, checklist("osp-ductbank"), civil=c)
    plan = overlay_pdf(s.pdf, rv, cal)
    layers = {p.layer for p in linework.read_linework(plan)}
    assert "ICT-OVERLAY-DUCTS" in layers
    assert {"MH-S-1", "MH-S-4"} <= {w.text for w in linework.read_words(plan)}
