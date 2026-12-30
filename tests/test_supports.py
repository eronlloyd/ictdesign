"""Strut frames: the published load tables, beams worked by hand, and what a check must catch."""

import doctest
import importlib
from itertools import pairwise

import pytest

from ictdesign.data import by_slug
from ictdesign.parts.assembly import Occurrence, Placement, bom
from ictdesign.supports.checks import (
    Load,
    _beam,
    analyze,
    anchor_schedule,
    check_anchors,
    continuous_mm,
    most_mm,
)
from ictdesign.supports.frames import (
    Frame,
    Hanger,
    Joint,
    Member,
    Seat,
    Tier,
    cut_list,
    trapeze,
)
from ictdesign.supports.strut import (
    SupportError,
    anchor,
    anchor_for,
    lateral_factor,
    nut,
    profile,
    profiles,
    rod,
    rods,
    uniform_load_kg,
)
from ictdesign.units import in_to_mm, lb_to_kg

SOLID = "41x41-12ga"


@pytest.mark.parametrize("name", ["strut", "frames", "checks"])
def test_the_examples_run(name):
    module = importlib.import_module(f"ictdesign.supports.{name}")
    r = doctest.testmod(module)
    assert r.attempted and not r.failed


# Total uniform load in lb from the makers' beam loading tables (unistrutohio.com product pages):
# profile, span in inches, sag ratio (None for the allowable load), load.
PUBLISHED = [
    ("41x41-12ga", 24, None, 1690), ("41x41-12ga", 36, None, 1130), ("41x41-12ga", 48, None, 850),
    ("41x41-12ga", 60, None, 680), ("41x41-12ga", 72, None, 560), ("41x41-12ga", 96, None, 420),
    ("41x41-12ga", 120, None, 340), ("41x41-12ga", 240, None, 170),
    ("41x41-12ga", 48, 360, 500), ("41x41-12ga", 60, 240, 480), ("41x41-12ga", 72, 180, 450),
    ("41x41-12ga", 120, 180, 160), ("41x41-12ga", 120, 240, 120), ("41x41-12ga", 120, 360, 80),
    ("41x41-14ga", 120, None, 270),
    ("41x22-12ga", 24, None, 600), ("41x22-12ga", 120, None, 120),
    ("41x62-12ga", 24, None, 3270), ("41x62-12ga", 120, None, 650), ("41x62-12ga", 120, 240, 340),
    ("41x83-12ga", 24, None, 5260), ("41x83-12ga", 120, None, 1050), ("41x83-12ga", 60, 360, 1920),
    ("41x41-12ga-double", 24, None, 3500), ("41x41-12ga-double", 60, None, 1910),
    ("41x41-12ga-double", 120, None, 960), ("41x41-12ga-double", 120, 240, 610),
    ("41x35-12ga-double", 24, None, 2960), ("41x35-12ga-double", 120, None, 720),
    ("41x22-12ga-double", 24, None, 1690), ("41x22-12ga-double", 120, None, 340),
    ("41x83-12ga-double", 48, None, 6890), ("41x83-12ga-double", 120, None, 3210),
]  # fmt: skip


@pytest.mark.parametrize(("slug", "span_in", "ratio", "lb"), PUBLISHED)
def test_simple_spans_match_the_published_tables(slug, span_in, ratio, lb):
    got = uniform_load_kg(slug, in_to_mm(span_in), sag_ratio=ratio)
    # The tables round to 10 lb.
    assert got == pytest.approx(lb_to_kg(lb), abs=lb_to_kg(10))


def test_every_profile_has_sound_factors():
    lengths = by_slug("strut", "lateral")["unbraced-length"]["spans_in"]
    for p in profiles().values():
        f = p.lateral_factors
        assert len(f) <= len(lengths) and all(1 >= a >= b > 0 for a, b in pairwise(f))
        assert p.double == p.slug.endswith("-double")


def test_lateral_factor_reads_between_lengths_and_stops_at_the_table():
    assert lateral_factor(SOLID, 100) == 1
    assert lateral_factor(SOLID, in_to_mm(42)) == pytest.approx(0.91)
    with pytest.raises(SupportError, match="no lateral bracing factor"):
        lateral_factor("41x22-12ga", in_to_mm(144))


@pytest.mark.parametrize("ask", [
    lambda: profile("no"), lambda: rod("7/16"), lambda: nut("3/8", 10), lambda: anchor("glue"),
    lambda: anchor("beam-seat").load_kg("3/8"), lambda: uniform_load_kg(SOLID, 0),
    lambda: Load("m", -1, 0), lambda: Load("m", 1, 5, 5), lambda: trapeze("T", [], 4000),
    lambda: Member("m", (0, 0), (0, 0), 0), lambda: Hanger("h", 0, 0, 100, 200),
])  # fmt: skip
def test_bad_input_is_refused(ask):
    with pytest.raises(SupportError):
        ask()


# --- the beam solver, against closed forms (EI = 1e10 N·mm2, w = 1 N/mm, L = 3000 mm) ---

EI, L = 1e10, 3000.0


def test_simple_beam_by_hand():
    b = _beam(L, EI, [0, L], [], [(0, L, 1.0)])
    assert b.reactions_n == pytest.approx([1500, 1500])
    assert max(b.moment_nmm) == pytest.approx(L**2 / 8)
    assert max(b.sag_mm) == pytest.approx(5 * L**4 / (384 * EI))


def test_a_middle_support_carries_ten_eighths():
    b = _beam(2 * L, EI, [0, L, 2 * L], [], [(0, 2 * L, 1.0)])
    assert b.reactions_n == pytest.approx([0.375 * L, 1.25 * L, 0.375 * L])
    assert max(b.moment_nmm) == pytest.approx(L**2 / 8)


@pytest.mark.parametrize(("at", "start", "end"), [
    ([0, 1000], 0, 1000), ([0, 1000], -300, 1200), ([200, 1700, 3700, 5000], 0, 5600),
    ([0, 1500, 3000, 4500, 6000, 7500], 0, 7500)])  # fmt: skip
def test_the_three_moment_shares_are_the_solved_beams(at, start, end):
    solved = _beam(end - start, 1e12, [v - start for v in at], [], [(0, end - start, 1.0)])
    shares = continuous_mm(at, start, end)
    assert shares == pytest.approx(solved.reactions_n, rel=1e-4)
    assert sum(shares) == pytest.approx(end - start)
    assert all(a >= b - 1e-9 for a, b in zip(most_mm(at, start, end), shares, strict=True))


def test_one_support_holds_it_all_and_none_holds_nothing():
    assert most_mm([500], 0, 900) == [900] and most_mm([], 0, 900) == []
    assert most_mm([0, 0.5, 1000], 0, 1000) == [0.25, 500, 499.75]  # two at one place


def test_a_cantilever_lifts_the_far_support():
    b = _beam(L + 500, EI, [0, L], [(L + 500, 100)], [])
    assert b.reactions_n == pytest.approx([-100 * 500 / L, 100 * (L + 500) / L])
    assert max(b.moment_nmm) == pytest.approx(100 * 500)


# --- frames ---


def two_way(kg: float = 100) -> tuple[Frame, list[Load]]:
    """Two main channels on rods with two cross channels hung under them, each cross
    channel carrying ``kg`` at its middle."""
    mains = [Member(f"main-{i}", (0, y), (3000, y), 3000) for i, y in enumerate((0, 1000), 1)]
    cross = [Member(f"cross-{i}", (x, -100), (x, 1100), 2950) for i, x in enumerate((500, 2500), 1)]
    rods = [Hanger(f"rod-{m}{e}", x, y, 4000, 2900) for m, y in ((1, 0), (2, 1000))
            for e, x in (("a", 100), ("b", 2900))]  # fmt: skip
    joints = tuple(Joint(c.name, m.name) for c in cross for m in mains)
    f = Frame("grid", (*mains, *cross), tuple(rods), joints)
    return f, [Load(c.name, kg, 600) for c in cross]


def test_loads_add_up_through_every_level():
    f, loads = two_way()
    r = analyze(f, loads)
    own = sum(m.length_mm / 1000 * m.section.weight_kg_per_m for m in f.members)
    own += sum(h.length_mm / 1000 * rod(h.size).weight_kg_per_m for h in f.hangers)
    assert sum(a.load_kg for a in r.anchors) == pytest.approx(200 + own, abs=0.3)
    assert len({a.load_kg for a in r.anchors}) == 1  # symmetric
    assert [m.name for m in f.order()][-2:] == ["main-2", "main-1"]
    pulls = [c for c in r.checks if c.kind == "nut-pull-out"]
    assert len(pulls) == 4 and all(c.value == pytest.approx(51.7, abs=0.1) for c in pulls)


def test_a_rod_hung_from_a_member_loads_it():
    top = Member("top", (0, 0), (2000, 0), 3000)
    low = Member("low", (500, 0), (1500, 0), 2000)
    f = Frame("two", (low, top), (
        Hanger("a", 0, 0, 4000, 2900), Hanger("b", 2000, 0, 4000, 2900),
        Hanger("c", 600, 0, 2958, 1900, hung_from="top"),
        Hanger("d", 1400, 0, 2958, 1900, hung_from="top"),
    ))  # fmt: skip
    r = analyze(f, [Load("low", 80, 500)])
    assert [a.name for a in r.anchors] == ["a", "b"]
    assert r.anchors[0].load_kg == pytest.approx(40 + (2 + 1) * 2.813 / 2 + 2.158 * 0.432, abs=0.1)
    assert [c.part for c in r.checks if c.kind == "nut-pull-out"] == ["c", "d"]


def test_a_seat_holds_a_member_on_the_steel():
    m = Member("beam-to-beam", (0, 0), (2400, 0), 3000, hole="solid")
    f = Frame("bridge", (m,), seats=(Seat("s1", m.name, 0), Seat("s2", m.name, 2400)))
    r = analyze(f, [Load(m.name, 60, 0, 2400)])
    assert [a.load_kg for a in r.anchors] == [pytest.approx(33.4, abs=0.05)] * 2
    rows = anchor_schedule([(r, Placement(1000, 2000, 100, 90))])
    assert [row[3:6] for row in rows] == [(1000, 2000, 3100), (1000, -400, 3100)]


@pytest.mark.parametrize(("kind", "frame", "loads"), [
    ("bending", trapeze("T", [Tier(3000, 2000)], 4000), [Load("tier-1", 250, 1075)]),
    ("sag", trapeze("T", [Tier(3000, 2900)], 4000), [Load("tier-1", 80, 1525)]),
    ("rod-load", trapeze("T", [Tier(3000, 600)], 4000, size="1/2", anchor="channel-insert"),
     [Load("tier-1", 1300, 75, 675)]),
    ("weld", trapeze("T", [Tier(3000, 600)], 4000, profile="41x41-12ga-double", size="3/4"),
     [Load("tier-1", 1700, 75, 675)]),
    ("uplift", trapeze("T", [Tier(3000, 600)], 4000), [Load("tier-1", 200, 0)]),
    ("anchor-load", trapeze("T", [Tier(3000, 600)], 4000), [Load("tier-1", 320, 75, 675)]),
    ("nut-pull-out", *two_way(1400)),
    ("unbraced", trapeze("T", [Tier(3000, 3300)], 4000, profile="41x22-12ga"), []),
])  # fmt: skip
def test_each_overload_is_caught(kind, frame, loads):
    assert kind in {p.kind for p in analyze(frame, loads).problems}


def test_a_bought_products_rating_replaces_the_librarys():
    t = trapeze("T", [Tier(3000, 600)], 4000)
    r = analyze(t, [Load("tier-1", 320, 75, 675)], anchor_kg={"beam-clamp": 240})
    assert not r.problems and r.anchors[0].rated_kg == 240


def test_a_braced_member_keeps_its_full_load():
    def limit(braced):
        t = trapeze("T", [Tier(3000, 2000)], 4000, braced=braced)
        return next(c.limit for c in analyze(t, []).checks if c.kind == "bending")

    assert limit(True) == pytest.approx(0.85 * profile(SOLID).moment_n_m, abs=0.1)
    assert limit(False) < limit(True)


def test_a_frame_that_cannot_stand_is_refused():
    one = Frame("one", (Member("m", (0, 0), (1000, 0), 3000),), (Hanger("h", 500, 0, 4000, 2900),))
    with pytest.raises(SupportError, match="held at 1 point; it needs two"):
        analyze(one, [])
    a, b = Member("a", (0, 0), (1000, 0), 3000), Member("b", (0, 500), (1000, 500), 2950)
    with pytest.raises(SupportError, match="do not cross"):
        Frame("f", (a, b), joints=(Joint("b", "a"),))
    c = Member("c", (500, -500), (500, 500), 2950)
    with pytest.raises(SupportError, match=r"a holds c|c holds a"):
        Frame("f", (a, c), joints=(Joint("c", "a"), Joint("a", "c")))
    with pytest.raises(SupportError, match="named twice"):
        Frame("f", (a, a))
    with pytest.raises(SupportError, match="off the end"):
        analyze(trapeze("T", [Tier(3000, 600)], 4000), [Load("tier-1", 5, 900)])


def test_the_bom_and_cut_list_agree():
    f, _ = two_way()
    cut_m = sum(n * mm for n, part, mm in cut_list([f]) if "channel" in part) / 1000
    rows = {name: qty for qty, _, _, name, _ in bom([Occurrence("support:1", f)])}
    assert cut_m == rows["Strut channel, 1-5/8 x 1-5/8 in, 12 gauge, slotted"] == 8.4
    assert rows["Channel nut, 1/2 in"] == rows["Hex bolt, 1/2 in"] == 4
    assert rows["Hex nut, 3/8 in"] == 8 and rows["Beam clamp, 3/8 in rod"] == 4


@pytest.mark.parametrize(("tray_in", "channel_in"), [(12, 22), (18, 28), (24, 34), (36, 46)])
def test_a_trapeze_is_as_long_as_a_makers_kit(tray_in, channel_in):
    """Eaton's trapeze kits, catalog CA302006EN p. H-13."""
    f = trapeze("T", [Tier(2700, tray_in * 25.4)], 3600)
    (strut,) = f.members
    assert strut.length_mm == pytest.approx(channel_in * 25.4)
    for rod_, way in zip(f.hangers, (-1, 1), strict=True):
        past = way * rod_.x_mm - tray_in * 25.4 / 2  # from the tray's side to the rod
        assert 41.3 < past < 127 and rod_.y_mm == 0, "a clamp fits, and the rod is in the strut"


def test_a_rod_names_its_thread():
    assert [(r.size, r.thread) for r in rods().values()] == [
        ("1/4", "1/4-20 UNC"), ("3/8", "3/8-16 UNC"), ("1/2", "1/2-13 UNC"),
        ("5/8", "5/8-11 UNC"), ("3/4", "3/4-10 UNC"),
    ]  # fmt: skip


def test_the_usual_anchor_holds_to_what_is_there():
    assert [anchor(anchor_for(s)).structure for s in ("", "steel", "concrete", "deck")] == [
        "steel", "steel", "concrete", "deck"]  # fmt: skip
    with pytest.raises(SupportError, match="'wood'"):
        anchor_for("wood")
    clamped = trapeze("T1", [Tier(3000, 600)], top_mm=4000)
    assert check_anchors(clamped, "steel") == []
    [said] = check_anchors(clamped, "deck")  # one for both rods
    assert (said.kind, said.severity) == ("anchor-structure", "error")
    assert "use a deck-insert" in said.message


def test_a_rating_with_no_safety_factor_is_said():
    assert anchor("beam-clamp").safety_factor is None and anchor("deck-insert").safety_factor == 5
    for kind, says in (("beam-clamp", True), ("spot-insert", False)):
        found = analyze(trapeze("T1", [Tier(3000, 600)], top_mm=4000, anchor=kind), [])
        assert any("gives no safety factor" in s for s in found.unchecked) == says
