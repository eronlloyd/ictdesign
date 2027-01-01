"""Entrance facilities on the floor plan (spaces.entrance, #571 step 9)."""

import pytest

from ictdesign.draw import to_svg
from ictdesign.spaces.bonding import Bond, Busbar
from ictdesign.spaces.entrance import (
    Demarc,
    EntranceCable,
    EntranceConduit,
    EntranceError,
    Protector,
    check,
    conduit_fill,
    inside_length_m,
    media,
    media_kinds,
    rules,
    schedule,
    schedule_csv,
    schedule_table,
)
from ictdesign.spaces.floor import Floor, Layout, Space, floor_plan, rect


def _layout() -> Layout:
    er = Space("entrance-room", "ER-1", rect(0, 0, 4000, 4000))
    lay = Layout(Floor("Level 1", rect(0, 0, 20000, 10000)), spaces=[er])
    lay.entrance += [
        EntranceConduit("EC-1", ((0, 1000), (2000, 1000)), provider="Telco"),
        EntranceConduit("EC-2", ((0, 1500), (2000, 1500)), spare=True),
        EntranceCable("OSP-1", "Telco", "copper", "EC-1", od_mm=30, end="PR-1", pairs=100),
        EntranceCable("OSP-2", "Telco", "fiber", "EC-1", od_mm=14, end="DM-1"),
        Protector("PR-1", 2500, 1000, "Telco", pairs=100),
        Demarc("DM-1", 2500, 2500, "Telco"),
        Busbar("PBB", 3000, 3500, role="PBB"),
        Bond("BC-1", "equipment", "PBB", "PR-1", points=((2500, 3500),)),
    ]
    lay.bonding = [x for x in lay.entrance if isinstance(x, (Busbar, Bond))]
    lay.entrance = [x for x in lay.entrance if not isinstance(x, (Busbar, Bond))]
    return lay


def test_clean_entrance():
    assert check(_layout()) == []


def test_data():
    assert rules().min_size == 103
    assert media("copper").metallic and not media("fiber").metallic
    assert {m.slug for m in media_kinds()} >= {"copper", "coax", "fiber", "fiber-conductive"}
    with pytest.raises(EntranceError):
        media("rope")
    with pytest.raises(EntranceError):
        EntranceConduit("X", ((0, 0),))


def test_lengths_and_fill():
    lay = _layout()
    [osp1, osp2] = [x for x in lay.entrance if isinstance(x, EntranceCable)]
    assert inside_length_m(lay, osp1) == 2.5
    assert inside_length_m(lay, osp2) == 3.6  # 2 m of conduit, then 1.6 m to DM-1
    assert round(conduit_fill(lay, lay.entrance[0]).fill_pct, 1) == 10.6
    assert conduit_fill(lay, lay.entrance[1]) is None


def test_problems():
    lay = _layout()
    lay.entrance[1] = EntranceConduit("EC-2", ((0, 1500), (2000, 1500)), size=78)
    lay.entrance += [
        EntranceCable("CATV", "Cable co", "coax", "EC-9", od_mm=10),
        EntranceCable("OSP-3", "Telco", "copper", "EC-1", od_mm=20, end="PR-1", pairs=50),
        EntranceCable("FX", "Campus", "fiber", "EC-2", od_mm=12, end="FAR"),  # fmt: skip
        Protector("PR-2", 2600, 400, "Cable co"),
        Demarc("DM-2", 15000, 5000, "Campus"),
    ]
    lay.entrance.append(EntranceConduit("EC-3", ((0, 6000), (18000, 6000)), provider="Campus"))
    lay.entrance[-4] = EntranceCable("FX", "Campus", "fiber", "EC-3", od_mm=12, end="DM-2")
    found = {(p.kind, p.refs, p.warning) for p in check(lay)}
    assert ("size", ("EC-2",), True) in found
    assert ("spare", ("EC-1", "EC-2", "EC-3"), True) in found
    assert ("conduit", ("CATV",), False) in found
    assert ("protector", ("CATV",), False) in found
    assert ("protector", ("PR-1",), False) in found  # 150 pairs on 100
    assert ("listed", ("FX",), False) in found  # 18 m unlisted
    assert ("demarc", ("CATV",), False) in found
    assert ("demarc", ("DM-2",), True) in found
    assert ("bond", ("PR-2",), False) in found


def test_count_and_long_bond():
    lay = _layout()
    del lay.entrance[1]
    lay.bonding[1] = Bond("BC-1", "equipment", "PBB", "PR-1", points=((9000, 3500),))
    found = {(p.kind, p.warning) for p in check(lay)}
    assert ("count", True) in found and ("bond", True) in found


def test_schedule():
    lay = _layout()
    rows = schedule(lay)
    assert rows[0] == ("EC-1", "Entrance conduit", "Telco", "103 pvc40, 10.6 % full", "2", "")
    assert rows[1][3] == "spare" or rows[1][3].endswith("spare")
    assert rows[2] == ("OSP-1", "Cable in EC-1", "Telco",
                       "Copper twisted-pair, 100 pairs, unlisted OSP", "2.5", "PR-1")  # fmt: skip
    assert schedule_csv(lay).splitlines()[0] == "Id,Tag,Item,Provider,Detail,Inside (m),Ends at"
    assert len(schedule_table(lay).rows) == 6


def test_floor_plan_draws_entrance():
    svg = to_svg(floor_plan(_layout()))
    assert ">DMARC<" in svg and ">EC-1<" in svg and ">PR-1<" in svg
    assert ">DMARC<" not in to_svg(floor_plan(_layout(), entrance=False))
