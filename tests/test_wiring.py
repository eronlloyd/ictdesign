"""Terminal strips, point-to-point conductors and boards (schematic.wiring, #419)."""

import pytest

from ictdesign.schematic import Schematic, SchematicError
from ictdesign.schematic.wiring import Conductor, TerminalStrip, board, conductor_colors


def door() -> tuple[Schematic, TerminalStrip, TerminalStrip]:
    with Schematic(title="Door") as d:
        ps = d.add(TerminalStrip("PS-1", ("+12V", "-12V")).at((0, 0)))
        lock = d.add(TerminalStrip("DR-1", ("LOCK+", "LOCK-"), side="west").at((60, 0)))
    return d, ps, lock


def test_terminals_are_numbered_with_a_landing_on_each_side():
    _, ps, lock = door()
    assert list(ps.numbers) == [1, 2]
    assert ps.t1 == ps.terminal(1) == ps.t1e and ps.t1w[0] == ps.nw[0]
    assert lock.t1 == lock.t1w  # a west strip lands on its west side
    assert ps.t2[1] - ps.t1[1] == pytest.approx(4.5)  # the pitch: 1.8 × 2.5 mm, rounded up
    assert ps.terminal(2, "west") == ps.t2w
    with pytest.raises(SchematicError, match="1 to 2, not 3"):
        ps.terminal(3)


def test_numbering_starts_where_told_and_counts_work():
    with Schematic() as d:
        tb = d.add(TerminalStrip("TB-2", 3, first=11))
    assert list(tb.numbers) == [11, 12, 13]
    assert {"t11", "t13w", "t13e"} <= set(tb.anchors)
    svg = d.to_svg()
    assert all(f">{n}</text>" in svg for n in (11, 12, 13)) and ">TB-2</text>" in svg


@pytest.mark.parametrize("bad", [0, ()])
def test_a_strip_needs_a_terminal(bad):
    with pytest.raises(SchematicError, match="one terminal or more"):
        TerminalStrip("TB", bad)


def test_a_strip_lands_east_or_west():
    with pytest.raises(SchematicError, match="east or west"):
        TerminalStrip("TB", 2, side="north")


def test_a_conductor_runs_across_down_and_across_labeled_at_both_ends():
    d, ps, lock = door()
    c = d.add(Conductor(ps.t1, lock.t2, "RD", 18))
    (x0, y0), (x1, y1) = ps.t1, lock.t2
    mid = (x0 + x1) / 2
    assert c.points == [(x0, y0), (mid, y0), (mid, y1), (x1, y1)]
    assert c.data == {"color": "RD", "gauge_awg": 18}
    tags = [t for t in c.placed.labels if t.text == "RD 18"]
    assert [t.anchor for t in tags] == ["start", "end"]  # on the run, beside each landing
    straight = d.add(Conductor(ps.t2, lock.t2, "BK", 18))
    assert straight.points == [ps.t2, lock.t2]  # level landings: one straight run


def test_a_conductor_is_drawn_in_its_color_round_a_dark_core():
    d, ps, lock = door()
    d.add(Conductor(ps.t1, lock.t1, "wh/bu", 22, via_x=20))
    svg = d.to_svg()
    assert 'stroke="#ffffff"' in svg and 'stroke="#1c64d1"' in svg and 'stroke="#1a1a1a"' in svg
    assert ">WH/BU 22</text>" in svg


@pytest.mark.parametrize("color", ["XX", "RD/BK/WH", "red"])
def test_an_unknown_color_is_an_error(color):
    with pytest.raises(SchematicError, match="IEC 60757"):
        Conductor((0, 0), (10, 0), color)


def test_a_gauge_is_positive():
    with pytest.raises(SchematicError, match="AWG"):
        Conductor((0, 0), (10, 0), "RD", 0)


def test_the_colors_are_the_iec_codes():
    colors = conductor_colors()
    assert len(colors) == 12 and colors["BU"] == "blue" and colors["VT"] == "violet"


def test_a_board_goes_round_its_strips_and_under_them():
    d, ps, _ = door()
    here = d.here
    b = board(d, "PS-1 power supply", [ps])
    assert d.elements.index(b) < d.elements.index(ps)  # drawn first, under the strip
    assert d.here == here
    assert b.nw[0] < ps.nw[0] and b.se[0] > ps.se[0] and b.nw[1] < ps.nw[1] - 4
    assert "PS-1 power supply" in d.to_svg()
    with pytest.raises(SchematicError, match="placed"):
        board(d, "x", [TerminalStrip()])


def test_pdf_and_dxf_draw_it():
    d, ps, lock = door()
    d.add(Conductor(ps.t1, lock.t2, "RD", 18))
    pytest.importorskip("ezdxf")
    import io

    import ezdxf

    doc = ezdxf.read(io.StringIO(d.to_dxf().decode()))
    texts = {e.dxf.text for e in doc.modelspace().query("TEXT MTEXT")}
    assert {"PS-1", "LOCK+", "RD 18", "1", "2"} <= texts
    pytest.importorskip("reportlab")
    assert d.pdf_file().startswith(b"%PDF")
