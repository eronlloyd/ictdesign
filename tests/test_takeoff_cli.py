"""``ictutils takeoff``: a room's quantities from a bare sheet, on the command line (#717)."""

import csv
import io
import json

import pytest

pytest.importorskip("pypdf")
pytest.importorskip("pypdfium2")
pytest.importorskip("reportlab")

from ictdesign.cli import FAIL, PASS, USAGE, main
from ictdesign.markups import page_png
from ictdesign.takeoff import Example, SignatureDetector, markup, read_sheet, recreate, revit_sheet

BOX = "565,360,25,45"  # the legend's rack on sheet 5, in whole millimeters


@pytest.fixture(scope="module")
def sheet():
    return revit_sheet(5)


@pytest.fixture
def pdf(sheet, tmp_path):
    path = tmp_path / "T-401.pdf"
    path.write_bytes(sheet.pdf)
    return str(path)


def run(*argv, stdin=None):
    out, err = io.StringIO(), io.StringIO()
    code = main(["takeoff", *argv], out, err, stdin)
    return code, out.getvalue(), err.getvalue()


def test_quantities_count_the_room_and_not_the_legend(sheet):
    t = recreate(sheet.pdf, [Example("rack", sheet.example)])
    got = {(q.kind, q.item): (q.quantity, q.unit) for q in t.quantities()}
    assert got["rack", "Cabinet, 42U, 600 × 1070 mm"] == (6, "ea")
    assert got["door", "900 mm wide"] == (1, "ea")
    assert sum(q.quantity for q in t.quantities() if q.unit == "ea") == len(t.detections) + 1
    assert len(t.elsewhere) == 1
    xs, ys = zip(*t.layout.floor.outline, strict=True)
    w, h = (max(xs) - min(xs)) / 1000, (max(ys) - min(ys)) / 1000
    assert len(xs) == 4  # a rectangle, so by hand:
    assert got["room", "floor area"] == (pytest.approx(w * h, abs=0.01), "m2")
    assert got["room", "wall length, inside face"] == (pytest.approx(2 * (w + h), abs=0.01), "m")


def test_the_table_reports_the_room_and_what_is_wrong(pdf):
    code, out, err = run(pdf, "--rack", BOX)
    assert code == PASS
    assert "1:24, from text and dimension" in out
    assert "6      ea    rack          Cabinet, 42U, 600 × 1070 mm" in out
    assert "Clearances: 10 met, 2 missed, 0 unknown" in out
    assert "Not counted: 1 copy outside the room" in out
    assert "A01 has 599 mm clear in front of it, up to BENCH-1; 900 mm needed." in err


def test_csv_to_a_file_and_to_standard_output_are_the_same(pdf, tmp_path):
    path = tmp_path / "q.csv"
    code, out, _ = run(pdf, "--rack", BOX, "--csv", str(path))
    assert code == PASS and f"Wrote {path}" in out
    code, out, _ = run(pdf, "--rack", BOX, "--csv", "-")
    assert code == PASS and out == path.read_text(encoding="utf-8")
    first = next(csv.DictReader(io.StringIO(out)))
    assert first == {"kind": "rack", "item": "Cabinet, 42U, 600 × 1070 mm", "quantity": "6",
                     "unit": "ea", "confidence": "1.0",
                     "names": "A01; A02; A03; A04; A05; A06"}  # fmt: skip


def test_json_from_standard_input(sheet, pdf):
    stdin = io.TextIOWrapper(io.BytesIO(sheet.pdf))
    code, out, _ = run("-", "--rack", BOX, "--json", stdin=stdin)
    data = json.loads(out)
    assert code == PASS and data["file"] == "-" and data["scale"]["ratio"] == 24
    assert data["quantities"][0]["quantity"] == 6 and data["outside_room"] == 1
    assert len(data["clearances"]) == 12 and len(data["problems"]) == 2
    a01 = next(o for o in data["objects"] if o["name"] == "A01")
    assert a01["facing"] == "south" and len(a01["sheet_box_mm"]) == 4


def test_a_named_symbol_is_counted_by_its_kind(pdf):
    _, out, _ = run(pdf, "--rack", BOX, "--symbol", "ups=294,100,27,47", "--json")
    kinds = {q["kind"]: q["names"] for q in json.loads(out)["quantities"]}
    assert kinds["ups"] == ["UPS-1"] and "UPS-1" not in kinds["unidentified"]


def test_the_tray_is_measured_and_its_height_is_the_caller_s(pdf):
    data = json.loads(run(pdf, "--rack", BOX, "--json", "--tray-above-rack", "450")[1])
    [tray] = data["trays"]
    assert (tray["width_mm"], tray["elevation_mm"]) == (300, 2450)
    assert [(h["rack"], h["height_mm"]) for h in data["rack_heights"]] == [
        ("A01", 2000),
        ("A02", 2000),
    ]
    [q] = [q for q in data["quantities"] if q["kind"] == "tray"]
    assert q["quantity"] == pytest.approx(6.4, abs=0.05) and q["unit"] == "m"


def test_failing_on_clearance_is_asked_for(pdf):
    assert run(pdf, "--rack", BOX)[0] == PASS
    assert run(pdf, "--rack", BOX, "--fail-on-clearance")[0] == FAIL


def test_a_sheet_with_every_clearance_met_passes(tmp_path):
    for seed in range(20):
        s = revit_sheet(seed)
        if not s.planted:
            break
    t = recreate(s.pdf, [Example("rack", s.example)])
    assert {c.outcome for c in t.clearances()} == {"met"}
    path = tmp_path / "ok.pdf"
    path.write_bytes(s.pdf)
    x, y, w, h = s.example
    code, _, _ = run(str(path), "--rack", f"{x},{y},{w},{h}", "--fail-on-clearance")
    assert code == PASS


def test_the_marked_sheet_is_the_library_s(sheet, pdf, tmp_path):
    path = tmp_path / "marked.pdf"
    assert run(pdf, "--rack", BOX, "--markup", str(path))[0] == PASS
    ours = markup(sheet.pdf, recreate(sheet.pdf, [Example("rack", sheet.example)]))
    assert page_png(path.read_bytes(), 0, dpi=60) == page_png(ours, 0, dpi=60)


@pytest.mark.parametrize(("argv", "message"), [
    (("--rack", "1,2,3"), "is not a box"),
    (("--rack", "1,2,3,x"), "is not a box"),
    (("--rack", "1,2,3,4,east,6"), "is not a box"),
    (("--rack", BOX + ",up"), "An example faces"),
    (("--rack", "1,1,2,2"), "has 0 lines in it"),
    (("--rack", BOX, "--symbol", "ups"), "is not a symbol"),
    (("--rack", BOX, "--page", "0"), "pages count from 1"),
    (("--rack", BOX, "--page", "9"), "has no page 9"),
    (("--rack", BOX, "--scale", "0"), "--scale"),
    (("--rack", BOX, "--scale", "nan"), "--scale"),
    (("--rack", BOX, "--tray-above-rack", "-1"), "0 or more"),
    (("--rack", BOX, "--clearance", "nope"), "Unknown clearance"),
    (("--rack", BOX, "--csv", "-", "--json"), "both print"),
    (("--rack", BOX, "--csv", "no/such/folder.csv"), "cannot write"),
])  # fmt: skip
def test_input_it_cannot_use_exits_2(pdf, argv, message):
    code, out, err = run(pdf, *argv)
    assert code == USAGE and message in err and not out


def test_files_it_cannot_read_exit_2(tmp_path):
    junk = tmp_path / "junk.pdf"
    junk.write_bytes(b"not a PDF")
    assert "cannot read" in run(str(tmp_path / "none.pdf"), "--rack", BOX)[2]
    assert run(str(junk), "--rack", BOX)[0] == USAGE


@pytest.mark.parametrize("seed", [3, 5, 9])
def test_a_box_drawn_a_little_too_big_gives_the_same_racks(seed):
    s = revit_sheet(seed)
    x, y, w, h = s.example
    exact, loose = (
        SignatureDetector([Example("rack", box)]).detect(read_sheet(s.pdf))
        for box in (s.example, (x - 2, y - 1, w + 3, h + 3))
    )
    assert [d.name for d in loose] == [d.name for d in exact]
    for a, b in zip(loose, exact, strict=True):
        assert a.box_mm == pytest.approx(b.box_mm, abs=0.1)


def test_a_provision_gives_the_clearance(pdf):
    nec = ("--clearance", "nfpa-70:2023/working-space", "--given", "condition=3")
    code, out, _ = run(pdf, "--rack", BOX, "--json", *nec, "--given", "voltage_to_ground_v=480.0")
    found = json.loads(out)["clearances"]
    assert code == 0 and {(c["side"], c["required_mm"]) for c in found} == {("front", 1200.0)}
    code, _, err = run(pdf, "--rack", BOX, *nec)
    assert code != 0 and "voltage_to_ground_v" in err
    for odd in (("--given", "condition=2"), ("--given", "condition")):
        code, _, err = run(pdf, "--rack", BOX, *odd)
        assert code != 0 and "--given" in err
