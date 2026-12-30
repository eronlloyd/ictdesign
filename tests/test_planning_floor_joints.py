"""The building's expansion joints in a planned hall (J1 to J12 of the test catalog of #994)."""

import doctest
from dataclasses import replace
from pathlib import Path

import pytest

from ictdesign.draw import Text, svg_file
from ictdesign.draw.parts import leaf_shapes
from ictdesign.errors import ICTDesignError
from ictdesign.ifc import building_joints as ifc_module
from ictdesign.pathways.assemblies import at_building_joints, occurrences
from ictdesign.pathways.components import components
from ictdesign.planning.floor import hall_joints as module
from ictdesign.planning.floor.assumptions import assumptions
from ictdesign.planning.floor.equipment import Load
from ictdesign.planning.floor.hall_file import example_texts, load
from ictdesign.planning.floor.hall_joints import (
    HallJoint,
    check_building_joints,
    crossings,
    with_joints,
)
from ictdesign.planning.floor.hall_parts import materials, materials_by_phase
from ictdesign.planning.floor.hall_results import crossed, finish, plan, results
from ictdesign.planning.floor.handoff import handoff_pages
from ictdesign.planning.floor.mirror import mirror, mirror_room, misfits, row_plans_for_both
from ictdesign.planning.floor.overhead import over_floor, overhead_section, section_across
from ictdesign.planning.floor.rows import Door, Room, Spacing, row_plans
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.search import search
from ictdesign.planning.scorecard import score_hall
from ictdesign.serialize import dumps, loads
from ictdesign.spaces import building_joints as spaces_module
from ictdesign.spaces.building_joints import BuildingJoint, crossing_kinds
from ictdesign.spaces.floor import Floor, Layout, Pathway, PlacedRack, rect
from ictdesign.spaces.floor_plan import floor_plan
from ictdesign.spaces.racks import Rack, rack_type
from ictdesign.spaces.review import review

from .ifc_building import building
from .ifc_room import needs_ifc
from .test_planning_floor_phases import SMALL

ACROSS = '[[joint]]\nname = "EJ1"\nx_mm = 11300\nmoves_mm = 20\n'  # across the rows
ALONG = '[[joint]]\nname = "EJ1"\ny_mm = 8000\nmoves_mm = 30\n'  # along them, in an aisle
COLD = '[containment]\naisle = "cold"\n'
RACKING = "[racking]\ngap_mm = 120\nbay_cabinets = [4, 6]\n"
SERVICES = """
[power]
rack_systems = {"GPU*" = "dgx-gb200"}
it_kw = {"*" = 10}
[[service]]
kind = "coolant-supply"
back_mm = 850
elevation_mm = 2900
size = "dn100"
[[service]]
kind = "ac-busway"
back_mm = 300
elevation_mm = 3300
"""
RAISED = '[raised_floor]\nheight = 600\npanel = "concrete-1250"\n[grid]\ntile = 600\n'
PHASES = """
[buildout]
trays = "first-use"
[[buildout.phase]]
pods = [1]
[[buildout.phase]]
rest = true
"""


class Planned:
    """A hall planned from its file: its best layout, and what the results say."""

    def __init__(self, folder: Path, text: str) -> None:
        (folder / "rules.toml").write_text(example_texts()[1])
        (folder / "hall.toml").write_text(text)
        self.hall = load(folder / "hall.toml")
        self.found = search(**self.hall.request())
        self.made = finish(self.hall, self.found.designs[:1])
        self.results = results(self.hall, self.hall.ruleset(), self.found, self.made)
        self.layout = self.made[0].layout
        self.notes = " ".join(self.results["notes"])

    def crossing(self, kind):
        [joint] = self.results["joints"]
        return [c for c in joint["crosses"] if c["kind"] == kind]


def texts(drawing):
    return [s.text for s, _ in leaf_shapes(drawing.items) if isinstance(s, Text)]


@pytest.fixture(scope="module")
def make(tmp_path_factory):
    """Plans the small hall with some more in its file; each is planned once."""
    done: dict[tuple, Planned] = {}

    def plan_it(*more, **edits):
        key = (more, tuple(edits.items()))
        if key not in done:
            text = SMALL
            for name, v in edits.items():
                old = {"length_mm": 22000, "width_mm": 17000}[name]
                text = text.replace(f"{name} = {old}", f"{name} = {v}")
                if name == "length_mm":
                    text = text.replace("x_mm = 21900", f"x_mm = {v - 100}")
            done[key] = Planned(tmp_path_factory.mktemp("hall"), text + "".join(more))
        return done[key]

    return plan_it


def tray(name="Tray 1", *points):
    return Pathway(name, points or ((1000, 4000), (17000, 4000)), product="generic:ladder-24x4",
                   elevation_mm=2700)  # fmt: skip


def empty(*trays, joint=None):
    """An empty hall of 18 by 9 m, with trays over it and a joint across it."""
    lay = Layout(Floor("Hall", rect(0, 0, 18_000, 9000), ceiling_mm=4000), name="Hall")
    lay.pathways += trays
    return with_joints(lay, [joint or HallJoint("EJ1", x_mm=9000, moves_mm=20)])


def kinds(problems):
    return [(p.severity, p.kind) for p in problems]


@pytest.mark.parametrize("tested", [module, spaces_module])
def test_the_examples_run(tested):
    r = doctest.testmod(tested)
    assert r.attempted and not r.failed


# --- J1: nothing said, nothing changed ---


def test_j1_a_hall_with_no_joint_is_as_before(make):
    plain = make(COLD)
    assert plain.hall.joint == () and plain.layout.floor.joints == ()
    assert "joints" not in plain.results and "expansion joint" not in plain.notes
    assert "joints" not in dumps(plain.layout)  # so what it saves is the same, byte for byte
    assert not any("Expansion" in line[3] for line in materials(plain.made[0]))
    assert crossings(plain.layout) == () == crossed(plain.hall, plain.made[0])
    assert check_building_joints(plain.layout) == []
    assert not any(
        v.what.startswith("joint") for v in assumptions(plain.hall, plain.made[0]).values
    )
    drawn = texts(plan(plain.hall, plain.found.best, plain.made[0]))
    assert not any("joint" in t.lower() for t in drawn)
    # the commented lines of the example file change nothing
    text = example_texts()[0]
    assert "# [[joint]]" in text


# --- J2 and J3: from the building's model ---


def site(tmp_path, space="Data hall 1", **how):
    from ictdesign.ifc.site import site_from_ifc

    path = tmp_path / "campus.ifc"
    building(**how).write(str(path))
    return site_from_ifc(path, space=space)


@needs_ifc
def test_j2_a_joint_named_in_the_model_is_found(tmp_path):
    """A cover plate 60 mm wide runs across both halls, 14 m from the west wall of hall 1."""
    plate = ("IfcDiscreteAccessory", "Expansion joint 2", 14.0, -0.3, 14.06, 12.3, 0.01)
    lay = site(tmp_path, more=[plate])
    [j] = lay.floor.joints
    assert (j.name, j.status, j.width_mm, j.moves_mm) == ("Expansion joint 2", "sure", 60, None)
    assert j.found == "its name in the model"
    x0, y0, _, y1 = lay.floor.bounds
    assert [(round(x - x0), round(y - y0)) for x, y in j.points] == [(14_030, 0), (14_030, 12_000)]
    assert y1 - y0 == pytest.approx(12_000)
    assert loads(dumps(lay)) == lay
    said = texts(floor_plan(lay))
    assert "Expansion joint 2" in said and "Expansion joint" in said  # its name, and the legend
    # the other hall has none
    assert site(tmp_path, "Data hall 2", more=[plate]).floor.joints == ()


@needs_ifc
@pytest.mark.parametrize("cls", ["IfcPipeFitting", "IfcRailing"])
def test_a_joint_in_a_pipe_is_not_the_buildings(tmp_path, cls):
    lay = site(tmp_path, more=[(cls, "Expansion joint 2", 14.0, 1.0, 14.06, 11.0, 0.06)])
    assert lay.floor.joints == ()


@needs_ifc
def test_revits_own_expansion_joint_is_found_by_its_category(tmp_path):
    """Revit writes one as a proxy named by its family, type and id, with its category in a property
    set of its own."""
    import ifcopenshell.api as api

    from ictdesign.ifc.site import site_from_ifc

    name = "Floor cover:300 mm:481516"
    f = building(more=[("IfcBuildingElementProxy", name, 14.0, -0.3, 14.06, 12.3, 0.01)])
    path = tmp_path / "campus.ifc"
    f.write(str(path))
    assert site_from_ifc(path, space="Data hall 1").floor.joints == ()  # nothing says what it is
    [o] = f.by_type("IfcBuildingElementProxy")
    ps = api.run("pset.add_pset", f, product=o, name="Other")
    api.run("pset.edit_pset", f, pset=ps, properties={"Category": "Expansion Joints"})
    f.write(str(path))
    [j] = site_from_ifc(path, space="Data hall 1").floor.joints
    assert (j.name, j.status, j.width_mm) == ("Floor cover:300 mm", "sure", 60)
    api.run("pset.edit_pset", f, pset=ps, properties={"Mark": "EJ-4"})
    f.write(str(path))
    assert site_from_ifc(path, space="Data hall 1").floor.joints[0].name == "EJ-4"


@needs_ifc
@pytest.mark.parametrize(("name", "found"), [("Gap:50 mm:481516", 1), ("Air gap", 0),
                                             ("Building Expansion Gap:50 mm:99", 1)])  # fmt: skip
def test_an_element_named_as_a_gap(tmp_path, name, found):
    lay = site(tmp_path, more=[("IfcBuildingElementProxy", name, 14.0, -0.3, 14.05, 12.3, 0.01)])
    assert len(lay.floor.joints) == found
    if name.startswith("Gap"):  # it doesn't say which kind, so somebody has to
        [j] = lay.floor.joints
        assert (j.name, j.status) == ("Likely joint 1", "likely")
        assert j.found == "an element named “Gap:50 mm”"


HALVES = (("Slab 1", -0.3, -6.6, 14.0, 12.3), ("Slab 1b", 14.04, -6.6, 40.6, 12.3))
PAIRS = [("IfcColumn", f"C{n}", x, y, x + 0.3, y + 0.3, 4.0)
         for n, (x, y) in enumerate(((5.0, 1.0), (5.8, 1.0), (5.0, 9.0), (5.8, 9.0)))]  # fmt: skip


@needs_ifc
@pytest.mark.parametrize(
    ("how", "at_mm", "says"),
    [
        ({"slabs": HALVES}, 14_020, "a gap of 40 mm in the slab"),
        ({"more": PAIRS}, 5550, "two lines of columns 800 mm apart"),
    ],
)
def test_j3_a_gap_or_two_column_lines_are_only_likely(tmp_path, how, at_mm, says):
    lay = site(tmp_path, **how)
    [j] = lay.floor.joints
    assert (j.name, j.status, j.found) == ("Likely joint 1", "likely", says)
    assert j.points[0][0] - lay.floor.bounds[0] == pytest.approx(at_mm)
    [p] = check_building_joints(lay)
    assert (p.severity, p.kind) == ("warning", "joint-likely") and says in p.message
    # it changes nothing until the file confirms it
    assert Room.of(lay).doors == Room.of(replace(lay, floor=replace(lay.floor, joints=()))).doors
    assert crossings(lay) == ()
    sure = with_joints(lay, [HallJoint("Likely joint 1", moves_mm=12)])
    assert [d.name for d in Room.of(sure).doors if d.joint] == ["Likely joint 1"]
    assert sure.floor.joints[0].movement_mm == 12
    # J5: and one that isn't a joint is not used, and not reported again
    no = with_joints(lay, [HallJoint("Likely joint 1", is_joint=False)])
    assert no.floor.joints[0].status == "not a joint"
    assert check_building_joints(no) == [] and not any(d.joint for d in Room.of(no).doors)


@needs_ifc
def test_a_model_with_neither_has_none(tmp_path):
    assert site(tmp_path).floor.joints == ()
    # slabs that touch, and slabs with a stair's width between them, are not joints
    for x in (14.0, 15.5):
        slabs = (HALVES[0], ("Slab 1b", x, -6.6, 40.6, 12.3))
        assert site(tmp_path, slabs=slabs).floor.joints == ()


# --- J4 and J5: from the hall's file ---


def test_j4_what_the_file_gives_and_what_is_assumed(make):
    p = make(COLD, ACROSS)
    [j] = p.layout.floor.joints
    assert (j.status, j.found, j.points) == ("sure", "the hall's file",
                                             ((11_300, 0), (11_300, 17_000)))  # fmt: skip
    assert (j.movement_mm, j.wide_mm, j.splice_mm) == (20, 50, 25.4)
    held = assumptions(p.hall, p.made[0])
    assert (held["joint.EJ1.width_mm"].status, held["joint.EJ1.width_mm"].ask) == (
        "assumed", "structural engineer")  # fmt: skip
    assert "joint.EJ1.moves_mm" not in {v.what for v in held.assumed}
    # a movement nobody gave
    bare = make(COLD, ACROSS.replace("moves_mm = 20\n", ""))
    v = assumptions(bare.hall, bare.made[0])["joint.EJ1.moves_mm"]
    assert (v.status, v.value, v.unit, v.ask) == ("assumed", 25, "mm", "structural engineer")
    assert "moves 25 mm, which is assumed" in bare.notes


def test_the_file_can_say_more_of_one_from_the_model():
    lay = Layout(Floor("Hall", rect(0, 0, 9000, 6000),
                       joints=(BuildingJoint("Expansion joint 2", ((3000, 0), (3000, 6000)), 40),
                               BuildingJoint("Likely joint 1", ((7000, 0), (7000, 6000)),
                                             status="likely"))))  # fmt: skip
    one, two = with_joints(lay, [HallJoint("Expansion*", moves_mm=30)]).floor.joints
    assert (one.moves_mm, one.width_mm, two.status) == (30, 40, "likely")
    # one with a place takes that of a likely one beside it, and of one with its name
    now = with_joints(lay, [HallJoint("EJ7", x_mm=7200), HallJoint("Expansion joint 2", x_mm=3100)])
    assert [(j.name, j.points[0][0]) for j in now.floor.joints] == [
        ("EJ7", 7200), ("Expansion joint 2", 3100)]  # fmt: skip
    assert lay.floor.joints[1].status == "likely"  # the room itself is left alone


@pytest.mark.parametrize(
    ("given", "says"),
    [
        ({"name": " "}, "needs a name"),
        ({"name": "EJ1", "x_mm": 1, "y_mm": 1}, "not two of them"),
        ({"name": "EJ1", "line": ((0, 0),)}, "two or more places"),
        ({"name": "EJ1", "x_mm": 1, "moves_mm": 0}, "moves_mm is over 0"),
        ({"name": "EJ1", "x_mm": 1, "is_joint": False}, "give its name alone"),
    ],
)
def test_a_joint_that_cannot_be_says_so(given, says):
    with pytest.raises(RuleError, match=says):
        HallJoint(**given)


@pytest.mark.parametrize(
    ("given", "says"),
    [
        (HallJoint("EJ1"), "no joint of that name .it has none.: give its place"),
        (HallJoint("EJ1", x_mm=99_000), "isn't in the room"),
    ],
)
def test_a_joint_that_is_not_there_says_so(given, says):
    with pytest.raises(RuleError, match=says):
        with_joints(Layout(Floor("Hall", rect(0, 0, 9000, 6000))), [given])


# --- J6: no row runs over one ---

SIZES = Spacing((1829, 2440), (1830, 3050), (10, 26))


def test_j6_a_joint_across_the_rows_by_hand():
    """One line in a room 18 m long holds 26 cabinets between two walls with 1,200 mm of way. With
    a joint 50 mm wide across the middle, a corridor of 1,830 mm goes over it: (18,000 - 2,400 -
    1,830) / 600 is 22 cabinets."""
    room = Room(18_000, 3470)
    joint = Door("EJ1", (8975, 9025), False, True)
    assert row_plans(room, SIZES)[0].cabinets == 26
    best = row_plans(replace(room, doors=(joint,)), SIZES)[0]
    assert best.cabinets == 22
    for q in best.rows:
        assert q.x_mm >= 9025 or q.x_mm + 600 * q.cabinets <= 8975


def test_j6_the_most_pods_is_worked_out_with_it(make):
    """By hand: the dock's door keeps the first line 2,600 mm from the north wall, and four lines
    of 1,070 mm with three aisles of 1,829 mm and 1,200 mm of way take 13,567 mm. A joint 50 mm wide
    whose middle is at 3,000 mm pushes the first line to 3,025 mm, so they take 13,992 mm. The MDA
    has one line, and each other holds a pod."""
    joint = '[[joint]]\nname = "EJ1"\ny_mm = 3000\nwidth_mm = 50\n'
    for width_mm, more, pods in ((13_567, "", 3), (13_991, joint, 2), (13_992, joint, 3)):
        p = make(more, width_mm=width_mm)
        assert (len(p.found.best.plan.pods), p.found.at_most) == (pods, pods), width_mm
        for r in p.layout.racks if more else ():
            assert r.box_mm[1] >= 3025 or r.box_mm[3] <= 2975


def test_the_scorecard_says_what_the_joint_costs(make):
    p = make('[[joint]]\nname = "EJ1"\ny_mm = 3000\nwidth_mm = 50\n', width_mm=13_991)
    limits = {x.name: x for x in score_hall(p.hall, p.found).limits}
    assert (limits["Expansion joints"].at_most, limits["Expansion joints"].gain) == (3, 1)
    plain = make("", width_mm=13_567)
    assert "Expansion joints" not in {x.name for x in score_hall(plain.hall, plain.found).limits}


@pytest.mark.parametrize("joint", [ACROSS, ALONG])
def test_j6_no_cabinet_stands_on_one(make, joint):
    p = make(COLD, joint)
    [j] = p.layout.floor.joints
    assert not any(j.under(r.box_mm) for r in p.layout.racks)
    assert "No row runs over it" in p.notes


def test_a_cabinet_on_one_is_an_error():
    lay = empty()
    lay.racks.append(PlacedRack(Rack(rack_type("generic-cabinet-42u-600x1070"), name="A-01"),
                                8800, 2000))  # fmt: skip
    [p] = check_building_joints(lay)
    assert (p.severity, p.kind) == ("error", "joint-cabinet")
    assert p in review(lay).problems  # a review of any layout has it


def test_one_at_an_angle_or_stepped_only_warns_or_counts_right_across():
    angled = empty(joint=HallJoint("EJ1", line=((3000, 0), (6000, 9000))))
    assert kinds(check_building_joints(angled)) == [("warning", "joint-angle")]
    assert not any(d.joint for d in Room.of(angled).doors)
    stepped = empty(joint=HallJoint("EJ1", line=((3000, 0), (3000, 4000), (6000, 4000),
                                                 (6000, 9000))))  # fmt: skip
    assert [(d.span_mm, d.at_row_ends) for d in Room.of(stepped).doors] == [
        ((2975, 3025), False), ((5975, 6025), False), ((3975, 4025), True)]  # fmt: skip


# --- J7 and J8: trays ---


def test_j7_a_tray_gets_a_splice_two_jumpers_and_no_support_across(make):
    p = make(COLD, ACROSS)
    [j] = p.layout.floor.joints
    trays = p.crossing("tray")
    assert [c["name"] for c in trays] == [f"Row {n} tray" for n in (2, 4, 6, 8, 10)]
    assert all(c["ok"] and abs(c["x_mm"] - 11_300) <= 610 for c in trays)
    # in the parts list, one splice kit and two jumpers for each
    bill = {line[2]: line[0] for line in materials(p.made[0])}
    assert bill["generic:expansion-splice-kit"] == 5 and bill["generic:bonding-jumper"] == 10
    # and no support stands or hangs across it
    held = [o.box_mm for o in over_floor(p.layout) if o.kind == "support"]
    assert held and not any(j.under(b) for b in held)
    assert not any(q.kind == "joint-support" for q in check_building_joints(p.layout))


def test_j7_a_support_stands_on_each_side_within_reach():
    at = sorted({round(q[0]) for c in components(empty(tray())) if c.kind == "support"
                 for q in c.points})  # fmt: skip
    before, after = (max(x for x in at if x < 9000), min(x for x in at if x > 9000))
    assert 9000 - before <= 610 and after - 9000 <= 610
    lay = empty(tray())
    parts = [
        line.part.slug
        for o in at_building_joints(lay, occurrences(lay))
        for line in getattr(o.type, "lines", ())
        for _ in range(int(line.quantity))
    ]
    assert parts.count("generic:expansion-splice-kit") == 1
    assert parts.count("generic:bonding-jumper") == 2


def test_a_tray_that_turns_on_the_joint_has_no_room_for_a_splice():
    # it goes over the joint between two turns with nothing straight between them, and its straight
    # runs lie along the joint, where a splice would take up nothing
    lay = empty(tray("Tray 1", (8500, 1000), (8500, 4000), (9500, 4000), (9500, 8000)))
    found = [q for q in check_building_joints(lay) if q.kind == "joint-splice"]
    assert len(found) == 1 and "no straight run" in found[0].message


def test_j8_a_joint_that_moves_more_than_the_splice_takes(make):
    p = make(COLD, ALONG)
    [c] = p.crossing("tray")
    assert not c["ok"]
    [q] = [x for x in check_building_joints(p.layout) if x.kind == "joint-splice"]
    assert q.severity == "error"
    for said in ("Corridor 1 backbone tray", "EJ1", "moves 30 mm", "takes 25.4 mm"):
        assert said in q.message
    assert q.message in p.notes
    # the edge: a splice takes just what it is rated for
    for moves_mm, wrong in ((25.4, 0), (25.5, 1)):
        lay = empty(tray(), joint=HallJoint("EJ1", x_mm=9000, moves_mm=moves_mm))
        assert len(check_building_joints(lay)) == wrong
    more = HallJoint("EJ1", x_mm=9000, moves_mm=40, splice_takes_mm=50)
    assert check_building_joints(empty(tray(), joint=more)) == []


# --- J9 and J10: everything else ---


def test_j9_pipes_busways_and_the_raised_floor_are_listed_with_what_they_need(make):
    p = make(COLD, ACROSS.replace("11300", "15000"), SERVICES, length_mm=30_000)
    for kind in ("busway", "pipe"):
        found = p.crossing(kind)
        assert found and all(c["needs"] == crossing_kinds()[kind]["needs"] for c in found)
    over = [r.name for r in p.layout.service_runs
            if min(x for x, *_ in r.points) < 15_000 < max(x for x, *_ in r.points)]  # fmt: skip
    assert sorted(over) == sorted(c["name"] for k in ("busway", "pipe", "busbar")
                                  for c in p.crossing(k))  # fmt: skip
    raised = make(COLD, ACROSS, RAISED)
    assert len(raised.crossing("raised-floor")) == 1


@pytest.mark.parametrize("joint", [ACROSS, ALONG])
def test_j9_racking_and_an_aisles_roof_do_not_cross_one(make, joint):
    p = make(COLD, joint, RACKING)
    [j] = p.layout.floor.joints
    assert p.crossing("racking") == [] == p.crossing("aisle")
    names = [r.name for r in p.layout.racking]
    assert names and all(n.endswith((", side 1", ", side 2")) for n in names)
    for r in p.layout.racking:
        sides = {(x if joint is ACROSS else y) < (11_300 if joint is ACROSS else 8000)
                 for a, b, _ in r.pieces for x, y in (a, b)}  # fmt: skip
        assert len(sides) == 1, r.name
    assert not any(q.kind in ("joint-racking", "joint-aisle") for q in
                   check_building_joints(p.layout))  # fmt: skip
    if joint is ALONG:
        # the aisle over the joint stays open, and the notes say so
        assert (
            "the aisle between Row 3 and Row 5 stays open, as its roof would go over EJ1" in p.notes
        )
        assert len(p.layout.containment) == len(make(COLD, RACKING).layout.containment) - 2
    assert j.name == "EJ1"


def test_racking_and_a_roof_over_one_are_errors(make):
    """A layout made without the joint, checked against a building that has it."""
    p = make(COLD, RACKING)
    late = with_joints(p.layout, [HallJoint("EJ1", y_mm=8000, moves_mm=20)])
    found = {q.kind for q in check_building_joints(late) if q.severity == "error"}
    assert {"joint-racking", "joint-aisle"} <= found


def test_j10_a_route_may_cross_and_its_cover_is_checked(make):
    """The crate weighs 1,200 kg; the wheel load is the structural check's own, before impact."""
    p = make(COLD, ACROSS)
    [c] = p.crossing("route")
    assert c["name"] == "Crate" and not c["ok"]
    [q] = [x for x in check_building_joints(p.layout, p.hall.equipment_routes(p.layout))
           if x.kind == "joint-cover"]  # fmt: skip
    assert q.severity == "warning" and "nobody has said" in q.message
    wheel = Load("Crate", 1300, 1000, 2200, 1200, 100).wheel_kn
    for cover_kn, wrong in ((round(wheel + 0.1, 1), []), (round(wheel - 0.1, 1), ["error"])):
        r = make(COLD, ACROSS + f"cover_kn = {cover_kn}\n")
        routes = r.hall.equipment_routes(r.layout)
        assert [x.severity for x in check_building_joints(r.layout, routes)] == wrong
        assert r.crossing("route")[0]["ok"] == (not wrong)


# --- J11: what is said and drawn ---


def test_j11_the_plan_the_section_the_results_and_the_engineers_sheet(make):
    p = make(COLD, ALONG)
    drawing = plan(p.hall, p.found.best, p.made[0])
    said = texts(drawing)
    assert "EJ1" in said and "Expansion joint" in said
    section = texts(overhead_section(p.layout, section_across(p.layout, "Row 3")))
    assert "EJ1: expansion joint, moves 30 mm" in section
    [row] = p.results["joints"]
    assert row["line_mm"] == [[0, 8000], [22_000, 8000]] and row["assumed"] == [
        "width_mm",
        "splice_takes_mm",
    ]
    found = crossed(p.hall, p.made[0])
    assert [(c.kind, c.name, not c.wrong) for c in found] == [
        (c["kind"], c["name"], c["ok"]) for c in row["crosses"]]  # fmt: skip
    pages = [texts(d) for d in handoff_pages(p.hall, p.made[0])]
    [sheet] = [s for s in pages if any("for the structural engineer" in t for t in s)
               and "EXPANSION JOINTS OF THE BUILDING" in s]  # fmt: skip
    assert "WHAT GOES OVER THE JOINTS" in sheet
    assert any("Corridor 1 backbone" in t for t in sheet) and "NO" in sheet


def test_a_section_that_misses_the_joint_does_not_show_it(make):
    p = make(COLD, ALONG)
    section = texts(overhead_section(p.layout, section_across(p.layout, "Row 9")))
    assert not any("expansion joint" in t for t in section)


# --- J12: a second hall, and phases ---


def test_j12_the_joint_stays_where_the_building_has_it():
    """Two halls of one size, side by side, with one joint across the second, 5 m from its wall. By
    hand: ten cabinets are the shortest row, so none fits on the short side, and (18,000 - 1,200 -
    5,025) / 600 is 19 on the other."""
    room = Room(18_000, 3470)
    two = replace(room, doors=(Door("EJ1", (4975, 5025), False, True),))
    alone = row_plans(room, SIZES)[0]
    twin = mirror(alone, two)
    [q] = misfits(twin)
    assert q.kind == "joint" and "EJ1, an expansion joint" in q.message
    # its place in the first hall is the mirror image, and fitting both at once clears it
    assert mirror_room(two).doors[0].span_mm == (12_975, 13_025)
    a, b = row_plans_for_both(room, two, SIZES)[0]
    assert misfits(a) == misfits(b) == [] and a.cabinets == b.cabinets == 19


def test_j12_a_later_trays_splice_comes_with_it(make):
    p = make(COLD, ACROSS, PHASES)
    built = p.made[0].buildout
    first = {c["name"]: c["phase"] for c in p.crossing("tray")}
    assert set(first.values()) == {1, 2}
    assert all(built.of_tray[name] == n for name, n in first.items())
    bills = materials_by_phase(p.made[0], built.of_tray, 2)
    for n, bill in enumerate(bills, 1):
        kits = {line[2]: line[0] for line in bill}
        now = sum(v == n for v in first.values())
        assert (kits["generic:expansion-splice-kit"], kits["generic:bonding-jumper"]) == (
            now,
            2 * now,
        )
    whole = {line[2]: line[0] for line in materials(p.made[0])}
    assert whole["generic:expansion-splice-kit"] == len(first)


@needs_ifc
def test_a_joint_in_a_newer_model_is_checked_against_a_layout(tmp_path):
    from ictdesign.planning.floor.recheck import recheck

    lay = site(tmp_path)
    x0, y0, *_ = lay.floor.bounds
    lay.racks.append(PlacedRack(Rack(rack_type("generic-cabinet-42u-600x1070"), name="A-01"),
                                x0 + 13_800, y0 + 3000))  # fmt: skip
    plate = ("IfcDiscreteAccessory", "Expansion joint 2", 14.0, -0.3, 14.06, 12.3, 0.01)
    newer = tmp_path / "newer.ifc"
    building(more=[plate]).write(str(newer))
    again = recheck(lay, newer)
    assert any(q.kind == "joint-cabinet" for q in again.problems)


def test_the_finder_takes_bad_input():
    assert ifc_module.find_joints(()) == ()
    with pytest.raises(ICTDesignError):
        BuildingJoint("EJ1", ((0, 0),))


def test_a_plan_with_a_joint_is_the_same_each_time(make):
    p = make(COLD, ACROSS)
    one, two = (svg_file(plan(p.hall, p.found.best, p.made[0])) for _ in range(2))
    assert one == two
