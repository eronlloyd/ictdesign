"""``assembly_drawing(width_mm=...)``: only the straight cable gets longer."""

import pytest

from ictdesign.cabling.assemblies import AssemblyError, assembly_drawing, bend_problems
from ictdesign.cabling.build import parse
from ictdesign.draw import Polyline, Rect, Use, to_svg

LINES = {
    "coiled": "MPO-12/APC/unpinned → MPO-12/APC/unpinned, OM4, 30 m, type B, od 3 mm",
    "straight": "RJ45 → RJ45, Cat6, 2 m, type A",
    "split": "MPO-12/APC/unpinned → 2 × MPO-12/APC/unpinned, OM4, 30 m, type B, legs 0.5 m, "
    "fibers 8, od 3 mm",
    "trunk": "2 × LC/UPC → 2 × LC/UPC, OS2, 10 m, type B",
    "modules": "QSFP56 → QSFP56, AOC, 30 m",
    "hybrid": "2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 12 AWG Cu stranded, 30 m, type B",
}


def _coil(d):
    """The points of the longest line, but its ends: the slack coil."""
    line = max((i for i in d.items if isinstance(i, Polyline)), key=lambda i: len(i.points))
    return line.points[1:-1]


@pytest.mark.parametrize("detail", ["detailed", "simple"])
@pytest.mark.parametrize("name", LINES)
def test_width_lengthens_only_the_cable(name, detail):
    asm = parse(LINES[name])
    own = assembly_drawing(asm, detail)
    wide = assembly_drawing(asm, detail, width_mm=own.view[2] + 150)
    assert wide.view[2] == pytest.approx(own.view[2] + 150)
    assert not bend_problems(wide)

    # what is at end A stays, and what is at end B moves by the whole 150 mm
    def places(d):
        shown = [i for i in d.items if isinstance(i, Rect | Use)]
        plugs = [i for i in shown if isinstance(i, Rect) or "face" not in i.component.name]
        return [i.x if isinstance(i, Rect) else i.transform.e for i in plugs]

    moves = {round(w - o, 6) for o, w in zip(places(own), places(wide), strict=True)}
    assert moves == {0.0, 150.0}
    sizes = [[(i.w, i.h) for i in d.items if isinstance(i, Rect)] for d in (own, wide)]
    assert sizes[0] == sizes[1]


@pytest.mark.parametrize("name", ["coiled", "split", "hybrid"])
def test_coil_moves_in_one_piece(name):
    asm = parse(LINES[name])
    own = assembly_drawing(asm)
    a, b = _coil(own), _coil(assembly_drawing(asm, width_mm=own.view[2] + 100))
    assert len(a) == len(b) > 72
    assert {round(q[0] - p[0], 3) for p, q in zip(a, b, strict=True)} == {50.0}


@pytest.mark.parametrize("name", LINES)
def test_own_width_changes_nothing(name):
    asm = parse(LINES[name])
    own = assembly_drawing(asm)
    assert to_svg(assembly_drawing(asm, width_mm=own.view[2])) == to_svg(own)


def test_too_narrow():
    with pytest.raises(AssemblyError, match=r"takes at least .* mm; width_mm is 50"):
        assembly_drawing(parse(LINES["coiled"]), width_mm=50)
    with pytest.raises(AssemblyError, match="takes at least"):
        assembly_drawing(parse(LINES["hybrid"]), width_mm=50)
