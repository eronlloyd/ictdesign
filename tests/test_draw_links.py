"""Hyperlinks: the allowlist, SVG anchors, PDF link annotations and destinations, and the
links construction sets and reference sheets carry (#358)."""

import re

import pytest

from ictdesign.draw import Circle, Drawing, Group, Meta, Rect, Text, to_svg
from ictdesign.draw.links import LinkError, anchor_of, check_anchor, check_href, sheet_link
from ictdesign.draw.sheets import Column, Project, Sheet, SheetSet, Table, View, fold
from ictdesign.draw.store import content_hash, dumps, loads
from ictdesign.draw.transform import Transform


@pytest.mark.parametrize("href", [
    "https://www.ictdesign.dev/", "http://example.com/a?b=c&d=e#f", "HTTPS://EXAMPLE.COM",
    "mailto:someone@example.com", "#T-101", "#A-301", "#page.2_b",
])  # fmt: skip
def test_allowed_links(href):
    assert check_href(href) == href
    assert Meta(href=href).href == href


@pytest.mark.parametrize("href", [
    "javascript:alert(1)", "JavaScript:alert(1)", "data:text/html,<b>x</b>", "file:///etc/passwd",
    "vbscript:x", "docs/guide.html", "/absolute/path", "//example.com", "ftp://example.com",
    "http://", "https:///nohost", "mailto:nobody", "https://exa mple.com", 'https://a.b/"x',
    "https://a.b/<script>", "#", "#-starts-with-dash", "#has space", "#a/b", "#" + "a" * 200,
    "https://a.b/\nx",
])  # fmt: skip
def test_refused_links(href):
    with pytest.raises(LinkError, match="isn't allowed"):
        check_href(href)
    with pytest.raises(LinkError):
        Meta(href=href)


def test_meta_of_takes_href_and_a_link_alone_is_a_meta():
    m = Meta.of("p1", "port", href="#T-101", row="A")
    assert m.href == "#T-101" and m.data == (("row", "A"),)
    assert bool(Meta(href="#x")) and "href='#x'" in repr(Meta(href="#x"))
    assert "href" not in repr(Meta("p1"))


def test_anchors():
    assert check_anchor("T-101") == "T-101" and sheet_link("T-501") == "#T-501"
    assert anchor_of("#T-1") == "T-1" and anchor_of("https://a.b/") == ""
    with pytest.raises(LinkError):
        Drawing(anchor="bad anchor")
    with pytest.raises(LinkError):
        sheet_link("T 101")


def _linked() -> Drawing:
    return Drawing(view=(0, 0, 100, 50), anchor="T-001", title="Index").add(
        Text(10, 10, "Plan", 4, anchor="start", title="Go to the plan",
             meta=Meta(href="#T-101")),
        Rect(10, 20, 30, 10, fill="#cccccc", meta=Meta("site", href="https://www.ictdesign.dev/")),
    )  # fmt: skip


def test_svg_wraps_linked_parts_in_a_and_names_the_page():
    svg = to_svg(_linked())
    assert svg.startswith('<svg viewBox="0 0 100 50" role="img" id="T-001"')
    assert '<a href="#T-101"><text' in svg
    assert '<a href="https://www.ictdesign.dev/"><rect' in svg and 'data-id="site"' in svg
    assert svg.count("<a ") == svg.count("</a>") == 2


def test_svg_escapes_the_link():
    svg = to_svg(Drawing().add(Rect(0, 0, 1, 1, meta=Meta(href="https://a.b/?x=1&y=2"))))
    assert '<a href="https://a.b/?x=1&amp;y=2">' in svg


def test_a_drawing_without_links_is_unchanged():
    d = Drawing().add(Rect(0, 0, 1, 1, meta=Meta("a")))
    assert "<a " not in to_svg(d) and " id=" not in to_svg(d).split(">", 1)[0]
    assert '"href"' not in dumps(d) and '"anchor"' not in dumps(d)


def test_links_and_anchors_are_stored():
    d = _linked()
    back = loads(dumps(d)).drawing
    assert back.anchor == "T-001" and back.items == d.items
    assert content_hash(back) == content_hash(d)


def test_fold_keeps_a_linked_group_linked():
    src = Drawing().add(
        Rect(0, 0, 5, 5),
        Group((Circle(10, 10, 2), Text(10, 10, "A", 1)), title="View A", meta=Meta(href="#A-301")),
    )  # fmt: skip
    out = fold(src, Transform.scale(2), {})
    assert isinstance(out[0], Rect)
    assert isinstance(out[1], Group) and out[1].meta.href == "#A-301"
    assert out[1].title == "View A" and len(out[1].items) == 2
    assert out[1].items[0].r == 4  # folded as before, inside the group


def test_table_rows_link_and_keep_their_links_when_split():
    rows = [(f"T-10{i}", f"Plan {i}") for i in range(1, 7)]
    links = [f"#T-10{i}" for i in range(1, 7)]
    t = Table("Index", [Column("Sheet", 20), Column("Title", 40)], rows, links=links)
    groups = [g for g in t.draw(0, 0) if isinstance(g, Group)]
    assert [g.meta.href for g in groups] == [f"#T-10{i}" for i in range(1, 7)]
    assert groups[0].title == "T-101, Plan 1"
    assert isinstance(groups[0].items[0], Rect)  # the row's box, so the whole row is a target
    parts = t.split(t.height() / 2)
    assert len(parts) > 1
    assert [h for p in parts for h in p.links] == t.links


def _set(**project) -> SheetSet:
    plan = Drawing(view=(0, 0, 10000, 6000)).add(Rect(0, 0, 10000, 6000, stroke="#000"))
    sheets = [Sheet("T-101", "Plan", [View(plan, (40, 40, 400, 300), "1:50", "Plan", "1")]),
              Sheet("T-501", "Details")]  # fmt: skip
    return SheetSet(Project("Demo", firm="Firm", **project), sheets, paper="A3")


def test_sheet_set_pages_are_named_and_the_index_links_to_them():
    ss = _set()
    pages = ss.pages()
    assert [p.anchor for p in pages] == ["T-000", "T-001", "T-101", "T-501"]
    index = ss.index_table()
    assert index.links == ["#T-000", "#T-001", "#T-101", "#T-501"]
    svg = to_svg(pages[1])
    assert all(f'<a href="#{n}">' in svg for n in ("T-101", "T-501"))


def test_project_url_links_the_designer():
    svg = to_svg(_set(url="https://firm.example/").pages()[2])
    assert '<a href="https://firm.example/"><g><title>Firm</title>' in svg


reportlab = pytest.importorskip("reportlab")


def _annots(pdf: bytes) -> list[bytes]:
    objects = re.findall(rb"\d+ 0 obj\n(.*?)\nendobj", pdf, re.S)
    return [o for o in objects if b"/Subtype /Link" in o]


def test_pdf_link_annotations_and_destinations():
    from ictdesign.draw.pdf import pdf_pages

    plan = Drawing(view=(0, 0, 100, 50), anchor="T-101", title="Plan").add(
        Group((Rect(5, 5, 20, 10), Text(15, 10, "Back", 3)), title="Back to the index",
              meta=Meta(href="#T-001")))  # fmt: skip
    pdf = pdf_pages([_linked(), plan], invariant=True)
    annots = _annots(pdf)
    assert len(annots) == 3
    assert sum(b"/URI (https://www.ictdesign.dev/)" in a for a in annots) == 1
    assert sum(b"/Dest [" in a for a in annots) == 2
    assert b"/Contents (Go to the plan)" in pdf and b"/Contents (Back to the index)" in pdf
    rect = re.search(rb"/Rect \[ ([\d. ]+) \]", next(a for a in annots if b"/URI" in a))
    x0, y0, x1, y1 = (float(v) for v in rect.group(1).split())
    k = 72 / 25.4  # the rectangle 10..40 mm across and 20..30 mm down, on a 50 mm page
    assert (x0, x1) == pytest.approx((10 * k, 40 * k), abs=0.01)
    assert (y0, y1) == pytest.approx(((50 - 30) * k, (50 - 20) * k), abs=0.01)
    assert pdf == pdf_pages([_linked(), plan], invariant=True)  # byte-reproducible


def test_pdf_leaves_out_links_to_anchors_it_doesnt_have():
    from ictdesign.draw.pdf import pdf_file, pdf_pages

    pdf = pdf_pages([_linked()], invariant=True)  # #T-101 isn't in this document
    assert [b"/URI" in a for a in _annots(pdf)] == [True]
    assert len(_annots(pdf_file(_linked()))) == 1


def test_pdf_without_links_has_no_annotations_or_outline():
    from ictdesign.draw.pdf import pdf_pages

    pdf = pdf_pages([Drawing().add(Rect(0, 0, 10, 10, fill="#000"))], invariant=True)
    assert b"/Annot" not in pdf and b"/Outlines" not in pdf


def test_pdf_pages_refuses_two_pages_with_one_anchor():
    from ictdesign.draw.pdf import pdf_pages

    with pytest.raises(LinkError, match="Two pages"):
        pdf_pages([Drawing(anchor="A"), Drawing(anchor="A")])


def test_pdf_outline_of_the_pages():
    from ictdesign.draw.pdf import pdf_pages

    pdf = pdf_pages([Drawing(title="One"), Drawing(title="Two", anchor="two")], invariant=True,
                    outline=True)  # fmt: skip
    assert b"/Type /Outlines" in pdf and b"/PageMode /UseOutlines" in pdf
    assert b"/Title (One)" in pdf and b"/Title (Two)" in pdf


def test_sheet_set_pdf_jumps_from_the_index_to_each_sheet():
    pdf = _set().pdf()
    dests = _annots(pdf)
    # the cover's index and the index sheet's, four rows each
    assert sum(b"/Dest [" in a for a in dests) == 8
    assert b"/Contents (T-501, Details)" in pdf and b"/Type /Outlines" in pdf


def test_floor_plan_bubbles_link_to_their_sheet():
    from ictdesign.spaces.floor_plan import _bubble

    d = Drawing()
    _bubble(d, 0, 0, "A", "A-301", (1, 0))
    _bubble(d, 0, 0, "B", "", (1, 0))
    assert isinstance(d.items[0], Group) and d.items[0].meta.href == "#A-301"
    assert not isinstance(d.items[1], Group)


def test_reference_sheet_footer_links_to_the_site():
    from ictdesign.refsheets import sheet
    from ictdesign.refsheets.layout import CREDIT_URL

    s = sheet("rj45-pinouts")
    assert f'<a href="{CREDIT_URL}">' in s.svg().decode()
    assert f"/URI ({CREDIT_URL})".encode() in s.pdf()
