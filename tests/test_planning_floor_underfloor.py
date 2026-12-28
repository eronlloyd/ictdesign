"""What runs under a planned hall's raised floor: trays, cooling air and the bonding grid
(#1140)."""

import dataclasses
import doctest
import io
import json

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.cli import main
from ictdesign.draw import to_svg
from ictdesign.geometry.plan import boxes_overlap
from ictdesign.planning.floor import underfloor
from ictdesign.planning.floor.areas import FloorGrid
from ictdesign.planning.floor.hall_file import load, write_example
from ictdesign.planning.floor.hall_parts import materials, model
from ictdesign.planning.floor.hall_results import finish, plan, results
from ictdesign.planning.floor.pod_cables import PodCable, cabling
from ictdesign.planning.floor.pod_fit import fit_pods
from ictdesign.planning.floor.pods import FloorTrays, PodRacks, PodTrays, pod_plans
from ictdesign.planning.floor.raised import HallRaisedFloor
from ictdesign.planning.floor.rows import row_plans
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.search import search
from ictdesign.planning.floor.underfloor import HallUnderfloor, add_underfloor, check_under
from ictdesign.routing.tray_study import TrayAssembly
from ictdesign.spaces.floor import Floor, Layout, floor_plan, rect

from .test_planning_floor_hall_file import SMALL as SMALL_FILE
from .test_planning_floor_pods import CABINET, SMALL, small_plan, small_room
from .test_planning_floor_rows import SIZES

UP = HallRaisedFloor(600, weight_kg={"*": 900})
PAIR = PodRacks(("NET", "R1", "R2", "R3", "R4"), 8, (("SPINE", 4),), mda=8)
TABLES = """
[raised_floor]
height = 600
weight_kg = {"*" = 900}
[underfloor]
cables = CABLES
heat_kw = {"R*" = 5, "*" = 2}
busbar_mm = [300, 300]
[search]
keep = 1"""
BOTH = """
[[assembly]]
name = "Trunk"
build = "MPO-12/APC/unpinned -> MPO-12/APC/unpinned, OS2, 30 m"
od_mm = 10.0
[[cable]]
assembly = "Trunk"
a = "SPINE"
b = "MDA-A-*"
quantity = 12
within = "hall"
[raised_floor]"""


def wire(name, od_mm):
    return TrayAssembly(name, CableLine.custom(od_mm, 1, label=name))


CORD, TRUNK = wire("Cord", 3.0), wire("Trunk", 10.7)
CABLES = (
    PodCable(CORD, "R*", "NET", 72, within="su"),
    PodCable(CORD, "NET", "SPINE", 72),
    PodCable(TRUNK, "SPINE", "MDA-A-*", 12, within="hall", in_turn=True, tray_tier=2),
    PodCable(TRUNK, "SPINE", "MDA-B-*", 12, within="hall", in_turn=True, tray_tier=2),
)


def placed(plan):
    room = plan.rows.room
    size = (room.width_mm, room.length_mm) if room.turned else (room.length_mm, room.width_mm)
    return plan.place(Layout(Floor("Hall", rect(0, 0, *size), ceiling_mm=5000)), CABINET)


def under(want, *, turned=False, start=(0, 0)):
    """A small hall with some cables under its floor: the plan, its cabling and what was found."""
    cables = want.split(CABLES)
    trays = want.trays(PodTrays(), cables, height_mm=600, tile_mm=600, start_mm=start)
    room = dataclasses.replace(small_room([(12_300, 12_800, 12_700, 13_200)]), turned=turned)
    best = fit_pods(room, SIZES, SMALL, trays).best
    layout = placed(best)
    done = cabling(best, layout, cables, slack_mm=500)
    grid = FloorGrid.of(layout, start=start)
    kinds = {c.name: c.kind for c in best.cabinets()}
    return best, done, check_under(layout, grid, UP, want, cabling=done, kinds=kinds)


def test_the_examples_run():
    r = doctest.testmod(underfloor)
    assert r.attempted and not r.failed


# --- which cables go below ---


def test_each_level_numbers_its_own_tray_tiers():
    split = HallUnderfloor(cables=("Trunk",)).split(CABLES)
    assert [(c.under, c.tray_tier) for c in split] == [(False, 1)] * 2 + [(True, 1)] * 2
    split = HallUnderfloor().split(CABLES)
    assert [(c.under, c.tray_tier) for c in split] == [(True, 1)] * 2 + [(True, 2)] * 2


def test_a_cable_that_is_not_there_is_named():
    with pytest.raises(RuleError, match="is called Coax; the assemblies are: Cord, Trunk"):
        HallUnderfloor(cables=("Coax",)).split(CABLES)


def test_no_cables_below_leaves_the_trays_overhead_as_they_are():
    want, over = HallUnderfloor(cables=()), PodTrays()
    assert want.trays(over, want.split(CABLES), height_mm=600, tile_mm=600) is over


@pytest.mark.parametrize(
    ("want", "height_mm", "says"),
    [
        (HallUnderfloor(), 300, "2 tray tiers of it 300 mm apart, needs a floor at least 578 mm"),
        (HallUnderfloor(cables=("Trunk",)), 250, "6 in deep needs a floor at least 278 mm high"),
        (HallUnderfloor(row_in=(24, 6)), 900, "24 in wide doesn't fit between two pedestals"),
    ],
)
def test_trays_that_do_not_fit_under_the_floor(want, height_mm, says):
    with pytest.raises(RuleError, match=says):
        want.trays(PodTrays(), want.split(CABLES), height_mm=height_mm, tile_mm=600)


@pytest.mark.parametrize(
    ("bad", "says"),
    [
        ({"heat_kw": {"*": -1}}, "heat_kw"),
        ({"bond_every": -1}, "bond_every"),
        ({"rise_c": 0}, "rise_c"),
        ({"airflow_panel": "no-such"}, "airflow_panel"),
        ({"airflow_panel": "concrete-1250"}, "lets no air through"),
    ],
)
def test_a_wish_that_makes_no_sense_is_refused(bad, says):
    with pytest.raises(RuleError, match=says):
        HallUnderfloor(**bad)


# --- the trays, the openings and the cables ---


@pytest.mark.parametrize("turned", [False, True])
@pytest.mark.parametrize("cables", [("*",), ("Trunk",)])
@pytest.mark.parametrize("start", [(0, 0), (150, 250)])
def test_every_tray_passes_between_the_pedestals(turned, cables, start):
    best, done, found = under(HallUnderfloor(cables=cables), turned=turned, start=start)
    assert found.ok, [p.message for p in found.problems]
    reach = 11.1 + 10  # half a post of 22.2 mm and the room to leave by it
    for w in found.trays:
        a, b, c, d = w.boxes()[0]
        for x, y in ((p.x_mm, p.y_mm) for p in found.floor.pedestals):
            assert not (a - reach < x < c + reach and b - reach < y < d + reach), w.name
    overhead = [w for w in best.pathways() if w.kind == "overhead"]
    assert bool(overhead) == (cables != ("*",))
    assert {r.under for r in done.routes.values()} == (
        {True} if cables == ("*",) else {True, False}
    )


def test_the_openings_are_in_one_panel_each_under_the_cabinets_with_cables_below():
    best, done, found = under(HallUnderfloor(cables=("Trunk",)))
    ends = {e for r in done.routes.values() if r.under for e in (r.a, r.b)}
    assert len(found.cutouts) == len(ends) > 0
    racks = [r.box_mm for r in placed(best).racks]
    for cut in found.cutouts:
        inside = [t for t in found.floor.tiles
                  if t.box[0] < cut[0] and t.box[1] < cut[1]
                  and cut[2] < t.box[2] and cut[3] < t.box[3]]  # fmt: skip
        assert len(inside) == 1
        assert any(boxes_overlap(cut, r) for r in racks)


def test_the_lengths_are_the_routing_engines():
    """To within a turn: the engine takes a drop square, 238 mm more than its curve, where the
    curve would end beside the next cabinet's opening."""
    _, done, _ = under(HallUnderfloor())
    study = done.study()
    for k, r in done.routes.items():
        assert -2 * 238 <= r.length_mm - study.routes[k].length_mm <= 800


# --- the air and the bonding grid ---


def test_every_aisle_gets_its_air_and_no_panel_is_over_a_tray():
    _, _, found = under(HallUnderfloor(heat_kw={"R*": 5.0, "*": 1.0}))
    assert found.airflow and all(a.ok for a in found.airflow.aisles)
    air = [t for t in found.floor.tiles if t.panel.kind == "airflow"]
    boxes = [b for w in found.trays for b in w.boxes()]
    assert air and not [t.name for t in air if any(boxes_overlap(t.box, b) for b in boxes)]


def test_the_first_heat_that_fits_a_cabinet_counts():
    _, _, some = under(HallUnderfloor(heat_kw={"R*": 5.0}))
    _, _, more = under(HallUnderfloor(heat_kw={"R*": 5.0, "*": 1.0}))
    assert some.airflow.supply_m3_per_h < more.airflow.supply_m3_per_h


def test_what_is_not_asked_for_is_not_laid():
    _, _, found = under(HallUnderfloor(cables=("Trunk",), bond_every=0))
    assert (found.airflow, found.plenum, found.grid) == (None, None, None)
    assert not found.layout.bonding
    assert set(underfloor.said(found)) == {"trays", "tray_m", "openings", "bracket_kn", "ok"}


def test_the_grid_is_tied_to_the_busbar_where_there_is_one():
    _, _, alone = under(HallUnderfloor())
    _, _, tied = under(HallUnderfloor(busbar_mm=(300, 300)))
    assert "Say where the busbar is" in underfloor.notes(alone)[-1]
    assert "Say where" not in underfloor.notes(tied)[-1]
    assert len([b for b in tied.layout.bonding if getattr(b, "kind", "") == "grid"]) == 2


def test_the_plan_shows_them_on_layers_a_reader_can_hide():
    _, _, found = under(HallUnderfloor(heat_kw={"*": 3.0}))
    d = add_underfloor(floor_plan(found.layout), found)
    assert {"underfloor/bonding-grid", "underfloor/airflow", "underfloor/openings"} <= set(d.layers)
    text = to_svg(d)
    assert "airflow panels" in text
    assert "openings for cables" in text


# --- the trays themselves ---


def test_a_row_tray_stays_in_its_line_of_tiles_and_off_a_column():
    trays = FloorTrays(tile_mm=600)
    assert trays.lane(1000, 0, 228.6, [], 1200) == 900
    assert trays.lane(1000, 0, 228.6, [(800, 1000)], 1200) == 1500
    assert trays.lane(1000, 0, 228.6, [(0, 9000)], 600) == 900  # none is clear: the nearest


@pytest.mark.parametrize(
    "bad",
    [{"held_by": "trapeze-kit"}, {"elevation_mm": 100}, {"tile_mm": 0}, {"over": FloorTrays()}],
)
def test_floor_trays_that_make_no_sense_are_refused(bad):
    with pytest.raises(RuleError):
        FloorTrays(**bad)


def test_trays_on_both_levels_have_names_of_their_own():
    rows = row_plans(small_room(), SIZES, pairs=True, worth=PAIR.worth)[0]
    names = [w.name for w in pod_plans(rows, PAIR, FloorTrays(over=PodTrays()))[0].pathways()]
    assert len(names) == len(set(names))
    assert sum("underfloor" in n.lower() for n in names) == len(names) / 2
    assert [w.name for w in small_plan().pathways()] == [
        n for n in names if "underfloor" not in n.lower()
    ]


# --- the hall's file ---


@pytest.fixture
def folder(tmp_path):
    write_example(tmp_path)
    return tmp_path


def small(folder, cables='["*"]', more="", tables=TABLES):
    text = SMALL_FILE.replace("WIDTH", "17600").replace("[search]", tables.strip())
    text = text.replace("CABLES", cables).replace("[raised_floor]", more or "[raised_floor]", 1)
    (folder / "hall.toml").write_text(text)
    return folder / "hall.toml"


def planned(file):
    hall = load(file)
    ask = hall.request()
    found = search(**ask)
    best = finish(hall, found.designs, ask["rules"])
    return hall, best[0], results(hall, ask["rules"], found, best)


@pytest.mark.parametrize(("cables", "more"), [('["*"]', ""), ('["Trunk"]', BOTH)])
def test_one_table_puts_them_all_on_the_plan(folder, cables, more):
    hall, best, data = planned(small(folder, cables, more))
    said = data["underfloor"]
    assert said["ok"] and said["trays"] and said["openings"]
    assert said["bonding_grid"]["clamps"] and not said["airflow"]["short"]
    assert any(n.startswith("bonding grid: ") for n in data["notes"])
    assert "airflow panels" in to_svg(plan(hall, best.design, best))
    lines = {name for _, _, _, name, *_ in materials(best)}
    assert any("Pedestal" in n for n in lines)
    assert any("Straight section, basket tray 18 x 6 in" in n for n in lines)
    assert any(e.name.endswith("underfloor tray") for e in _elements(best))


def _elements(best):
    pytest.importorskip("ifcopenshell")
    return model(best).elements


def test_the_command_says_what_is_below(folder):
    out, err = io.StringIO(), io.StringIO()
    argv = ["hall-plan", str(small(folder)), "--quiet", "--json"]
    assert main(argv, out=out, err=err, stdin=io.StringIO()) == 0
    assert json.loads(out.getvalue())["underfloor"]["ok"]


def test_a_floor_to_run_them_under_is_needed(folder):
    only = TABLES[TABLES.index("[underfloor]") :]
    with pytest.raises(RuleError, match="no raised floor"):
        load(small(folder, tables=only))


def test_racking_needs_a_tray_overhead(folder):
    file = small(folder, tables="[racking]\nbay_cabinets = [6]\n" + TABLES.strip())
    with pytest.raises(RuleError, match="Leave \\[racking\\] out"):
        load(file).request()


def test_a_racking_post_through_a_tray_is_reported(folder):
    """Wide row trays leave no room by the posts in some rows; narrow ones do."""
    file = small(
        folder, '["Trunk"]', BOTH.replace("[raised", "[racking]\nbay_cabinets = [6]\n[raised")
    )
    said = {p.kind for p in planned(file)[1].under.problems if p.severity == "error"}
    text = file.read_text().replace('cables = ["Trunk"]', 'cables = ["Trunk"]\nrow_in = [12, 6]')
    file.write_text(text)
    narrow = {p.kind for p in planned(file)[1].under.problems if p.severity == "error"}
    assert said <= {"underfloor-racking"}
    assert not narrow
