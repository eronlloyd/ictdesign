"""Plywood backboards, and a ladder that comes up the wall from the floor."""

import math
from dataclasses import replace

import pytest

from ictdesign import serialize
from ictdesign.cabling.enclosures import Enclosure
from ictdesign.draw import to_svg
from ictdesign.ifc import ifc_model
from ictdesign.pathways import systems
from ictdesign.pathways.components import components
from ictdesign.pathways.drops import PullBox
from ictdesign.pathways.moves import check_moves
from ictdesign.pathways.pull_status import pull_run
from ictdesign.planning.floor.quantities import quantities
from ictdesign.routing.graph import build
from ictdesign.spaces.backboards import Backboard, BackboardError, check
from ictdesign.spaces.floor import Floor, Keepout, Layout, LayoutError, Pathway, rect
from ictdesign.spaces.floor_plan import floor_plan
from ictdesign.spaces.layout_changes import compare


def _room(board=None, *, keepouts=(), **ladder):
    walls = [Keepout("West wall", rect(-150, 0, 150, 2400), "wall", 0, 3300), *keepouts]
    room = Layout(Floor("TR-1", rect(0, 0, 3600, 2400), ceiling_mm=3300, keepouts=walls))
    room.backboards.append(board or Backboard("BB-1", (0, 2400), (0, 0)))
    given = {"product": "generic:ladder-18x4", "foot_mm": 200, **ladder}
    room.pathways.append(Pathway("Ladder", ((190, 1000), (3400, 1000)), 457.2, 2540, **given))
    return room


def _kinds(room):
    return [p.kind for p in check(room)]


def test_a_board_is_made_of_whole_and_cut_sheets():
    board = Backboard("BB-1", (0, 3000), (0, 0))
    assert [round(p.wide_mm, 1) for p in board.pieces] == [1219.2, 1219.2, 561.6]
    assert board.low_mm == pytest.approx(152.4)
    assert board.thick_mm == pytest.approx(19.05)
    tall = replace(board, height_mm=3000)
    assert tall.sheets == 6
    assert sum(p.wide_mm * p.high_mm for p in tall.pieces) == pytest.approx(3000 * 3000)


def test_a_board_stands_in_the_room_on_the_right_of_its_way():
    west = Backboard("W", (0, 2400), (0, 0)).outline
    east = Backboard("E", (3600, 0), (3600, 2400)).outline
    assert max(x for x, _ in west) == pytest.approx(19.05)
    assert min(x for x, _ in east) == pytest.approx(3600 - 19.05)


@pytest.mark.parametrize("given", [{"sheet": "drywall"}, {"end": (0, 2400)}, {"height_mm": 0},
                                   {"base_mm": -1}])  # fmt: skip
def test_a_board_that_cannot_be_made(given):
    with pytest.raises(BackboardError):
        Backboard(**{"name": "BB-1", "start": (0, 2400), "end": (0, 0), **given})


def test_a_good_room_has_no_problems():
    room = _room()
    assert check(room) == []
    assert check_moves(room) == []


def test_plywood_is_treated_or_painted():
    board = Backboard("BB-1", (0, 2400), (0, 0), fire_retardant=False)
    assert _kinds(_room(board)) == ["backboard-fire"]
    assert _kinds(_room(replace(board, painted=True))) == []


def test_a_hidden_stamp_is_a_warning():
    (problem,) = check(_room(Backboard("BB-1", (0, 2400), (0, 0), stamp_visible=False)))
    assert problem.kind == "backboard-stamp"
    assert problem.warning


def test_a_board_is_on_a_wall_and_under_the_ceiling():
    assert _kinds(_room(Backboard("BB-1", (500, 2400), (500, 0)))) == ["backboard-wall"]
    assert "backboard-wall" in _kinds(_room(Backboard("BB-1", (0, 2600), (0, 0))))
    assert _kinds(_room(Backboard("BB-1", (0, 2400), (0, 0), height_mm=3300))) == [
        "backboard-ceiling"]  # fmt: skip


def test_a_board_stops_at_a_door():
    door = Keepout("Door 1", rect(-150, 1800, 150, 600), "door", 0, 2100)
    assert _kinds(_room(keepouts=[door])) == ["backboard-door"]
    assert _kinds(_room(Backboard("BB-1", (0, 1800), (0, 0)), keepouts=[door])) == []
    far = Keepout("Door 2", rect(3600, 900, 150, 900), "door", 0, 2100)
    assert _kinds(_room(keepouts=[far])) == []


def test_a_riser_beside_its_board_is_told():
    problems = check(_room(Backboard("BB-1", (0, 2400), (0, 1100))))
    assert {p.kind for p in problems} == {"backboard-riser"}
    assert all(p.warning and p.refs == ("BB-1", "Ladder") for p in problems)
    # A board far along the wall has nothing to do with it.
    assert check(_room(Backboard("BB-1", (0, 2400), (0, 2000)))) == []


def test_a_pathway_with_a_foot_comes_up_the_wall():
    parts = {c.key: c for c in components(_room())}
    riser, bend = parts["riser:Ladder:foot"], parts["fitting:Ladder:foot:top"]
    assert [p[2] for p in riser.points] == pytest.approx([200, bend.mouth[2]])
    assert riser.points[1][2] == pytest.approx(2540 - bend.radius_mm)
    assert bend.kind == "vertical-outside-bend"
    run = next(c for c in parts.values() if c.kind == "segment")
    assert run.points[0][0] == pytest.approx(190 + bend.reach_mm)
    held = [c for c in parts.values() if c.kind == "riser-support"]
    assert len(held) == 2
    assert all(200 < c.points[0][2] < riser.points[1][2] for c in held)


def test_a_foot_too_near_the_run_is_told():
    assert check_moves(_room(foot_mm=2400))
    assert not [c for c in components(_room(foot_mm=2400)) if c.kind == "riser"]


def test_a_level_pathway_is_as_it_was():
    level = components(_room(foot_mm=None))
    assert not [c for c in level if c.kind.startswith("riser")]


def test_cables_can_go_up_the_riser():
    graph = build(_room())
    foot = next(n for n in graph.nodes.values() if n.at[2] == 200)
    (edge,) = [e for e in graph.edges if foot.id in (e.a, e.b)]
    assert edge.kind == "riser"


def test_the_board_is_drawn_counted_and_compared():
    room = _room()
    text = to_svg(floor_plan(room))
    assert "Plywood backboard" in text
    assert "from 200" in text
    sheets = [e for e in ifc_model(room).elements if e.key.startswith("backboard:")]
    assert [e.ifc_class for e in sheets] == ["IfcCovering"] * 2
    # Walking up the page along the west wall, the board's own x runs to the model's north.
    assert [e.origin[1] for e in sheets] == pytest.approx([-2400, -2400 + 1219.2])
    line = next(q for q in quantities(room).lines if "Plywood" in q.description)
    assert (line.quantity, line.description) == (2, "Plywood, 3/4 in, fire-retardant")
    bare = replace(room, backboards=[])
    assert [(c.kind, c.name) for c in compare(bare, room)] == [("added", "BB-1")]


def test_the_record_keeps_the_board_and_the_foot():
    room = _room()
    again = serialize.loads(serialize.dumps(room))
    assert again.backboards == room.backboards
    assert again.pathways[0].foot_mm == 200
    assert math.isclose(again.backboards[0].length_mm, 2400)


def test_sleeves_side_by_side_do_not_cover_each_other_on_the_plan():
    from ictdesign.pathways.drops import Sleeve

    room = _room()
    room.pathway_items += [Sleeve(f"S-{n}", 150, 900 + 150 * n, barrier="floor") for n in (1, 2)]
    boxes = [i for i in floor_plan(room).items if (getattr(i, "title", "") or "").startswith("S-")
             and hasattr(i, "h")]  # fmt: skip
    a, b = boxes
    assert a.y + a.h < b.y


def test_the_bend_at_the_foot_counts():
    from ictdesign.pathways.bends import bends, total_bend_deg
    from ictdesign.pathways.drops import pull_sections

    lay = Layout(Floor("TR-1", rect(0, 0, 3600, 2400), ceiling_mm=3300))
    points = ((190, 1000), (3000, 1000), (3000, 2300))
    lay.pathways.append(Pathway("C-1", points, 55.8, 2500, product="conduit:emt-53", foot_mm=200))
    assert [(b.way, b.along_mm) for b in bends(lay, "C-1")] == [("level", 2300), ("right", 5110)]
    assert pull_sections(lay, "C-1") == [("C-1 start", "C-1 end", 6.41, 180.0)]
    down = bends(lay, "C-1", start=(3000, 2300), end=(190, 1000))
    assert [b.way for b in down] == ["left", "down"]
    assert total_bend_deg(lay, "C-1") == down[-1].total_deg == 180


def test_a_riser_in_a_run_of_two_counts_the_same_both_ways():
    from ictdesign.pathways.bends import bends
    from ictdesign.pathways.drops import pull_runs

    lay = Layout(Floor("TR-1", rect(0, 0, 9000, 2400), ceiling_mm=3300))
    conduit = {"width_mm": 55.8, "product": "conduit:emt-53"}
    lay.pathways.append(
        Pathway("C-2", ((8000, 1000), (3000, 1000)), elevation_mm=2500, foot_mm=200, **conduit)
    )
    lay.pathways.append(Pathway("C-1", ((1000, 1000), (3000, 1000)), elevation_mm=2500, **conduit))
    ((_, sections),) = pull_runs(lay)
    assert (sections[0][2], sections[0][3]) == (9.3, 90.0)
    run = ["C-1", "C-2"]
    there = bends(lay, run, start=(1000, 1000), end=(8000, 1000))
    assert [(b.way, b.along_mm) for b in there] == [("down", 7000)]
    back = bends(lay, run, start=(8000, 1000), end=(1000, 1000))
    assert [(b.way, b.along_mm) for b in back] == [("level", 2300)]


def test_the_climb_from_the_foot_is_part_of_the_pull():
    lay = Layout(Floor("TR", rect(0, 0, 9000, 6000)))
    points = ((500, 500), (6000, 500))
    lay.pathways.append(Pathway("C-1", points, 55.8, 2500, product="conduit:emt-53", foot_mm=200))
    run = systems.create(lay, "Riser", ["C-1"])
    (pull,) = run.pulls()
    assert (pull.bends_deg, pull.length_m) == (90, 7.8)
    kinds = [(s.kind, round(s.length_m, 3)) for s in pull_run(lay, pull).sections if s.length_m]
    assert ("up", 2.3) in kinds
    assert ("straight", 5.5) in kinds


def test_a_riser_is_not_turned_round():
    way = Pathway("C-1", ((500, 500), (6000, 500)), 55.8, 2500, foot_mm=200)
    with pytest.raises(LayoutError, match="can't be drawn from the other end"):
        way.reversed()


def test_only_the_first_piece_of_a_split_riser_keeps_its_foot():
    lay = Layout(Floor("TR", rect(0, 0, 9000, 6000)))
    lay.pathways.append(Pathway("C-1", ((500, 500), (6000, 500)), 55.8, 2500,
                                product="conduit:emt-53", foot_mm=200))  # fmt: skip
    systems.create(lay, "Riser", ["C-1"]).between((3000, 500), (4000, 500)).elevate(2200)
    assert [w.foot_mm for w in lay.pathways] == [200, None, None]


def _boxed(x_mm=0.0, y_mm=1200.0, up_mm=1500.0, size_mm=300.0):
    """A room with a conduit up the middle of its west wall's board, and a pull box on it."""
    room = Layout(Floor("TR-1", rect(0, 0, 3600, 2400), ceiling_mm=3300))
    room.backboards.append(Backboard("BB-1", (0, 1800), (0, 600)))  # 152 to 2,591 mm high
    room.pathways.append(Pathway("C-1", ((x_mm, 0), (x_mm, 2400)), elevation_mm=up_mm,
                                 product="conduit:emt-53"))  # fmt: skip
    room.pathway_items.append(PullBox("PB-1", x_mm, y_mm, "C-1", size_mm))
    return room


@pytest.mark.parametrize(("where", "found"), [
    ({}, []),
    ({"y_mm": 750}, []),  # its edge on the board's end
    ({"y_mm": 740}, ["backboard-box"]),
    ({"y_mm": 200}, ["backboard-box"]),  # 24 in from the board, less than half a box
    ({"y_mm": 600 - 150 - 610}, []),  # further: it was never meant for the board
    ({"up_mm": 2500}, ["backboard-box"]),  # over its top
    ({"up_mm": 3250, "size_mm": 80}, []),  # well over it, at the ceiling
    ({"x_mm": 1800}, []),  # out in the room
    ({"y_mm": 300, "x_mm": 3600}, []),  # on the other wall
])  # fmt: skip
def test_a_pull_box_is_on_the_board_or_away_from_it(where, found):
    assert _kinds(_boxed(**where)) == found


def test_a_wall_enclosure_is_checked_on_the_plan():
    room = _boxed()
    room.enclosures.append(Enclosure("TE-1", 100, 1200, "te-wall-6u"))
    assert check(room) == []
    room.enclosures.append(Enclosure("TE-2", 100, 2000, "te-wall-6u"))
    [p] = check(room)
    assert (p.kind, p.refs, p.warning) == ("backboard-box", ("BB-1", "TE-2"), True)


def test_a_conduit_body_needs_no_board():
    room = _boxed(y_mm=300)
    room.pathway_items[0] = PullBox("LB-1", 0, 300, "C-1", body="LB")
    assert check(room) == []
