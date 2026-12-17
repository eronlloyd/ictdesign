"""Civil sheets as underlays (#743): the synthetic sheet, reading it, calibration, the duct bank
review, markups and the overlay."""

import cmath
import math

import pytest

pytest.importorskip("pypdf")
pytest.importorskip("pypdfium2")
pytest.importorskip("reportlab")

from ictdesign import provisions
from ictdesign.audit import checklist
from ictdesign.markups import read_markups
from ictdesign.precision import COINCIDENT_MM
from ictdesign.underlay import calibrate, linework, synth
from ictdesign.underlay.ductbank import parse_callout, read_ductbank
from ictdesign.underlay.features import read_civil
from ictdesign.underlay.overlay import overlay_pdf
from ictdesign.underlay.review import (
    Cable,
    ReviewError,
    parse_test,
    review,
    revise,
)
from ictdesign.underlay.review import markup as review_markup
from ictdesign.underlay.synth import PROBLEMS, CivilSheetError, raster

OWNER = checklist("osp-ductbank")
CABLES = [Cable("F-1", "loose-tube-144", "Building A", "Building B"),
          Cable("F-2", "ribbon-288", "Building A", "Building B")]  # fmt: skip
SEEDS = range(10)


def _read(seed: int, **kw):
    s = synth(seed, **kw)
    words = linework.read_words(s.pdf)
    # The scale from the sheet's text; one point known on the site: the site grid's origin.
    cal = calibrate.from_scale(calibrate.read_scale(words), s.to_page((0, 0)), (0, 0))
    civil = read_civil(s.pdf, cal)
    return s, cal, civil, read_ductbank(civil)


def test_the_same_seed_gives_the_same_sheet():
    a, b = synth(11), synth(11)
    assert a.pdf == b.pdf and a.planted == b.planted and a.transform == b.transform
    assert synth(12).pdf != a.pdf


def test_the_sheet_credits_the_library_and_says_it_is_made_up():
    s = synth(1)
    assert b"ictdesign.dev" in s.pdf and "CC BY 4.0" in s.notice
    text = " ".join(w.text for w in linework.read_words(s.pdf))
    assert "Synthetic drawing" in text and "not for" in text


def test_problems_can_be_chosen_and_must_be_known():
    assert synth(1, problems=()).planted == ()
    assert synth(1, problems=("cover", "bends")).planted == ("bends", "cover")
    with pytest.raises(CivilSheetError):
        synth(1, problems=("flooding",))


def test_linework_keeps_each_cad_layer_and_flattens_curb_returns():
    s = synth(2)
    paths = linework.read_linework(s.pdf)
    layers = {p.layer for p in paths}
    assert {"C-ROAD-CURB", "C-COMM-DUCT", "C-COMM-STRC", "C-NGAS", "C-PROP-RWAY"} <= layers
    curbs = [p for p in paths if p.layer == "C-ROAD-CURB"]
    assert len(curbs) == 4 and all(len(p.points) > 3 for p in curbs)  # arcs as many points
    # A curb drawn 0.5 mm wide on paper reads as 0.5 mm (in points).
    assert curbs[0].width_pt == pytest.approx(0.5 * 72 / 25.4, rel=0.01)


def test_a_scanned_sheet_has_nothing_to_read():
    scan = raster(synth(2), dpi=50)
    assert linework.read_linework(scan) == [] and linework.read_words(scan) == []
    cal = calibrate.sheet_frame(480, linework.page_size(scan))
    assert "scanned" in read_civil(scan, cal).notes[0]


def test_two_points_recover_the_true_transform():
    s = synth(4)
    (p, q) = s.structures[0].point, s.structures[2].point
    c = calibrate.two_points(s.to_page(p), p, s.to_page(q), q)
    for got, want in zip(c.matrix(), s.transform, strict=True):
        assert got == pytest.approx(want, rel=1e-9, abs=1e-6)
    assert c.ratio == pytest.approx(480)  # 1" = 40'


def test_a_fit_reports_the_point_picked_wrong():
    s = synth(4)
    pairs = [(s.to_page(x.point), x.point) for x in s.structures]
    assert calibrate.fit(pairs).rms_mm < COINCIDENT_MM
    (px, py), site = pairs[1]
    pairs[1] = ((px + 3.0, py), site)  # 3 pt off on the page: about 0.5 m on the site
    r = calibrate.fit(pairs).residuals_mm
    assert max(range(len(r)), key=r.__getitem__) == 1


def test_scale_from_text_and_one_point_matches_the_truth():
    s = synth(5)
    sc = calibrate.read_scale(linework.read_words(s.pdf))
    assert sc.ratio == 480
    c = calibrate.from_scale(sc, s.to_page((0, 0)), (0, 0))
    far = (250000.0, 160000.0)
    assert math.dist(c.to_site(s.to_page(far)), far) < 1.0  # within a mm across the site


def test_the_sheet_frame_keeps_distances():
    s = synth(5)
    c = calibrate.sheet_frame(480, linework.page_size(s.pdf))
    a, b = (s.to_page(x.point) for x in s.structures[:2])
    want = math.dist(s.structures[0].point, s.structures[1].point)
    assert math.dist(c.to_site(a), c.to_site(b)) == pytest.approx(want, abs=1.0)


def test_a_turned_sheet_calibrates_by_two_points():
    a = 0.3 * cmath.exp(0.4j)  # a page turned and scaled on the site
    truth = calibrate.Calibration(a, complex(5000, -2000))
    p, q = (100.0, 200.0), (900.0, 650.0)
    c = calibrate.two_points(p, truth.to_site(p), q, truth.to_site(q))
    assert c.rotation_deg == pytest.approx(truth.rotation_deg)
    assert c.to_page(truth.to_site((321.0, 123.0))) == pytest.approx((321.0, 123.0))


@pytest.mark.parametrize(("text", "ratio"), [('1" = 40\'', 480), ("1\"=20'-0\"", 240),
                                             ('1/8" = 1\'-0"', 96), ("SCALE 1:500", 500),
                                             ('3/4" = 1\'-0"', 16)])  # fmt: skip
def test_scales_read_as_civil_and_architectural_sheets_write_them(text, ratio):
    assert calibrate.parse_scale(text).ratio == pytest.approx(ratio)


def test_no_scale_text_asks_for_two_points():
    with pytest.raises(calibrate.CalibrationError, match="two points"):
        calibrate.read_scale(["NOT TO SCALE"])


def test_callouts_read_ducts_size_and_cover():
    c = parse_callout('D-7: (6) 4" PVC DUCT BANK, 42" MIN COVER')
    assert (c.name, c.ducts, c.size_in, c.cover_mm, c.encased) == ("D-7", 6, "4", 1066.8, True)
    assert parse_callout("MAIN STREET") is None
    assert parse_callout('D-1: (2) 2" HDPE').cover_mm is None


@pytest.mark.parametrize("seed", SEEDS)
def test_the_duct_bank_reads_back_as_drawn(seed):
    s, _, _, r = _read(seed)
    assert [x.tag for x in r.site.structures] == [x.tag for x in s.structures]
    for got, want in zip(r.site.structures, s.structures, strict=True):
        assert math.dist(got.point, want.point) < 50  # mm, rounding through points
        assert got.type == want.type
    assert [(w.name, w.a, w.b, w.ducts) for w in r.site.pathways] == [
        (w.name, w.a, w.b, w.ducts) for w in s.runs
    ]
    for got, want in zip(r.site.pathways, s.runs, strict=True):
        assert -got.elevation_mm == pytest.approx(want.cover_mm, abs=0.1)
    names = [u.name for u in r.site.utilities]
    assert names == [label for _, label, _ in s.utilities]
    assert [n for n in r.notes if "Sweeps" not in n] == []


def test_utilities_are_named_and_sized_by_their_labels():
    _, _, civil, _ = _read(0)
    gas = next(u for u in civil.utilities() if u.kind == "gas")
    assert (gas.name, gas.size_mm, gas.elevation_mm) == ('EX 6" G', 152.4, -900.0)


POINT_OF = {"spacing": "ductbank/spacing", "bends": "ductbank/bends",
            "roadway": "ductbank/roadway", "crossing": "ductbank/crossing",
            "ducts": "ductbank/ducts", "cover": "ductbank/cover",
            "separation": "ductbank/separation"}  # fmt: skip


@pytest.mark.parametrize("seed", SEEDS)
def test_the_review_finds_every_planted_problem_and_no_other(seed):
    s, _, civil, r = _read(seed)
    rv = review(r.site, OWNER, civil=civil, cables=CABLES)
    missed = {f.point for f in rv.findings if f.outcome == "missed"}
    # A bend that breaks the owner's limit breaks the TIA-758 rule of underground.check too.
    expected = {POINT_OF[p] for p in s.planted} | (
        {"ductbank/construction"} if "bends" in s.planted else set()
    )
    assert missed == expected
    assert rv.works is (not s.planted)


def test_a_clean_design_works_and_its_cables_get_ducts():
    _, _, civil, r = _read(3, problems=())
    rv = review(r.site, OWNER, civil=civil, cables=CABLES)
    assert rv.works and rv.assessment.outcome("ductbank") in ("met", "unknown")
    routed = [f for f in rv.findings if f.point == "ductbank/routed"]
    assert [f.outcome for f in routed] == ["met", "met"]
    assert "D-1, D-2, D-3, D-4, D-5" in routed[0].message
    assert all(f.outcome == "met" for f in rv.findings if f.point == "ductbank/spare")


def test_crossings_at_assumed_depths_are_to_verify_not_issues():
    _, _, civil, r = _read(1)
    rv = review(r.site, OWNER, civil=civil)
    unknown = [f for f in rv.findings if f.point == "ductbank/separation"
               and f.outcome == "unknown"]  # fmt: skip
    assert unknown and all(f.assumed and "pothole" in f.message for f in unknown)


def test_a_cable_with_nowhere_to_go_is_missed():
    _, _, civil, r = _read(3, problems=())
    rv = review(
        r.site, OWNER, civil=civil, cables=[Cable("F-9", "loose-tube-144", "Building A", "Nowhere")]
    )
    assert [f.outcome for f in rv.findings if f.point == "ductbank/routed"] == ["missed"]
    assert not rv.works


def test_revise_fixes_what_a_rule_can_and_leaves_the_rest():
    _, _, civil, r = _read(5)  # spacing, roadway, cover, separation
    rv = review(r.site, OWNER, civil=civil, cables=CABLES)
    v = revise(rv)
    assert {c.point for c in v.changes} == {"ductbank/spacing", "ductbank/roadway",
                                            "ductbank/cover"}  # fmt: skip
    after = review(v.site, OWNER, civil=civil, cables=CABLES)
    assert {f.point for f in after.findings if f.outcome == "missed"} == {"ductbank/separation"}
    assert {f.point for f in v.left} >= {"ductbank/separation"}
    added = {x.tag for x in v.site.structures} - {x.tag for x in r.site.structures}
    assert added == {"MH-2A"}


def test_markups_carry_each_issue_and_change():
    s, cal, civil, r = _read(5)
    rv = review(r.site, OWNER, civil=civil, cables=CABLES)
    v = revise(rv)
    marked = review_markup(s.pdf, rv, cal, changes=v.changes)
    ms = read_markups(marked)
    texts = " ".join(m.text for m in ms)
    for point in ("ductbank/spacing", "ductbank/roadway", "ductbank/cover", "ductbank/separation"):
        assert point in texts
    assert any(m.text.startswith("Change: Added MH-2A") for m in ms)
    assert {m.color for m in ms} >= {"#ff0000", "#00a000"} or len({m.color for m in ms}) >= 2


def test_the_overlay_is_its_own_layers_over_the_untouched_sheet():
    s, cal, civil, r = _read(3, problems=())
    rv = review(r.site, OWNER, civil=civil, cables=CABLES)
    out = overlay_pdf(s.pdf, rv, cal)
    before = linework.read_linework(s.pdf)
    after = linework.read_linework(out)
    civil_after = [p for p in after if not p.layer.startswith("ICT")]
    assert civil_after == before  # the civil sheet as it was
    assert {"ICT-OVERLAY-CABLES", "ICT-OVERLAY-STRUCTURES"} <= {p.layer for p in after}
    import io

    import pypdf

    oc = pypdf.PdfReader(io.BytesIO(out)).trailer["/Root"]["/OCProperties"]
    names = {str(g.get_object()["/Name"]) for g in oc["/OCGs"]}
    assert {"C-COMM-DUCT", "ICT-OVERLAY", "ICT-OVERLAY-CABLES"} <= names
    # The cables land on the duct bank: each overlay cable point is within 2 mm of a run.
    ducts = [p for p in before if p.layer == "C-COMM-DUCT"]
    from ictdesign.underlay.features import distance_to_line

    for p in (q for q in after if q.layer == "ICT-OVERLAY-CABLES"):
        for pt in p.points:
            assert min(distance_to_line(pt, d.points) for d in ducts) < 2 * 72 / 25.4


def test_the_overlay_alone_and_over_a_scan():
    s, cal, civil, r = _read(3, problems=())
    rv = review(r.site, OWNER, civil=civil, cables=CABLES)
    alone = overlay_pdf(s.pdf, rv, cal, separate=True)
    assert linework.page_size(alone) == pytest.approx(linework.page_size(s.pdf), abs=0.01)
    scan = raster(s, dpi=50)
    over = overlay_pdf(scan, rv, cal)
    assert any(p.layer == "ICT-OVERLAY-CABLES" for p in linework.read_linework(over))


def test_ductbank_tests_resolve_as_provision_checks():
    assert provisions.resolves("ductbank: spacing_m <= 150")
    assert provisions.resolves("ductbank: routed")
    assert not provisions.resolves("ductbank: spacing_m")
    assert not provisions.resolves("ductbank: depth_ft > 3")
    assert provisions.check(OWNER) == []
    with pytest.raises(ReviewError):
        parse_test("ductbank: ducts")
    assert parse_test("ductbank: ducts >= 4").ok(4)


def test_every_problem_has_a_requirement():
    points = {p.point for p in OWNER.walk()}
    assert {POINT_OF[p] for p in PROBLEMS} <= points
