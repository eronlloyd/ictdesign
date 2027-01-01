"""What a planned hall's cabling comes out as: a size for each tray tier, the file a tray study
reads and the schedule of cable assemblies (Q1 to Q12 of the test catalog of #994)."""

import doctest
import io
import json
import math
from collections import Counter
from dataclasses import replace

import pytest

from ictdesign.cabling.build import describe, parse
from ictdesign.cli import main
from ictdesign.draw import Text
from ictdesign.draw.parts import leaf_shapes
from ictdesign.pathways.components import components
from ictdesign.planning.floor import assembly_schedule, study_file
from ictdesign.planning.floor.assembly_schedule import (
    assembly_rows,
    makeup,
    schedule_pages,
    schedule_pdf,
)
from ictdesign.planning.floor.cable_bom import cable_bill
from ictdesign.planning.floor.hall_file import load, loads, write_example
from ictdesign.planning.floor.hall_parts import materials
from ictdesign.planning.floor.hall_results import bill, every_cable, finish
from ictdesign.planning.floor.overhead import check_overhead
from ictdesign.planning.floor.pod_cables import PodCable, cabling
from ictdesign.planning.floor.pods import FloorTrays, PodRacks, PodTrays, TraySizes, pod_plans
from ictdesign.planning.floor.rows import row_plans
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.search import search
from ictdesign.planning.floor.study_file import OVERHEAD, UNDERFLOOR, study_files
from ictdesign.planning.structural_loads import structural_loads
from ictdesign.routing.density_report import density_pages
from ictdesign.routing.tray_records import TrayRecords, run
from ictdesign.serialize import dumps
from ictdesign.serialize import loads as read
from ictdesign.spaces.floor import Floor, Layout, rect

from .test_planning_floor_hall_file import SMALL as SMALL_FILE
from .test_planning_floor_pod_cables import COPPER, CORD, TRUNK, one_pod, placed
from .test_planning_floor_pods import CABINET, SMALL, small_plan, small_room, two_lines
from .test_planning_floor_rows import SIZES

IN = 25.4
TIER = """
[[trays.tier]]
tray_tier = 2
row_in = [12, 4]
backbone_in = [36, 6]
"""
FABRICS = """
[[scenario]]
name = "Day one"
fabrics = ["Production"]
[[scenario]]
name = "All of it"
fabrics = ["Production", "OOBM"]
"""


@pytest.mark.parametrize("module", [assembly_schedule, study_file])
def test_the_examples_run(module):
    r = doctest.testmod(module)
    assert r.attempted and not r.failed


def sized(*tiers, **kw):
    return PodTrays(tier=tuple(tiers), **kw)


def small_hall(folder, extra="", text=SMALL_FILE):
    """A small hall's file, and its best layout."""
    folder.mkdir(exist_ok=True)
    write_example(folder)
    file = folder / "hall.toml"
    file.write_text(text.replace("WIDTH", "17600").replace("[search]", f"{extra}\n[search]"))
    h = load(file)
    return h, finish(h, search(**h.request()).designs)


# --- a size for each tray tier ---


def test_q1_trays_of_one_size_are_as_before(tmp_path):
    plan = small_plan()
    assert all(w.upper == () and w.tray_tiers() == [w] for w in plan.pathways())
    lay = plan.place(Layout(Floor("H", rect(0, 0, 50_000, 26_000), ceiling_mm=5000)), CABINET)
    assert "upper" not in dumps(lay)
    assert lay.unstacked() is lay
    # a second tier as large as the first changes no tray, fill or length either
    same = replace(plan, trays=sized(TraySizes(2)))
    cables = [PodCable(CORD, "R*", "NET", 72, within="su"),
              PodCable(COPPER, "R*", "NET", 18, within="su", tray_tier=2)]  # fmt: skip
    a, b = (cabling(p, placed(p), cables) for p in (plan, same))
    assert [replace(w, upper=()) for w in same.pathways()] == plan.pathways()
    assert {k: r.length_mm for k, r in a.routes.items()} == {
        k: r.length_mm for k, r in b.routes.items()}  # fmt: skip
    ours = {(f.pathway, f.tier): f.fill_pct for f in b.fills()}
    assert {(f.pathway, f.tier): f.fill_pct for f in a.fills()}.items() <= ours.items()
    # nor does the file's own search, its digest included, while no tier is listed
    one, two = (small_hall(tmp_path / x, y)[0].request()
                for x, y in (("a", ""), ("b", '[trays]\ncarrier = "basket"')))  # fmt: skip
    assert search(**one).digest == search(**two).digest


def test_q2_each_tray_tier_is_measured_by_its_own_size():
    rows = one_pod().rows
    trays = sized(TraySizes(2, row_in=(12, 4)), row_in=(24, 4))
    p = pod_plans(rows, PodRacks(("NET", "R1", "R2"), 2, (("SPINE", 2),), mdas=0), trays)[0]
    got = cabling(p, placed(p), [PodCable(CORD, "NET", "SPINE", 100),
                                 PodCable(CORD, "NET", "SPINE", 100, tray_tier=2)])  # fmt: skip
    cords_mm2 = 200 * math.pi * 1.5**2  # the 200 that cross the corridor, side by side
    fills = {(f.pathway, f.tier): f.fill_pct for f in got.fills()}
    for tier, wide_in in ((1, 24), (2, 12)):
        by_hand = 100 * cords_mm2 / (wide_in * IN * 4 * IN)
        assert fills["Row 1 tray", tier] == pytest.approx(by_hand, abs=0.01)
    assert fills["Row 1 tray", 2] == pytest.approx(2 * fills["Row 1 tray", 1], abs=0.02)
    study = {(f.pathway, f.tier): f.fill_pct for f in got.study().fills()}
    assert fills == pytest.approx(study, abs=0.01)


def test_q3_the_widest_tray_tier_keeps_clear_of_columns():
    """By hand: a 36 in tray is 914.4 mm wide, and 50 mm of gap each side make 1,014.4 mm between
    two columns; a 30 in one takes 862 mm."""
    racks = PodRacks(("A", "B"), 16, (("N", 2),), mdas=0)

    def corridor(clear_mm, trays):
        at = [8250 + s * clear_mm / 2 for s in (-1, 1)]
        columns = [(at[0] - 300, 8400, at[0], 8600), (at[1], 8400, at[1] + 300, 8600)]
        return pod_plans(two_lines(3000, columns), racks, trays)

    wider = sized(TraySizes(2, backbone_in=(36, 6)))
    for clear_mm, trays in ((1014.4, wider), (862, PodTrays())):
        assert corridor(clear_mm, trays)
        with pytest.raises(RuleError, match="has room between its columns for a backbone tray"):
            corridor(clear_mm - 1, trays)
    assert corridor(1013.4, PodTrays())  # the same columns are no trouble to one tier of 30 in


def fittings(layout):
    """Each fitting's trays, with the width of its opening to each arm."""
    return [(q.pathways, sorted(q.arm_widths_mm)) for q in components(layout) if q.arms]


def test_q4_a_fitting_opens_to_each_trays_own_width():
    racks = PodRacks(("A", "B"), 16, (("N", 2),), mdas=0)
    trays = sized(TraySizes(2, row_in=(12, 4), backbone_in=(36, 6)))
    p = pod_plans(two_lines(3000), racks, trays)[0]
    lay = p.place(Layout(Floor("H", rect(0, 0, 35_000, 17_140), ceiling_mm=5000)), CABINET)
    row, backbone, cross = 24 * IN, 30 * IN, 30 * IN
    got = [x for x in fittings(lay.unstacked()) if any("Row" in n for n in x[0])]
    assert len(got) == 8  # where two row trays meet a backbone tray, in two tray tiers
    for names, openings in got:
        over = "tray tier 2" in names[0]
        assert all(("tray tier 2" in n) == over for n in names)
        want = [12 * IN, 12 * IN, 36 * IN] if over else [row, row, backbone]
        assert openings == pytest.approx(want)
    tees = [o for n, o in fittings(lay.unstacked()) if "Cross tray 1, tray tier 2" in n]
    assert tees and all(o == pytest.approx([cross, 36 * IN, 36 * IN]) for o in tees)
    # and the trays themselves are as wide as asked, over their whole length
    assert {w.width_mm for w in lay.unstacked().pathways if w.name.startswith("Row 1 ")} == {
        round(12 * IN, 1), round(24 * IN, 1)}  # fmt: skip


def test_q5_a_tray_tier_with_no_cables_yet_is_laid(tmp_path):
    made = small_hall(tmp_path, TIER)[1]
    best = made[0]
    upper = [f for f in best.design.cabling.fills() if f.tier == 2]
    laid = {w.name for w in best.layout.pathways}
    assert {f.pathway for f in upper} == laid
    assert all((f.cables, f.fill_pct) == (0, 0) and f.status == "ok" for f in upper)
    assert check_overhead(best.layout) == []
    (tmp_path / "one").mkdir()
    before = small_hall(tmp_path / "one")[1][0]
    trays = {t: Counter() for t in ("before", "now")}
    for name, m in (("before", before), ("now", best)):
        for q in materials(m):
            trays[name][str(q)] += 1
    more = {k for k in trays["now"] if k not in trays["before"]}
    assert any("304.8" in k or "12" in k for k in more)  # the narrow row trays
    hung = [structural_loads(m.layout).hanging for m in (before, best)]
    assert hung[0] and hung[1]
    assert hung[1].weight_kg > hung[0].weight_kg


def test_q6_a_tray_too_deep_for_the_tier_over_it():
    with pytest.raises(RuleError) as e:
        sized(TraySizes(2, row_in=(24, 4)), row_in=(24, 11))
    said = str(e.value)
    assert "the row trays of tray tier 1 are 11 in (279 mm) deep" in said
    assert "tray tier 2 leaves them 259 mm" in said
    sized(TraySizes(2, row_in=(24, 11)))  # nothing is over tray tier 2
    with pytest.raises(RuleError, match="tray tier 2 are 11 in"):
        sized(TraySizes(2, row_in=(24, 11)), TraySizes(3))
    for bad in ((TraySizes(1),), (TraySizes(2), TraySizes(2))):
        with pytest.raises(RuleError, match="list each tray tier once, from 2 up"):
            sized(*bad)
    with pytest.raises(RuleError, match="need a width and a depth"):
        sized(TraySizes(2, cross_in=(0, 4)))
    with pytest.raises(RuleError, match="all of one size"):
        FloorTrays(tier=(TraySizes(2),))


# --- the file a tray study reads ---


def command(*argv):
    out, err = io.StringIO(), io.StringIO()
    code = main([*map(str, argv)], out=out, err=err, stdin=io.StringIO())
    return code, out.getvalue(), err.getvalue()


def fills(got):
    return {(f.pathway, f.tier): f.fill_pct for f in got.fills() if f.cables}


@pytest.fixture(scope="module")
def planned(tmp_path_factory):
    """A small hall written by ``ictutils hall-plan``, with cables in two sizes of tray."""
    folder = tmp_path_factory.mktemp("hall")
    second = """
[[cable]]
assembly = "Cord"
a = "R*"
b = "NET"
quantity = 12
within = "su"
tray_tier = 2
"""
    h, made = small_hall(folder, TIER + second)
    code, _, err = command("hall-plan", folder / "hall.toml", "--quiet", "-o", folder / "out",
                           "--study", "*", "--assemblies")  # fmt: skip
    assert (code, err) == (0, "")
    return folder, h, made[0].design


def test_q7_the_study_file_gives_the_halls_own_fills(planned):
    folder, _, design = planned
    file = folder / "out" / "layout-1-study.json"
    code, out, _ = command("tray-study", file, "--json", "-o", folder / "density.pdf")
    assert code in (0, 1)  # 1 when cords are too short, which the hall's plan leaves to the bill
    assert (folder / "density.pdf").read_bytes().startswith(b"%PDF")
    records = read(file.read_text(), TrayRecords)
    case = run(records)
    ours = fills(design.cabling)
    assert {t for _, t in ours} == {1, 2}
    assert ours == pytest.approx(fills(case.study), abs=0.01)
    said = {(f["pathway"], f["tray_tier"]): f["fill_pct"] for f in json.loads(out)["trays"]}
    assert {k: v for k, v in said.items() if v} == pytest.approx(ours, abs=0.1)
    # every stretch, not only the fullest of each tray
    mine = {(s.fill.pathway, s.fill.tier, s.fill.cables, round(s.fill.fill_pct, 1))
            for s in design.cabling.stretches()}  # fmt: skip
    theirs = {(s.fill.pathway, s.fill.tier, s.fill.cables, round(s.fill.fill_pct, 1))
              for s in case.study.stretches() if s.fill.cables}  # fmt: skip
    assert theirs <= mine
    # the study goes from cabinet to cabinet; the hall also tells the gap between two apart
    assert max(s.end_mm - s.start_mm for s in design.cabling.stretches() if (
        s.fill.pathway, s.fill.tier, s.fill.cables, round(s.fill.fill_pct, 1)
    ) in mine - theirs) <= 10  # fmt: skip


def test_q8_a_study_of_one_pod_says_that_it_is_part_of_the_hall(planned):
    folder, h, design = planned
    whole = design.cabling
    records = study_files(h, whole, "P01-*")[OVERHEAD]
    assert records.cables and len(records.cables) < len(whole.runs)
    assert all("P01-" in c.a.rack + c.b.rack for c in records.cables)
    of = sum(x.quantity for x in whole.runs)
    mine = sum(c.quantity for c in records.cables)
    note = f"Only the cables of P01-* are here: {mine:,} of the {of:,} in these trays."
    assert note in records.notes[0]
    case = run(read(dumps(records), TrayRecords))
    assert case.notes[0] == records.notes[0]
    assert records.notes[0] in density_pages(case)[1].desc  # and the report, under its headline
    assert study_files(h, whole)[OVERHEAD].notes == ()
    every = {r.name for r in records.racks}
    assert records.pods[0].name == "Pod 1" and records.pods[0].racks == ("P01-*",)
    assert all(any(r.startswith(q.racks[0][:-1]) for r in every) for q in records.pods)
    with pytest.raises(RuleError, match="No cable starts or ends at P99"):
        study_files(h, whole, "P99-*")
    code, _, err = command("hall-plan", folder / "hall.toml", "--quiet", "-o", folder / "none",
                           "--study", "P99-*")  # fmt: skip
    assert code == 2 and "No cable starts or ends at P99-*" in err


def test_q9_trays_overhead_and_under_the_floor_each_have_a_file(planned):
    _, h, _ = planned
    rows = row_plans(small_room(), SIZES, pairs=True, worth=SMALL.worth)[0]
    p = pod_plans(rows, SMALL, FloorTrays(elevation_mm=-400, over=PodTrays()))[0]
    got = cabling(p, placed(p), [PodCable(CORD, "NET", "SPINE", 72),
                                 PodCable(TRUNK, "NET", "SPINE", 12, under=True)])  # fmt: skip
    names = {a.name: replace(h.assembly[0], name=a.name, od_mm=a.cable.od_mm)
             for a in (CORD, TRUNK)}  # fmt: skip
    files = study_files(replace(h, assembly=tuple(names.values())), got)
    assert list(files) == [OVERHEAD, UNDERFLOOR]
    ours = fills(got)
    for where, assembly in ((OVERHEAD, "Cord"), (UNDERFLOOR, "Trunk")):
        records = files[where]
        assert {c.assembly for c in records.cables} == {assembly}
        assert {t.underfloor for t in records.trays} == {where == UNDERFLOOR}
        case = run(read(dumps(records), TrayRecords))
        names = {t.name for t in records.trays}
        assert fills(case.study) == pytest.approx(
            {k: v for k, v in ours.items() if k[0] in names}, abs=0.1)  # fmt: skip
        other = "overhead" if where == UNDERFLOOR else "under the floor"
        assert f"The hall has cables {other} too." in case.notes[0]


# --- the schedule of cable assemblies ---


@pytest.fixture(scope="module")
def two(planned):
    """A hall with two fabrics, planned for one of them, and all its cables."""
    folder, _, _ = planned
    text = SMALL_FILE.replace('assembly = "Cord"', 'assembly = "Cord"\nfabric = "Production"')
    text = text.replace("od_mm = 3.0", "od_mm = 3.0\nlengths_m = [3, 5, 8]")
    oobm = """
[[assembly]]
name = "Patch cord"
build = "8P8C -> 8P8C, Cat6A, 30 m"
[[cable]]
fabric = "OOBM"
assembly = "Patch cord"
a = "R*"
b = "NET"
quantity = 4
within = "su"
"""
    text = text.replace("[search]", f'{oobm}{FABRICS}\n[search]\nscenario = "Day one"')
    (folder / "two").mkdir()
    h, made = small_hall(folder / "two", text=text)
    return h, made[0].design


def texts(drawing):
    return [x for x, *_ in leaf_shapes(drawing.items) if isinstance(x, Text)]


def words(drawing):
    return " ".join(x.text for x in texts(drawing))


def test_q10_every_assembly_under_its_fabric(two):
    h, design = two
    got = every_cable(h, design)
    rows = assembly_rows(h, got)
    assert [(r.fabric, r.name, r.makeup) for r in rows] == [
        ("Production", "Cord", "Multifiber, 12 fibers"),
        ("OOBM", "Patch cord", "Twisted pair")]  # fmt: skip
    assert all(describe(parse(r.line)) == r.line for r in rows)
    whole = bill(h, design)
    assert {r.fabric: r.quantity for r in rows} == whole.total("fabric")
    assert [x for r in rows for x in r.lines] == list(whole.summary())
    assert rows[0].diameter == "3 mm"
    first = words(schedule_pages(h, got)[0])
    for x in rows[0].lines:
        assert f"{x.quantity:,}" in first
    for said in ("Multifiber, 12 fibers", "Diameter 3 mm", rows[0].line, "ictdesign.dev"):
        assert said in first
    line = "LC/UPC -> LC/UPC, OS2, 3 m"
    assert makeup(parse(line)) == "Simplex fiber"
    assert makeup(parse(line.replace("LC", "2 x LC"))) == "Duplex fiber"


def test_q11_what_is_not_known_is_said_in_the_row(two):
    h, design = two
    got = every_cable(h, design)
    patch = assembly_rows(h, got)[1]
    assert patch.diameter == "7.6 mm, estimated: typical of Cat 6A UTP"
    said = words(schedule_pages(h, got)[1])
    assert patch.diameter in said and "no stock lengths given" in said
    short = replace(h, assembly=(replace(h.assembly[0], lengths_m=(3,)), *h.assembly[1:]))
    assert "longer than any stock length" in words(schedule_pages(short, got)[0])


def test_q12_a_long_schedule_goes_on_over_more_sheets(two):
    h, design = two
    got = every_cable(h, design)
    pages = schedule_pages(h, got)
    assert [p.title for p in pages] == ["Production", "OOBM"]
    assert "Planned for the scenario Day one." in pages[0].desc
    assert "Day one, which leaves this fabric out." in pages[1].desc
    # nine assemblies, and one of them in more stock lengths than a sheet has room for
    base = small_plan()
    kinds = [replace(CORD, name=f"Cord {k}") for k in range(1, 10)]
    laid = cabling(base, placed(base), [PodCable(c, "NET", "SPINE", 7, fabric="Production")
                                        for c in kinds])  # fmt: skip
    runs_m = sorted({r.length_mm / 1000 for r in laid.routes.values()})
    fine = tuple(round(m, 3) for m in runs_m)
    given = tuple(replace(h.assembly[0], name=c.name, lengths_m=fine if c is kinds[4] else ())
                  for c in kinds)  # fmt: skip
    cables = tuple(replace(c, assembly="Cord 1") for c in h.cable)
    many = replace(h, assembly=given, cable=cables)
    rows = assembly_rows(many, laid)
    assert sum(r.quantity for r in rows) == cable_bill(laid).total()[""]
    pages = schedule_pages(many, laid)
    assert len(pages) > 1
    for k, page in enumerate(pages, 1):
        said = words(page)
        assert f"Sheet {k} of {len(pages)}" in said
        assert h.name in said and "Day one" in said and "Production" in said
        assert (", continued" in page.title) == (k > 1)
        low = max(x.y for x in texts(page) if x.size > 2.9)
        assert low < 282  # the rows end over the footer
    for c in kinds:
        assert sum(words(p).count(c.name) for p in pages) >= 1
    assert schedule_pdf(many, laid) == schedule_pdf(many, laid)


def test_the_files_go_when_a_later_search_does_not_ask_for_them(planned):
    folder, _, _ = planned
    out = folder / "out"
    names = {"layout-1-study.json", "layout-1-assemblies.pdf"}
    assert names <= {f.name for f in out.iterdir()}
    assert (out / "layout-1-assemblies.pdf").read_bytes().startswith(b"%PDF")
    code, _, _ = command("hall-plan", folder / "hall.toml", "--quiet", "-o", out)
    assert code == 0 and not names & {f.name for f in out.iterdir()}
    for option in (["--assemblies"], ["--study", "*"]):
        code, _, err = command("hall-plan", folder / "hall.toml", *option)
        assert code == 2 and f"{option[0]} needs --out FOLDER" in err


def test_the_file_reads_the_sizes_of_a_tray_tier(tmp_path):
    h, _ = small_hall(tmp_path, TIER)
    assert h.request()["trays"].tier == (TraySizes(2, (12, 4), (36, 6)),)
    with pytest.raises(RuleError, match="from 2 up"):
        loads((tmp_path / "hall.toml").read_text().replace("tray_tier = 2", "tray_tier = 1"))
