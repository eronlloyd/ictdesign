"""Cable manager fill: makers' published fills and sizing a manager for its cords."""

import math

import pytest

from ictdesign.cabling.cables import FillError
from ictdesign.pathways import managers


def test_every_basis_is_sourced_and_in_range():
    bases = managers.fill_bases()
    assert len(bases) == 7
    for b in bases:
        assert b.source and b.face in managers.FACES and b.stage in managers.STAGES
        assert 0 < b.fill_fraction <= 0.5


def test_faces_include_the_any_face_rows():
    front = {b.slug for b in managers.fill_bases("front")}
    assert {"leviton-front-practical", "cpi-initial", "cpi-absolute"} <= front
    assert "leviton-rear-practical" not in front
    with pytest.raises(FillError):
        managers.fill_bases("side")


def test_leviton_worked_example_by_hand():
    # Leviton's app note: 144 cables of 0.23 in in a 4.75 x 3.9 in channel; at 35 % about 155.
    od, w, d = 0.23 * 25.4, 4.75 * 25.4, 3.9 * 25.4
    hand = 144 * math.pi * (od / 2) ** 2 / (w * d)
    assert managers.manager_fill(144, od, w, d) == pytest.approx(hand)
    assert managers.manager_fill(144, od, w, d) == pytest.approx(0.323, abs=0.001)
    cap = managers.manager_capacity(od, w, d, basis="leviton-rear-practical")
    assert cap == math.floor(w * d * 0.35 / (math.pi * (od / 2) ** 2))
    assert abs(cap - 155) <= 1  # the note rounds the cable's area


def test_leaf_cabinet_sides_by_hand():
    # 1,152 cords of 3.0 mm, half each side, at 30 %: 600 mm cabinet vs 800 mm
    need = 576 * math.pi / 4 * 9 / 0.30
    assert managers.area_needed_mm2(576, 3.0) == pytest.approx(need)
    s600, s800 = managers.side_width_mm(600), managers.side_width_mm(800)
    assert s600 == pytest.approx((600 - 482.6) / 2)
    assert managers.depth_needed_mm(576, 3.0, s600) == pytest.approx(need / s600)
    assert round(managers.depth_needed_mm(576, 3.0, s600)) == 231
    assert round(managers.depth_needed_mm(576, 3.0, s800)) == 86


def test_check_is_consistent_with_capacity():
    c = managers.calculate(373, 3.0, managers.side_width_mm(600), 150)
    assert c.ok and c.capacity == 373 and c.basis == managers.DEFAULT_BASIS
    over = managers.calculate(374, 3.0, managers.side_width_mm(600), 150)
    assert not over.ok
    given = managers.calculate(10, 3.0, 100, 100, fill_fraction=0.5)
    assert given.basis == "given" and given.limit_fraction == 0.5


def test_a_higher_basis_holds_more():
    caps = [managers.manager_capacity(3.0, 150, 150, basis=b.slug) for b in managers.fill_bases()]
    assert caps == sorted(caps)


@pytest.mark.parametrize(
    "call",
    [
        lambda: managers.fill_fraction("nope"),
        lambda: managers.manager_fill(-1, 3.0, 100, 100),
        lambda: managers.manager_fill(1, 0, 100, 100),
        lambda: managers.manager_fill(1, 3.0, 0, 100),
        lambda: managers.area_needed_mm2(1, 3.0, fill_fraction=1.5),
        lambda: managers.depth_needed_mm(1, 3.0, 0),
        lambda: managers.side_width_mm(482.6),
    ],
)
def test_bad_input_raises(call):
    with pytest.raises(FillError):
        call()
