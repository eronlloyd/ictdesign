"""Vault racking: racks, arms, saddles, anchors, closure brackets, text lines, checks and
drawings, and the racking a site's maintenance holes get (#730 phase 4)."""

import pytest

from ictdesign.cabling.osp import Closure
from ictdesign.draw import svg_file
from ictdesign.lines import LineError
from ictdesign.pathways import vault_hardware as vh
from ictdesign.pathways.structures import Structure
from ictdesign.pathways.underground import DuctRoute
from ictdesign.routing.site import placement
from ictdesign.spaces import site_bom
from ictdesign.spaces.entrance import EntranceConduit
from ictdesign.spaces.floor import Floor, Layout, rect
from ictdesign.spaces.site import Site, SiteBuilding

HEAD = "MH-1 north wall, mh-4x6x7-h20: 3 × 36 in rack at 610 mm"


def _building(name, x, y, width, depth, conduit):
    floor = Layout(Floor("Level 1", rect(0, 0, width, depth)))
    floor.entrance.append(EntranceConduit("EC-1", conduit))
    return SiteBuilding(name, rect(x, y, width, depth), origin_mm=(x, y), layouts=[floor])


def _site(cables=(("F-1", "ribbon-864"), ("F-2", "loose-tube-144"), ("F-3", "loose-tube-144"))):
    site = Site("East campus", boundary=rect(-10000, -60000, 300000, 120000))
    site.buildings += [
        _building("HQ", 0, -10000, 30000, 20000, ((30000, 0), (27000, 0))),
        _building("Shop", 230000, -5000, 15000, 10000, ((0, 0), (3000, 0))),
    ]
    site.structures.append(Structure("MH-1", 130000, 0, "mh-4x6x7-h20", "roadway"))
    site.pathways += [
        DuctRoute("D-1", ((30000, 0), (130000, 0)), a="HQ", b="MH-1", ducts=4, rows=2),
        DuctRoute("D-2", ((130000, 0), (230000, 0)), a="MH-1", b="Shop", ducts=4, rows=2),
    ]
    for name, cable in cables:
        site.cables.append(placement(site, name, cable, "HQ", "Shop"))
    return site


def test_every_rack_and_arm_comes_from_the_data_with_a_source():
    assert [r.length_in for r in vh.racks()] == [18, 24, 36, 48, 60]
    assert all(r.source for r in vh.racks()) and all(a.source for a in vh.arms())
    assert vh.rack(36).slots == 24 and vh.rack(36).pitch_mm == pytest.approx(38.1)
    assert vh.arm(8).rated_n == pytest.approx(250 * 4.448222)
    with pytest.raises(vh.VaultHardwareError, match="stock racks are 18, 24"):
        vh.rack(30)
    with pytest.raises(vh.VaultHardwareError, match="stock arms are 4, 6"):
        vh.arm(5)
    with pytest.raises(vh.VaultHardwareError, match="No vault part"):
        vh.vault_part("cable-sadle")


def test_racks_are_centered_on_the_wall_and_the_parts_counted():
    r = vh.parse(f"{HEAD}; 8 in arm at slot 2: F-1 loose-tube-144, F-2 loose-tube-144; "
                 "6 in arm at slot 6: C-1 25 mm")  # fmt: skip
    assert r.span_mm == pytest.approx(72 * 25.4) and r.depth_mm == pytest.approx(84 * 25.4)
    assert r.positions_mm == (304.4, 914.4, 1524.4)
    counts = {p.slug: n for n, p in r.items()}
    assert counts == {
        "cable-rack-36in": 3,
        "wedge-anchor-1-2in": 9,
        "rack-arm-8in": 3,
        "rack-arm-6in": 3,
        "cable-saddle": 9,
    }
    assert r.level_z_mm(r.levels[1]) == pytest.approx(305 + 6 * 38.1)
    assert vh.check(r) == []


def test_each_line_reads_back_from_its_description():
    for text in (
        HEAD,
        f"{HEAD}, top 250 mm; 8 in arm at slot 2: F-1 loose-tube-144",
        f"{HEAD}; 4 in arm at slot 3: C-1 25 mm; closure SC-1 inline-closure-96 at 914 mm, "
        "1700 mm down",
    ):
        r = vh.parse(text)
        assert vh.parse(vh.describe(r)) == r


def test_diagnose_points_at_each_bad_word():
    text = "MH-1 northe wall, mh-4x6x7-h20: 3 × 30 in rack at 610 mm; 5 in arm at slot 2: F-1 x"
    errs = vh.diagnose(text)
    assert [text[e.span[0] : e.span[1]] for e in errs] == [
        "northe",
        "30",
        "5 in arm at slot 2: F-1 x",
    ]
    assert "north" in errs[0].message
    with pytest.raises(LineError, match="starts with the structure"):
        vh.parse("north wall racks")
    with pytest.raises(LineError, match="semicolons"):
        vh.parse(f"{HEAD}; hooks everywhere")


def test_check_finds_spacing_depth_slots_gap_reach_load_and_closure_clearance():
    wide = vh.parse("MH-1 north wall, mh-4x6x7-h20: 2 × 36 in rack at 1219 mm")
    assert [p.kind for p in vh.check(wide)] == ["spacing"]
    assert "Use 3 racks" in vh.check(wide)[0].message
    off = vh.parse("MH-1 north wall, mh-4x6x7-h20: 4 × 36 in rack at 610 mm")
    assert "fit" in [p.kind for p in vh.check(off)]
    deep = vh.parse("MH-1 north wall, mh-4x6x7-h20: 3 × 60 in rack at 610 mm")
    assert [p.kind for p in vh.check(deep)] == ["depth"]
    assert "use a 48 in rack" in vh.check(deep)[0].message
    levels = vh.parse(f"{HEAD}; 4 in arm at slot 2: C-1 25 mm; 4 in arm at slot 3: C-2 25 mm; "
                      "4 in arm at slot 30: C-3 25 mm")  # fmt: skip
    assert [p.kind for p in vh.check(levels)] == ["gap", "slot"]
    copper = ", ".join(f"C-{i} filled-copper-100-24awg" for i in range(1, 4))
    reach = vh.parse(f"{HEAD}; 4 in arm at slot 2: {copper}")
    [p] = vh.check(reach)
    assert p.kind == "reach" and "use 6 in arms" in p.message
    heavy = ", ".join(f"C-{i} 25 mm" for i in range(1, 4))
    assert vh.check(vh.parse(f"{HEAD}; 6 in arm at slot 2: {heavy}")) == []  # no weight: no load
    # 12 copper cables of 0.75 kg/m over 610 mm: 54 N, under a 14 in arm's 890 N rating
    many = ", ".join(f"C-{i} filled-copper-100-24awg" for i in range(1, 13))
    assert [p.kind for p in vh.check(vh.parse(f"{HEAD}; 14 in arm at slot 2: {many}"))] == ["reach"]
    near = vh.parse(f"{HEAD}; 6 in arm at slot 2: C-1 25 mm; "
                    "closure SC-1 inline-closure-96 at 610 mm, 600 mm down")  # fmt: skip
    assert [p.kind for p in vh.check(near)] == ["closure"]
    assert "from a rack" in vh.check(near)[0].message
    under = vh.parse(f"{HEAD}; closure SC-1 inline-closure-96 at 914 mm, 1700 mm down")
    assert vh.check(under) == []
    # a dome hung exactly the clearance below the lowest arms (slot 2 at 381 mm) is clear of them
    arms = f"{HEAD}; 4 in arm at slot 2: C-1 25 mm; closure SC-1 dome-closure-144 at 610 mm"
    assert vh.check(vh.parse(f"{arms}, 813.6 mm down")) == []
    assert "from the arms at slot 2" in vh.check(vh.parse(f"{arms}, 790 mm down"))[0].message
    floor = vh.parse(f"{HEAD}; closure SC-1 inline-closure-96 at 914 mm, 2050 mm down")
    assert "off the floor" in vh.check(floor)[0].message


def test_an_arm_loaded_past_its_rating_is_flagged(monkeypatch):
    r = vh.parse(f"{HEAD}; 8 in arm at slot 2: C-1 filled-copper-100-24awg")
    assert vh.check(r) == []
    # 0.75 kg/m over 610 mm is 4.5 N: an arm rated 1 lbf (4.4 N) is overloaded
    monkeypatch.setattr(vh, "arm", lambda length_in: vh.Arm(length_in, 1, "test"))
    [p] = vh.check(r)
    assert p.kind == "load" and "carries 4 N" in p.message


def test_rack_wall_racks_the_long_free_wall_for_the_cables_through_it():
    site = _site()
    r = vh.rack_wall(site, "MH-1")
    assert r.wall == "north"  # the ducts come in the east and west walls
    assert r.rack_in == 48  # 60 in leaves less than 305 mm to the floor
    assert r.count == 3 and r.spacing_mm == pytest.approx((72 * 25.4 - 610) / 2, abs=0.1)
    assert [c.name for lv in r.levels for c in lv.cables] == ["F-1", "F-2", "F-3"]
    assert [lv.slot for lv in r.levels] == [2, 5]
    assert vh.check(r) == []
    assert vh.rack_wall(site, "MH-1", "south").wall == "south"
    with pytest.raises(vh.VaultHardwareError, match="no structure"):
        vh.rack_wall(site, "MH-9")


def test_closures_hang_between_racks_or_under_them():
    site = _site()
    site.closures.append(Closure("SC-1", "MH-1", "inline-closure-96"))
    r = vh.rack_wall(site, "MH-1")
    [c] = r.closures
    # 600 mm long, too wide for the 609 mm between racks with 152 mm each side: under them
    assert c.u_mm == pytest.approx(r.span_mm / 2, abs=0.1)
    assert c.z_mm > r.top_mm + r.rack.length_mm
    assert vh.check(r) == []
    long = vh.Racking("MH-2", "east", "mh-6x12x7-h20", 36, 2, 610)
    assert long.span_mm == pytest.approx(72 * 25.4)  # an end wall: the structure's width


def test_rackings_and_the_site_bill_count_the_hardware_once():
    site = _site()
    site.closures.append(Closure("SC-1", "MH-1", "inline-closure-96"))
    [r] = vh.rackings(site)
    assert r.structure == "MH-1"
    rows = {row[2]: row[0] for row in site_bom.bom(site)}
    assert rows["generic:cable-rack-48in"] == 3
    assert rows["generic:rack-arm-4in"] == 6
    assert rows["generic:closure-bracket"] == 2
    assert rows["generic:inline-closure-96"] == 1  # counted with the site's closures only
    assert vh.bom([r])[0] == (3, "cable-rack-48in", "cable rack, 48 in")


def test_a_hand_hole_is_not_racked_and_a_pedestal_has_no_walls():
    site = _site()
    site.structures[0] = Structure("MH-1", 130000, 0, "handhole-30x48x36-t22")
    assert vh.rackings(site) == []
    site.structures.append(Structure("PED-1", 0, 5000, "pedestal-10x10x36"))
    with pytest.raises(vh.VaultHardwareError, match="not below grade"):
        vh.rack_wall(site, "PED-1")


def test_drawings_number_every_part_and_dimension_the_racks():
    site = _site()
    site.closures.append(Closure("SC-1", "MH-1", "inline-closure-96"))
    r = vh.rack_wall(site, "MH-1")
    svg = svg_file(vh.racking_drawing(r)).decode()
    assert "MH-1 north wall racking" in svg
    for label in ("cable rack, 48 in", "rack arm, 4 in", "cable saddle", "splice closure wall"):
        assert label in svg
    assert "48 in rack" in svg and "wall 1829" in svg and "Section at a rack" in svg
    parts = svg_file(vh.parts_drawing()).decode()
    assert all(r.part.label in parts for r in vh.racks())
