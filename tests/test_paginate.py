"""Spreading a long drawing over pages at a set scale (draw.paginate, #918)."""

import itertools
import math
from dataclasses import replace

import pytest

from ictdesign.cabling.assemblies import (
    AssemblyError,
    assembly,
    assembly_drawing,
    assembly_pages,
)
from ictdesign.cabling.build import parse
from ictdesign.cabling.channels import Channel, Equipment, Part, channel_drawing, channel_pages
from ictdesign.draw import Drawing, Line, Rect, Text, svg_file
from ictdesign.draw.drawing import shape_bounds, walk
from ictdesign.draw.paginate import (
    PaginateError,
    cut_spans,
    fit_problems,
    keep_spans,
    page_size,
    paginate,
    plan,
)
from ictdesign.draw.shapes import Dim, Group
from ictdesign.draw.sheets import Paper, Project, Sheet, SheetSet, View, fold
from ictdesign.draw.transform import Transform
from ictdesign.precision import COINCIDENT_MM


def long_channel(link_m: float = 60.0) -> Channel:
    cord = assembly("lc-lc-duplex-os2-3m")
    link = replace(cord, name=f"Backbone, OS2, {link_m:g} m", length=link_m)
    return Channel(
        (
            Equipment("Switch A", "lc", ports=2),
            cord,
            Part("lc-adapter", panel="1MC.AA01-40"),
            link,
            Part("lc-adapter", panel="2TR.AB01-40"),
            cord,
            Equipment("Switch B", "lc", ports=2),
        ),
        name="MDF to TR 2",
    )


def strip_drawing(width_mm: float = 1000.0) -> Drawing:
    """A long line with a box and a label part way, which no cut may go through."""
    d = Drawing(view=(0.0, -10.0, width_mm, 20.0), title="Run")
    d.add(Line(0, 0, width_mm, 0))
    d.add(Rect(380, -5, 40, 10))
    d.add(Text(700, -7, "Label in the way", 3.0))
    return d


def test_page_size_turns_the_paper_and_knows_us_names():
    assert page_size("letter")[:2] == (279.4, 215.9)
    assert page_size("letter", "portrait")[:2] == (215.9, 279.4)
    assert page_size("tabloid")[2].name == "ANSI B"
    assert page_size("A3", "portrait")[:2] == (297.0, 420.0)
    with pytest.raises(PaginateError, match="orientation"):
        page_size("A4", "sideways")
    with pytest.raises(PaginateError, match="letter"):
        page_size("napkin")


def test_cuts_avoid_kept_spans_and_cover_the_drawing():
    spans = cut_spans(0, 1000, 400, keep=[(380, 420), (650, 700)], overlap=6)
    assert spans[0][0] == 0 and spans[-1][1] == 1000
    for (_, cut), (start, _) in itertools.pairwise(spans):
        assert not any(a < cut < b for a, b in [(380, 420), (650, 700)])
        assert start <= cut  # each strip reaches back to where the last was cut
    assert all(b - a <= 400 + 1e-6 for a, b in spans)


def test_cuts_are_the_fewest_then_even():
    spans = cut_spans(0, 1000, 400, overlap=0)
    assert len(spans) == 3
    lengths = [b - a for a, b in spans]
    assert max(lengths) - min(lengths) < 1.0  # 333 each, not 400, 400, 200


def test_a_kept_span_wider_than_a_strip_is_an_error():
    with pytest.raises(PaginateError, match="wider than a strip"):
        cut_spans(0, 1000, 300, keep=[(100, 500)])
    with pytest.raises(PaginateError, match="overlap"):
        cut_spans(0, 1000, 5, overlap=6)


def test_keep_spans_keep_small_shapes_and_labels_but_not_long_lines():
    spans = keep_spans(strip_drawing(), 250)
    assert any(a <= 380 and b >= 420 for a, b in spans)  # the box
    assert any(a <= 690 and b >= 710 for a, b in spans)  # the label, centered on 700
    assert not any(a <= 100 <= b for a, b in spans)  # the line is free to cut


def test_pages_carry_the_drawing_at_scale_with_paired_marks():
    d = strip_drawing()
    pages = paginate(d, "letter", scale_label="1:1")
    pl = plan(d, "letter")
    assert len(pages) == pl.pages == 2  # five strips, four rows to a page
    assert len(pl.strips) == 5
    for n, page in enumerate(pages, 1):
        assert page.view == (0.0, 0.0, 279.4, 215.9)
        assert page.anchor == f"page-{n}"
        assert page.title == f"Run, {n} of {len(pages)}"
        strips = [it for it in page.items if isinstance(it, Group) and it.clip]
        assert all(g.transform.a == 1.0 for g in strips)  # the drawing's scale is kept
    marks = [it for p in pages for it in p.items if getattr(it.meta, "kind", "") == "match-line"]
    letters = [dict(m.meta.data)["letter"] for m in marks]
    assert len(marks) == 2 * (len(pl.strips) - 1)
    assert all(letters.count(x) == 2 for x in set(letters))  # each cut marked on both sides
    # each mark links to the page its partner is on
    last = [m for m in marks if dict(m.meta.data)["letter"] == "D"]  # across the page break
    assert {m.meta.href for m in last} == {"#page-1", "#page-2"}
    same = [m for m in marks if dict(m.meta.data)["letter"] == "A"]  # rows on one page
    assert {m.meta.href for m in same} == {""}


def test_a_portrait_page_wraps_strips_into_rows():
    d = strip_drawing(2000)
    landscape, portrait = plan(d, "tabloid"), plan(d, "tabloid", orientation="portrait")
    assert landscape.rows > 1 and portrait.rows > landscape.rows
    rows = {s.row for s in portrait.strips}
    assert rows == set(range(portrait.rows)) or portrait.pages == 1
    page = paginate(d, "tabloid", orientation="portrait")[0]
    words = [t.text for g in page.items if isinstance(g, Group) for t in g.items
             if isinstance(t, Text)]  # fmt: skip
    assert "continues below" in words


def test_too_tall_a_drawing_says_what_to_change():
    d = Drawing(view=(0.0, 0.0, 1000.0, 400.0))
    d.add(Line(0, 0, 1000, 400))
    with pytest.raises(PaginateError, match="smaller scale"):
        paginate(d, "letter")
    assert len(paginate(d, "letter", scale=0.2)) == 1  # small enough to fit on one


def test_the_same_drawing_gives_the_same_pages():
    a = [svg_file(p) for p in paginate(strip_drawing(), "letter")]
    b = [svg_file(p) for p in paginate(strip_drawing(), "letter")]
    assert a == b


def test_channel_pages_draw_cable_at_its_length_and_cut_only_cable():
    ch = long_channel(60)
    pages = channel_pages(ch, "letter", scale=10, coil_over_m=math.inf)  # nothing coiled
    assert len(pages) == 5
    assert pages[0].title == "MDF to TR 2, 1 of 5"
    # the mark at each cut names how far along the channel it is, and they climb
    words = [t.text for p in pages for g in p.items if isinstance(g, Group)
             and g.meta.kind == "match-line" for t in g.items if isinstance(t, Text)
             and "continues on" in t.text]  # fmt: skip
    meters = [float(w.split("at ")[1].split(" m on ")[0]) for w in words]
    assert all(w.endswith(" on Backbone, OS2, 60 m") for w in words)  # the cable it cuts
    assert len(meters) == 4 and meters == sorted(meters)
    assert 3 < meters[0] < meters[-1] < 63  # every cut is along the 60 m backbone


def walk_texts(d: Drawing) -> list[Text]:
    return [s for s, *_ in walk(d.items) if isinstance(s, Text)]


def test_long_runs_are_coiled_down_to_a_drawn_length():
    """By default a run over 15 m shows 15 m and coils the rest, so the 60 m channel takes
    3 letter pages, not 5, and the page says so."""
    pages = channel_pages(long_channel(60), "letter", scale=10)
    assert len(pages) == 3
    assert "45 m coiled" in [t.text for t in walk_texts(pages[1])]
    assert any("runs over 15 m coiled" in t.text for t in walk_texts(pages[0]))


def test_short_cords_are_drawn_at_least_their_minimum():
    """A 2 m pigtail at 1:200 would be 10 mm, too short to hold its labels: it is drawn
    40 mm, and the cuts still name true distances along the channel."""
    from ictdesign.cabling.channels import _channel_drawing

    runs: list = []
    _channel_drawing(pon_channel(), 5.0, 15.0, "cables", None, "", None, runs, 40.0)
    pigtail = [r for r in runs if r[4] == "Pigtail"]
    assert pigtail and all(x1 - x0 >= 40.0 - COINCIDENT_MM for x0, x1, *_ in pigtail)
    assert all(m1 - m0 == pytest.approx(2.0, abs=0.2) for _, _, m0, m1, _ in pigtail)


def test_channel_running_length_matches_the_scale():
    """Hand check: at 1:100 the backbone starts 3.044 m along (cord and adapter) plus its
    LC plug, so 100 mm further along the drawing is 10 m further along the channel."""
    ch = long_channel(60)
    runs: list = []
    from ictdesign.cabling.channels import _channel_drawing

    _channel_drawing(ch, 10.0, math.inf, "cables", None, "", None, runs, 0.0)
    x0, x1, m0, m1, name = runs[1]
    assert name == "Backbone, OS2, 60 m"
    assert m1 - m0 == pytest.approx((x1 - x0) / 10.0)
    assert 3.02 < m0 < 3.1
    assert m1 - m0 == pytest.approx(60 - 2 * (runs[1][0] - x0) / 1000, abs=0.2)


def test_channel_drawing_itself_is_unchanged():
    d = channel_drawing(long_channel(60))
    words = [t.text for t in d.items if isinstance(t, Text)]
    assert "Not to scale" in words and any("coiled" in w for w in words)


def test_a_long_assembly_alone_spreads_over_pages():
    b = replace(assembly("mpo8-lc-breakout-os2-5m"), name="Breakout, 40 m", length=40)
    pages = channel_pages(Channel((b,), name=b.name), "tabloid", orientation="portrait",
                          scale=10)  # fmt: skip
    assert len(pages) == 2
    with pytest.raises(PaginateError, match="tall"):
        channel_pages(Channel((b,), name=b.name), "letter", scale=10)


def pon_channel() -> Channel:
    from ictdesign.cabling.assemblies import End
    from ictdesign.cabling.channels import Bulk

    return Channel(
        (
            Equipment("OLT", "sc", polish="apc"),
            Bulk("Pigtail", "smf-os2", 2, a=End("sc", "apc")),
            Part("fusion-splice-40", tray="OLT FDP, tray 1"),
            Bulk("Feeder", "smf-os2", 120, outside_plant=True),
            Part("fusion-splice-40", tray="Hub closure HC-2, tray 3"),
            Bulk("Pigtail", "smf-os2", 2, b=End("sc", "apc")),
            Part("plc-splitter-1x8", port=3),
            Bulk("Distribution", "smf-os2", 60, a=End("sc", "apc")),
            Part("fusion-splice-40", tray="Terminal T-14, tray 1"),
            Bulk("Drop pigtail", "smf-os2", 3, b=End("sc", "apc")),
            Equipment("ONT", "sc", polish="apc"),
        ),
        name="OLT to ONT",
    )


def test_splice_trays_are_drawn_round_their_splices():
    ch = pon_channel()
    assert ch.problems() == []
    d = channel_drawing(ch)
    trays = [it for it in d.items if getattr(it, "style", "") == "splice-tray"]
    assert len(trays) == 3
    words = {t.text for t in d.items if isinstance(t, Text)}
    assert {"OLT FDP, tray 1", "Hub closure HC-2, tray 3", "Terminal T-14, tray 1"} <= words


def test_a_tray_on_a_part_that_is_not_a_splice_is_a_problem():
    ch = Channel((LC_CORD, Part("lc-adapter", tray="Tray 1"), LC_CORD))
    assert [p.kind for p in ch.problems()] == ["splice"]


def test_a_busy_channel_is_cut_only_along_cable():
    """Splices in trays, pigtails and a splitter: every cut falls on a feeder, distribution
    or drop cable, never on a part or a pigtail, which is drawn longer than its scale."""
    pages = channel_pages(pon_channel(), "tabloid", scale=5)
    words = [t.text for p in pages for g in p.items if isinstance(g, Group)
             and g.meta.kind == "match-line" for t in g.items if isinstance(t, Text)
             and t.text.startswith("continues ")]  # fmt: skip
    assert len(pages) == 3 and len(words) == 2
    assert all(w.endswith((" on Feeder", " on Distribution")) for w in words)


LC_CORD = assembly("lc-lc-duplex-om4-2m")


def test_a_splitter_names_the_port_this_channel_takes():
    """The traced port is labeled at the splitter's face, like a splice's tray; all eight
    outputs are drawn 1:1, the other seven with short tails grouped as other channels."""
    from ictdesign.draw.shapes import Use

    d = channel_drawing(pon_channel())
    words = {t.text for t in d.items if isinstance(t, Text)}
    assert {"Port 3", "Ports 1–2: other channels", "Ports 4–8: other channels"} <= words
    (splitter,) = [u for u in d.items if isinstance(u, Use) and "splitter" in u.component.title]
    ports = [r for r in splitter.component.items
             if isinstance(r, Rect) and r.style.startswith("adapter")]  # fmt: skip
    assert len(ports) == 9  # its one input and eight outputs
    assert len({round(r.y, 3) for r in ports}) == 8


def test_a_port_the_part_does_not_have_is_a_problem():
    ch = Channel((LC_CORD, Part("lc-adapter", port=2), LC_CORD))
    assert [p.kind for p in ch.problems()] == ["count"]
    over = replace(pon_channel(), items=tuple(
        replace(it, port=9) if isinstance(it, Part) and it.port else it
        for it in pon_channel().items))  # fmt: skip
    assert "count" in [p.kind for p in over.problems()]


def test_the_key_numbers_each_page():
    pages = channel_pages(pon_channel(), "tabloid", scale=5)
    for p in pages:
        numbers = [t for t in p.items if isinstance(t, Text) and t.title.startswith("Page ")]
        assert [t.text for t in numbers] == ["1", "2", "3"]
        assert [t.style for t in numbers].count("page-key-number") == 1  # this page's


def test_a_pigtail_is_drawn_as_its_colored_buffer():
    """A short fiber with a plug on one end is a pigtail: its 900 µm buffer in its TIA-598
    color (Blue by default), named in its label; a long one is a cable."""
    from ictdesign.cabling.assemblies import End
    from ictdesign.cabling.channels import Bulk

    d = channel_drawing(pon_channel())
    words = {t.text for t in d.items if isinstance(t, Text)}
    assert "Pigtail · Blue 900 µm buffer" in words
    assert "Distribution" in words  # 60 m with one plug: a cable, not a pigtail
    orange = Bulk("Pigtail", "smf-os2", 2, a=End("sc", "apc"), color="Orange")
    ch = Channel((Equipment("OLT", "sc", polish="apc"), orange,
                  Part("fusion-splice-40"), Bulk("Feeder", "smf-os2", 50)))  # fmt: skip
    assert ch.problems() == []
    lines = [it for it in channel_drawing(ch).items if isinstance(it, Line)]
    assert any(it.style == "buffer-orange" for it in lines)
    bad = replace(ch, items=(ch.items[0], replace(orange, color="Teal"), *ch.items[2:]))
    assert [p.kind for p in bad.problems()] == ["color"]


def test_a_cassette_names_the_duplex_port_this_channel_takes():
    cord = assembly("lc-lc-duplex-om4-2m")
    trunk = replace(assembly("mpo12-trunk-om4-15m"), name="Trunk", length=20)
    ch = Channel((Equipment("Spine", "lc", ports=2), cord,
                  Part("cassette-mpo12-lc12", port=4), trunk))  # fmt: skip
    words = {t.text for t in channel_drawing(ch).items if isinstance(t, Text)}
    assert {"Port 4", "Ports 1–3: other channels", "Ports 5–6: other channels"} <= words
    too_far = replace(ch, items=(*ch.items[:2], Part("cassette-mpo12-lc12", port=7), trunk))
    assert "count" in [p.kind for p in too_far.problems()]


def _boxes(page: Drawing) -> dict[str, tuple[float, float, float, float]]:
    """The words of a page's match lines, each with its box."""
    out = {}
    for item in page.items:
        if isinstance(item, Group) and item.title.startswith("Match line"):
            [words] = [t for t in item.items if isinstance(t, Text) and len(t.text) > 1]
            out[words.text] = shape_bounds(words, Transform(), 2.4)
    return out


@pytest.mark.parametrize(
    ("paper", "orientation"), [("letter", "landscape"), ("tabloid", "portrait")]
)
def test_match_line_words_never_print_over_each_other(paper, orientation):
    """A coiled backbone alone on a short strip has words from both its match lines (#1090)."""
    channel = long_channel(120.0)
    for page in channel_pages(channel, paper, orientation=orientation, scale=10):
        for (a, box_a), (b, box_b) in itertools.combinations(_boxes(page).items(), 2):
            across = min(box_a[2], box_b[2]) - max(box_a[0], box_b[0])
            down = min(box_a[3], box_b[3]) - max(box_a[1], box_b[1])
            assert across <= 0 or down <= 0, f"{a!r} over {b!r}"


def test_words_wider_than_their_strip_stay_on_the_page():
    d = Drawing(view=(0.0, 0.0, 490.0, 20.0), title="Run")
    d.add(Line(0, 10, 490, 10))
    keep = [(0, 230), (260, 490)]  # leaves a short strip between two long ones
    pages = paginate(d, "letter", keep=keep, at=lambda x: f"{x:.0f} mm along a very long run name")
    for page in pages:
        for words, (x0, _, x1, _) in _boxes(page).items():
            assert 0 < x0 < x1 < page.view[2], words


def test_the_loss_table_clears_the_channel_dimension():
    d = channel_pages(long_channel(), "letter", scale=10, wavelength_nm=1310)[0]
    [body] = [g for g in d.items if isinstance(g, Group) and g.clip]
    [head] = [t for t in body.items if isinstance(t, Text) and t.text.startswith("Loss at")]
    dims = [i for i in body.items if isinstance(i, Dim) and i.text.startswith("Channel")]
    assert dims[0].y1 - dims[0].offset < shape_bounds(head, Transform(), 2.6)[1]


TRUNK = replace(assembly("lc-lc-duplex-os2-3m"), name="Trunk", length=40)
BREAKOUT = replace(assembly("mpo8-lc-breakout-os2-5m"), name="Breakout", length=40)
HYBRID = parse("2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 12 AWG Cu stranded, 30 m, type B")


def _strips(pages) -> list[tuple[Group, float, float]]:
    """Each page's piece of the drawing, and the span of the drawing it shows."""
    bodies = [g for p in pages for g in p.items if isinstance(g, Group) and g.clip]
    return [(g, g.clip[0], g.clip[0] + g.clip[2]) for g in bodies]


@pytest.mark.parametrize("asm", [TRUNK, BREAKOUT, HYBRID], ids=["trunk", "breakout", "hybrid"])
def test_assembly_pages_never_cut_a_coil(asm):
    pages = assembly_pages(asm, "tabloid", orientation="portrait", scale=20)
    assert len(pages) > 1
    strips = _strips(pages)
    cuts = [x1 for _, _, x1 in strips[:-1]]
    # the coil is what rises off the cable's line, in the cable's own style
    style = "jacket" if asm.power else "cable"
    [cable] = [
        i for i in strips[0][0].items if getattr(i, "style", "") == style and i.title
    ]  # the cable itself carries the assembly's line as its title
    level = cable.points[0][1]
    off = [x for x, y in cable.points if abs(y - level) > 0.01]
    assert off, "a 30 m cable is coiled"
    assert not [c for c in cuts if min(off) < c < max(off)]


def test_assembly_pages_say_how_far_along_the_cable_a_cut_is():
    pages = assembly_pages(TRUNK, "tabloid", scale=20)
    (body, _, x1), *_ = _strips(pages)
    [cable] = [i for i in body.items if getattr(i, "style", "") == "cable" and i.title]
    [mark] = [g for g in pages[0].items if isinstance(g, Group) and "Match line" in g.title]
    said_m = float(mark.title.split(", at ")[1].split(" m")[0])
    boots = [i for i in body.items if getattr(i, "style", "") == "cable"]
    start = min(x for i in boots for x, _ in i.points)
    assert said_m == pytest.approx((x1 - start) / 20, abs=0.01)
    assert cable.points[0][0] > start  # its two cords come first


def test_an_assembly_that_fits_is_one_page():
    [page] = assembly_pages(replace(TRUNK, length=2), "tabloid")
    assert not [g for g in page.items if isinstance(g, Group) and "Match line" in g.title]


def test_assembly_pages_leave_the_plain_drawing_alone():
    assembly_pages(TRUNK, "tabloid", scale=20)
    assert "Cable length not to scale" in assembly_drawing(TRUNK).desc


@pytest.mark.parametrize("bad", [{"scale": 0}, {"coil_over_m": 0}, {"detail": "fancy"}])
def test_assembly_pages_refuse_input_they_cannot_use(bad):
    with pytest.raises(AssemblyError):
        assembly_pages(TRUNK, "tabloid", **bad)


def test_fit_warns_when_text_prints_too_small():
    d = Drawing(view=(0, 0, 900, 40)).add(Text(20, 20, "Panel A", 3.0))
    [problem] = fit_problems(d, "letter")
    assert (problem.kind, problem.severity) == ("small-text", "warning")
    assert "ANSI D" in problem.message  # the smallest of the same series that would do
    assert fit_problems(d, "ANSI D") == []
    assert "A2" in fit_problems(d, "A4")[0].message
    assert fit_problems(d, "letter", min_text_mm=0.5) == []
    assert fit_problems(Drawing(view=(0, 0, 9000, 40)).add(Line(0, 0, 9000, 0))) == []


def test_fit_does_not_blame_small_text_on_the_paper_when_no_paper_helps():
    d = Drawing(view=(0, 0, 90000, 40)).add(Text(20, 20, "Panel A", 3.0))
    assert "use " not in fit_problems(d)[0].message


def test_pages_on_a_sheet_set_name_and_link_their_sheets():
    ss = SheetSet(Project("Backbone"), [], paper="ANSI C", cover=False)
    x, y, w, h = ss.area
    room = Paper("sheet area", w, h, (0, 0, 0, 0))
    pages = assembly_pages(TRUNK, room, scale=30, sheets=["T-601", "T-602"])
    ss.sheets = [
        Sheet(p.anchor, "Trunk", views=[View(p, (x, y, w, h), scale="1:1")]) for p in pages
    ]
    assert ss.check() == []
    first = ss.pages()[1]
    marks = [g for g in first.items if isinstance(g, Group)]
    found = [i for g in marks for i in g.items if isinstance(i, Group) and i.meta.href == "#T-602"]
    assert found and "continues on T-602" in found[0].title
    with pytest.raises(PaginateError, match="names 1"):
        assembly_pages(TRUNK, room, scale=30, sheets=["T-601"])


def test_a_clipped_group_stays_clipped_on_a_sheet():
    inner = Group((Line(0, 0, 100, 0),), Transform(2, 0, 0, 2, 10, 0), clip=(0, -5, 20, 10))
    outer = Group((inner,), clip=(0, -5, 40, 10))
    [placed] = fold(Drawing().add(outer), Transform(1, 0, 0, 1, 5, 5), {})
    assert placed.clip == (15.0, 0.0, 30.0, 10.0)  # what both clips show, on the sheet
