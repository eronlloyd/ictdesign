"""Drawings of a site's outside plant: plan, strand map, straight-line diagram (#670)."""

import pytest

from ictdesign.cabling.osp import Closure, Placement, Slack
from ictdesign.draw.svg import to_svg
from ictdesign.pathways.aerial import Span
from ictdesign.pathways.locates import Utility
from ictdesign.pathways.structures import Attachment, Guy, Pole, Structure
from ictdesign.pathways.underground import DuctRoute
from ictdesign.spaces.site import Site
from ictdesign.spaces.site_plan import SitePlanError, site_plan, straight_line, strand_map


def _site() -> Site:
    site = Site("Campus")
    site.structures += [
        Structure("HH-1", 0, 0, "handhole-30x48x36-t22"),
        Structure("MH-2", 200000, 0, "mh-4x6x7-h20", setting="roadway"),
    ]
    site.poles += [
        Pole("P-1", 250000, 0, 12.2, guys=(Guy(7.0, 4.0, 270),)),
        Pole("P-2", 300000, 0, 12.2, attachments=(Attachment(10.0, "supply"),)),
    ]
    site.pathways += [
        DuctRoute("D-1", ((0, 0), (200000, 0)), a="HH-1", b="MH-2", elevation_mm=-610),
        DuctRoute("D-2", ((200000, 0), (250000, 0)), a="MH-2", b="P-1", elevation_mm=-610),
        Span("S-1", ((250000, 0), (300000, 0)), a="P-1", b="P-2", section="A"),
    ]
    site.cables.append(
        Placement(
            "F-1",
            "loose-tube-144",
            ("D-1", "D-2", "S-1"),
            slack=(Slack("MH-2", 15), Slack("MH-2", 5)),
        )
    )
    site.closures.append(Closure("SC-1", "MH-2"))
    site.utilities.append(Utility("W-1", "water", ((100000, -5000), (100000, 5000)), -1500))
    return site


def _texts(d):
    return [t.text for t in d.items if hasattr(t, "text")]


def _titles(d):
    return [getattr(t, "title", "") for t in d.items]


def test_plan_draws_every_item():
    d = site_plan(_site())
    titles = _titles(d)
    assert "Duct route D-1" in titles and "Span S-1" in titles
    assert any(t.startswith("HH-1:") for t in titles) and "Splice closure SC-1 at MH-2" in titles
    assert any(t.startswith("W-1:") for t in titles)
    assert any(t.startswith("Pole P-2") for t in titles)
    assert "<svg" in to_svg(d)


def test_plan_options_leave_things_out():
    d = site_plan(_site(), utilities=False, closures=False, labels=False, title="Key plan")
    titles = _titles(d)
    assert d.title == "Key plan" and not any(t.startswith("W-1") for t in titles)
    assert not any("Splice closure" in t for t in titles) and _texts(d) == []


def test_utility_drawn_in_its_locate_color():
    (u,) = [i for i in site_plan(_site()).items if getattr(i, "title", "").startswith("W-1")]
    assert u.stroke == "#0072ce" and u.layer == "utilities"


def test_joint_use_pole_is_filled_and_guys_reach_their_anchor():
    m = strand_map(_site())
    styles = {i.title: i.style for i in m.items if getattr(i, "title", "").startswith("Pole")}
    assert [s for t, s in styles.items() if t.startswith("Pole P-2")] == ["joint-use"]
    (guy,) = [i for i in m.items if getattr(i, "title", "") == "Guy on P-1"]
    assert (guy.x2, guy.y2) == pytest.approx(
        (250000, 4000)
    )  # bearing 270 (ccw from east): south, +y
    assert "S-1 · 50.0 m · 6M · A" in _texts(m)


def test_straight_line_stations_marks_and_slack():
    s = straight_line(_site(), "F-1")
    texts = _texts(s)
    assert [t.text for t in s.items if getattr(t, "style", "") == "sld-station"] == [
        "HH-1",
        "MH-2",
        "P-1",
        "P-2",
    ]
    assert "200 / 220 m" in texts and "20 m slack" in texts
    assert "Splice closure at MH-2" in _titles(s)
    assert "200.0 m · duct" in texts and "50.0 m · lashed" in texts


def test_straight_line_of_an_unknown_cable():
    with pytest.raises(SitePlanError, match="places no cable 'F-9'"):
        straight_line(_site(), "F-9")
