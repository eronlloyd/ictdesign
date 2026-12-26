"""Cassette and splitter drawings: each port's opening, both ends, and the fibers inside."""

import pytest

from ictdesign.cabling.catalog import passive_drawing, read
from ictdesign.draw import Text, Use, to_svg
from ictdesign.parts.joins import adapter_face, join, join_face, join_open, joins

MODULES = [j.slug for j in joins().values() if j.kind in ("cassette", "splitter")]


def _texts(comp) -> list[str]:
    return [t.text for t in comp.items if isinstance(t, Text)]


@pytest.mark.parametrize("slug", MODULES)
def test_every_port_is_on_the_face_inside_the_plate(slug):
    j = join(slug)
    for side, conn, ports in (("a", j.a, j.a_ports), ("b", j.b, j.b_ports)):
        face = join_face(slug, side)
        assert _texts(face) == [str(k + 1) for k in range(ports)]
        plate, adapters = face.items[0], [u for u in face.items if isinstance(u, Use)]
        assert len(adapters) == (ports // 2 if conn == "lc" else ports)
        boxes = []
        for u in adapters:
            body = u.component.items[0]
            x, y = u.transform.apply(0, 0)
            assert abs(x) + body.w / 2 < plate.w / 2 and abs(y) + body.h / 2 < plate.h / 2
            boxes.append((x, y, body.w, body.h))
        for i, (x, y, w, h) in enumerate(boxes):  # no adapter covers another
            assert all(abs(x - p) >= w or abs(y - q) >= h for p, q, _, _ in boxes[i + 1 :])


def test_openings_differ_by_connector():
    def openings(slug: str) -> list[tuple[float, float]]:
        big = [i for i in adapter_face(slug).items if i.style == "opening" and hasattr(i, "w")]
        return [(round(i.w, 1), round(i.h, 1)) for i in big if i.h > 2]

    assert openings("lc") == [(4.8, 4.8), (4.8, 4.8)]  # duplex
    assert openings("sc") == [(9.3, 7.7)]
    assert openings("mpo") == [(12.7, 8.3)]
    with pytest.raises(ValueError, match="fiber connectors"):
        adapter_face("8p8c")


def test_a_u1_cassette_shows_its_wiring_and_colors():
    # U1 wires pair 1 to positions 1 and 12, pair 2 to 2 and 11 (cabling.polarity).
    words = _texts(passive_drawing(join("cassette-mpo12-lc12-u1")))
    assert words[:4] == ["1 · fiber 1", "2 · fiber 12", "3 · fiber 2", "4 · fiber 11"]
    assert "Front, 6 × LC duplex" in words and "Rear, 1 × MPO-12" in words
    eight = _texts(passive_drawing(join("cassette-mpo8-lc8")))
    assert eight[3:5] == ["4 · fiber 4", "5 · fiber 9"]  # the outer four of each side
    inside = join_open("cassette-mpo12-lc12", (0.0,), tuple(8.0 * k for k in range(12)))
    colored = {i.style for i in inside.items if i.style.startswith("fiber-")}
    assert colored == {"fiber-case", *(f"fiber-{k}" for k in range(1, 13))}


def test_a_splitter_sheet_names_apc_and_only_its_return_loss():
    p = read('[[passive]]\nslug = "plc-splitter-1x32"').passives[0]
    spec = dict(p.spec())
    assert spec["Side B"] == "32 × SC/APC"
    assert spec["Return loss, APC"] == "≥ 60 dB" and spec["Return loss, splitter"] == "≥ 40 dB"
    assert "Return loss, UPC" not in spec and "Return loss, multimode" not in spec
    svg = to_svg(passive_drawing(p.join))
    assert "Outputs, 32 × SC/APC" in svg and "Input, 1 × SC/APC" in svg


def test_only_modules_have_faces():
    for draw in (lambda: join_face("lc-adapter"), lambda: join_face("plc-splitter-1x2", "c"),
                 lambda: join_open("lc-adapter", (0.0,), (0.0,))):  # fmt: skip
        with pytest.raises(ValueError):
            draw()
