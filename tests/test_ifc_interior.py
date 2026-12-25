"""Fire ratings, furniture and work areas read from an architect's IFC model (#1023)."""

import importlib.util
from pathlib import Path

import pytest

from ictdesign.cabling import work_areas as wa
from ictdesign.cabling.horizontal import HorizontalError, Jack, Outlet
from ictdesign.ifc.fire import fire_ratings, rating_h
from ictdesign.ifc.model import Element, ElementType, Geometry, IfcModel
from ictdesign.spaces.floor import Floor, Keepout, Layout, Space, rect
from ictdesign.spaces.placing_layout import from_layout

from .ifc_room import needs_ifc

SAMPLES = Path(__file__).resolve().parent.parent / "examples" / "floor" / "sample_floors.py"


@pytest.mark.parametrize(
    ("label", "hours"),
    [
        ("1 HR", 1), ("1HR", 1), ("1-hr", 1), ("2 hours", 2), ("2-hour rated", 2), ("3 h", 3),
        ("1 1/2 HR", 1.5), ("1½ hr", 1.5), ("1/2 hour", 0.5), ("0.5 hr", 0.5), ("1 hr.", 1),
        ("45 min", 0.75), ("90 minutes", 1.5), ("REI 60", 1), ("EI120", 2), ("F90", 1.5),
        ("EI 30", 0.5), ("NR", 0), ("Non-rated", 0), ("none", 0), ("0", 0), ("0 HR", 0),
        ("60", None), ("2", None), ("per code", None), ("smoke", None), ("1 HR / 2 HR", None),
        ("see A-101", None), ("", None), ("N/A", None), ("1/0 hr", None),
    ],
)  # fmt: skip
def test_a_rating_is_read_only_when_its_label_is_clear(label, hours):
    assert rating_h(label) == hours


def wall(name, ring, rating=None, type_key="", x_axis=(1.0, 0.0), object_type=""):
    """A wall whose outline is ``ring`` in the model's frame, y to the north."""
    n = len(ring)
    points = tuple((float(x), float(y), z) for z in (0.0, 3000.0) for x, y in ring)
    faces = [(tuple(range(n)),), (tuple(range(n, 2 * n)),)]
    faces += [((k, (k + 1) % n, n + (k + 1) % n, n + k),) for k in range(n)]
    psets = () if rating is None else (("Pset_WallCommon", (("FireRating", ("label", rating)),)),)
    return Element(name, "IfcWall", "", object_type, name, (0.0, 0.0, 0.0), x_axis=x_axis,
                   type_key=type_key, psets=psets,
                   geometry=(Geometry("mesh", points=points, faces=tuple(faces)),))  # fmt: skip


def box(x, y, w, d):
    return ((x, y), (x + w, y), (x + w, y + d), (x, y + d))


def model(*elements, types=()):
    return IfcModel(
        "IFC4", "P", "S", "B", "L", "l", 0.0, elements=tuple(elements), types=tuple(types)
    )


def test_a_rated_wall_is_a_line_along_its_middle():
    found = fire_ratings(model(wall("CMU 1", box(1000, 2000, 5000, 200), "2 HR"),
                               wall("Stud 2", box(0, 0, 150, 4000), "60 min")))  # fmt: skip
    a, b = found.barriers
    assert (a.name, a.points, a.rating_h) == ("CMU 1", ((1000, -2100), (6000, -2100)), 2)
    assert a.construction == "masonry"
    assert sorted(b.points) == [(75, -4000), (75, 0)] and b.construction == "gypsum"
    assert found.to_verify == ()


def test_what_a_model_does_not_say_is_not_taken_as_not_rated():
    found = fire_ratings(model(wall("A", box(0, 0, 5000, 200)),
                               wall("B", box(0, 0, 5000, 200), "NR"),
                               wall("C", box(0, 0, 5000, 200), "60")))  # fmt: skip
    assert found.barriers == ()
    assert (found.unknown, found.not_rated) == (("A",), ("B",))
    assert found.to_verify == ("C: its fire rating, “60”, can't be read as hours.",)


def test_a_wall_takes_its_types_rating_and_its_own_wins():
    kind = ElementType("t", "IfcWallType", "", "", "Drywall partition",
                       (("Pset_WallCommon", (("FireRating", ("label", "1 HR")),)),))  # fmt: skip
    found = fire_ratings(model(wall("A", box(0, 0, 5000, 200), type_key="t"),
                               wall("B", box(0, 0, 5000, 200), "2 HR", type_key="t"),
                               types=[kind]))  # fmt: skip
    assert [b.rating_h for b in found.barriers] == [1, 2]


def test_a_bent_wall_is_listed_and_not_drawn_wrong():
    bent = ((0, 0), (4000, 0), (4000, 200), (200, 200), (200, 3000), (0, 3000))
    found = fire_ratings(model(wall("L", bent, "1 HR")))
    assert found.barriers == ()
    assert found.to_verify == (
        "L is rated 1 h and isn't one straight wall: add its barrier by hand.",
    )


def test_the_room_plan_flags_the_rated_walls_of_the_room():
    from ictdesign.pathways.firestop import RatedBarrier

    room = Space("telecommunications-room", "TR", rect(1000, 1000, 4000, 3000))
    lay = Layout(Floor("L", rect(0, 0, 9000, 9000)), [room])
    lay.barriers += [
        RatedBarrier("West # 1", ((900, 0), (900, 9000)), 2),
        RatedBarrier("North, half", ((1000, 925), (3000, 925)), 1),
        RatedBarrier("Far", ((0, 8000), (9000, 8000)), 3),
        RatedBarrier("Across", ((2500, 0), (2500, 9000)), 3),
    ]
    start = from_layout(lay, "TR")
    assert [(f.wall, f.rating_h) for f in start.plan.fire_ratings] == [("west", 2), ("north", 1)]
    assert start.plan.fire_ratings[0].reason == "West 1 in the building's model"
    assert len(start.to_verify) == 1 and "North, half is only" in start.to_verify[0]


@pytest.mark.parametrize(
    ("name", "predefined", "kind"),
    [
        ("Desk Chair", "", "chair"), ("Table w/ Chairs", "", "table"),
        ("Coffee table", "", "low-table"),
        ("Coffee table", "TABLE", "low-table"), ("Dining table", "TABLE", "dining-table"),
        ("Dining chair", "", "chair"), ("Conference", "TABLE", "table"),
        ("Cubicle panel", "PANEL", "panel"), ("Cubicle 1 worksurface", "WORKSURFACE", "desk"),
        ("Return worksurface", "WORKSURFACE", "return"), ("M_WorkStation:60x30", "", "desk"),
        ("Lateral file cabinet", "", "storage"), ("Network cabinet 42U", "", ""),
        ("Planter", "", ""),
    ],
)  # fmt: skip
def test_the_kind_of_a_piece_is_told_by_its_type_and_name(name, predefined, kind):
    assert wa.kind_of(name, predefined) == kind


def office(*keepouts):
    room = Space("other", "201", rect(0, 0, 6000, 4000))
    return Layout(Floor("L", rect(-200, -200, 9000, 6000), keepouts=list(keepouts)), [room])


def test_a_desk_has_its_own_chair_and_return():
    pieces = [wa.Furniture("desk", rect(1000, 1500, 1500, 750), source_id="d1"),
              wa.Furniture("return", rect(1000, 2250, 600, 600), source_id="r1"),
              wa.Furniture("chair", rect(1800, 2400, 500, 500), source_id="c1"),
              wa.Furniture("desk", rect(3500, 1500, 1500, 750), source_id="d2"),
              wa.Furniture("chair", rect(5400, 3400, 500, 500), source_id="c9"),
              wa.Furniture("storage", rect(0, 3000, 400, 900))]  # fmt: skip
    a, b = wa.work_areas(office(), pieces)
    assert (a.name, a.seats, a.source_ids) == ("201-1", 1, ("d1", "r1", "c1"))
    assert (b.name, b.seats, b.source_ids) == ("201-2", 0, ("d2",))
    assert a.outline == rect(1000, 1500, 1500, 1400)


def test_a_long_desk_and_one_in_no_room_are_to_verify():
    a, b = wa.work_areas(office(), [wa.Furniture("desk", rect(500, 500, 3600, 750)),
                                    wa.Furniture("desk", rect(7000, 700, 1500, 750))])  # fmt: skip
    assert a.verify == "a desk this long may be for more than one person"
    assert (b.name, b.verify) == ("WA-1", "it is in no room")


def test_an_outlet_is_not_put_in_a_door():
    lay = office(Keepout("D1", rect(1300, -200, 900, 200), "door"))
    areas = wa.work_areas(lay, [wa.Furniture("desk", rect(1000, 100, 1500, 750))])
    (o,) = wa.propose(lay, areas)
    assert (o.mounting, o.y_mm) == ("wall", 0)
    assert not 1200 < o.x_mm < 2300


def test_outlets_that_are_there_count_and_only_the_rest_is_proposed():
    lay = office()
    lay.outlets.append(Outlet("X", 1750, 0, "1-port-wall", (Jack(),), space="201"))
    areas = [wa.PlacedWorkArea("A", rect(1000, 100, 1500, 750), ports=4, room="201")]
    (o,) = wa.propose(lay, areas)
    assert (o.tag, len(o.jacks), o.faceplate) == ("A", 3, "4-port-wall")
    lay.outlets.append(o)
    assert wa.check(lay, areas) == []
    assert wa.propose(lay, areas) == []


def test_ceiling_outlets_and_far_ones_do_not_serve_a_desk():
    lay = office()
    lay.outlets += [
        Outlet("AP", 1700, 500, "2-port-ceiling", use="wireless"),
        Outlet("Far", 5800, 0),
    ]
    areas = [wa.PlacedWorkArea("A", rect(1000, 100, 1500, 750), room="201")]
    assert [p.message for p in wa.check(lay, areas)] == [
        "Work area A has 0 outlet ports; it needs 2."
    ]


def test_a_neighbors_outlet_is_not_taken():
    lay = office()
    areas = [wa.PlacedWorkArea("A", rect(1000, 1000, 1500, 750), room="201"),
             wa.PlacedWorkArea("B", rect(2500, 1000, 1500, 750), room="201")]  # fmt: skip
    lay.outlets += wa.propose(lay, areas)
    assert {k: [o.tag for o in v] for k, v in wa.served(lay, areas).items()} == {
        "A": ["A"], "B": ["B"]}  # fmt: skip


def test_mistakes_by_hand_are_refused_or_found():
    with pytest.raises(HorizontalError, match="needs a name"):
        wa.PlacedWorkArea("", rect(0, 0, 1, 1))
    with pytest.raises(HorizontalError, match="Unknown furniture"):
        wa.Furniture("sideboard", rect(0, 0, 1, 1))
    twice = [wa.PlacedWorkArea("A", rect(0, 0, 900, 900), ports=0)] * 2
    assert [p.message for p in wa.check(office(), twice)] == ["Two work areas are named A."]
    with pytest.raises(HorizontalError, match="no furniture faceplate has that many"):
        wa.propose(office(), [wa.PlacedWorkArea("A", rect(2000, 2000, 900, 700), ports=9)])


@pytest.fixture(scope="module")
def samples(tmp_path_factory):
    spec = importlib.util.spec_from_file_location("sample_floors", SAMPLES)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    first, again = tmp_path_factory.mktemp("a"), tmp_path_factory.mktemp("b")
    paths = module.main(first)
    assert [p.read_bytes() for p in paths] == [p.read_bytes() for p in module.main(again)]
    return {p.stem: p for p in paths}


def read(path):
    from ictdesign.ifc.furniture import furniture
    from ictdesign.ifc.read import read_ifc
    from ictdesign.ifc.site import site_layout

    m = read_ifc(path, kernel=True)
    return m, site_layout(m), furniture(m)


@needs_ifc
def test_the_office_suite_has_a_work_area_at_each_desk_and_table(samples):
    m, lay, pieces = read(samples["office-suite"])
    assert [s.name for s in lay.spaces if s.kind == "telecommunications-room"] == ["307"]
    areas = wa.work_areas(lay, pieces)
    by_room = {}
    for a in areas:
        by_room.setdefault(a.room, []).append((a.kind, a.seats))
    assert by_room == {"301": [("desk", 1)], "302": [("table", 12)], "303": [("desk", 1)] * 7,
                       "304": [("desk", 3)], "305": [("desk", 3)],
                       "306": [("desk", 3)]}  # fmt: skip
    assert not any("cabinet 1, 42U" in f.name for f in pieces)
    lay.outlets += wa.propose(lay, areas, served_from="307")
    assert wa.check(lay, areas) == []
    where = {o.space: o.mounting for o in lay.outlets}
    assert where == {"301": "furniture", "302": "floor", "303": "furniture", "304": "wall",
                     "305": "wall", "306": "wall"}  # fmt: skip
    lay.barriers += fire_ratings(m).barriers
    flagged = {f.wall: f.rating_h for f in from_layout(lay, "307").plan.fire_ratings}
    assert flagged == {"west": 1, "south": 1, "east": 1}
    assert len(wa.schedule_table(lay, areas).rows) == 12
    drawn = [i.text for i in wa.plan(lay, areas, pieces).items if hasattr(i, "text")]
    assert "303-7: 2 of 2 ports" in drawn


@needs_ifc
def test_the_apartment_floor_has_one_idf_and_no_work_area_at_a_dining_table(samples):
    m, lay, pieces = read(samples["apartment-floor"])
    assert [s.name for s in lay.spaces if s.kind == "telecommunications-room"] == ["IDF-2"]
    assert len([s for s in lay.spaces if s.name.endswith("-LIV")]) == 6
    assert [a.room for a in wa.work_areas(lay, pieces)] == ["205-BR2"]
    found = fire_ratings(m)
    assert len(found.unknown) == 4 and all("Exterior" in n for n in found.unknown)
    lay.barriers += found.barriers
    flagged = {f.wall: f.rating_h for f in from_layout(lay, "IDF-2").plan.fire_ratings}
    assert flagged == {"west": 2, "north": 1, "south": 1, "east": 1}
