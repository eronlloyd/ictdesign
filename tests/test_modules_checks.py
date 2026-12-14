"""Checks on modules and their copies, and fitting copies to a floor (#548, phase 3)."""

from ictdesign.modules import (
    Module,
    SubModule,
    Supply,
    array,
    check,
    check_module,
    fit,
    flatten,
    grid,
    row,
    stamp,
)
from ictdesign.spaces.capacity import Basis, RackProfile
from ictdesign.spaces.floor import Floor, Keepout, Layout, rect
from ictdesign.spaces.racks import Rack, rack_type

CAB = rack_type("generic-cabinet-42u-600x1070")
AI = RackProfile("ai-40", it_kw=40, liquid_fraction=0.75, depth_mm=1070)
SUPPLY = (Supply("power_kw", 400, "A"), Supply("power_kw", 400, "B"),
          Supply("liquid_cooling_kw", 300), Supply("air_cooling_kw", 100))  # fmt: skip


def pod(**kw) -> Module:
    """Two rows of five 40 kW racks round a hot aisle, half a cold aisle each side: 400 kW."""
    a = [Rack(CAB, name=f"A{i}") for i in range(1, 6)]
    b = [Rack(CAB, name=f"B{i}") for i in range(1, 6)]
    return Module("pod", "Pod", (
        *row(a, (0, 600), facing="north", group="A", profile=AI),
        *row(b, (0, 2870), facing="south", group="B", profile=AI),
    ), size_mm=(3000, 4540), supplies=kw.get("supplies", SUPPLY))  # fmt: skip


def kinds(problems) -> list[str]:
    return [p.kind for p in problems]


def test_a_good_pod_has_no_problems_alone_or_mirrored_in_pairs():
    assert check_module(pod()) == []
    copies = grid(pod(), 2, 2, names="P{n}", mirror_rows=True)
    assert check(copies, basis=Basis(utility_kw=2500, pue=1.25)) == []


def test_members_outside_the_footprint_or_on_each_other():
    m = Module("m", "M", (
        *row([Rack(CAB, name="R1"), Rack(CAB, name="R2")], (0, 0)),
        Keepout("CDU", rect(900, 0, 600, 1070), "equipment"),
        Keepout("Light", rect(0, 0, 600, 600), "lighting", z_min_mm=2800),
    ), size_mm=(1200, 1070))  # fmt: skip
    got = check_module(m)
    assert kinds(got) == ["footprint", "overlap"]
    assert got[0].refs == ("m", "CDU") and got[1].refs == ("m", "R2", "CDU")


def test_sub_modules_are_checked_too():
    bad = Module("bad", "Bad", row([Rack(CAB, name="R1")], (0, 0)), size_mm=(500, 1070))
    assert kinds(check_module(Module("outer", "Outer", (SubModule(bad, "S"),)))) == ["footprint"]


def test_copies_with_one_name_and_copies_that_overlap():
    copies = [stamp(pod(), "P1"), stamp(pod(), "P1", (2000, 0))]
    assert kinds(check(copies)) == ["name", "overlap"]


def test_copies_off_the_floor_or_on_a_column():
    column = Keepout("Column C1", rect(3200, 2000, 600, 600), "column")
    lay = Layout(Floor("Hall", rect(0, 0, 6000, 4540), keepouts=[column]))
    copies = array(pod(), 3, names="P{n}")
    got = check(copies, layout=lay)
    assert [(p.kind, p.refs) for p in got] == [("keepout", ("P2", "Column C1")),
                                               ("floor", ("P3",))]  # fmt: skip


def test_keepouts_a_copy_brought_with_it_are_its_own():
    m = Module("m", "M", (Keepout("CDU", rect(0, 0, 600, 600), "equipment"),), size_mm=(1000, 1000))
    lay = Layout(Floor("Hall", rect(0, 0, 3000, 3000)))
    copies = [stamp(m, "M1")]
    flatten(lay, copies)
    assert check(copies, layout=lay) == []


def test_a_row_facing_the_back_of_the_next_copy_is_found():
    one_row = Module("row", "Row", row([Rack(CAB, name=f"R{i}") for i in (1, 2)], (0, 0)),
                     size_mm=(1200, 2270))  # fmt: skip
    # Unmirrored copies down the floor: each row's front looks at the next row's back.
    got = check(array(one_row, 2, axis="y", names="R{n}"))
    assert kinds(got) == ["airflow", "airflow"]
    assert got[0].refs == ("R1", "R1/R1", "R2", "R2/R1") and "1200 mm ahead" in got[0].message
    # Mirrored, the second row turns to face the first: a shared cold aisle.
    assert check(array(one_row, 2, axis="y", names="R{n}", mirror_every=2)) == []


def test_a_copy_short_of_supply_and_a_hall_over_the_utility():
    short = pod(supplies=(Supply("power_kw", 150, "A"), *SUPPLY[1:]))
    got = check([stamp(short, "P1")])
    assert [(p.kind, p.refs) for p in got] == [("supply", ("P1", "power_kw"))]
    assert "needs 400 of power_kw on path A and supplies 150" in got[0].message
    over = check(array(pod(), 3, names="P{n}"), basis=Basis(utility_kw=1000, pue=1.25))
    assert [p.message for p in over] == [
        "Facility load at PUE 1.25: 1,500 kW over the 1,000 kW provided."
    ]


def test_fit_by_hand():
    # 12 × 9.08 m holds 4 × 2 pods of 3 × 4.54 m; at 400 kW × 1.25 = 500 kW each, a 4,000 kW
    # utility takes 8 and a 2,000 kW one takes 4.
    hall = Layout(Floor("Hall", rect(0, 0, 12000, 9080)))
    room = fit(pod(), hall, basis=Basis(utility_kw=4000, pue=1.25))
    assert (room.count, room.limit, room.stopped_by) == (8, "floor", ())
    power = fit(pod(), hall, basis=Basis(utility_kw=2000, pue=1.25))
    assert (power.count, power.limit) == (4, "power")
    assert [c.key for c in power.copies] == [f"module:pod-{n}" for n in range(1, 5)]
    assert [c.at.mirror for c in room.copies] == [False] * 4 + [True] * 4


def test_fit_skips_places_on_a_column_or_racks_already_there():
    column = Keepout("C1", rect(3200, 1000, 600, 600), "column")
    hall = Layout(Floor("Hall", rect(0, 0, 12000, 9080), keepouts=[column]))
    hall.place(Rack(CAB, name="Existing"), 9500, 6000)
    f = fit(pod(), hall)
    assert f.count == 6 and f.limit == "floor"
    assert [c.key for c in f.copies][-1] == "module:pod-6"


def test_fit_on_a_floor_too_small_and_a_broken_module():
    assert fit(pod(), Layout(Floor("Closet", rect(0, 0, 2000, 2000)))).count == 0
    bad = Module("bad", "Bad", row([Rack(CAB, name="R1")], (0, 0)), size_mm=(500, 1070))
    f = fit(bad, Layout(Floor("Hall", rect(0, 0, 5000, 5000))))
    assert (f.count, f.limit) == (0, "footprint")


def test_checks_are_deterministic():
    copies = array(pod(), 5, names="P{n}")
    basis = Basis(utility_kw=600, pue=1.3)
    assert check(copies, basis=basis) == check(copies, basis=basis)
