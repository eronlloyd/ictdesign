"""Telecommunications space sizes (spaces.sizing, #571 step 11)."""

from ictdesign.cabling.horizontal import Outlet
from ictdesign.spaces.floor import Floor, Layout, Space, rect
from ictdesign.spaces.sizing import (
    check,
    dimensions_mm,
    rules,
    schedule,
    schedule_csv,
    schedule_table,
    served_m2,
    tr_size,
    tr_sizes,
)


def _layout(tr_w=3000, tr_d=3400, office_w=24000) -> Layout:
    tr = Space("telecommunications-room", "TR-2", rect(30000, 14000, tr_w, tr_d))
    er = Space("equipment-room", "ER-1", rect(30000, 0, 6000, 4000))
    office = Space("work-area", "Office", rect(0, 0, office_w, 14000), served_by=tr)
    return Layout(Floor("Level 2", rect(0, 0, 40000, 30000)), spaces=[tr, er, office])


def test_data():
    assert [t.max_served_m2 for t in tr_sizes()] == [500, 800, 1000]
    assert tr_size(1200) is None and tr_size(450).depth_mm == 2200
    assert rules().er_min_m2 == 14


def test_served_area_from_served_by_and_outlets():
    lay = _layout()
    tr = lay.spaces[0]
    assert served_m2(lay, tr) == 336.0
    lay.spaces.append(Space("work-area", "Lab", rect(0, 14000, 10000, 10000)))
    lay.outlets.append(Outlet("2-501", 5000, 20000, served_from="TR-2"))
    assert served_m2(lay, tr) == 436.0
    assert dimensions_mm(tr) == (3000, 3400)


def test_whole_floor_when_nothing_names_it():
    tr = Space("telecommunications-room", "TR-9", rect(0, 0, 3000, 3400))
    lay = Layout(Floor("Level 9", rect(0, 0, 30000, 30000)), spaces=[tr])
    assert served_m2(lay, tr) == 900.0
    assert check(lay) == []  # 3.4 m x 3 m serves up to 1000 m²
    lay.spaces[0] = Space("telecommunications-room", "TR-9", rect(0, 0, 3000, 2800))
    assert [p.kind for p in check(lay)] == ["size"]


def test_clean_and_problems():
    assert check(_layout()) == []
    lay = _layout(tr_w=2500, tr_d=2500, office_w=30000)
    lay.spaces.append(
        Space("work-area", "Annex", rect(0, 14000, 40000, 16000), served_by=lay.spaces[0])
    )
    lay.spaces[1] = Space("equipment-room", "ER-1", rect(30000, 0, 3000, 3000), ceiling_mm=2200)
    found = [(p.kind, p.refs, p.warning) for p in check(lay)]
    assert ("served", ("TR-2",), False) in found  # 640 m² of annex and 420 m² of office
    assert ("size", ("TR-2",), False) in found
    assert ("size", ("ER-1",), False) in found  # 9 m² of 14
    assert ("height", ("ER-1",), True) in found


def test_te_served_limit():
    te = Space("telecommunications-enclosure", "TE-1", rect(0, 0, 1000, 600))
    lay = Layout(Floor("Warehouse", rect(0, 0, 80000, 60000)), spaces=[te])
    assert [p.kind for p in check(lay)] == ["served"]


def test_schedule():
    lay = _layout()
    rows = schedule(lay)
    assert rows[0] == ("TR-2", "telecommunications room", "3.4 x 3", "10.2", "336",
                       "3 m x 2.2 m", "ok")  # fmt: skip
    assert rows[1][-2:] == ("14 m²", "ok")
    assert schedule_csv(lay).splitlines()[0].startswith("Id,Space,Kind,Size (m)")
    assert len(schedule_table(lay).rows) == 2


def test_floor_plan_outlines_small_rooms():
    from ictdesign.draw import to_svg
    from ictdesign.spaces.floor import floor_plan

    lay = _layout(tr_w=2500, tr_d=2500)
    svg = to_svg(floor_plan(lay, sizing=True))
    assert "too small: needs 3 x 2.2 m" in svg
    assert "too small" not in to_svg(floor_plan(lay))
