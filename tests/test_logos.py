"""Logos (draw.logos): what read_logo draws and refuses, and the logo in a sheet's title block."""

import pytest

from ictdesign.draw import Drawing
from ictdesign.draw.logos import LogoError, ictdesign_logo, read_logo
from ictdesign.draw.shapes import Polygon, Polyline
from ictdesign.draw.sheets import PAPER, Project, Sheet, SheetSet
from ictdesign.draw.svg import svg_file

RED = '<path fill="#a00" d="M0 0H30V10H0Z"/>'


def logo(body: str, view: str = "0 0 30 10") -> Drawing:
    return read_logo(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view}">{body}</svg>')


def area(ring) -> float:
    return abs(sum(a[0] * b[1] - b[0] * a[1]
                   for a, b in zip(ring, [*ring[1:], ring[0]], strict=True))) / 2  # fmt: skip


def page(project: Project, paper: str = "ARCH D") -> str:
    ss = SheetSet(project, [Sheet("T-101", "Plan")], paper, cover=False, index_number="")
    assert not ss.check()
    return svg_file(ss.pages()[0]).decode()


@pytest.mark.parametrize(("body", "expected"), [
    (RED, 300.0),
    ('<rect x="1" y="1" width="8" height="8"/>', 64.0),
    ('<circle cx="5" cy="5" r="4"/>', 50.27),
    ('<ellipse cx="9" cy="5" rx="8" ry="4"/>', 100.53),
    ('<polygon points="0,0 10,0 10,10"/>', 50.0),
    ('<g transform="translate(5 0) scale(2)"><rect width="4" height="4"/></g>', 64.0),
    ('<path d="M1 5A4 4 0 1 1 9 5A4 4 0 1 1 1 5Z"/>', 50.27),
    # a hole: the bridge into it has no width, so the area is exact
    ('<path fill-rule="evenodd" d="M0 0H10V10H0ZM2 2H8V8H2Z"/>', 64.0),
    ('<path d="M0 0H10V10H0ZM2 2V8H8V2Z"/>', 64.0),
])  # fmt: skip
def test_fills_have_their_area(body, expected):
    (shape,) = logo(body).items
    assert isinstance(shape, Polygon)
    assert area(shape.points) == pytest.approx(expected, rel=0.005)


def test_stroke_is_a_line():
    (line,) = logo('<path fill="none" stroke="#1b64be" stroke-width="2" d="M0 0H10V5"/>').items
    assert isinstance(line, Polyline)
    assert (line.stroke, line.width) == ("#1b64be", 2.0)


@pytest.mark.parametrize("body", [
    "<text>Firm</text>",
    '<image href="logo.png"/>',
    '<path fill="url(#g)" d="M0 0H1V1Z"/>',
    "<style>path{fill:red}</style>" + RED,
    '<g opacity="0.5">' + RED + "</g>",
    "",
])  # fmt: skip
def test_refuses_what_it_cannot_draw(body):
    with pytest.raises(LogoError):
        logo(body)


def test_refuses_entities_and_unknown_endings():
    with pytest.raises(LogoError):
        read_logo('<!DOCTYPE svg [<!ENTITY a "b">]><svg viewBox="0 0 1 1">&a;</svg>')
    with pytest.raises(LogoError):
        ictdesign_logo("shop")


def test_endings_only_get_longer():
    widths = [ictdesign_logo(e).view[2] for e in ("", "dev", "tools", "training")]
    assert widths == sorted(widths)


def test_dark_logo_has_no_dark_ink():
    fills = {it.fill for it in ictdesign_logo(dark=True).items}
    assert fills == {"#ffffff", "#6aaef5"}


def test_reads_a_file(tmp_path):
    path = tmp_path / "ours.svg"
    path.write_text(f'<svg viewBox="0 0 30 10">{RED}</svg>')
    assert read_logo(path).view == read_logo(str(path)).view == (0, 0, 30, 10)


def test_ictdesign_logo_is_the_example_until_there_is_a_firm():
    ours = "#1b64be"
    assert ours in page(Project("Example"))
    assert ours not in page(Project("Example", firm="Example Design Group"))
    assert ours in page(Project("Example", firm="Example Design Group", logo=ictdesign_logo()))
    assert ours not in page(Project("Example", logo=False))


def test_a_firms_own_logo_replaces_it():
    out = page(Project("Example", firm="Example Design Group", logo=logo(RED)))
    assert "#1b64be" not in out
    assert "#aa0000" in out


@pytest.mark.parametrize("paper", PAPER)
@pytest.mark.parametrize("shape", ["0 0 400 20", "0 0 20 400"])
def test_a_wide_or_tall_logo_stays_in_the_title_block(paper, shape):
    w, h = (float(v) for v in shape.split()[2:])
    mark = logo(f'<rect width="{w}" height="{h}" fill="#a00"/>', shape)
    project = Project("Example", firm="Example Design Group", logo=mark)
    ss = SheetSet(project, [Sheet("T-101", "Plan")], paper, cover=False, index_number="")
    assert not ss.check()


def test_dxf_fills_the_logo_in_its_colors(tmp_path):
    ezdxf = pytest.importorskip("ezdxf")
    from ictdesign.draw.dxf import to_dxf

    ss = SheetSet(Project("Example"), [Sheet("T-101", "Plan")], cover=False, index_number="")
    path = tmp_path / "sheet.dxf"
    path.write_bytes(to_dxf(ss.pages()[0]))
    doc = ezdxf.readfile(path)
    assert not doc.audit().errors
    hatches = doc.modelspace().query("HATCH")
    assert {tuple(h.rgb) for h in hatches} == {(27, 100, 190), (14, 42, 71)}
