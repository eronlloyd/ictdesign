"""Drawings of a site's outside plant: plan, strand map, straight-line diagram (#670)."""

from dataclasses import replace

import pytest

from ictdesign.cabling.osp import Closure, Placement, Slack
from ictdesign.draw import legibility
from ictdesign.draw.svg import to_svg
from ictdesign.pathways.aerial import Span
from ictdesign.pathways.locates import Utility
from ictdesign.pathways.structures import Attachment, Guy, Pole, Structure
from ictdesign.pathways.underground import DuctRoute
from ictdesign.spaces.site import Site
from ictdesign.spaces.site_plan import (
    SitePlanError,
    butterfly,
    duct_profile,
    pole_elevation,
    site_plan,
    straight_line,
    strand_map,
)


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


def test_utility_label_sits_level_past_its_start_clear_of_the_crossing():
    # W-1 runs south across D-1 at (100000, 0); a label at its middle would sit on the route
    (t,) = [i for i in site_plan(_site()).items if getattr(i, "text", "") == "W-1 · water"]
    assert t.x == 100000 and t.y < -5000 and not t.rotate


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
    assert "200 / 220 m" in texts and "20 m coil" in texts
    assert "Splice closure at MH-2" in _titles(s)
    assert "200.0 m · duct" in texts and "50.0 m · lashed" in texts


def test_straight_line_of_an_unknown_cable():
    with pytest.raises(SitePlanError, match="places no cable 'F-9'"):
        straight_line(_site(), "F-9")


def _hole() -> Site:
    from ictdesign.spaces.site import Site as S

    site = S("Campus")
    site.structures += [
        Structure("MH-1", 0, 0, "mh-4x6x7-h20", setting="roadway"),
        Structure("MH-2", 100000, 0, "mh-4x6x7-h20", setting="roadway"),
        Structure("HH-3", 100000, 50000, "handhole-30x48x36-t22"),
    ]
    site.pathways += [
        DuctRoute(
            "D-1", ((0, 0), (100000, 0)), a="MH-1", b="MH-2", ducts=4, rows=2, elevation_mm=-760
        ),
        DuctRoute("D-2", ((100000, 0), (100000, 50000)), a="MH-2", b="HH-3", elevation_mm=-610),
    ]
    site.cables.append(Placement("F-1", "loose-tube-144", ("D-1", "D-2")))
    return site


def test_butterfly_puts_each_route_on_the_wall_it_comes_through():
    b = butterfly(_hole(), "MH-2")
    ducts = {i.title: (i.cx, i.cy) for i in b.items if getattr(i, "style", "") == "duct"}
    assert sorted(ducts) == ["D-1 A1 (W1): F-1", "D-1 A2 (W2)", "D-1 B1 (W3)", "D-1 B2 (W4)",
                             "D-2 A1 (S1): F-1"]  # fmt: skip
    assert all(x < 0 for t, (x, _) in ducts.items() if t.startswith("D-1"))  # west wall
    assert ducts["D-2 A1 (S1): F-1"][1] > 1219.2  # south wall, past the floor's width
    with pytest.raises(SitePlanError, match="no structure 'MH-9'"):
        butterfly(_hole(), "MH-9")


def test_profile_shows_cover_at_every_station():
    site = _hole()
    site.pathways[0] = DuctRoute(
        "D-1", ((0, 0), (100000, 0)), a="MH-1", b="MH-2", elevation_mm=-760, profile=((50, -300),)
    )
    texts = _texts(duct_profile(site, "D-1", vertical_scale=5))
    assert [t for t in texts if t.startswith("cover")] == ["cover 760", "cover 1060", "cover 760"]
    assert "Heights 5 × lengths" in texts
    with pytest.raises(SitePlanError, match="no duct route 'S-1'"):
        duct_profile(_site(), "S-1")


def test_pole_elevation_lists_attachments_strand_and_guys_by_height():
    site = _site()
    site.pathways[2] = Span(
        "S-1", ((250000, 0), (300000, 0)), a="P-1", b="P-2", heights_m=(7.0, 7.2)
    )
    texts = _texts(pole_elevation(site, "P-2"))
    assert "10.00 m  supply" in texts and "7.20 m  strand 6M (S-1)" in texts
    assert any(t.startswith("guy 7 m") for t in _texts(pole_elevation(site, "P-1")))
    with pytest.raises(SitePlanError, match="no pole 'P-9'"):
        pole_elevation(site, "P-9")


def test_pole_elevation_labels_never_lie_over_each_other():
    site = _site()
    site.pathways[2] = Span(
        "S-1", ((250000, 0), (300000, 0)), a="P-1", b="P-2", heights_m=(7.0, 7.2)
    )
    site.pathways.append(Span("S-2", ((300000, 0), (350000, 0)), a="P-2", b="", heights_m=(7.2, 7)))
    site.poles[1] = replace(site.poles[1], attachments=(Attachment(7.21, "supply"),))
    d = pole_elevation(site, "P-2")
    assert "7.20 m  strand 6M (S-1, S-2)" in _texts(d) and "7.21 m  supply" in _texts(d)
    assert "text-overlap" not in [p.kind for p in legibility.check(d)]


def test_a_short_ducts_label_keeps_clear_of_the_names_at_its_ends():
    site = _site()
    site.structures.append(Structure("HH-3", 210000, 0, "handhole-30x48x36-t22"))
    site.pathways.append(DuctRoute("D-9", ((200000, 0), (210000, 0)), a="MH-2", b="HH-3"))
    assert "text-overlap" not in [p.kind for p in legibility.check(site_plan(site))]


def test_straight_line_names_each_kind_of_slack():
    site = _site()
    f = site.cables[0]
    site.cables[0] = replace(f, slack=(Slack("MH-2", 15, "closure"), Slack("P-2", 30, "snowshoe"),
                                       Slack("P-2", 5)))  # fmt: skip
    texts = _texts(straight_line(site, "F-1"))
    assert "15 m closure slack" in texts and "30 m snowshoe + 5 m coil" in texts


def test_butterfly_keeps_every_duct_inside_its_wall_and_lists_the_cables_below():
    from ictdesign.cabling.osp import Placement

    site = _hole()
    site.pathways[0] = DuctRoute(
        "D-1", ((0, 0), (100000, 0)), a="MH-1", b="MH-2", ducts=9, rows=3, elevation_mm=-760
    )
    site.cables[:] = [Placement(f"F-{i}", "loose-tube-144", ("D-1", "D-2")) for i in range(1, 6)]
    b = butterfly(site, "MH-2")
    t = site.structures[1].structure_type
    west = [i for i in b.items if getattr(i, "style", "") == "duct" and i.title.startswith("D-1")]
    assert len(west) == 9
    for c in west:  # the west wall spans x -depth..0 and y 0..width on the page
        assert -t.inside_depth_mm <= c.cx - c.r and c.cx + c.r <= 0
        assert 0 <= c.cy - c.r and c.cy + c.r <= t.inside_width_mm
    listed = [i.text for i in b.items if getattr(i, "style", "") == "duct-cables"]
    assert any(x.startswith("W1 (D-1 A1): F-1") for x in listed)
