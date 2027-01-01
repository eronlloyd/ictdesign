"""Bonding on the floor plan (spaces.bonding busbars and bonds, #571 step 8)."""

import pytest

from ictdesign.draw import to_svg
from ictdesign.errors import ICTDesignError
from ictdesign.spaces.bonding import (
    Bond,
    Building,
    Busbar,
    bond_length_m,
    bond_path,
    bonding_report,
    needs_bond,
    plan_check,
    rooms,
    schedule,
    schedule_csv,
    schedule_table,
)
from ictdesign.spaces.floor import Floor, Layout, Pathway, Space, floor_plan, rect
from ictdesign.spaces.racks import Rack, rack_type

CAB = "generic-cabinet-42u-600x1070"


def _layout() -> Layout:
    tr = Space("telecommunications-room", "TR-2", rect(30000, 14000, 6000, 6000))
    lay = Layout(Floor("Level 2", rect(0, 0, 36000, 20000), level=2), spaces=[tr])
    lay.place(Rack(rack_type(CAB), name="A01"), 33000, 15500, space=tr)
    lay.place(Rack(rack_type(CAB), name="A02"), 33600, 15500, space=tr)
    lay.pathways.append(Pathway("T-1", ((30000, 17000), (36000, 17000)), 300, 2400))
    lay.bonding += [
        Busbar("SBB-2", 30600, 19700, panel=True),
        Bond("B-1", "rbc", "SBB-2", "A01", points=((33300, 19700),)),
        Bond("B-2", "tbb", "SBB-2", "TBB-1", "3/0", points=((30300, 19700),), rise_m=4),
        Bond("B-3", "pathway", "SBB-2", "T-1", "6"),
    ]
    return lay


def test_plan_check_finds_unbonded_rack_and_panel():
    probs = plan_check(_layout())
    assert [(p.kind, p.refs) for p in probs] == [
        ("rack", ("A02", "SBB-2")),
        ("bond", ("SBB-2",)),
    ]


def test_fixed_layout_is_clean():
    lay = _layout()
    lay.bonding += [
        Bond("B-4", "rbc", "SBB-2", "A02", points=((33900, 19700),)),
        Bond("B-5", "panel", "SBB-2", "Panel L2A", points=((30600, 18500),)),
    ]
    assert plan_check(lay) == []


def test_unbonded_pathway_and_missing_busbar():
    lay = _layout()
    lay.pathways.append(Pathway("T-2", ((31000, 14000), (31000, 20000)), 300, 2400))
    assert ("bond", ("T-2", "SBB-2")) in [(p.kind, p.refs) for p in plan_check(lay)]
    lay.bonding = [b for b in lay.bonding if not isinstance(b, Busbar)]
    kinds = [(p.kind, p.refs) for p in plan_check(lay)]
    assert ("busbar", ("TR-2",)) in kinds
    assert ("target", ("B-1",)) in kinds


def test_jhooks_and_pvc_need_no_bond():
    assert not needs_bond(Pathway("J", ((0, 0), (1000, 0)), 50, carrier="jhook"))
    assert not needs_bond(Pathway("P", ((0, 0), (1000, 0)), 300, service="power"))
    assert needs_bond(Pathway("T", ((0, 0), (1000, 0)), 300))


def test_target_problems():
    lay = _layout()
    lay.bonding += [Bond("B-9", "rbc", "SBB-2", "Z99"), Bond("B-8", "pathway", "SBB-2", "T-1", "6"),
                    Bond("B-7", "rbc", "SBB-X", "A02")]  # fmt: skip
    kinds = [(p.kind, p.refs) for p in plan_check(lay)]
    assert ("target", ("B-9",)) in kinds and ("target", ("B-7",)) in kinds


def test_paths_and_lengths():
    lay = _layout()
    b1, b2, b3 = lay.bonding[1:]
    assert bond_path(lay, b1) == ((30600, 19700), (33300, 19700), (33300.0, 16035.0))
    assert bond_length_m(lay, b1) == 6.4
    assert bond_length_m(lay, b2) == 4.3  # 0.3 m on the plan, 4 m up the riser
    assert bond_path(lay, b3)[-1] == (30600.0, 17000.0)  # the nearest point on the tray


def test_rooms_feed_the_building_check():
    lay = _layout()
    [room] = rooms(lay)
    assert (room.name, room.floor, room.racks, room.racks_bonded, room.panel_bonded) == (
        "TR-2", 2, 2, 1, False)  # fmt: skip
    kinds = sorted(p.kind for p in bonding_report(Building("HQ", rooms(lay))).problems)
    assert kinds == ["bond", "busbar", "rack", "tbb"]


def test_bad_kinds_refused():
    with pytest.raises(ICTDesignError):
        Bond("B", "wire", "SBB-2")
    with pytest.raises(ICTDesignError):
        Busbar("X", 0, 0, role="TGB")
    with pytest.raises(ICTDesignError):
        Bond("B", "rbc", "SBB-2", "A01", "7 AWG")


def test_schedule():
    lay = _layout()
    rows = schedule(lay)
    assert rows[0] == ("SBB-2", "SBB busbar", "TR-2", "", "", "")
    assert rows[1] == ("B-1", "Rack bonding conductor", "SBB-2", "A01", "6 AWG min", "6.4")
    assert schedule_csv(lay).splitlines()[0] == "Id,Tag,Kind,From,To,Size,Length (m)"
    assert len(schedule_table(lay).rows) == 4


def test_floor_plan_draws_bonding():
    svg = to_svg(floor_plan(_layout()))
    assert ">SBB-2<" in svg and "B-2 3/0 AWG to TBB-1" in svg and "B-1 6 AWG" in svg
    assert ">SBB-2<" not in to_svg(floor_plan(_layout(), bonding=False))
