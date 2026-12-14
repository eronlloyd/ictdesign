import pytest

from ictdesign.draw import Line, Text
from ictdesign.draw.sheets import Project, Sheet, SheetSet
from ictdesign.draw.store import Revision
from ictdesign.draw.transmittal import (
    Transmittal,
    TransmittalError,
    transmittal,
    transmittal_rows,
)


def _set(system="imperial", extra=0):
    sheets = [Sheet("T-101", "Floor plan"), Sheet("T-301", "Sections", revisions=("A",)),
              Sheet("T-501", "Details", revisions=("A", "B"))]  # fmt: skip
    sheets += [Sheet(f"T-1{i + 2:02d}", f"Plan part {i}") for i in range(extra)]
    return SheetSet(Project("Example", "P-001", firm="Example Design Group"), sheets,
                    paper="ARCH D" if system == "imperial" else "A1",
                    revisions=[Revision("A", "2026-12-01", note="Issued for review"),
                               Revision("B", "2026-12-15", note="Issued for permit")])  # fmt: skip


def _texts(page):
    return [it.text for it, _, _ in page.walk() if isinstance(it, Text)]


def test_rows_are_the_sheets_issued_at_the_revision():
    ss = _set()
    assert [r[0] for r in transmittal_rows(ss)] == ["T-000", "T-001", "T-101", "T-501"]
    assert [r[0] for r in transmittal_rows(ss, "A")] == ["T-000", "T-001", "T-101", "T-301",
                                                         "T-501"]  # fmt: skip
    assert {r[2] for r in transmittal_rows(ss, "A")} == {"A"}
    with pytest.raises(TransmittalError, match="no revision 'C'"):
        transmittal_rows(ss, "C")


def test_transmittal_page_says_who_why_and_what():
    ss = _set()
    sent = Transmittal("TR-002", "Owner's rep\nExample Owner LLC", "For approval",
                       remarks=["Return by Friday."])  # fmt: skip
    (page,) = transmittal(ss, sent)
    assert page.view == (0, 0, 215.9, 279.4)  # letter, portrait, for a set in US units
    texts = _texts(page)
    for want in ("TRANSMITTAL", "NO. TR-002", "Owner's rep", "Example Owner LLC", "2026-12-15",
                 "Example Design Group", "B · Issued for permit", "T-501", "Return by Friday.",
                 "SENT BY", "RECEIVED BY", "TR-002 · PAGE 1 OF 1"):  # fmt: skip
        assert want in texts
    assert "T-301" not in texts
    # the chosen purpose's box is crossed: two strokes inside one 3 mm box
    crosses = [it for it, _, _ in page.walk() if isinstance(it, Line) and it.width == 0.35]
    assert len(crosses) == 2
    assert ss.check(transmittal(ss, Transmittal("TR-002", "Owner"))) == []


def test_a4_for_metric_sets_and_more_pages_for_long_lists():
    ss = _set("metric", extra=90)
    pages = transmittal(ss, Transmittal("TR-003", "Owner", remarks=["Remark."] * 3))
    assert pages[0].view == (0, 0, 210.0, 297.0)
    assert len(pages) > 1
    listed = [t for p in pages for t in _texts(p) if t.startswith("T-1")]
    assert len(set(listed)) == 91  # T-101 and the 90 parts, each once
    assert f"TR-003 · PAGE {len(pages)} OF {len(pages)}" in _texts(pages[-1])


def test_purpose_must_be_a_known_one():
    with pytest.raises(TransmittalError, match="No purpose"):
        transmittal(_set(), Transmittal("TR-1", "Owner", "For fun"))
