from itertools import pairwise

import pytest

from ictdesign.cabling.assemblies import (
    BOM_HEADER,
    Assembly,
    End,
    Legs,
    Profile,
    assemblies,
    assembly,
    assembly_bend,
    assembly_drawing,
    bend_problems,
    bom,
    spec,
)  # fmt: skip
from ictdesign.cabling.build import parse
from ictdesign.draw import Polyline, Text, to_svg
from ictdesign.draw.dxf import to_dxf
from ictdesign.draw.pdf import to_reportlab


@pytest.mark.parametrize("slug", ["single-1c12p", "trunk-2c1p", "breakout-1c8p-8c1p",
                                  "single-1c1p", "trunk-4c2p"])  # fmt: skip
def test_profiles_round_trip(slug):
    assert Profile.parse(slug).slug == slug


@pytest.mark.parametrize("slug", ["single-2c1p", "trunk-1c4p", "breakout-1c8p-4c1p",
                                  "breakout-1c8p", "single-1c12p-shuffle", "nonsense"])  # fmt: skip
def test_bad_profiles_are_refused(slug):
    with pytest.raises(ValueError):
        Profile.parse(slug)


def test_profile_kinds_and_lanes():
    assert Profile.parse("breakout-1c8p-8c1p").kind == "breakout"
    assert Profile.parse("trunk-2c1p").lanes == 2
    assert Profile.parse("single-1c12p").lanes == 12


def mpo(polarity):
    return Assembly("t", "mmf-om4", Profile.parse("single-1c12p"), End("mpo", "pc"),
                    End("mpo", "pc"), 10, polarity=polarity)  # fmt: skip


def test_polarity_types_map_lanes():
    assert [lane.b[1] for lane in mpo("A").lanes()] == list(range(1, 13))
    assert [lane.b[1] for lane in mpo("B").lanes()] == list(range(12, 0, -1))
    assert [lane.b[1] for lane in mpo("C").lanes()] == [2, 1, 4, 3, 6, 5, 8, 7, 10, 9, 12, 11]


def test_breakout_lanes_land_on_each_leg():
    asm = assembly("mpo8-lc-breakout-os2-5m")
    assert [lane.b for lane in asm.lanes()] == [(k, 1) for k in range(1, 9)]
    assert all(lane.a[0] == 1 for lane in asm.lanes())


def test_validation():
    p = Profile.parse("trunk-2c1p")
    lc = End("lc", "upc")
    with pytest.raises(ValueError, match="NetBox cable type"):
        Assembly("x", "fiber", p, lc, lc, 2)
    with pytest.raises(ValueError, match="length"):
        Assembly("x", "smf", p, lc, lc, 2, length_unit="yd")
    with pytest.raises(ValueError, match="polarity"):
        Assembly("x", "smf", p, lc, lc, 2, polarity="D")
    with pytest.raises(ValueError, match="position"):
        Assembly("x", "smf", Profile.parse("single-1c2p"), lc, lc, 2)
    with pytest.raises(ValueError, match="legs"):
        Assembly("x", "smf", p, lc, lc, 2, legs=Legs(0.5))
    with pytest.raises(ValueError, match="legs"):
        Assembly("x", "smf", Profile.parse("breakout-1c8p-8c1p"), End("mpo"), lc, 2)
    with pytest.raises(ValueError, match="even"):
        Assembly("x", "smf", Profile.parse("single-1c1p"), End("sc"), End("sc"), 2, polarity="C")
    with pytest.raises(ValueError):
        End("lc", "flat")
    with pytest.raises(ValueError):
        End("nope")
    with pytest.raises(ValueError, match="Unknown"):
        assembly("nope")


def test_length_converts_to_meters():
    asm = Assembly("x", "cat6", Profile.parse("single-1c1p"), End("8p8c"), End("8p8c"), 10,
                   length_unit="ft")  # fmt: skip
    assert asm.length_m == pytest.approx(3.048)


def test_catalog_rows_load():
    found = assemblies()
    assert len(found) >= 6
    assert all(a.source for a in found.values())


def test_spec_and_bom():
    cord = assembly("lc-lc-duplex-om4-2m")
    rows = dict(spec(cord))
    assert rows["Profile"] == "trunk-2c1p (2 lanes)"
    assert rows["End A"] == "2 × LC/UPC"
    assert rows["Polarity"].startswith("Type B")
    breakout = dict(spec(assembly("mpo8-lc-breakout-os2-5m")))
    assert breakout["End A"] == "1 × MPO-8/APC/pinned"
    assert breakout["End B"] == "8 × LC/UPC"
    assert breakout["Legs"] == "0.5 m"
    lines = bom([cord, cord, assembly("cat6a-8p8c-3m")])
    assert len(lines[0]) == len(BOM_HEADER)
    assert lines[0][0] == 2 and lines[1][0] == 1


@pytest.mark.parametrize("slug", sorted(assemblies()))
def test_every_assembly_draws(slug):
    d = assembly_drawing(assembly(slug))
    svg = to_svg(d)
    assert svg.startswith("<svg") and "→" in svg
    assert to_dxf(d)
    assert to_reportlab(d, 500, 300) is not None


def test_detailed_drawings_use_plug_parts_and_faces():
    d = assembly_drawing(assembly("mpo8-lc-breakout-os2-5m"))
    svg = to_svg(d)
    assert "plug-side-mpo-smf-apc" in svg and "plug-side-lc-smf-upc" in svg
    assert "End A face" in svg and "plug-face-mpo-8-pinned" in svg
    simple = to_svg(assembly_drawing(assembly("mpo8-lc-breakout-os2-5m"), detail="simple"))
    assert "plug-side" not in simple
    with pytest.raises(ValueError):
        assembly_drawing(assembly("cat6a-8p8c-3m"), detail="photo")


def test_mixed_plugs_on_end_b():
    from ictdesign.cabling.assemblies import Assembly, End, Legs, Plugs, Profile, spec

    lc, sc = End("lc", "upc"), End("sc", "upc")
    fields = {"name": "Mixed", "type": "smf-os2", "profile": Profile(1, 8, 8, 1),
              "a": End("mpo", "apc", "pinned"), "b": lc, "length": 5,
              "legs": Legs(0.5)}  # fmt: skip
    asm = Assembly(**fields, b_mixed=(Plugs(4, lc), Plugs(4, sc)))
    assert asm.ends("B") == (lc,) * 4 + (sc,) * 4
    assert asm.ends("A") == (asm.a,)
    assert asm.end_label("B") == "4 × LC/UPC + 4 × SC/UPC"
    assert ("End B", "4 × LC/UPC + 4 × SC/UPC") in spec(asm)
    assert Assembly.from_dict(asm.to_dict()) == asm
    with pytest.raises(ValueError, match="add up to 7"):
        Assembly(**fields, b_mixed=(Plugs(4, lc), Plugs(3, sc)))
    with pytest.raises(ValueError, match="first group"):
        Assembly(**{**fields, "b": sc}, b_mixed=(Plugs(4, lc), Plugs(4, sc)))
    with pytest.raises(ValueError, match="two or more different"):
        Assembly(**fields, b_mixed=(Plugs(8, lc),))
    with pytest.raises(ValueError, match="position"):
        Assembly(**fields, b_mixed=(Plugs(4, lc), Plugs(4, End("sn", "upc"))))
    with pytest.raises(ValueError, match="at least one plug"):
        Plugs(0, lc)


def test_a_mixed_breakout_draws_each_leg_with_its_plug():
    from ictdesign.cabling.build import parse

    asm = parse("MPO-8/APC/pinned → 4 × LC/UPC + 4 × SC/UPC, OS2, 5 m, legs 0.5 m")
    for detail in ("detailed", "simple"):
        svg = to_svg(assembly_drawing(asm, detail=detail))
        assert svg.count("LC/UPC 1<") + svg.count("LC/UPC 4<") == 2
        assert "SC/UPC 5<" in svg and "SC/UPC 8<" in svg


def _trunk(d):
    """The cable's own run in an assembly drawing: the one carrying its line."""
    (run,) = [it for it in d.items if isinstance(it, Polyline) and it.meta.kind == "assembly"]
    return run


def test_slack_loops_grow_with_length_and_stop_at_the_cap():
    from ictdesign.cabling.assemblies import SLACK_MAX_LOOPS, AssemblyError, slack_loops

    assert [slack_loops(m) for m in (0.5, 3, 3.01, 6, 6.01, 9.01)] == [0, 0, 1, 1, 2, 3]
    assert slack_loops(2000) == slack_loops(1e6) == SLACK_MAX_LOOPS
    assert slack_loops(10, over_m=None) == 0
    assert slack_loops(10, over_m=20) == 0 and slack_loops(10, over_m=2) == 4
    with pytest.raises(AssemblyError, match="past 0 m"):
        slack_loops(10, over_m=0)


def test_a_cable_up_to_the_threshold_is_drawn_straight():
    from ictdesign.cabling.build import parse

    d = assembly_drawing(parse("2 × LC/UPC → 2 × LC/UPC, OS2, 3 m"))
    assert len(_trunk(d).points) == 2
    assert "coiled" not in d.desc


@pytest.mark.parametrize("detail", ["detailed", "simple"])
def test_a_long_cable_is_drawn_with_a_slack_coil_on_its_run(detail):
    from ictdesign.cabling.build import parse

    asm = parse("2 × LC/UPC → 2 × LC/UPC, OS2, 15 m")
    straight = _trunk(assembly_drawing(asm, detail, slack_over_m=None))
    d = assembly_drawing(asm, detail)
    run = _trunk(d)
    # level ends, the coil between them and above the cable; the cable drawn longer than
    # the straight one to make room for the coil's loops at the cable's bend radius
    assert run.points[0] == straight.points[0] and run.points[-1][1] == straight.points[-1][1]
    (x0, y), (x1, _) = run.points[0], run.points[-1]
    assert x1 > straight.points[-1][0]
    assert all(x0 < x < x1 for x, _ in run.points[1:-1])
    # the coil's loops are circles at the cord's least bend radius (25 mm for 2 fibers,
    # TIA-568.3), to the center line of the cord as drawn: 2 mm, or 2.2 mm in simple
    cord_mm = 2.0 if detail == "detailed" else 2.2
    rise = 2 * (assembly_bend(asm, cord_mm).installed.radius_mm + cord_mm / 2)
    assert rise == pytest.approx(2 * (25 + cord_mm / 2))
    assert min(py for _, py in run.points) == pytest.approx(y - rise, abs=0.01)
    assert all(py <= y for _, py in run.points)
    assert len(run.points) > 100 and "its slack drawn coiled" in d.desc
    # the title stays over the coil
    (title,) = [it for it in d.items if isinstance(it, Text) and it.text == asm.name]
    assert title.y < min(py for _, py in run.points) - 3 and d.view[1] < title.y - 4


def _crossings(points):
    """How many loops a coil makes: each turns back once, against the cable's way."""
    back = [b[0] < a[0] for a, b in pairwise(points)]
    return sum(1 for a, b in pairwise(back) if b and not a)


def test_the_coil_is_denser_the_longer_the_cable():
    from ictdesign.cabling.assemblies import SLACK_MAX_LOOPS
    from ictdesign.cabling.build import parse

    line = "MPO-12/APC/pinned → MPO-12/APC/unpinned, OS2, {} m"
    runs = {m: _trunk(assembly_drawing(parse(line.format(m)))).points for m in (4, 10, 30, 5000)}
    loops = {m: _crossings(p) for m, p in runs.items()}
    assert loops == {4: 1, 10: 3, 30: SLACK_MAX_LOOPS, 5000: SLACK_MAX_LOOPS}

    def pitch(pts):  # how far apart the loops' tops are drawn
        top = min(y for _, y in pts)
        tops = [x for x, y in pts if y == top]
        return (tops[-1] - tops[0]) / (len(tops) - 1)

    assert pitch(runs[30]) < pitch(runs[10])


def test_a_coil_never_draws_turns_closer_than_the_cord_allows():
    from ictdesign.cabling.assemblies import slack_coil

    # a thick cord in little room: fewer loops, as far apart as it needs
    pts = slack_coil(0, 40, 0, 8, 3.0)
    assert 0 < _crossings(pts) < 8
    # no room at all: straight
    assert slack_coil(0, 10, 0, 8, 3.0) == ((0, 0), (10, 0))
    assert slack_coil(0, 100, 0, 0, 2.0) == ((0, 0), (100, 0))


def test_a_long_hybrid_coils_its_jacket_and_labels_it_underneath():
    from ictdesign.cabling.build import parse

    line = "2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 16 AWG Cu stranded, {} m"
    for m, coiled in ((2, False), (40, True)):
        d = assembly_drawing(parse(line.format(m)))
        (jacket,) = [it for it in d.items if isinstance(it, Polyline) and it.style == "jacket"]
        assert (len(jacket.points) > 2) is coiled
        (label,) = [it for it in d.items if isinstance(it, Text) and it.text == "One jacket"]
        assert (label.y > jacket.points[0][1]) is coiled


# --- bend radius ---------------------------------------------------------------------------

BEND_LINES = [
    "MPO-8/APC/pinned → 8 × LC/UPC, OS2, 5 m, type A, legs 0.5 m",
    "MPO-12/UPC/pinned → 12 × LC/UPC, OM4, 40 m, legs 1 m",
    "2 × LC/UPC → 2 × LC/UPC, OS2, 15 m",
    "4 × LC/UPC → 4 × LC/UPC, OM4, 9 m",
    "MPO-12/APC/pinned → MPO-12/APC/unpinned, OS2, 5000 m",
    "SN/UPC → SN/UPC, OS2, 2 m",
    "MPO-8/APC/pinned → 4 × LC/UPC + 4 × SC/UPC, OS2, 5 m, legs 0.5 m",
    "MPO-8/APC/pinned → 8 × LC/UPC, OS2 + 4 × 12 AWG Cu stranded, 20 m, legs 0.5 m",
    "2 × LC/APC → 2 × LC/APC, OS2 + 2 × 12 AWG Cu stranded, 60 m, "
    "breakout A fiber 1 m power 3 m, breakout B fiber 0.5 m power 2 m",
]


@pytest.mark.parametrize("detail", ["detailed", "simple"])
@pytest.mark.parametrize("line", BEND_LINES)
def test_no_drawn_bend_is_tighter_than_the_cable_allows(line, detail):
    from ictdesign.cabling.build import parse

    d = assembly_drawing(parse(line), detail)
    marked = [it for it in d.items if isinstance(it, Polyline)
              and "min-bend-radius-mm" in dict(it.meta.data)]  # fmt: skip
    assert marked  # every cable run carries its least bend radius
    assert bend_problems(d) == []


def test_a_trunk_coils_at_the_radius_of_its_own_diameter():
    # 10 x OD (TIA-568.3): a 10.7 mm trunk bends to 107 mm, not to 10 x the 3 mm it is drawn
    trunk = parse("12 × MPO-12/APC/unpinned → 12 × MPO-12/APC/unpinned, OS2, 110 m, od 10.7 mm")
    assert assembly_bend(trunk, 3.0).installed.radius_mm == pytest.approx(107.0)
    d = assembly_drawing(trunk)
    run = next(it for it in d.items if dict((getattr(it, "meta", None) and it.meta.data) or ())
               .get("line"))  # fmt: skip
    assert dict(run.meta.data)["min-bend-radius-mm"] == "107"
    assert bend_problems(d) == []
    assert any("R 107 mm" in it.text for it in d.items if isinstance(it, Text))


@pytest.mark.parametrize("asm", list(assemblies().values()), ids=lambda a: a.slug)
def test_no_catalog_assembly_drawing_bends_too_tight(asm):
    for detail in ("detailed", "simple"):
        assert bend_problems(assembly_drawing(asm, detail)) == []


def test_a_tight_loop_is_caught():
    from ictdesign.cabling.assemblies import bend_meta, slack_coil
    from ictdesign.draw import Drawing, Meta

    d = Drawing()
    d.add(Polyline(slack_coil(0, 100, 0, 1, 3.0), meta=bend_meta(Meta(kind="cord"), 30.0, 3.0)))
    (problem,) = bend_problems(d)
    assert "under its least bend radius of R 30 mm" in problem


def test_the_mpo_breakout_by_hand():
    from ictdesign.cabling.build import parse

    # an MPO-8 cable of 3 mm: more than 4 fibers, 10 x OD at rest, 20 x OD pulled; its legs
    # single fibers, 25 mm at rest (TIA-568.3)
    asm = parse("MPO-8/APC/pinned → 8 × LC/UPC, OS2, 5 m, legs 0.5 m")
    b = assembly_bend(asm, 3.0)
    assert (b.installed.radius_mm, b.pulling.radius_mm) == (30.0, 60.0)
    assert assembly_bend(asm, 2.0, cord=True).installed.radius_mm == 25.0
    d = assembly_drawing(asm)
    (trunk,) = [it for it in d.items if isinstance(it, Polyline) and it.meta.kind == "assembly"]
    from ictdesign.draw.route import least_radius_mm

    assert least_radius_mm(trunk.points) - 3.0 / 2 == pytest.approx(30.0, rel=0.005)
    texts = [it.text for it in d.items if isinstance(it, Text)]
    assert "R 30 mm (1.18 in) min" in texts  # dimensioned on the coil
    note = " ".join(t for t in texts if t.startswith("Least bend radius") or "Bends drawn" in t)
    assert "R 30 mm (1.18 in) at rest (10 × OD)" in note and "legs R 25 mm" in note


@pytest.mark.parametrize(("line", "rule"), [
    ("2 × LC/UPC → 2 × LC/UPC, OS2, 3 m", "fiber-indoor-2-4"),
    ("MPO-12/APC/pinned → MPO-12/APC/unpinned, OS2, 5 m", "fiber-indoor"),
])  # fmt: skip
def test_the_rule_follows_the_fiber_count(line, rule):
    from ictdesign.cabling.assemblies import bend_rule_for
    from ictdesign.cabling.build import parse

    assert bend_rule_for(parse(line)) == rule


@pytest.mark.parametrize("line", [
    "MPO-12/APC/unpinned → MPO-12/APC/unpinned, OS2, 20 m",
    "MPO-12/APC/unpinned → MPO-12/APC/unpinned, OS2, 20 m, head A 41 mm",
])  # fmt: skip
def test_the_drawing_writes_its_lane_map_once(line):
    texts = [i.text for i in assembly_drawing(parse(line)).items if isinstance(i, Text)]
    lanes = [t for t in texts if "→ B1." in t]
    assert len(lanes) == len(set(lanes)) == 12
    assert sum(t.startswith("A: ") for t in texts) == 1
