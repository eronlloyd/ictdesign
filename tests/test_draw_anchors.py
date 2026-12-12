"""Ports as connection points (``draw.anchors``, #308): anchors and slots placed with their
parts, written as data in SVG and left out of other outputs, and connection checks."""

import io

import pytest

from ictdesign.draw import (
    Anchor,
    Component,
    Drawing,
    Group,
    Meta,
    Rect,
    Slot,
    rotate,
    to_svg,
    translate,
)
from ictdesign.draw.anchors import (
    AnchorError,
    anchors,
    check_connection,
    check_fit,
    find,
    slots,
)
from ictdesign.draw.diff import compare
from ictdesign.draw.lower import GroupOp, lower
from ictdesign.draw.store import from_dict, to_dict

JACK = Component("lc-port", (
    Rect(0, 0, 6, 8, fill="#3a3936"),
    Anchor("front", 3, 8, 270, "lc-upc", "female", polarity="A"),
    Slot("bay", 0, 0, 6, 8, ("lc-module",)),
))  # fmt: skip


def panel() -> Drawing:
    from ictdesign.draw import Use

    return Drawing().add(
        Group(tuple(Use(JACK, translate(10 * i, 0), meta=Meta.of(f"pp1-{i + 1}", "port"))
                    for i in range(3)), translate(5, 5), meta=Meta.of("pp1", "panel")),
        Group((Rect(0, 0, 4, 4), Anchor("out", 4, 2, 0, "lc")), rotate(90, 50, 50)),
    )  # fmt: skip


def plug(**kw) -> Anchor:
    return Anchor("cord-a", 0, 0, **{"connector": "lc-upc", "gender": "male", **kw})


class TestPlaced:
    def test_anchors_in_drawing_coordinates_with_their_part(self):
        found = anchors(panel())
        assert [a.ref for a in found] == ["pp1-1:front", "pp1-2:front", "pp1-3:front", ":out"]
        assert (found[1].x, found[1].y, found[1].direction) == (18.0, 13.0, 270.0)

    def test_direction_turns_with_the_part(self):
        out = anchors(panel())[-1]
        assert out.direction == 90.0  # pointing right, turned a quarter counter-clockwise
        assert out.x == pytest.approx(2) and out.y == pytest.approx(96)

    def test_find(self):
        assert find(panel(), "pp1-3:front").x == 28.0
        with pytest.raises(AnchorError, match="No anchor 'pp1-9:front'"):
            find(panel(), "pp1-9:front")

    def test_two_anchors_of_one_name_on_a_part_are_refused(self):
        d = Drawing().add(Group((Anchor("a", 0, 0), Anchor("a", 1, 0)), meta=Meta.of("p")))
        with pytest.raises(AnchorError, match="Part 'p' has two anchors named 'a'"):
            anchors(d)

    def test_slots(self):
        found = slots(panel())
        assert [s.ref for s in found] == ["pp1-1:bay", "pp1-2:bay", "pp1-3:bay"]
        assert found[2].box == (25.0, 5.0, 31.0, 13.0)


class TestOutputs:
    def test_svg_writes_anchors_and_slots_as_data(self):
        svg = to_svg(panel())
        assert ('<circle cx="3" cy="8" r="0" fill="none" data-anchor="front" '
                'data-direction="270" data-connector="lc-upc" data-gender="female" '
                'data-polarity="A"/>') in svg  # fmt: skip
        assert ('<rect x="0" y="0" width="6" height="8" fill="none" data-slot="bay" '
                'data-accepts="lc-module"/>') in svg  # fmt: skip

    def test_they_draw_nothing_and_take_no_room(self):
        d = Drawing().add(Rect(0, 0, 2, 2), Anchor("a", 50, 50), Slot("s", 60, 60, 5, 5))
        assert d.fit().view == (0.0, 0.0, 2.0, 2.0)
        marks = [op for op in lower(d) if isinstance(op, GroupOp)]
        assert [m.kind for m in marks] == ["anchor", "slot"] and not any(m.items for m in marks)

    def test_pdf_png_and_dxf_leave_them_out(self):
        pytest.importorskip("reportlab")
        ezdxf = pytest.importorskip("ezdxf")
        from ictdesign.draw.dxf import to_dxf
        from ictdesign.draw.pdf import pdf_file
        from ictdesign.draw.png import png_file

        d = panel().fit(1)
        assert pdf_file(d).startswith(b"%PDF") and png_file(d).startswith(b"\x89PNG")
        doc = ezdxf.read(io.StringIO(to_dxf(d).decode()))
        assert {e.dxftype() for e in doc.blocks["lc-port"]} == {"LWPOLYLINE"}

    def test_stored_and_compared(self):
        d = panel()
        assert to_dict(from_dict(to_dict(d))) == to_dict(d)
        assert from_dict(to_dict(d)).items[0] == d.items[0]
        assert not compare(d, from_dict(to_dict(d))).changes


class TestCheckConnection:
    def test_a_plug_that_fits(self):
        port = find(panel(), "pp1-1:front")
        assert check_connection(port, plug(polarity="B")) == []

    def test_the_same_anchor(self):
        port = find(panel(), "pp1-1:front")
        assert [p.kind for p in check_connection(port, port)] == ["same"]

    def test_another_connector(self):
        problems = check_connection(plug(), Anchor("p", 0, 0, connector="sc", gender="female"))
        assert [p.message for p in problems] == ["cord-a takes lc-upc, not sc."]

    def test_a_connector_without_polish_takes_either(self):
        assert check_connection(plug(connector="lc-apc"), Anchor("p", 0, 0, connector="lc")) == []

    def test_apc_meets_upc(self):
        problems = check_connection(Anchor("p", 0, 0, connector="sc-upc"),
                                    plug(connector="sc-apc"))  # fmt: skip
        assert [p.kind for p in problems] == ["polish"]
        assert problems[0].message.startswith("An APC end face (sc-apc) meets a UPC one (sc-upc)")

    def test_accepts_lists_what_a_port_takes(self):
        cage = Anchor("cage", 0, 0, connector="sfp28", accepts=("sfp", "sfp+", "sfp28"))
        assert check_connection(cage, Anchor("m", 0, 0, connector="sfp+")) == []
        problems = check_connection(Anchor("m", 0, 0, connector="qsfp28"), cage)
        assert [p.message for p in problems] == ["cage takes sfp, sfp+, sfp28, not qsfp28."]

    def test_two_plugs_or_two_ports(self):
        assert [p.message for p in check_connection(plug(), plug())] == [
            "cord-a and cord-a are both male: they need a port or adapter between them."
        ]
        assert check_connection(Anchor("p", 0, 0, gender="female"),
                                Anchor("q", 0, 0, gender="female"))[0].kind == "gender"  # fmt: skip

    def test_polarity_a_meets_b(self):
        problems = check_connection(plug(polarity="A"), Anchor("p", 0, 0, polarity="A"))
        assert [p.kind for p in problems] == ["polarity"]

    def test_fit(self):
        bay = slots(panel())[0]
        assert check_fit(bay, "lc-module") == []
        assert [p.kind for p in check_fit(bay, "mpo-module")] == ["fit"]
        assert check_fit(Slot("any", 0, 0, 1, 1), "anything") == []
