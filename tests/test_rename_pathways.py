"""Renaming pathways everywhere a layout names them, and naming branches (#1220)."""

import pytest

from ictdesign.pathways import systems as ps
from ictdesign.pathways.drops import Drop, PullBox
from ictdesign.spaces.backbone import Riser
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect


def _layout(*ways):
    lay = Layout(Floor("Hall", rect(0, 0, 30000, 20000)))
    lay.pathways += [Pathway(n, pts, elevation_mm=2700) for n, pts in ways]
    return lay


def _tree():
    return _layout(
        ("Main", ((0, 1000), (20000, 1000))),
        ("T9", ((15000, 1000), (15000, 9000))),
        ("T7", ((5000, 1000), (5000, 9000))),
        ("T7a", ((5000, 6000), (9000, 6000))),
        ("Far", ((0, 15000), (9000, 15000))),
    )


def test_everything_on_the_layout_that_names_a_pathway_follows():
    lay = _tree()
    t = ps.create(lay, "T-1", ["Main", "T7"])
    lay.pathway_items += [
        Drop("D1", 1000, 1000, pathway="T7"),
        PullBox("P1", 5000, 3000, pathway="T7"),
        Drop("D2", 1000, 1000),
    ]
    lay.risers.append(Riser("R1", 0, 0, "T7"))
    ps.rename_pathways(lay, {"T7": "Row A"})
    assert t.pathway_names == ("Main", "Row A")
    assert [i.pathway for i in lay.pathway_items] == ["Row A", "Row A", ""]
    assert lay.risers[0].pathway == "T7"  # a building's riser pathway, not this floor's


def test_two_pathways_can_swap_names():
    lay = _tree()
    t = ps.create(lay, "T-1", ["T7", "T9"])
    was = {w.name: w.points for w in t.pathways}
    t.rename_pathways({"T7": "T9", "T9": "T7"})
    assert {w.name: w.points for w in t.pathways} == {"T7": was["T9"], "T9": was["T7"]}


@pytest.mark.parametrize(
    ("names", "says"),
    [
        ({"T8": "X"}, "No pathway named “T8”"),
        ({"T7": ""}, "needs a name"),
        ({"T7": "Main"}, "Two pathways would be named “Main”"),
    ],
)
def test_a_name_that_cannot_be_used_changes_nothing(names, says):
    lay = _tree()
    was = list(lay.pathways)
    with pytest.raises(ps.SystemError, match=says):
        ps.rename_pathways(lay, names)
    assert lay.pathways == was


def test_only_a_system_s_own_pathways_are_renamed_through_it():
    lay = _tree()
    t = ps.create(lay, "T-1", ["Main"])
    with pytest.raises(ps.SystemError, match="T7 is not in T-1"):
        t.rename_pathways({"T7": "X"})


def test_branches_are_numbered_along_the_main_and_then_along_each_branch():
    lay = _tree()
    t = ps.create(lay, "T-1", connected_to="Main")
    assert t.branch_names() == {"T7": "Main-B1", "T7a": "Main-B1-B1", "T9": "Main-B2"}


def test_turning_the_main_round_numbers_them_from_the_other_end():
    lay = _tree()
    t = ps.create(lay, "T-1", connected_to="Main").reverse("Main")
    assert t.branch_names("Main") == {"T9": "Main-B1", "T7": "Main-B2", "T7a": "Main-B2-B1"}


def test_a_main_or_branch_in_pieces_is_one_line():
    lay = _layout(
        ("M1", ((0, 1000), (10000, 1000))),
        ("M2", ((20000, 1000), (10000, 1000))),  # drawn the other way
        ("B-far", ((12000, 1000), (12000, 5000))),
        ("B-on", ((12000, 5000), (16000, 5000))),
        ("B-last", ((18000, 1000), (18000, 5000))),
    )
    t = ps.create(lay, "T-1", connected_to="M1")
    assert t.branch_names("M1") == {
        "B-far": "M1-B1", "B-on": "M1-B1~2", "B-last": "M1-B2",
    }  # fmt: skip


def test_ten_branches_sort_by_number():
    branches = [(f"x{k}", ((2000 * k, 1000), (2000 * k, 5000))) for k in range(1, 12)]
    lay = _layout(("Main", ((0, 1000), (29000, 1000))), *branches)
    t = ps.create(lay, "T-1", connected_to="Main")
    assert list(t.branch_names().values()) == [f"Main-B{k}" for k in range(1, 12)]


def test_a_pathway_not_joined_to_the_main_has_no_branch_name():
    lay = _tree()
    t = ps.create(lay, "T-1", ["Main", "Far"])
    assert t.branch_names() == {}
    with pytest.raises(ps.SystemError, match="Nope is not in T-1"):
        t.branch_names("Nope")
