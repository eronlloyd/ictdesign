"""The site around the buildings (spaces.site, #670 phase 0)."""

import pytest

from ictdesign.pathways.structures import Pole, Structure
from ictdesign.spaces.entrance import EntranceConduit
from ictdesign.spaces.floor import Floor, Layout, rect
from ictdesign.spaces.site import Site, SiteBuilding, SiteError, SiteSpace


def _hq(**kw) -> SiteBuilding:
    lay = Layout(Floor("Level 1", rect(0, 0, 20000, 10000)))
    lay.entrance.append(EntranceConduit("EC-1", ((0, 4000), (3000, 4000))))
    lay.entrance.append(EntranceConduit("EC-2", ((20000, 1000), (18000, 1000))))
    return SiteBuilding("HQ", rect(50000, 20000, 20000, 10000), origin_mm=(50000, 20000),
                        layouts=[lay], **kw)  # fmt: skip


def test_floor_points_land_on_the_site_grid():
    b = _hq()
    assert b.entrances() == [("Level 1", "EC-1", (50000.0, 24000.0)),
                             ("Level 1", "EC-2", (70000.0, 21000.0))]  # fmt: skip


def test_a_turned_building_turns_its_floor_plans():
    # turned 90 degrees counter-clockwise on the page: east on the floor plan is north on site
    b = _hq(rotation_deg=90)
    assert b.site_point((1000, 0)) == pytest.approx((50000, 19000))
    assert b.site_point((0, 1000)) == pytest.approx((51000, 20000))


def test_names_must_be_unique_across_the_site():
    site = Site("S", buildings=[_hq()],
                structures=[Structure("HQ", 0, 0, "handhole-13x24x18-t8")])  # fmt: skip
    [p] = site.check()
    assert (p.kind, p.refs) == ("name", ("HQ",))


def test_items_outside_the_boundary():
    site = Site("S", boundary=rect(0, 0, 100000, 100000), buildings=[_hq()],
                poles=[Pole("P-9", 150000, 5000, length_m=12)],
                spaces=[SiteSpace("hut", "HUT-1", rect(99000, 0, 2000, 2000))])  # fmt: skip
    assert sorted((p.kind, p.refs) for p in site.check()) == [
        ("boundary", ("HUT-1",)), ("boundary", ("P-9",))]  # fmt: skip
    on_line = Site("S", boundary=rect(0, 0, 100000, 100000),
                   structures=[Structure("HH-1", 0, 50000, "handhole-13x24x18-t8")])  # fmt: skip
    assert on_line.check() == []


def test_structures_and_spaces_stand_outside_buildings():
    site = Site("S", buildings=[_hq()],
                structures=[Structure("HH-1", 60000, 25000, "handhole-13x24x18-t8"),
                            Structure("HH-2", 40000, 25000, "handhole-13x24x18-t8")],
                spaces=[SiteSpace("controlled-environment-vault", "CEV-1",
                                  rect(65000, 25000, 3000, 2000))])  # fmt: skip
    assert [(p.kind, p.refs) for p in site.check()] == [
        ("building", ("HH-1", "HQ")), ("building", ("CEV-1", "HQ"))]  # fmt: skip


def test_structure_problems_come_through():
    site = Site("S", structures=[Structure("HH-1", 0, 0, "handhole-13x24x18-t8",
                                           setting="roadway")])  # fmt: skip
    assert [p.kind for p in site.check()] == ["rating"]


def test_crs_tie_flips_y_to_northing():
    site = Site("S", crs="EPSG:2272", origin_m=(2_690_000.0, 240_000.0))
    assert site.to_crs((10_000, 5_000)) == (2_690_010.0, 239_995.0)


def test_bad_inputs_are_refused():
    with pytest.raises(SiteError, match="Unknown site space kind"):
        SiteSpace("manhole", "MH-1", rect(0, 0, 1, 1))
    with pytest.raises(SiteError, match="three points"):
        SiteBuilding("B", ((0, 0), (1, 1)))
    assert SiteSpace("outdoor-cabinet", "FDH-1", rect(0, 0, 1, 1)).abbreviation == "CAB"
