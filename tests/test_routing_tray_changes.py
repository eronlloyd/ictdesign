"""Closed tickets applied to a tray study (#969), and the trays as they stood on any date."""

import io
import json
from dataclasses import replace

import pytest

from ictdesign.cli import main
from ictdesign.routing.graph import RoutingError
from ictdesign.routing.tray_changes import (
    TrayChange,
    apply,
    history,
    move_steps,
    read_changes,
    reclaimable,
    standing,
)
from ictdesign.routing.tray_records import StudyRoute, TrayRecords, example, run
from ictdesign.serialize import dumps, loads

CORD, TRUNK, ROUTE = "Cat 6A cord", "144F trunk", "MDA to B1"
HEAD = "date,ticket,action,assembly,route,tray_tier,quantity,cable,to_route,to_tray_tier\n"


def _count(records, status, route=None, assembly=CORD):
    """Cables of a status on a route that the example names by its racks."""
    b = route and route.removeprefix("MDA to ")
    return sum(c.quantity for c in records.cables if c.status == status
               and c.assembly == assembly
               and (not b or (c.b.rack or c.b.device.partition("-")[0]) == b))  # fmt: skip


def _do(records, action, quantity=None, **more):
    """One change, a year after the last."""
    day = f"{int(records.as_of[:4] or 2026) + 1}-02-01"
    more = {"assembly": CORD, "route": ROUTE} | more
    return apply(records, [TrayChange(day, action, quantity=quantity, **more)])


def _fill(records, pathway, tier=1):
    fills = run(standing(records)).study.fills()
    return next(f for f in fills if (f.pathway, f.tier) == (pathway, tier))


def test_a_decommissioned_cable_fills_the_tray_until_it_is_removed():
    was = example()
    off = _do(was, "decommission", 18).records
    out = _do(off, "remove", 10).records
    assert _count(off, "decommissioning", ROUTE) == 18 and _count(off, "active", ROUTE) == 0
    assert _fill(off, "MDA feed").cables == _fill(was, "MDA feed").cables
    assert _fill(out, "MDA feed").cables == _fill(was, "MDA feed").cables - 10
    assert (_count(out, "removed"), _count(out, "decommissioning")) == (10, 8)
    # by hand: 10 cords' area over the tray's 609.6 x 100 mm
    study = run(was).study
    od = study.assemblies[CORD].cable.od_mm
    less = 10 * 3.141592653589793 / 4 * od**2 / (609.6 * 100) * 100
    got = _fill(off, "MDA feed").fill_pct - _fill(out, "MDA feed").fill_pct
    assert got == pytest.approx(less, abs=0.011)


def test_remove_takes_decommissioned_cables_first_then_active():
    r = _do(_do(example(), "decommission", 5).records, "remove", 7).records
    assert [_count(r, s, ROUTE) for s in ("active", "decommissioning", "removed")] == [11, 0, 7]


def test_install_makes_planned_cables_active_before_it_adds_any():
    was = example()
    planned = replace(was, cables=tuple(replace(c, status="planned") for c in was.cables))
    some = _do(planned, "install", 10).records
    assert (_count(some, "active", ROUTE), _count(some, "planned", ROUTE)) == (10, 8)
    more = _do(planned, "install", 20).records
    assert (_count(more, "active", ROUTE), _count(more, "planned", ROUTE)) == (20, 0)
    assert sum(c.quantity for c in standing(more).cables) == 20


def test_one_cable_by_its_id_keeps_its_ports():
    was = example()
    done = apply(was, [TrayChange("2027-02-01", "decommission", cable="T-003")])
    c = next(c for c in done.records.cables if c.id == "T-003")
    assert c.status == "decommissioning" and c.a.ports == ("25-36",)
    new = _do(was, "install", cable="T-900", assembly=TRUNK, route="MDA to B6").records
    assert new.cables[-1].id == "T-900" and new.cables[-1].b.rack == "B6"


def test_a_decommissioned_cables_port_is_free():
    was = example()
    first, second = (c for c in was.cables if c.id in ("F-001", "F-002"))
    both = replace(was, cables=(first, replace(second, a=first.a)))
    assert any("is used 2 times" in p for p in run(both).problems)
    off = apply(both, [TrayChange("2027-02-01", "decommission", cable="F-001")]).records
    assert not any("is used 2 times" in p for p in run(off).problems)


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"action": "remove", "route": "MDA to Z9"}, "there is no route MDA to Z9"),
        ({"action": "remove", "assembly": "Cat 6 cord"}, "did you mean Cat 6A cord?"),
        ({"action": "remove", "quantity": 19}, "has 18 decommissioning or active of Cat 6A cord"),
        ({"action": "remove", "quantity": None}, "give the quantity"),
        ({"action": "decommission", "tray_tier": 2}, "has 0 active"),
        ({"action": "move"}, "needs another to_route or to_tray_tier"),
        ({"action": "move", "to_route": "MDA to B2"}, "does not join the racks"),
        ({"action": "remove", "cable": "T-999"}, "there is no cable T-999"),
        ({"action": "remove", "cable": "T-003"}, "cable T-003 is a 144F trunk, not Cat 6A cord"),
        (
            {"action": "remove", "assembly": TRUNK, "route": "MDA to B6", "quantity": 1},
            "say which by their cable ids: T-003, T-004",
        ),
        ({"action": "install", "cable": "T-900", "quantity": 2}, "is one cable, not 2"),
        ({"action": "install", "cable": "T-003", "assembly": "", "route": ""}, "is active, not"),
        ({"action": "scrap"}, "there is no action scrap"),
    ],
)
def test_a_row_that_does_not_fit_is_refused_whole(change, reason):
    was = example()
    got = apply(was, [TrayChange("2027-02-01", **{"assembly": CORD, "route": ROUTE,
                                                  "quantity": 1} | change)])  # fmt: skip
    assert not got.done and reason in got.refused[0].reason
    assert sum(c.quantity for c in got.records.cables) == sum(c.quantity for c in was.cables)
    assert {c.status for c in got.records.cables} == {"active"}


def test_all_the_cables_of_a_route_need_no_ids():
    got = apply(example(), [TrayChange("2027-02-01", "remove", TRUNK, "MDA to B6", quantity=2)])
    assert got.done and _count(got.records, "removed", assembly=TRUNK) == 2


def test_dates_order_the_log_and_stop_it():
    log = read_changes(HEAD + f"2027-03-01,OPS-2,remove,{CORD},{ROUTE},,18,,,\n"
                       f"2027-02-01T16:20Z,OPS-1,decommission,{CORD},{ROUTE},,18,,,\n")  # fmt: skip
    feb = apply(example(), log, through="2027-02-15")
    assert [x.ticket for x in feb.done] == ["OPS-1"] and feb.records.as_of == "2027-02-15"
    # the whole log again: what the file shows already is skipped
    mar = apply(feb.records, log)
    assert (mar.skipped, [x.ticket for x in mar.done]) == (1, ["OPS-2"])
    assert mar.records == replace(apply(example(), log).records, as_of=mar.records.as_of)
    with pytest.raises(RoutingError, match="up to date to 2027-03-01"):
        apply(mar.records, log, through="2027-02-15")
    rows = [r for r in history(example(), log) if r["pathway"] == "MDA feed"]
    assert [r["date"] for r in rows] == ["2027-02-01", "2027-03-01"]
    assert rows[0]["cables"] - rows[1]["cables"] == 18


def test_rows_that_cannot_be_read_are_refused_with_their_place():
    log = read_changes(HEAD + f"\n1/2/2027,OPS-1,remove,{CORD},{ROUTE},,1,,,\n"
                       f"2027-02-01,OPS-2,pull,{CORD},{ROUTE},,1,,,\n"
                       f"2027-02-01,OPS-3,remove,{CORD},{ROUTE},,1.5,,,\n")  # fmt: skip
    assert not log.changes
    assert [(r.row, r.ticket) for r in log.refused] == [(3, "OPS-1"), (4, "OPS-2"), (5, "OPS-3")]
    assert "2027-01-31, not 1/2/2027" in log.refused[0].reason
    with pytest.raises(RoutingError, match="no column action"):
        read_changes("date,ticket\n")
    with pytest.raises(RoutingError, match="There is no column tickets; did you mean ticket"):
        read_changes(HEAD, {"tickets": "ID"})


def test_a_move_has_both_cables_in_place_at_once():
    """Two ways to A6: its cords move from the north to the west, tray tier 1 to 2."""
    was = example()
    way = next(r for r in was.routes if r.name == "A6 by the west")
    move = TrayChange("2027-02-01", "move", CORD, way.name, quantity=18, to_tray_tier=2)
    after = apply(was, [move]).records
    assert any(c.tray_tier == 2 and c.quantity == 18 for c in after.cables)
    up = [r for r in move_steps(was, move) if r["tray_tier"] == 2]
    down = [r for r in move_steps(was, move) if r["tray_tier"] == 1]
    assert all(r["before_pct"] == 0 < r["both_pct"] == r["after_pct"] for r in up) and up
    assert all(r["after_pct"] < r["before_pct"] == r["both_pct"] for r in down)
    with pytest.raises(RoutingError, match="Only a move"):
        move_steps(was, replace(move, action="remove"))


def test_a_move_to_another_route_between_the_same_racks():
    was = example()
    was = replace(was, routes=(*was.routes, StudyRoute("A6 direct", "A6", "MDA")))
    move = TrayChange("2027-02-01", "move", CORD, "A6 by the west", quantity=8,
                      to_route="A6 direct")  # fmt: skip
    after = apply(was, [move]).records
    assert sum(c.quantity for c in after.cables if c.route == "A6 direct") == 8
    run(after)


def test_what_could_be_reclaimed():
    was = example()
    assert all(r["pulled_pct"] == r["fill_pct"] for r in reclaimable(was))
    assert next(r for r in reclaimable(was) if r["pathway"] == "Row B")["coils_pct"] > 0
    off = _do(was, "decommission", 18).records
    feed = next(r for r in reclaimable(off) if r["pathway"] == "MDA feed")
    gone = _do(off, "remove", 18).records
    assert feed["pulled_pct"] == _fill(gone, "MDA feed").fill_pct < feed["fill_pct"]
    two = replace(was, routes=tuple(replace(r, tray_tiers=2) for r in was.routes))
    rows = reclaimable(two)
    top = [r for r in rows if r["tray_tier"] == 2]
    assert all(r["fill_pct"] == 0 for r in top) and any(r["shared_pct"] > 0 for r in top)


def test_a_coil_goes_with_its_cables_and_an_empty_tray_reports_nothing():
    was = example()
    gone = apply(was, [TrayChange("2027-02-01", "remove", cable=c) for c in ("F-001", "F-002")])
    now = standing(gone.records)
    assert not now.coils and "2 coils left out" in now.notes[-1]
    none = replace(was, cables=tuple(replace(c, status="planned") for c in was.cables))
    assert reclaimable(none) == [] and history(none, [], ["2027-01-01"]) == []


def _cli(tmp_path, *argv):
    out, err = io.StringIO(), io.StringIO()
    code = main(["tray-study", str(tmp_path / "hall.json"), *argv], out=out, err=err,
                stdin=io.StringIO())  # fmt: skip
    return code, out.getvalue(), err.getvalue()


def test_the_command_applies_a_log_and_saves_the_study(tmp_path):
    (tmp_path / "hall.json").write_text(dumps(example()), encoding="utf-8")
    log, saved = tmp_path / "log.csv", tmp_path / "now.json"
    log.write_text(f"Closed,Change,action,assembly,route,quantity\n"
                   f"2027-02-01,OPS-1,decommission,{CORD},{ROUTE},18\n"
                   f"2027-02-02,OPS-2,remove,{CORD},MDA to Z9,1\n", encoding="utf-8")  # fmt: skip
    how = ["--changes", str(log), "--column", "date=Closed", "--column", "ticket=Change"]
    code, text, err = _cli(tmp_path, *how, "--save", str(saved))
    assert code == 1 and "Row 3, ticket OPS-2: there is no route MDA to Z9" in err
    assert "1 change applied, 1 refused, 0 already in the file; up to date to 2027-02-02" in text
    assert "MDA feed, tray tier 1, could give back points of fill: 1." in text
    now = loads(saved.read_text(encoding="utf-8"), TrayRecords)
    assert now.as_of == "2027-02-02" and _count(now, "decommissioning") == 18
    data = json.loads(_cli(tmp_path, *how, "--json")[1])
    assert data["changes"]["refused"][0]["ticket"] == "OPS-2" and data["reclaimable"]
    code, _, err = _cli(tmp_path, "--through", "2027-02-01")
    assert code == 2 and "--through goes with --changes" in err
    assert "up to date" not in _cli(tmp_path, "--standing")[1]
