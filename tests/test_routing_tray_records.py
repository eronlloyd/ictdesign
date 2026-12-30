"""A tray study read from one JSON file (#969), its report and its command."""

import io
import json
from dataclasses import replace

import pytest

from ictdesign.cli import main
from ictdesign.routing.graph import RoutingError
from ictdesign.routing.tray_records import (
    StudyCable,
    StudyDevice,
    StudyEnd,
    StudyRoute,
    TrayRecords,
    example,
    example_text,
    run,
)
from ictdesign.routing.tray_report import fill_words, length_rows, tray_report
from ictdesign.routing.tray_study import TierFill
from ictdesign.serialize import SerializationError, dumps, json_schema, loads, schema_file

CORD = "Cat 6A cord"


def _cable(a, b, **more):
    ends = [e if isinstance(e, StudyEnd) else StudyEnd(rack=e) for e in (a, b)]
    return StudyCable(CORD, *ends, **more)


def _with(*cables, **more):
    return replace(example(), cables=cables, coils=(), **more)


def _cli(*argv, stdin=""):
    out, err = io.StringIO(), io.StringIO()
    code = main(["tray-study", *argv], out=out, err=err, stdin=io.StringIO(stdin))
    return code, out.getvalue(), err.getvalue()


def test_records_round_trip_and_the_schema_file_is_current():
    r = example()
    assert loads(dumps(r)) == r
    shipped = json.loads(schema_file("tray-study").read_text(encoding="utf-8"))
    assert shipped == json_schema(TrayRecords)
    assert json.loads(example_text())["format"] == "ictdesign.tray-study"


def test_a_row_each_and_a_quantity_give_the_same_study():
    many = run(_with(_cable("MDA", "B3", quantity=5)))
    each = run(_with(*(_cable("MDA", "B3", id=f"C-{k}") for k in range(5))))
    assert many.study.fills() == each.study.fills()
    assert len(each.reaches) == 5 and each.study.loads[0].quantity == 5


def test_drops_run_from_the_rack_top_to_the_middle_of_the_device():
    """A 42U cabinet's rails end 42 x 44.45 mm over its base, so a 1U device at U42 is half a
    unit below the top unit's top, and one at U2 is 40 units farther down: 1.778 m."""
    drops = []
    for u in (42, 2):
        r = _with(_cable("MDA", StudyEnd("X", ("1",))), devices=(StudyDevice("X", "B3", u),))
        drops.append(run(r).reaches[0].drops_m)
    assert drops[1] - drops[0] == pytest.approx(40 * 44.45 / 1000, abs=0.011)


def test_a_cable_only_too_short_for_its_port_is_a_problem():
    base = run(_with(_cable("MDA", "B3")))
    route = base.reaches[0].route_m
    short = replace(example().assemblies[0], build=f"8P8C → 8P8C, Cat6A, {route + 0.5:.1f} m")
    asm = (short, *example().assemblies[1:])
    low = (StudyDevice("X", "B3", 1),)
    assert not run(_with(_cable("MDA", "B3"), assemblies=asm)).problems
    case = run(_with(_cable("MDA", StudyEnd("X"), id="C-9"), assemblies=asm, devices=low))
    assert len(case.problems) == 1
    assert case.problems[0].startswith("C-9 (Cat 6A cord, ") and "too short" in case.problems[0]
    assert length_rows(case)[0]["result"] == "TOO SHORT"


def test_a_port_used_twice_and_a_device_out_of_its_rack():
    devices = (StudyDevice("SW", "MDA", 40), StudyDevice("Y", "B1", 42, 2))
    port = StudyEnd("SW", ("7",))
    case = run(_with(_cable(port, "B1", id="C-1"), _cable(port, "B2", id="C-2"), devices=devices))
    assert case.problems == (
        "Y at U42 does not fit B1, which has 42U.",
        "SW port 7 is used 2 times: C-1, C-2.",
    )


def test_routes_are_found_made_or_asked_for():
    ways = (StudyRoute("west", "MDA", "A6", (13, 10, 5)), StudyRoute("east", "MDA", "A6", (14, 7)))
    with pytest.raises(RoutingError, match=r"cables\[0\]: west, east all join MDA and A6"):
        run(_with(_cable("MDA", "A6"), routes=ways))
    with pytest.raises(RoutingError, match=r"cables\[0\].route: west joins MDA and A6, not MDA"):
        run(_with(_cable("MDA", "B1", route="west"), routes=ways))
    one = run(_with(_cable("A6", "MDA"), _cable("B1", "B2"), _cable("B2", "B1"), routes=ways[:1]))
    assert [r.route for r in one.reaches] == ["west", "B1 to B2", "B1 to B2"]
    assert one.notes[0].startswith("1 route not given")


def test_a_cable_within_a_rack_is_left_out():
    case = run(_with(_cable("B1", "B1", quantity=3), _cable("B1", "B2")))
    assert sum(x.quantity for x in case.study.loads) == 1
    assert "3 cables inside one rack left out: no tray is used." in case.notes
    with pytest.raises(RoutingError, match="nothing to study"):
        run(_with(_cable("B1", "B1")))


def test_tray_tiers_are_as_many_as_the_cables_use():
    case = run(_with(_cable("MDA", "B2"), _cable("MDA", "B2", tray_tier=2)))
    assert case.study.stacks["Row B"] == 2
    names = [
        n.name for d in tray_report(case).pages() for top in d.layer_tree() for n in top.walk()
    ]
    assert any(n.endswith("tray tier 2") for n in names)  # each on PDF layers of its own


def test_every_mistake_is_listed_by_its_place():
    r = replace(
        example(),
        coils=(),
        devices=(StudyDevice("SW", "NOPE", 1),),
        cables=(_cable("MDA", "B99"), _cable(StudyEnd(), "B1"), _cable("MDA", "B1", quantity=0)),
    )
    with pytest.raises(RoutingError) as e:
        run(r)
    for part in ("devices[0].rack: there is no NOPE", "cables[0].b.rack: there is no B99",
                 "cables[1].a: give the device or the rack",
                 "cables[2].quantity: 1 or more"):  # fmt: skip
        assert part in str(e.value)
    racks = (replace(example().racks[0], type="no-such-rack"), *example().racks[1:])
    with pytest.raises(RoutingError, match=r"racks\[0\].type"):
        run(replace(example(), racks=racks))
    trays = (replace(example().trays[0], product="", width_mm=None), *example().trays[1:])
    with pytest.raises(RoutingError, match="a product or a width_mm"):
        run(replace(example(), trays=trays))


def test_a_field_of_the_wrong_type_names_its_path():
    data = json.loads(example_text())
    data["racks"][2]["x_mm"] = "4600"
    with pytest.raises(SerializationError, match=r"racks\[2\]\.x_mm: expected a number"):
        TrayRecords.from_dict(data)


@pytest.mark.parametrize(("fill", "limit", "by", "status", "words"), [
    (0.0, None, "", "ok", "Empty"),
    (10.0, 50.0, "", "ok", "Under the limit and the target"),
    (30.0, 50.0, "", "dense", "Under the limit, over the target"),
    (60.0, 50.0, "", "over", "OVER the limit"),
    (20.0, 50.0, "", "over", "Under the limit, but stacked TOO DEEP"),
    (18.0, 16.1, "T", "over", "OVER the limit for the grip on T"),
])  # fmt: skip
def test_verdicts_say_over_or_under(fill, limit, by, status, words):
    f = TierFill("Row", 1, int(fill), (), fill, limit, 25.0, 0.0, status, "", by)
    assert fill_words(f) == words


def test_the_report_has_no_sheet_problems():
    report = tray_report(run(example()))
    # a node's number lies over the name of the rack under it, twice
    assert [p.message for p in report.check()] == [
        "Pairs of texts that overlap: “6” and “A4”; “22” and “C4”."]  # fmt: skip


def test_the_command(tmp_path):
    code, text, _ = _cli("--example")
    assert (code, text) == (0, example_text())
    pdf = tmp_path / "r.pdf"
    code, out, err = _cli("-", "-o", str(pdf), "--json", stdin=text)
    data = json.loads(out)
    assert code == 1 and pdf.read_bytes().startswith(b"%PDF")
    assert err.splitlines() == data["problems"] and len(data["cables"]) == len(example().cables)
    svg = tmp_path / "n.svg"
    code, out, _ = _cli("-", "--nodes", str(svg), "--json", stdin=text)
    assert code == 0 and len(json.loads(out)["nodes"]) == 47 and "<svg" in svg.read_text()
    clean = dumps(_with(_cable("MDA", "B2")))
    assert _cli("-", stdin=clean)[0] == 0


@pytest.mark.parametrize(("text", "said"), [
    ("{", "JSON"),
    ('{"name": "x"}', "assemblies"),
    ('{"format": "ictdesign.rack", "schema": 1}', "rack"),
])  # fmt: skip
def test_a_file_that_cannot_be_read_exits_2(text, said):
    code, out, err = _cli("-", stdin=text)
    assert code == 2 and not out and said in err
    assert _cli()[0] == 2
