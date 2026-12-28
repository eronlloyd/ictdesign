"""Every bend of a run between two points, and what they add up to."""

import pytest

from ictdesign.draw import to_svg
from ictdesign.pathways import systems
from ictdesign.pathways.bends import BendError, bend_table, bends, mark, total_bend_deg
from ictdesign.pathways.detail import pathway_plan
from ictdesign.pathways.drops import PullBox, pull_runs
from ictdesign.pathways.moves import go_over
from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect

DUCT = Keepout("Duct", rect(3000, 0, 700, 3000), "duct", 2550, 2900)


def _pipe(name, points, z=2700, product="conduit:emt-53"):
    return Pathway(name, points, 55.8, z, product=product)


def _hall(*ways):
    lay = Layout(Floor("Hall", rect(0, 0, 12000, 9000), ceiling_mm=4600, keepouts=[DUCT]))
    lay.pathways += ways
    return lay


def _over(**kw):
    line = _pipe("C-3", ((500, 1500), (8000, 1500), (8000, 5500)))
    lay = _hall(*go_over(line, DUCT, **kw))
    systems.create(lay, "S", [w.name for w in lay.pathways])
    return lay


def test_turns_to_both_sides_add_up():
    lay = _hall(_pipe("C-1", ((0, 0), (3000, 0), (3000, 2000), (6000, 2000), (8000, 4000))))
    found = bends(lay, "C-1")
    assert [(b.way, b.turn_deg, b.total_deg) for b in found] == [
        ("right", 90, 90), ("left", 90, 180), ("right", 45, 225)]  # fmt: skip
    assert [b.along_mm for b in found] == [3000, 5000, 8000]
    assert total_bend_deg(lay, "C-1") == 225


def test_climbs_count():
    system = systems.get(_over(), "S")
    assert [(b.plane, b.way, b.turn_deg) for b in system.bends()] == [
        ("elevation", "up", 45), ("elevation", "level", 45), ("elevation", "down", 45),
        ("elevation", "level", 45), ("plan", "right", 90)]  # fmt: skip
    assert system.total_bend_deg() == 270
    assert systems.get(_over(climb_deg=90), "S").total_bend_deg() == 450


@pytest.mark.parametrize("climb_deg", [30, 45, 90])
def test_the_total_is_that_of_the_pull(climb_deg):
    lay = _over(climb_deg=climb_deg)
    ((_, ((_, _, length_m, turn_deg),)),) = pull_runs(lay)
    found = bends(lay, "S")
    assert found[-1].total_deg == pytest.approx(turn_deg, abs=0.2)
    assert found[-1].along_mm + 4000 == pytest.approx(length_m * 1000, abs=2)


def test_between_two_points():
    lay = _over()
    lay.pathway_items.append(PullBox("PB-1", 6500, 1500, "C-3 after Duct"))
    system = systems.get(lay, "S")
    assert system.total_bend_deg(end="PB-1") == 180
    assert system.total_bend_deg(start="PB-1") == 90
    assert system.total_bend_deg((1000, 1500), (3300, 1500)) == 90
    (one,) = system.bends(start="PB-1")
    assert (one.number, one.along_mm, one.total_deg) == (1, 1500, 90)
    assert system.bends(start=(8000, 4000)) == ()
    assert system.total_bend_deg(start=(8000, 4000)) == 0


def test_the_same_run_the_other_way_round():
    lay = _over()
    there, back = bends(lay, "S"), bends(lay, "S", start=(8000, 5500), end=(500, 1500))
    assert back[-1].total_deg == there[-1].total_deg
    assert [b.at for b in back] == [b.at for b in reversed(there)]
    assert [b.way for b in back] == ["left", "up", "level", "down", "level"]
    assert back[0].along_mm == 4000


def test_the_order_and_direction_drawn_do_not_matter():
    parts = [_pipe("A", ((0, 0), (3000, 0))), _pipe("B", ((3000, 4000), (3000, 0))),
             _pipe("C", ((3000, 4000), (6000, 4000)))]  # fmt: skip
    lay = _hall(*parts)
    assert [(b.way, b.along_mm) for b in bends(lay, ["A", "C", "B"])] == [
        ("right", 3000), ("left", 7000)]  # fmt: skip
    assert [b.along_mm for b in bends(lay, ["C", "B", "A"])] == [3000, 7000]


def test_a_tray_has_bends_too():
    line = Pathway("T-1", ((0, 0), (4000, 0), (4000, 4000)), 304.8, 2700,
                   product="generic:ladder-12x4")  # fmt: skip
    assert total_bend_deg(_hall(line), "T-1") == 90


def test_a_system_that_branches_has_no_total():
    ladder = {"product": "generic:ladder-12x4"}
    lay = _hall(Pathway("Main", ((0, 1000), (9000, 1000)), 304.8, 2700, **ladder),
                Pathway("Row A", ((4000, 1000), (4000, 5000)), 304.8, 2700, **ladder),
                Pathway("Up", ((7000, 1000), (7000, 6000)), 304.8, 3600, **ladder))  # fmt: skip
    system = systems.create(lay, "T", ["Main", "Row A"])
    with pytest.raises(BendError, match=r"T branches at \(4000 mm, 1000 mm\)"):
        system.total_bend_deg()
    with pytest.raises(BendError, match="branches at"):
        bends(lay, ["Main", "Up"])
    assert total_bend_deg(lay, "Main") == 0  # one way through it


def test_three_conduits_at_one_box_branch():
    lay = _hall(_pipe("A", ((0, 1000), (4000, 1000))), _pipe("B", ((4000, 1000), (8000, 1000))),
                _pipe("C", ((4000, 1000), (4000, 5000))))  # fmt: skip
    with pytest.raises(BendError, match="A, B and C meet"):
        bends(lay, ["A", "B", "C"])
    assert total_bend_deg(lay, ["A", "C"]) == 90


def test_what_is_not_one_run():
    lay = _hall(_pipe("A", ((0, 1000), (4000, 1000))), _pipe("B", ((5000, 1000), (8000, 1000))),
                _pipe("R1", ((0, 5000), (3000, 5000), (3000, 8000))),
                _pipe("R2", ((3000, 8000), (0, 8000), (0, 5000))))  # fmt: skip
    with pytest.raises(BendError, match="B is not joined end to end with A"):
        bends(lay, ["A", "B"])
    with pytest.raises(BendError, match="closes on itself"):
        bends(lay, ["R1", "R2"])
    with pytest.raises(BendError, match="No pathway or system is named X"):
        bends(lay, "X")
    with pytest.raises(BendError, match="No pull box is tagged PB-9"):
        bends(lay, "A", start="PB-9")
    with pytest.raises(BendError, match="isn't on A"):
        bends(lay, "A", end=(100, 100))


def test_they_are_numbered_on_the_plan_and_in_a_table():
    lay = _over()
    found = bends(lay, "S")
    svg = to_svg(mark(pathway_plan(lay), found))
    assert "1: 45°" in svg
    assert "5. 90° right, 270° so far" in svg
    rows = bend_table(found).csv().splitlines()
    assert len(rows) == 6
    assert rows[-1].endswith("Right,90,270")


def test_a_bend_knows_the_middle_of_its_elbow():
    lay = _hall(_pipe("C-1", ((0, 1000), (4000, 1000), (4000, 6000))))
    (bend,) = bends(lay, "C-1")
    x, y, z = bend.on
    assert (4000 - x, y - 1000) == pytest.approx((4000 - x, 4000 - x))
    radius = 15 * 25.4 + 55.8 / 2  # the inside of a 2 in telecom elbow, to the centerline
    assert 4000 - x == pytest.approx(radius * (1 - 0.5**0.5), rel=0.1)
    assert 2700 < z < 2760


def test_the_two_bends_of_a_riser_share_a_label_on_the_plan():
    lay = _over(climb_deg=90)
    first, second, *_ = found = bends(lay, "S")
    assert first.at[:2] == second.at[:2]
    assert "1: 90°" in to_svg(mark(pathway_plan(lay), found))
    # A slope has its two corners apart, as far as it is high at 45 degrees.
    one, two, *_ = bends(_over(), "S")
    assert two.at[0] - one.at[0] == pytest.approx(two.at[2] - one.at[2])
