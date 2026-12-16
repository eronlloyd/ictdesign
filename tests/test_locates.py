"""Finding buried plant: locate colors, separation from other utilities, tracer and tape (#670)."""

import pytest

from ictdesign.cabling.osp import Placement
from ictdesign.pathways import locates
from ictdesign.pathways.locates import LocatesError, Utility, approaches, check, locating
from ictdesign.pathways.structures import Structure
from ictdesign.pathways.underground import DuctRoute
from ictdesign.spaces.site import Site


def _site(**route) -> Site:
    site = Site(
        "Campus",
        structures=[
            Structure("HH-1", 0, 0, "handhole-30x48x36-t22"),
            Structure("HH-2", 400000, 0, "handhole-30x48x36-t22"),
        ],
    )
    kw = {"elevation_mm": -610} | route
    site.pathways.append(DuctRoute("D-1", ((0, 0), (400000, 0)), a="HH-1", b="HH-2", **kw))
    return site


def test_colors_follow_the_uniform_code():
    assert {c.slug: c.color for c in locates.colors()} == {
        "electric": "red",
        "communication": "orange",
        "gas": "yellow",
        "water": "blue",
        "reclaimed": "purple",
        "sewer": "green",
        "survey": "pink",
        "proposed": "white",
    }
    assert "survey" not in locates.UTILITY_KINDS
    with pytest.raises(LocatesError, match="not a utility kind"):
        Utility("X", "survey", ((0, 0), (1, 0)))
    with pytest.raises(LocatesError, match="Unknown locate color"):
        locates.color("chartreuse")


def test_crossing_measures_the_vertical_clear_distance():
    site = _site()
    # 100 mm gas main whose top is 200 mm under the 114.3 mm duct's bottom: 200 mm clear
    site.utilities.append(
        Utility("G-1", "gas", ((100000, -3000), (100000, 3000)), -610 - 114.3 - 200 - 50, 100)
    )
    (a,) = approaches(site)
    assert (a.where, a.station_m, a.distance_mm, a.required_mm, a.ok) == (
        "crossing",
        100.0,
        200.0,
        300.0,
        False,
    )
    (p,) = check(site)
    assert p.kind == "separation" and p.refs == ("D-1", "G-1") and p.severity == "error"


def test_duct_bank_needs_only_the_concrete_separation_from_power():
    bank = _site(formation="duct-bank")
    bank.utilities.append(Utility("E-1", "electric", ((0, 300), (400000, 300)), -900, 100))
    (a,) = approaches(bank)
    assert a.where == "parallel" and a.required_mm == 75.0 and a.ok
    buried = _site()
    buried.utilities.append(Utility("E-1", "electric", ((0, 300), (400000, 300)), -900, 100))
    assert approaches(buried)[0].required_mm == 300.0


def test_far_utilities_are_not_reported():
    site = _site()
    site.utilities.append(Utility("W-1", "water", ((0, 5000), (400000, 5000)), -1200, 150))
    assert approaches(site) == []
    assert approaches(site, within_factor=100) != []


def test_tracer_follows_the_cables_and_the_duct():
    site = _site()
    (lo,) = locating(site)
    assert lo.tracer and lo.access == ("HH-1", "HH-2")
    assert lo.test_stations_m == (133.333, 266.667)  # 400 m: no run past 152.4 m
    site.cables.append(Placement("F-1", "loose-tube-armored-144", ("D-1",)))
    (lo,) = locating(site)
    assert not lo.dielectric and not lo.tracer and lo.test_stations_m == ()
    steel = _site(conduit="rmc")
    assert not locating(steel)[0].tracer


def test_leaving_the_tracer_or_tape_out_warns():
    site = _site(tracer=False, tape=False)
    kinds = {(p.kind, p.severity) for p in check(site)}
    assert kinds == {("tracer", "warning"), ("tape", "warning")}
    assert {p.kind for p in check(_site(formation="bore", tracer=False))} == {"tracer"}


def test_tape_too_close_to_a_shallow_route_warns():
    (p,) = check(_site(elevation_mm=-400))
    assert p.kind == "tape" and "400 mm of cover" in p.message


def test_site_check_and_names_include_utilities():
    site = _site()
    site.utilities.append(Utility("HH-1", "water", ((0, 5000), (1000, 5000))))
    assert ("name", ("HH-1",)) in [(p.kind, p.refs) for p in site.check()]
    assert ("utility", "HH-1") in site.named()


def test_schedule_rows():
    site = _site()
    site.utilities.append(Utility("W-1", "water", ((200000, -2000), (200000, 2000)), -1200, 200))
    assert locates.schedule(site) == [
        ("D-1", "W-1", "water", "crossing", 200.0, 375.7, 300.0, "yes")
    ]
