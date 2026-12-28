"""Arrays of conduits that turn together (pathways.arrays)."""

import math

import pytest

from ictdesign.pathways.arrays import ArrayError, conduit_array
from ictdesign.pathways.assemblies import bom
from ictdesign.pathways.components import check_supports, components
from ictdesign.pathways.detail import pathway_plan
from ictdesign.pathways.trapezes import trapezes
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect

FIRST = Pathway("C", ((400, 600), (4200, 600), (6000, 2400), (6000, 5600)), elevation_mm=2600,
                product="conduit:emt-103")  # fmt: skip


def room(ways):
    return Layout(Floor("Room", rect(0, 0, 9000, 9000), ceiling_mm=3500), pathways=list(ways))


def test_columns_stand_beside_the_first_and_rows_above_it():
    bank = conduit_array(FIRST, columns=3, rows=2, spacing_mm=160, row_spacing_mm=200)
    assert [w.name for w in bank] == ["C-A1", "C-A2", "C-A3", "C-B1", "C-B2", "C-B3"]
    assert bank[0].points == FIRST.points
    assert [w.points[0] for w in bank[:3]] == [(400, 600), (400, 760), (400, 920)]
    assert [w.elevation_mm for w in bank] == [2600] * 3 + [2800] * 3
    left = conduit_array(FIRST, columns=2, spacing_mm=160, side="left")
    assert left[1].points[0] == (400, 440)


def test_concentric_bends_share_a_center_and_line_up_their_trapezes():
    bank = room(conduit_array(FIRST, columns=4, rows=2, spacing_mm=160, row_spacing_mm=200))
    hung = trapezes(bank, share=True)
    assert {(len(t.frame.members), len(t.holds)) for t in hung} == {(2, 8)}
    assert not [p for p in check_supports(bank, share=True) if p.kind == "support-clash"]
    # By hand: a turn of 45 degrees takes R tan(22.5 deg) from its corner, along each conduit.
    first = [c for c in components(bank) if c.kind == "bend" and c.pathway.startswith("C-A")]
    turn = [c for c in first if c.points[0][1] < 1500]
    ends = {round(c.points[0][0] - (c.radius_mm + c.width_mm / 2) * math.tan(math.pi / 8), 1)
            for c in turn}  # fmt: skip
    assert len(turn) == 4 and len(ends) == 1  # all start to turn on one line


def test_a_route_that_turns_both_ways_has_its_inside_on_either_side():
    way = Pathway("C", ((0, 0), (3000, 0), (3000, 3000), (6000, 3000)), product="conduit:emt-53")
    bank = conduit_array(way, columns=3, spacing_mm=100)
    radii = [w.corner_radii_mm for w in bank]
    assert [r[0] - radii[2][0] for r in radii] == pytest.approx([200, 100, 0])  # right turn
    assert [r[1] - radii[0][1] for r in radii] == pytest.approx([0, 100, 200])  # left turn


def test_the_same_bends_take_one_elbow_and_more_trapezes():
    layouts = {b: room(conduit_array(FIRST, columns=4, spacing_mm=160, bends=b))
               for b in ("concentric", "same")}  # fmt: skip
    kinds = {b: sum("-elbow-" in part for _, _, part, *_ in bom(lay)) for b, lay in layouts.items()}
    assert kinds == {"concentric": 4, "same": 1}
    count = {b: len(trapezes(lay, share=True)) for b, lay in layouts.items()}
    assert count["same"] > count["concentric"]


def test_the_plan_draws_shared_trapezes():
    def struts(d):
        return sum(getattr(s, "style", "") == "trapeze" and ":" in (getattr(s, "title", "") or "")
                   for s in d.items)  # fmt: skip

    bank = room(conduit_array(FIRST, columns=4, spacing_mm=160))
    assert struts(pathway_plan(bank, share=True)) == len(trapezes(bank, share=True))
    assert struts(pathway_plan(bank)) == 4 * len(trapezes(bank, share=True))


def test_an_array_goes_through_json_and_back():
    from ictdesign import serialize

    bank = room(conduit_array(FIRST, columns=2, spacing_mm=160))
    again = serialize.loads(serialize.dumps(bank))
    assert again.pathways == bank.pathways


@pytest.mark.parametrize(
    ("way", "how", "says"),
    [
        (FIRST, {"columns": 2, "spacing_mm": 100}, "touch"),
        (FIRST, {"columns": 0}, "at least one"),
        (Pathway("T", ((0, 0), (900, 0))), {"columns": 2}, "not a conduit"),
        (Pathway("C", ((0, 0), (900, 0), (900, 9000)), product="conduit:emt-103"),
         {"columns": 2}, "Straight run 1 of column 1"),
        (Pathway("C", ((0, 0), (900, 0), (1800, 0)), product="conduit:emt-53"),
         {"columns": 2}, "doesn't turn"),
    ],
)  # fmt: skip
def test_what_cant_be_built_is_said(way, how, says):
    with pytest.raises(ArrayError, match=says):
        conduit_array(way, **how)
