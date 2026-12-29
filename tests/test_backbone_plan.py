"""The backbone on floor plans (spaces.backbone risers, #571 step 13)."""

from ictdesign.draw import to_svg
from ictdesign.spaces.backbone import (
    BackboneCable,
    Riser,
    backbone_report,
    building,
    plan_check,
    schedule,
    schedule_csv,
    schedule_table,
)
from ictdesign.spaces.floor import Floor, Layout, Space, floor_plan, rect


def _floors() -> list[Layout]:
    out = []
    for level, kind in ((1, "entrance-room"), (2, "telecommunications-room"),
                        (3, "telecommunications-room")):  # fmt: skip
        name = "ER-1" if level == 1 else f"TR-{level}"
        lay = Layout(Floor(f"Level {level}", rect(0, 0, 36000, 20000), level=level),
                     spaces=[Space(kind, name, rect(30000, 14000, 6000, 6000))])  # fmt: skip
        lay.risers.append(Riser(f"R-{level}A", 30500, 19500, "SLV-A"))
        out.append(lay)
    return out


def _cables():
    return [BackboneCable("BB-2", "ER-1", "TR-2", "smf-os2", 24, 30, ("SLV-A",), od_mm=12,
                          a_panel="1ER.A01-42", b_panel="2TR.A01-42"),
            BackboneCable("BB-3", "ER-1", "TR-3", "smf-os2", 24, 35, ("SLV-A",), od_mm=12,
                          a_panel="1ER.A01-41", b_panel="3TR.A01-42")]  # fmt: skip


def test_building_from_plans():
    b = building("HQ", _floors(), _cables())
    assert [(s.name, s.floor, s.kind) for s in b.spaces] == [
        ("ER-1", 1, "entrance-room"), ("TR-2", 2, "telecommunications-room"),
        ("TR-3", 3, "telecommunications-room")]  # fmt: skip
    [p] = b.pathways
    assert (p.name, p.floors, p.size) == ("SLV-A", (1, 3), 103)
    report = backbone_report(b)
    assert report.problems == () and round(report.fills["SLV-A"].fill_pct, 1) == 2.4


def test_plan_check():
    floors = _floors()
    assert plan_check(floors) == []
    floors[2].risers[0] = Riser("R-3A", 31000, 19500, "SLV-A")
    floors[1].risers.append(Riser("R-2B", 1000, 1000, "SLV-B"))
    found = {(p.kind, p.refs, p.warning) for p in plan_check(floors)}
    assert found == {("align", ("R-3A", "R-2A"), False), ("space", ("R-2B",), True),
                     ("stack", ("SLV-B",), True)}  # fmt: skip


def test_bad_panel():
    cables = _cables()
    cables[0].b_panel = "TR2 rack 1"
    problems = backbone_report(building("HQ", _floors(), cables)).problems
    assert [p.kind for p in problems] == ["panel"]


def test_schedule():
    b = building("HQ", _floors(), _cables())
    assert schedule(b)[0] == ("BB-2", "ER-1", "1ER.A01-42", "TR-2", "2TR.A01-42", "smf-os2", 24,
                              "30", "SLV-A")  # fmt: skip
    assert schedule_csv(b).splitlines()[0].startswith("Cable,From,Panel,To,Panel")
    assert len(schedule_table(b).rows) == 2


def test_floor_plan_draws_risers():
    lay = _floors()[1]
    assert "R-2A · SLV-A" in to_svg(floor_plan(lay))
    assert "R-2A" not in to_svg(floor_plan(lay, risers=False))
