"""The density report of a tray study: its pages, its figures and what it says would help (#969)."""

import io
import json
import re
from dataclasses import replace

import pytest

from ictdesign.cli import main
from ictdesign.draw import Drawing, Text
from ictdesign.draw.legibility import check
from ictdesign.ifc import write_ifc
from ictdesign.routing.catalog import hall
from ictdesign.routing.density_report import density_pages, density_pdf
from ictdesign.routing.graph import RoutingError
from ictdesign.routing.tray_records import (
    StudyAssembly,
    StudyCable,
    StudyEnd,
    StudyPod,
    TrayRecords,
    example,
    layout_of,
    run,
)
from ictdesign.serialize import dumps
from ictdesign.spaces.keys import rack_name

CORD = "Cat 6A cord"


def _case(quantity: int, **more):
    """The example's hall with cords from the MDA to B3 and nothing else."""
    cable = StudyCable(CORD, StudyEnd(rack="MDA"), StudyEnd(rack="B3"), quantity=quantity, **more)
    return run(replace(example(), cables=(cable,), coils=()))


def _words(d: Drawing) -> list[str]:
    return [it.text for it, _, _ in d.walk() if isinstance(it, Text)]


def _page(case, start: str) -> list[str]:
    return next(_words(d) for d in density_pages(case) if d.title.startswith(start))


def _big_hall():
    """Six rows of 14 racks fed from two of them, in four phases."""
    lay = hall(6, 14)
    names = [rack_name(lay, p) for p in lay.racks]
    starts = (names[0], names[42])
    cables = tuple(
        StudyCable(
            CORD, StudyEnd(rack=starts[i % 2]), StudyEnd(rack=n), quantity=6, phase=1 + i % 4
        )
        for i, n in enumerate(names)
        if n not in starts
    )
    cord = (StudyAssembly(CORD, "8P8C → 8P8C, Cat6A, 60 m"),)
    pods = tuple(
        StudyPod(f"Pod {i // 14 + 1}", tuple(names[i : i + 14])) for i in range(0, len(names), 14)
    )
    return run(TrayRecords("Big hall", cord, cables, starts=starts, pods=pods), lay)


def _many_kinds():
    """Seven kinds of cable in twelve phases, more than there are colors or bars for."""
    made = tuple(StudyAssembly(f"Cord {i}", "8P8C → 8P8C, Cat6A, 60 m") for i in range(7))
    cables = tuple(
        StudyCable(
            made[i % 7].name, StudyEnd(rack="MDA"), StudyEnd(rack=r), quantity=30, phase=i + 1
        )
        for i, r in enumerate([f"{row}{n}" for row in "AB" for n in range(1, 7)])
    )
    return run(replace(example(), assemblies=made, cables=cables, routes=(), coils=(), devices=()))


CASES = {
    "example": lambda: run(example()),
    "one cable": lambda: _case(1),
    "over, one phase": lambda: _case(800),
    "two tray tiers": lambda: _case(800, tray_tier=2),
    "big hall": _big_hall,
    "many kinds": _many_kinds,
    "a block of cables": lambda: _case(1300),
}


@pytest.mark.parametrize("name", CASES)
def test_every_page_is_legible(name):
    pages = density_pages(CASES[name]())
    assert [p.message for d in pages for p in check(d)] == []
    assert {d.view for d in pages} == {(0.0, 0.0, 279.4, 215.9)}
    n = len(pages)
    assert [_words(d)[-1] for d in pages] == [f"Page {i} of {n}" for i in range(1, n + 1)]


def test_share_of_the_limit_by_hand():
    """668 cords 7.62 mm across: 668 x 45.60 mm² = 30,463 mm² in a 609.6 x 101.6 mm tray
    (61,935 mm²) would be 49.2% fill; the example's trays are 100 mm deep, so 60,960 mm² and
    49.97%, which is 99.9% of a 50% limit. One more is 100.1%."""
    under, over = _page(_case(668), "Every tray"), _page(_case(669), "2 of 2")
    assert "99.9%" in under and "99.9%, OVER" not in under
    assert "100.1%, OVER" in over


def test_the_limit_page_draws_the_study_and_names_its_rule():
    words = " ".join(_page(run(example()), "What the fill limit is"))
    for part in ("25%: the target on day one", "50%: the limit", "65%: over the limit",
                 "grip on 144F trunk is 51 mm", "as low as 16%", "TIA-569"):  # fmt: skip
        assert part in words
    own = run(replace(example(), fill_limit_pct=40.0))
    words = " ".join(_page(own, "What the fill limit is"))
    assert "40%: the limit" in words and "the project’s own" in words


def test_problems_other_than_fill_are_still_said():
    short = StudyAssembly(CORD, "8P8C → 8P8C, Cat6A, 2 m")
    case = run(replace(_case(4).records, assemblies=(short, *example().assemblies[1:])))
    words = _page(case, "Every tray")
    assert "other problem" in words and any("is too short" in w for w in words)


def test_a_map_for_each_tray_tier():
    one = _page(_case(5), "Bottleneck")
    assert not any(w.startswith("Tray tier") for w in one)
    two = _page(_case(5, tray_tier=2), "Bottleneck")
    assert [w for w in two if w.startswith("Tray tier")] == [
        "Tray tier 1, the lowest: empty", f"Tray tier 2: {CORD}"]  # fmt: skip


def test_changes_are_run_through_the_study():
    """800 cords fill 59.9%. Shared between two tray tiers each holds 400, half of it; in a 30 in
    tray it is 4/5 of it, 47.9%."""
    words = _page(_case(800), "Who fills")
    rows = {words[i]: words[i + 1 : i + 5] for i, w in enumerate(words) if i + 4 < len(words)}
    assert rows["As planned"] == ["59.9%", "50.0%", "120%", "OVER the limit"]
    tier = "Add a tray tier along these routes and share the cables evenly"
    assert rows[tier] == ["29.9%", "50.0%", "60%", "Under the limit"]
    wider = "Make it 762 mm (30 in) wide and as deep, up from 610 mm"
    assert rows[wider] == ["47.9%", "50.0%", "96%", "Under the limit"]


def test_a_tray_within_its_limit_says_what_room_is_left():
    words = _page(_case(600), "Who fills")
    assert "Room left before the limit" in words
    assert any("about 68 more of Cat 6A cord" in w and "25% target" in w for w in words)


def _row(words: list[str], name: str) -> list[str]:
    """A pod's words on the page of pod doors, to where its tray is cut."""
    i = words.index(name)
    return words[i : next(k for k in range(i, len(words)) if words[k].startswith("Cut in ")) + 1]


def test_a_pods_door_is_its_tray_where_it_is_fullest():
    """Row A carries 216 cords at 7.62 mm, 144 at 3 mm and 2 trunks at 10.7 mm: 9,850 + 1,018 +
    180 mm² in 60,960 mm², 18.1%."""
    words = _page(run(example()), "What hangs")
    assert _row(words, "Row A") == [
        "Row A", "18.1% fill", "112% of its limit, OVER", "216 × Cat 6A cord, 7.6 mm",
        "144 × MPO-12 cord, 3 mm", "2 × 144F trunk, 10.7 mm", "Cut in Row A"]  # fmt: skip


def test_a_pod_far_along_a_tray_is_cut_there_and_not_where_the_tray_starts():
    """Both pods are under Row B. The one at its end sees only its own cables."""
    cables = tuple(
        StudyCable(CORD, StudyEnd(rack="MDA"), StudyEnd(rack=r), quantity=100) for r in ("B1", "B6")
    )
    pods = (StudyPod("Near", ("B1",)), StudyPod("Far", ("B6",)))
    words = _page(run(replace(example(), cables=cables, coils=(), pods=pods)), "What hangs")
    assert "200 × Cat 6A cord, 7.6 mm" in _row(words, "Near")
    assert "100 × Cat 6A cord, 7.6 mm" in _row(words, "Far")


def test_pods_with_the_same_at_their_door_are_drawn_once():
    cables = tuple(
        StudyCable(CORD, StudyEnd(rack="MDA"), StudyEnd(rack=f"{r}{i}"), quantity=10)
        for r in "ABC"
        for i in range(1, 7)
    )
    words = _page(run(replace(example(), cables=cables, routes=(), coils=())), "What hangs")
    assert sum(w.endswith("% fill") for w in words) == 1
    assert "Row A, Row B and Row C" in words
    assert any(w.startswith("Cut in ") and w.endswith("the others are alike") for w in words)


def test_a_report_without_pods_or_phases_has_no_page_for_them():
    titles = [d.title for d in density_pages(run(replace(_case(5).records, pods=())))]
    assert not [t for t in titles if t.startswith(("What hangs", "Phase by phase"))]


def test_the_buildout_says_which_phase_goes_over_and_by_how_much():
    """400 cords are 59.8% of the limit and 300 more make 104.7%: 32 too many (668 fit)."""
    cables = tuple(
        StudyCable(CORD, StudyEnd(rack="MDA"), StudyEnd(rack="B3"), quantity=n, phase=q)
        for q, n in ((1, 400), (2, 300))
    )
    words = _page(run(replace(example(), cables=cables, coils=())), "Phase by phase")
    assert "What to decide before phase 2" in words
    assert "Phase 1 uses 60% of the limit, and phase 2 adds 45%." in words
    assert " ".join(words).count("That is 32 of phase 2’s 300 × Cat 6A cord more than fit.") == 1
    assert "60%" in words and "105% OVER" in words
    fits = replace(example(), cables=(cables[0], replace(cables[1], quantity=100)), coils=())
    assert "Every phase fits" in _page(run(fits), "Phase by phase")


def test_a_pod_names_racks_that_are_there_once():
    pods = (StudyPod("One", ("A*", "Z9")), StudyPod("Two", ("A1",)), StudyPod("Two", ("B*",)))
    with pytest.raises(RoutingError) as e:
        run(replace(example(), pods=pods))
    assert "pods[0].racks[1]: there is no Z9" in str(e.value)
    assert "pods[1]: A1 is in One already" in str(e.value)
    assert "pods" in str(e.value) and "Two" in str(e.value)


def test_the_pdf_is_the_same_every_time():
    pytest.importorskip("reportlab")
    case = _case(5)
    assert density_pdf(case) == density_pdf(case)


# --- a hall from somewhere else ------------------------------------------------------------------


def _bare(r: TrayRecords) -> TrayRecords:
    return replace(r, racks=(), trays=(), width_mm=0.0, depth_mm=0.0)


def test_a_layout_gives_the_racks_and_trays():
    r = example()
    lay = layout_of(r)
    whole, split = run(r), run(_bare(r), lay)
    assert split.study.fills() == whole.study.fills() and split.problems == whole.problems
    assert len(lay.racks) == len(r.racks)  # left as it was
    with pytest.raises(RoutingError, match="racks: two are named HDA"):
        run(replace(_bare(r), racks=r.racks[:1]), lay)
    with pytest.raises(RoutingError) as e:
        run(_bare(r))
    for part in ("width_mm and depth_mm", "racks: there are none", "trays: there are none"):
        assert part in str(e.value)


def _cli(*argv, stdin=""):
    out, err = io.StringIO(), io.StringIO()
    code = main(["tray-study", *argv], out=out, err=err, stdin=io.StringIO(stdin))
    return code, out.getvalue(), err.getvalue()


def test_the_command_reads_an_ifc_model(tmp_path):
    pytest.importorskip("ifcopenshell")
    r = replace(example(), coils=(), routes=(), devices=())
    r = replace(r, cables=(StudyCable(CORD, StudyEnd(rack="MDA"), StudyEnd(rack="B3")),))
    model = tmp_path / "hall.ifc"
    write_ifc(layout_of(r), model)
    study = dumps(_bare(r))
    pdf, sheets = tmp_path / "r.pdf", tmp_path / "s.pdf"
    code, out, err = _cli("-", "--ifc", str(model), "-o", str(pdf), "--sheets", str(sheets),
                          "--json", stdin=study)  # fmt: skip
    assert (code, err) == (0, "")
    data = json.loads(out)
    assert data["files"] == [str(pdf), str(sheets)]
    assert all(f.read_bytes().startswith(b"%PDF") for f in (pdf, sheets))
    want = run(r).study.fills()
    assert [(t["pathway"], t["fill_pct"]) for t in data["trays"] if t["phase"] is None] == [
        (f.pathway, f.fill_pct) for f in want]  # fmt: skip
    nodes = tmp_path / "n.svg"
    code, out, _ = _cli("--ifc", str(model), "--nodes", str(nodes))
    assert code == 0 and re.match(r"\d+ tray nodes drawn", out)


def test_a_model_given_the_wrong_way_says_so(tmp_path):
    code, _, err = _cli("-", stdin="ISO-10303-21;\nHEADER;")
    assert code == 2 and "--ifc" in err
    code, _, err = _cli("-", "--ifc", str(tmp_path / "none.ifc"), stdin=dumps(example()))
    assert code == 2 and "no such file" in err
