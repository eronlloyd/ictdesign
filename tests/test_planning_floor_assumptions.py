"""Every value a planned hall assumes, listed once with who confirms it (A1 to A5 and A11 of the
test catalog of #994)."""

import csv
import doctest
import io
import json
import typing
from dataclasses import MISSING, fields, is_dataclass, replace

import pytest

from ictdesign.cli import main
from ictdesign.data import rows
from ictdesign.planning.floor import assumptions as module
from ictdesign.planning.floor.assumptions import (
    CONFIRMED,
    HEADER,
    PEOPLE,
    assumptions,
    given_fields,
)
from ictdesign.planning.floor.hall_file import HallFile, example_texts, load
from ictdesign.planning.floor.hall_results import finish, results
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.search import search

from .test_planning_floor_phases import SMALL

ROOM = SMALL.replace("length_mm = 22000", "length_mm = 30000").replace(
    "x_mm = 21900", "x_mm = 29900"
)
POWER = """
[power]
rack_systems = {"GPU*" = "dgx-gb200"}
it_kw = {"*" = 10}
"""


def confirmed(what, value, by="A. Mason", on="2026-12-20"):
    said = json.dumps(value)
    return f'\n[[confirmed]]\nwhat = "{what}"\nvalue = {said}\nby = "{by}"\non = "{on}"\n'


@pytest.fixture(scope="module")
def plan(tmp_path_factory):
    """Reads a hall's file and finishes its best layout; the search is the same for all of them."""
    folder = tmp_path_factory.mktemp("hall")
    (folder / "rules.toml").write_text(example_texts()[1])
    done = {}

    def of(text):
        (folder / "hall.toml").write_text(text)
        hall = load(folder / "hall.toml")
        asked = text.partition("\n[[confirmed]]")[0]
        if asked not in done:
            done[asked] = search(**hall.request())
        return hall, done[asked], finish(hall, done[asked].designs[:1])[0]

    return of


@pytest.fixture(scope="module")
def usual(plan):
    hall, _, made = plan(ROOM + POWER)
    return hall, made, assumptions(hall, made)


def test_the_docs_example():
    assert doctest.testmod(module).failed == 0


# --- A2: each assumed value, once -------------------------------------------------------------


def test_every_value_is_listed_once_with_all_a_reader_needs(usual):
    _, _, listed = usual
    names = [v.what for v in listed.values]
    assert len(names) == len(set(names))
    for v in listed.values:
        assert v.name and v.used and v.ask and v.source, v
        assert v.ask in PEOPLE.values() or v.ask == "owner", v
    assert not listed.confirmed
    lift = listed["trays.elevation_mm"]
    assert (lift.said, lift.ask) == ("2,700 mm", "telecom designer")
    assert listed["trays.row_in"].said == "24 × 6 in"
    assert listed["power.cdu"].ask == "mechanical engineer"
    assert listed["structure.hanging_kn_m2"].ask == "structural engineer"
    assert listed["rules.aisle-min"].ask == "owner"


def test_what_the_file_gives_is_not_listed(plan, usual):
    _, _, before = usual
    more = "\n[trays]\nelevation_mm = 2700\n[structure]"  # the usual value, but given
    text = ROOM.replace("\n[structure]", more).replace(
        "[structure]", "[structure]\nhanging_kn_m2 = 1.5"
    ).replace("width_mm = 17000", "width_mm = 17000\nceiling_mm = 4000")  # fmt: skip
    hall, _, made = plan(text + POWER)
    listed = assumptions(hall, made)
    gone = {v.what for v in before.values} - {v.what for v in listed.values}
    assert gone == {"trays.elevation_mm", "structure.hanging_kn_m2", "room.ceiling_mm"}
    assert not {v.what for v in listed.values} & set(hall.given)


def test_values_only_some_halls_use(plan, usual):
    _, _, listed = usual
    assert "power.cdu" in listed
    assert "power.power_rack" not in listed  # nothing here runs on DC
    hall, _, made = plan(ROOM)
    none = assumptions(hall, made)
    assert not [v for v in none.values if v.what.startswith(("power.", "underfloor.", "lights."))]


def test_the_loads_of_a_file_with_no_structure_are_listed_too(plan):
    head, _, tail = ROOM.partition("[structure]")
    text = head + "[search]" + tail.partition("[search]")[2]
    hall, _, made = plan(text)
    assert hall.structure is None
    listed = assumptions(hall, made)
    assert {"structure.floor", "structure.hanging_kn_m2"} <= {v.what for v in listed.values}


# where things are, what they are called, and what the plan works out when it is left out
CHOICES = {
    "room.ifc", "room.space", "room.story", "room.saved", "room.length_mm", "room.width_mm",
    "room.column[].height_mm", "room.door[].height_mm", "room.outline",
    "room.column_grid.move", "room.column_grid.framing", "room.column_grid.floors_above",
    "room.column_grid.floor_live_kn_m2", "room.column_grid.snow_kn_m2",
    "room.column_grid.height_mm", "room.column_grid.min_column_mm",
    "pods.network", "pods.su", "pods.sus",
    "block_rule[].rows", "block[].su_gpus", "block[].su_kw",
    "block[].at_least", "block[].cabinet", "block[].count", "block[].network", "block[].aisle_mm",
    "buildout.phase[].blocks", "assembly[].od_mm", "assembly[].grip_od_mm",
    "assembly[].min_bend_radius_mm", "assembly[].lengths_m", "cable[].within",
    "cable[].in_turn", "cable[].tray_tier", "cable[].fabric", "cable[].beside", "fabric_maps",
    "trays.held_by",
    "trays.tier[].row_in", "trays.tier[].backbone_in", "trays.tier[].cross_in",
    "containment.height_mm", "containment.door_mm", "doors.door[].swing", "doors.no_doors_on",
    "equipment.doors", "grid.split", "area[].tiles", "area[].corner", "area[].size",
    "area[].near", "area[].weight_kg", "distribution.racks", "distribution.rule[].pod",
    "distribution.mda[].corridor", "distribution.mda[].rows", "distribution.mda[].corner",
    "distribution.mda[].size", "distribution.rule[].alone",
    "racking.bay_cabinets", "racking.frames", "racking.posts",
    "racking.beams", "racking.plate_mm", "racking.tray_rating_kg_per_m",
    "ceiling.systems", "raised_floor.stronger", "raised_floor.weight_kg",
    "underfloor.cables", "underfloor.heat_kw", "underfloor.airflow_panel",
    "underfloor.pressure_pa", "underfloor.busbar_mm", "structure.source",
    "structure.above",  # steel, which the list says when the file doesn't

    "structure.rack_systems", "structure.kg_per_m", "structure.loads", "cameras.to",
    "cameras.color_lux", "cameras.mono_lux", "cameras.ir_range_m", "cameras.light_factor",
    "cameras.lights_off",  # nothing is asked of the light until the file gives these
    "wireless.to", "wireless.anchor", "lights.anchor",
    "lights.light_lm", "lights.draw_w", "lights.length_mm", "lights.width_mm", "lights.deep_mm",
    "lights.weight_kg",  # the row of lights.type has them until the file gives its own
    "buildout.phase[].pods",
    "buildout.phase[].rest", "buildout.phase[].name", "buildout.phase[].date",
    "buildout.phase[].mdas", "buildout.phase[].doors", "buildout.trays",
    "buildout.rack_systems", "buildout.it_kw", "buildout.liquid_pct", "power.rack_systems",
    "power.liquid_pct", "power.dc", "power.mv_source", "power.air_handler_kw",
    "power.air_handler_power_kw", "power.positions", "power.rear_door", "power.building_rise_c",
    "power.busways_per_path", "power.pod_feed_kw", "power.hall_feed_kw", "service[].size",
    "service[].rows", "service[].name", "service[].drip_pan", "search.rows_along",
    "search.mda_lines",
    "search.keep", "search.scenario", "template.keep", "folder", "given",
    "doors.check_in.among", "doors.check_in.height_mm", "doors.check_in.name",
    "doors.check_in.use", "security.controller.doors", "security.controller.name",
    "security.controller.outside_m", "security.controller.rack",
    "security.door[].fire_rating_min", "security.door[].height_mm", "security.door[].hinge",
    "security.door[].leaves", "security.door[].lock", "security.door[].reader",
    "security.door[].set", "security.people", "security.set[].fire_alarm_release",
    "security.set[].items[].fail", "security.set[].items[].finish",
    "security.set[].items[].function", "security.set[].items[].grade",
    "security.set[].items[].height_mm", "security.set[].items[].note",
    "security.set[].items[].product", "security.set[].items[].quantity", "security.set[].note",
    "joint[].cover_kn", "joint[].is_joint", "joint[].line", "joint[].moves_mm",
    "joint[].splice_takes_mm", "joint[].width_mm", "joint[].x_mm", "joint[].y_mm",
    "equipment.load[].slope_pct", "way_in.avoid", "way_in.door[].height_mm",
    "way_in.door[].width_mm", "way_in.floor[].distributed_kn_m2", "way_in.floor[].rolling_kn",
    "way_in.lift[].car_depth_mm", "way_in.lift[].car_height_mm", "way_in.lift[].car_width_mm",
    "way_in.lift[].rated_kg", "way_in.mover_kg", "way_in.mover_length_mm", "way_in.opens",
    "way_in.shuts", "sheets.address", "sheets.approved", "sheets.checked", "sheets.client",
    "sheets.date", "sheets.drawn", "sheets.firm", "sheets.firm_address", "sheets.issue",
    "sheets.notice", "sheets.number", "sheets.paper", "sheets.project", "sheets.revision[].by",
    "sheets.revision[].issued", "sheets.revision[].name", "sheets.revision[].note",
    "sheets.revision[].parent",
}  # fmt: skip


def _defaults(cls, under="", seen=()):
    hints = typing.get_type_hints(cls)
    for f in fields(cls):
        inner = [t for t in (hints[f.name], *typing.get_args(hints[f.name])) if is_dataclass(t)]
        many = "[]" if "tuple" in str(hints[f.name]) else ""
        for t in inner:
            if t not in seen:
                yield from _defaults(t, f"{under}{f.name}{many}.", (*seen, t))
        if isinstance(f.default, str) and inner:  # a name, or a table of one's own in its place
            yield under + f.name
        if not inner and (f.default is not MISSING or f.default_factory is not MISSING):
            yield under + f.name


def test_every_default_of_a_halls_file_is_a_listed_value_or_a_known_choice():
    """A new field with a default goes in data/hall_assumptions.toml, or here if it isn't a value
    that somebody has to confirm."""
    every = set(_defaults(HallFile)) - {"files", "places"}  # where it was read, not what it says
    listed = {r["field"] for r in rows("hall_assumptions", "value")}
    found = {r["what"] for r in rows("hall_assumptions", "found")}  # the results say these
    assert not (listed | found) & CHOICES
    assert listed <= every
    assert every - listed - found == CHOICES


# --- A3: confirmed ----------------------------------------------------------------------------


def test_a_confirmed_value_moves_and_the_others_stay(plan, usual):
    _, _, before = usual
    hall, _, made = plan(ROOM + POWER + confirmed("trays.elevation_mm", 2700)
                         + confirmed("structure.hanging_kn_m2", 1.2, "S. Beam", "2026-12-21")
                         + confirmed("trays.row_in", [24, 6]))  # fmt: skip
    listed = assumptions(hall, made)
    moved = {v.what: (v.by, v.on) for v in listed.confirmed}
    assert moved == {
        "trays.elevation_mm": ("A. Mason", "2026-12-20"),
        "structure.hanging_kn_m2": ("S. Beam", "2026-12-21"),
        "trays.row_in": ("A. Mason", "2026-12-20"),
    }
    assert listed.assumed == tuple(v for v in before.assumed if v.what not in moved)
    assert len(listed.values) == len(before.values)


def test_a_confirmed_assumption_of_the_power_is_no_longer_said_to_be_assumed(plan, usual):
    _, before, _ = usual
    assert before.served.power.assumptions["cdu_spare"].status != CONFIRMED
    hall, found, made = plan(ROOM + POWER + confirmed("power.cdu_spare", 1))
    assert made.served.power.assumptions["cdu_spare"].status == CONFIRMED
    said = results(hall, hall.ruleset(), found, [made])
    asked = " ".join(x["what"] for x in said["power"]["assumed"])
    assert "spare CDU" not in asked
    assert "415 V" in asked


# --- A4: changed later ------------------------------------------------------------------------


def test_a_value_changed_since_counts_as_assumed_again(plan):
    text = ROOM.replace("[structure]", "[trays]\nelevation_mm = 2800\n[structure]")
    hall, found, made = plan(text + confirmed("trays.elevation_mm", 2700))
    listed = assumptions(hall, made)
    v = listed["trays.elevation_mm"]
    assert (v.open, v.said, v.was_said, v.by) == (True, "2,800 mm", "2,700 mm", "A. Mason")
    assert v in listed.assumed
    said = results(hall, hall.ruleset(), found, [made])
    assert said["assumptions"]["changed"] == [
        {"what": "trays.elevation_mm", "value": 2800, "was": 2700, "by": "A. Mason",
         "on": "2026-12-20"}]  # fmt: skip
    note = next(n for n in said["notes"] if "assumed again" in n)
    assert "2,800 mm" in note and "2,700 mm" in note and "A. Mason" in note
    row = next(r for r in listed.rows() if r[0] == "trays.elevation_mm")
    assert dict(zip(HEADER, row, strict=True))["was"] == "2700"


# --- A5: nothing the plan uses ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("more", "names"),
    [
        (confirmed("trays.elevation", 2700), ("trays.elevation.", "Is it trays.elevation_mm?")),
        (confirmed("power.cdu", "cdu-2mw"), ("power.cdu",)),  # this hall has no power
        (confirmed("trays.gap_mm", 50) * 2, ("trays.gap_mm is there twice",)),
    ],
)
def test_a_confirmation_of_something_else_is_an_error_that_names_it(plan, more, names):
    hall, found, made = plan(ROOM + more)
    with pytest.raises(RuleError) as e:
        results(hall, hall.ruleset(), found, [made])
    assert all(n in str(e.value) for n in names)


@pytest.mark.parametrize(
    ("line", "says"),
    [('by = "A. Mason"', "by"), ('on = "2026-12-20"', "on"), ("value = 2700", "value")],
)
def test_a_confirmation_needs_a_value_a_name_and_a_day(tmp_path, line, says):
    text = ROOM + confirmed("trays.elevation_mm", 2700).replace(line + "\n", "")
    (tmp_path / "hall.toml").write_text(text)
    with pytest.raises(RuleError, match=says):
        load(tmp_path / "hall.toml")


def test_a_day_that_is_no_date_is_an_error(tmp_path):
    (tmp_path / "hall.toml").write_text(ROOM + confirmed("cabinet", "x", on="last week"))
    with pytest.raises(RuleError, match="last week"):
        load(tmp_path / "hall.toml")


# --- A11: a rating that comes back ------------------------------------------------------------


def test_a_rating_that_came_back_is_used_and_leaves_the_list(plan, usual):
    _, _, before = usual
    assert "structure.hanging_kn_m2" in before
    text = ROOM.replace("[structure]", "[structure]\nhanging_kn_m2 = 9")
    hall, _, made = plan(text + POWER)
    assert "structure.hanging_kn_m2" not in assumptions(hall, made)
    loads = module.structural(hall, made)
    check = next(c for c in loads.checks if "ung load" in c.name)
    assert (check.rating_value, check.assumed) == (9, False)


def test_a_rating_agreed_to_as_it_was_assumed_counts_as_given(plan, usual):
    hall, made, _ = usual
    before = next(c for c in module.structural(hall, made).checks if "ung load" in c.name)
    assert before.assumed
    hall, _, made = plan(ROOM + POWER + confirmed("structure.hanging_kn_m2", 1.2))
    after = next(c for c in module.structural(hall, made).checks if "ung load" in c.name)
    assert after == replace(before, assumed=False)


# --- what the file gives, and the command ------------------------------------------------------


def test_given_fields_name_each_of_several_tables():
    raw = {"trays": {"row_in": [24, 6]}, "assembly": [{"name": "Cord", "od_mm": 3}], "name": "H"}
    assert {"trays.row_in", "assembly.Cord.od_mm", "name"} <= set(given_fields(raw))


def test_a_file_that_says_given_is_an_error(tmp_path):
    (tmp_path / "hall.toml").write_text('given = ["cabinet"]\n' + ROOM)
    with pytest.raises(RuleError, match="given"):
        load(tmp_path / "hall.toml")


def run(*args):
    out, err = io.StringIO(), io.StringIO()
    return main(list(map(str, args)), out, err), out.getvalue(), err.getvalue()


def test_the_command_writes_the_list_and_only_when_asked(tmp_path):
    """A1 and A2 from the command line."""
    (tmp_path / "rules.toml").write_text(example_texts()[1])
    hall, folder = tmp_path / "hall.toml", tmp_path / "out"
    hall.write_text(ROOM)
    code, said, _ = run("hall-plan", hall, "-o", folder, "--handoff", "--json", "--quiet")
    assert code == 0
    data = json.loads(said)
    listed = list(csv.DictReader((folder / "layout-1-assumptions.csv").open()))
    assert data["handoff"]["assumed"] == len(listed) == sum(data["handoff"]["asked"].values())
    assert {"trays.elevation_mm": "2700", "trays.row_in": "[24, 6]"}.items() <= {
        r["what"]: r["value"] for r in listed
    }.items()
    assert (folder / "layout-1-handoff.pdf").read_bytes().startswith(b"%PDF")
    names = {p.name for p in folder.iterdir()}
    code, said, _ = run("hall-plan", hall, "-o", folder, "--json", "--quiet")
    data = json.loads(said)
    assert "handoff" not in data and "assumptions" not in data
    gone = names - {p.name for p in folder.iterdir()}
    assert gone == {"layout-1-handoff.pdf", "layout-1-assumptions.csv"}


def test_the_command_says_what_the_options_need(tmp_path):
    code, _, err = run("hall-plan", tmp_path / "hall.toml", "--handoff")
    assert code == 2 and "--handoff needs --out" in err


def test_the_command_names_a_wrong_confirmation(tmp_path):
    (tmp_path / "rules.toml").write_text(example_texts()[1])
    (tmp_path / "hall.toml").write_text(ROOM + confirmed("trays.elevation", 2700))
    code, _, err = run("hall-plan", tmp_path / "hall.toml", "--quiet")
    assert code == 2 and "trays.elevation_mm" in err
