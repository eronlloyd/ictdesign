"""Wall penetrations and windows (knockouts): where duct banks come in through a structure's
walls, the windows that let them in, and what the windows mean for racks, cables and the
people working inside (#730, phases V1 and V1b)."""

from dataclasses import replace

import pytest

from ictdesign.draw import Rect
from ictdesign.pathways import penetrations as pn
from ictdesign.pathways import vault_hardware as vh
from ictdesign.pathways.ductbank import DEFAULT_SPACING_MM, OUTSIDE_DIAMETERS_MM
from ictdesign.pathways.structures import Structure, StructureError, Window
from ictdesign.pathways.underground import DuctRoute
from ictdesign.routing.site import placement
from ictdesign.spaces.entrance import EntranceConduit
from ictdesign.spaces.floor import Floor, Layout, rect
from ictdesign.spaces.site import Site, SiteBuilding
from ictdesign.spaces.site_plan import butterfly


def _building(name, x, y, width, depth, conduit):
    floor = Layout(Floor("Level 1", rect(0, 0, width, depth)))
    floor.entrance.append(EntranceConduit("EC-1", conduit))
    return SiteBuilding(name, rect(x, y, width, depth), origin_mm=(x, y), layouts=[floor])


def _site(kind="mh-4x6x7-h20", cables=(("F-1", "ribbon-864", "Shop"),)):
    """HQ to the west, Shop to the east and POP to the south of MH-1."""
    site = Site("East campus", boundary=rect(-10000, -60000, 300000, 220000))
    site.buildings += [
        _building("HQ", 0, -10000, 30000, 20000, ((30000, 0), (27000, 0))),
        _building("Shop", 230000, -5000, 15000, 10000, ((0, 0), (3000, 0))),
        _building("POP", 120000, 100000, 20000, 15000, ((10000, 0), (10000, 3000))),
    ]
    site.structures.append(Structure("MH-1", 130000, 0, kind, "roadway"))
    site.pathways += [
        DuctRoute("D-1", ((30000, 0), (130000, 0)), a="HQ", b="MH-1", ducts=4, rows=2,
                  elevation_mm=-1100),
        DuctRoute("D-2", ((130000, 0), (230000, 0)), a="MH-1", b="Shop", ducts=4, rows=2,
                  elevation_mm=-1100),
        DuctRoute("D-3", ((130000, 0), (130000, 100000)), a="MH-1", b="POP", ducts=2,
                  elevation_mm=-900),
    ]  # fmt: skip
    for name, cable, to in cables:
        site.cables.append(placement(site, name, cable, "HQ", to))
    return site


def _with(site, *windows):
    site.structures[0] = replace(site.structures[0], windows=windows)
    return site


def test_a_route_comes_in_at_its_true_size_and_depth_below_the_ceiling():
    site = _site()
    p = {x.route: x for x in pn.penetrations(site, "MH-1")}
    od = OUTSIDE_DIAMETERS_MM[103]
    t = site.structures[0].structure_type
    ceiling = t.neck_mm + t.wall_mm  # under the neck of grade rings and the roof
    assert t.ceiling_mm == pytest.approx(ceiling)
    d1 = p["D-1"]
    assert (d1.wall, d1.columns, d1.rows) == ("west", 2, 2)
    assert d1.width_mm == pytest.approx(2 * od + DEFAULT_SPACING_MM, abs=0.1)
    assert d1.box_mm[2] == pytest.approx(1100 - ceiling, abs=0.1)  # the ducts' top
    assert d1.u_mm == pytest.approx(t.inside_width_mm / 2, abs=0.1)
    assert d1.cables == ("F-1",) and p["D-3"].cables == ()
    (a1, u, z), *_ = d1.duct_centers()
    assert a1 == "A1" and u == pytest.approx(d1.box_mm[0] + od / 2)
    assert z == pytest.approx(d1.box_mm[2] + od / 2)


def test_routes_through_one_wall_spread_along_it_unless_a_window_names_them():
    site = _site()
    site.pathways.append(DuctRoute("D-4", ((30000, 500), (130000, 500)), a="HQ", b="MH-1"))
    p = {x.route: x for x in pn.penetrations(site, "MH-1")}
    span = site.structures[0].wall_span_mm("west")
    assert (p["D-1"].u_mm, p["D-4"].u_mm) == (round(span / 3, 1), round(2 * span / 3, 1))
    _with(site, Window("KO-9", "west", 300, 700, 300, 300, route="D-4"))
    p = {x.route: x for x in pn.penetrations(site, "MH-1")}
    assert p["D-4"].u_mm == 300 and p["D-4"].window == "KO-9"
    assert p["D-1"].u_mm == round(span / 2, 1)  # the only one left to spread


def test_proposed_knockouts_hold_their_ducts_with_the_margin_and_check_clean():
    site = _site()
    ko = pn.knockouts(site, "MH-1")
    assert [(w.tag, w.wall, w.route) for w in ko] == [
        ("KO-1", "west", "D-1"), ("KO-2", "east", "D-2"), ("KO-3", "south", "D-3")]  # fmt: skip
    margin = vh.rule().window_margin_in * 25.4
    for w, p in zip(ko, pn.penetrations(site, "MH-1"), strict=True):
        assert w.width_mm % 25 == 0 and w.height_mm % 25 == 0
        assert w.width_mm >= p.width_mm + 2 * margin and w.height_mm >= p.height_mm + 2 * margin
        assert p.within(w)
    assert pn.check(_with(site, *ko), "MH-1") == []
    assert pn.knockouts(site, "MH-1", kind="window")[0].tag == "W-1"


def test_a_window_too_small_off_the_ducts_or_on_the_wrong_wall_is_found():
    site = _with(_site(), Window("KO-1", "west", 610, 300, 460, 300, route="D-1"),
                 Window("KO-2", "north", 900, 700, 400, 400, route="D-2"))  # fmt: skip
    kinds = {(p.kind, p.refs[-1]) for p in pn.check(site, "MH-1")}
    assert ("outside", "KO-1") in kinds
    assert ("route", "KO-2") in kinds
    # a route in no window, where the structure has windows: core it or add one
    assert ("outside", "D-3") in kinds


def test_windows_near_a_corner_or_each_other_and_unused_cast_windows_are_found():
    near_corner = Window("KO-1", "north", 100, 700, 150, 150)
    a, b = Window("KO-2", "north", 900, 700, 200, 200), Window("KO-3", "north", 1150, 700, 200, 200)
    cast = Window("W-1", "south", 400, 900, 300, 300, kind="window")
    off = Window("KO-4", "east", 600, 2100, 300, 300)
    site = _with(_site(), *pn.knockouts(_site(), "MH-1", start=5), near_corner, a, b, cast, off)
    got = {(p.kind, p.refs[1:]) for p in pn.check(site, "MH-1")}
    assert ("edge", ("KO-1",)) in got and ("edge", ("KO-4",)) in got
    assert ("overlap", ("KO-2", "KO-3")) in got
    assert ("unused", ("W-1",)) in got  # a knockout no route uses is left in: no problem
    assert not [k for k, r in got if r and r[0] in ("KO-2", "KO-3") and k == "unused"]
    unused = next(p for p in pn.check(site, "MH-1") if p.kind == "unused")
    assert unused.warning


def test_a_window_is_checked_where_it_is_made():
    with pytest.raises(StructureError, match="a wall is one of"):
        Window("KO-1", "up", 0, 0, 100, 100)
    with pytest.raises(StructureError, match="knockout, window"):
        Window("KO-1", "north", 0, 0, 100, 100, kind="hole")
    with pytest.raises(StructureError, match="width and a height"):
        Window("KO-1", "north", 0, 0, 0, 100)
    with pytest.raises(StructureError, match="only a below-grade"):
        Structure(
            "PED-1", 0, 0, "pedestal-10x10x36", windows=(Window("KO-1", "north", 0, 0, 1, 1),)
        )
    w = Window("KO-1", "north", 500, 500, 100, 100)
    with pytest.raises(StructureError, match="its own tag"):
        Structure("MH-1", 0, 0, "mh-4x6x7-h20", windows=[w, w])
    assert Structure("MH-1", 0, 0, "mh-4x6x7-h20", windows=[w]).windows == (w,)
    with pytest.raises(pn.PenetrationError, match="not below grade"):
        pn.penetrations(Site("S", structures=[Structure("PED-1", 0, 0, "pedestal-10x10x36")]),
                        "PED-1")  # fmt: skip


def test_racks_go_on_a_wall_with_no_window_and_stay_clear_of_the_windows_on_theirs():
    site = _site()
    site.pathways.pop()  # no D-3: the north and south walls are free
    assert vh.rack_wall(site, "MH-1").wall == "north"
    # a window in the north wall sends the racks to the free wall that has none
    r = vh.rack_wall(_with(site, Window("KO-1", "north", 900, 700, 300, 300)), "MH-1")
    assert r.wall == "south" and r.windows == ()
    # forced onto the north wall, the racking carries its window, and a rack over it is wrong
    r = vh.rack_wall(site, "MH-1", "north")
    assert [w.tag for w in r.windows] == ["KO-1"]
    found = [p for p in vh.check(r) if p.kind == "window"]
    assert found and "Rack 2" in found[0].message
    # its line of text carries the window, and reads back
    line = vh.describe(r)
    assert "window KO-1 knockout 300 × 300 mm at 900 mm, 700 mm down" in line
    assert vh.parse(line) == r
    r2 = vh.parse(line + ", for D-9")
    assert r2.windows[0].route == "D-9" and vh.parse(vh.describe(r2)) == r2
    # a closure hung on a window is found too
    r3 = vh.parse(f"{vh.describe(r)}; closure SC-1 inline-closure-96 at 900 mm, 700 mm down")
    assert any("Closure SC-1" in p.message for p in vh.check(r3) if p.kind == "window")


def test_cables_turning_in_through_the_entry_or_the_work_area_or_with_no_room_are_flagged(
    monkeypatch,
):
    site = _site("mh-3x5x4-h20", cables=(("C-1", "filled-copper-100-24awg", "POP"),))
    got = {(p.kind, p.refs[-1]) for p in pn.check(site, "MH-1")}
    # the copper's 250 mm bend off the south wall sweeps under the cover and in front of the
    # racks on the north wall, across the 914 mm wide hole
    assert ("entry", "D-3") in got and ("work", "D-3") in got
    assert all(p.warning for p in pn.check(site, "MH-1") if p.kind in ("entry", "work"))
    # a cable that needs more room to bend than the hole has across
    monkeypatch.setattr(pn, "_bend_mm", lambda site, names: 1000.0 if names else 0.0)
    bends = [p for p in pn.check(site, "MH-1") if p.kind == "bend"]
    # 1524 mm in front of the west wall is room enough; 914 mm off the south wall is not
    assert {p.refs[-1] for p in bends} == {"D-3"}
    assert "914 mm across" in next(p.message for p in bends if p.refs[-1] == "D-3")


def test_the_sweep_is_the_floor_in_front_of_the_wall():
    s = Structure("MH-1", 0, 0, "mh-4x6x7-h20")
    assert pn.sweep_mm(s, "north", 100, 400, 300) == (100.0, 0.0, 400.0, 300.0)
    assert pn.sweep_mm(s, "west", 100, 400, 300) == (0.0, 819.2, 300.0, 1119.2)
    assert pn.sweep_mm(s, "east", 100, 400, 5000) == (0.0, 100.0, 1828.8, 400.0)


def test_the_butterfly_draws_each_window_round_its_ducts():
    site = _site()
    _with(site, *pn.knockouts(site, "MH-1"), Window("KO-9", "north", 900, 700, 300, 300))
    d = butterfly(site, "MH-1")
    rects = {r.title.split()[0]: r for r in d.items
             if isinstance(r, Rect) and r.title.startswith("KO-")}  # fmt: skip
    assert set(rects) == {"KO-1", "KO-2", "KO-3", "KO-9"}
    assert rects["KO-9"].style == "window-knockout"
    ko1 = rects["KO-1"]
    ducts = [c for c in d.items if getattr(c, "style", "") == "duct"
             and c.title.startswith("D-1 ")]  # fmt: skip
    assert len(ducts) == 4
    for c in ducts:  # every duct drawn inside its window
        assert ko1.x <= c.cx - c.r and c.cx + c.r <= ko1.x + ko1.w
        assert ko1.y <= c.cy - c.r and c.cy + c.r <= ko1.y + ko1.h
    assert any(getattr(t, "text", "") == "D-1 · KO-1" for t in d.items)


def test_the_schedule_lists_each_penetration_and_each_unused_window():
    site = _site()
    _with(site, *pn.knockouts(site, "MH-1"), Window("KO-9", "north", 900, 700, 300, 300))
    rows = pn.schedule(site, "MH-1")
    assert len(rows[0]) == len(pn.SCHEDULE_HEADER)
    assert [(r[1], r[2], r[3]) for r in rows] == [
        ("west", "KO-1", "D-1"), ("east", "KO-2", "D-2"), ("south", "KO-3", "D-3"),
        ("north", "KO-9", "")]  # fmt: skip
    assert rows[0][4] == "4 × 103 mm, 2 rows" and rows[0][8] == "F-1"
    assert rows[-1][-1] == "left in"
    # cored where there is no window: the opening is the ducts' own size
    assert pn.schedule(_site(), "MH-1")[0][2] == ""


def test_a_wall_is_drawn_to_scale_with_its_windows_and_ducts_dimensioned():
    from ictdesign.draw import Circle, Dim

    site = _site()
    _with(site, *pn.knockouts(site, "MH-1"))
    d = pn.wall_drawing(site, "MH-1", "west")
    ko = next(r for r in d.items if isinstance(r, Rect) and r.title.startswith("KO-1"))
    w = site.structures[0].windows[0]
    assert (ko.w, ko.h) == (w.width_mm, w.height_mm) and ko.dash
    ducts = [c for c in d.items if isinstance(c, Circle)]
    assert len(ducts) == 4 and ducts[0].r == pytest.approx(OUTSIDE_DIAMETERS_MM[103] / 2)
    dims = {x.text for x in d.items if isinstance(x, Dim)}
    assert {f"{w.box_mm[0]:.0f}", f"{w.box_mm[2]:.0f}", "1219", "2134"} <= dims


def test_ducts_are_numbered_by_wall_from_the_left_and_down_the_rows():
    site = _site()
    ids = pn.duct_ids(site, "MH-1")
    assert [ids[("D-1", p)] for p in ("A1", "A2", "B1", "B2")] == ["W1", "W2", "W3", "W4"]
    assert ids[("D-2", "A1")] == "E1" and ids[("D-3", "A2")] == "S2"
    # two routes on one wall count on from the left one
    site.pathways.append(DuctRoute("D-4", ((30000, 500), (130000, 500)), a="HQ", b="MH-1"))
    ids = pn.duct_ids(site, "MH-1")
    assert (ids[("D-1", "A1")], ids[("D-4", "A1")]) == ("W1", "W5")


def test_each_duct_end_gets_the_seal_its_cables_need():
    from ictdesign.pathways.structures import DuctSeal

    site = _site(cables=(("F-1", "loose-tube-144", "Shop"), ("F-2", "loose-tube-144", "Shop"),
                         ("C-1", "filled-copper-100-24awg", "POP")))  # fmt: skip
    ends = {e.id: e for e in pn.duct_ends(site, "MH-1")}
    assert ends["E2"].seal == "duct-plug" and not ends["E2"].cables
    assert ends["S1"].seal == "cable-seal" and ends["S1"].cables == ("C-1",)
    assert ends["E1"].seal == "multi-cable-seal" and len(ends["E1"].cables) == 2
    assert pn.check(site, "MH-1") == [p for p in pn.check(site, "MH-1") if p.warning]
    # innerducts: the duct is sealed round them, each innerduct on its own
    site.pathways[1] = replace(site.pathways[1], innerducts=3, innerduct_mm=32)
    ends = {e.id: e for e in pn.duct_ends(site, "MH-1")}
    assert ends["E1"].seal == "innerduct-seal" and ends["E1"].innerducts == 3
    assert {ends[f"E1.{k}"].seal for k in (1, 2, 3)} <= {"cable-seal", "duct-plug"}
    assert ends["E1.1"].inside_mm == 32
    # what a structure says otherwise, and what check finds wrong with it
    site.structures[0] = replace(site.structures[0], seals=(
        DuctSeal("S1", "duct-plug"), DuctSeal("S2", "none"), DuctSeal("E2", "cable-seal"),
        DuctSeal("W1", "innerduct-seal"), DuctSeal("E1.1", projection_mm=80)))  # fmt: skip
    got = {(p.kind, p.refs[-1]) for p in pn.check(site, "MH-1")}
    assert {("seal", "S1"), ("unsealed", "S2"), ("seal", "E2"), ("seal", "W1"),
            ("projection", "E1.1")} <= got  # fmt: skip
    rows = {r[1]: r for r in pn.seal_schedule(site, "MH-1")}
    assert rows["S2"][6] == "open" and rows["E1.1"][7] == "80"
    with pytest.raises(StructureError, match="out from the wall"):
        DuctSeal("W1", projection_mm=-1)
    site.structures[0] = replace(site.structures[0], seals=(DuctSeal("X9", "none"),))
    with pytest.raises(pn.PenetrationError, match="no duct X9"):
        pn.duct_ends(site, "MH-1")
    site.structures[0] = replace(site.structures[0], seals=(DuctSeal("W1", "duct-cork"),))
    with pytest.raises(pn.PenetrationError, match="No seal"):
        pn.duct_ends(site, "MH-1")


def test_the_seals_are_counted_and_drawn():
    from ictdesign.spaces import site_bom

    site = _site()
    counted = {row[3]: row[0] for row in site_bom.bom(site) if "seal" in row[3] or "plug" in row[3]}
    ends = pn.duct_ends(site, "MH-1")
    assert sum(counted.values()) == len(ends)
    assert counted["duct plug"] == sum(e.seal == "duct-plug" for e in ends)
    d = pn.seal_details()
    titles = {getattr(x, "title", "") for x in d.items}
    assert {s.label for s in vh.seals()} <= titles
