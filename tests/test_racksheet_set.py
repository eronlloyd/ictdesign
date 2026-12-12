import pytest

from ictdesign.cabling import trace
from ictdesign.cabling.racksheet import rack_set
from ictdesign.draw import Text
from ictdesign.draw.sheets import Project

from .test_racksheet import BUSY, ROW


def test_the_set_has_every_sheet():
    ss = rack_set(trace.load(ROW), project=Project("Row A"))
    assert [s.number for s in ss.ordered()] == ["T-000", "T-001", "T-201", "T-501", "T-601"]
    assert ss.check() == []
    (view,) = ss.sheets[0].views
    assert view.resolved(ss.system).label == "1:5"  # the largest scale that fits ARCH D
    pages = ss.pages()
    assert len(pages) == 5
    texts = {t.text for page in pages for t in page.items if isinstance(t, Text)}
    assert "AD02-42:MPO1 / AD03-42:MPO1" in texts  # the schedule's rows are on the set


def test_the_pdf_has_a_page_per_sheet():
    pytest.importorskip("reportlab")
    data = rack_set(trace.load(ROW)).pdf()
    assert data.startswith(b"%PDF")
    assert b"/Count 5" in data


def test_a_busy_set_reports_and_splits():
    doc = trace.Trace.from_dict(BUSY)
    ss = rack_set(doc, ["AD02", "AD03"], paper="ARCH B", scale="1:20", paths=True)
    t201 = next(s for s in ss.sheets if s.number == "T-201")
    assert any(n.startswith("G-2") for n in t201.notes)  # lanes overflow at 1:20
    assert any(n.startswith("Detail sheets (V-2, V-3): Ports of") for n in t201.notes)
    traces = [v for s in ss.sheets if s.title == "Path traces" for v in s.views]
    assert len(traces) > 6 and len({s.number for s in ss.sheets if s.title == "Path traces"}) >= 2
    quiet = rack_set(doc, ["AD02"], paths=False, scale="1:10")
    assert "Path traces" not in {s.title for s in quiet.sheets}
