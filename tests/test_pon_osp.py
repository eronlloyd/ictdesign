"""A PON defined on a site's outside plant: runs, checks, ODNs and budgets (#768)."""

import pytest

from ictdesign.cabling.osp import Closure, Placement
from ictdesign.network.pon import Odn, ont_budgets
from ictdesign.network.pon.classes import PonError
from ictdesign.network.pon.osp import (
    Olt,
    Ont,
    SitePon,
    Splitter,
    budgets,
    check,
    odns,
    parse_feed,
    port_pathways,
    runs,
)
from ictdesign.pathways.structures import Structure
from ictdesign.pathways.underground import DuctRoute
from ictdesign.spaces.floor import rect
from ictdesign.spaces.site import Site, SiteBuilding, SiteSpace


def _site() -> Site:
    site = Site("Campus")
    site.buildings += [
        SiteBuilding("HQ", rect(-15000, -10000, 12000, 20000)),
        SiteBuilding("Lab", rect(300000, -10000, 12000, 20000)),
    ]
    site.spaces.append(SiteSpace("outdoor-cabinet", "FDH-1", rect(99400, 30000, 1200, 600)))
    site.structures += [
        Structure("HH-1", 100000, 0, "handhole-30x48x36-t22"),
        Structure("HH-2", 200000, 0, "handhole-30x48x36-t22"),
    ]
    site.pathways += [
        DuctRoute("D-1", ((-3000, 0), (100000, 0)), a="HQ", b="HH-1"),
        DuctRoute("D-2", ((100000, 0), (200000, 0)), a="HH-1", b="HH-2"),
        DuctRoute("D-3", ((200000, 0), (300000, 0)), a="HH-2", b="Lab"),
        DuctRoute("D-4", ((100000, 0), (100000, 30000)), a="HH-1", b="FDH-1"),
    ]
    site.cables += [
        Placement("F-1", "loose-tube-144", ("D-1", "D-4")),  # HQ to the cabinet
        Placement("F-2", "loose-tube-72", ("D-4", "D-2", "D-3"), reel_m=150),  # cabinet to Lab
    ]
    site.closures += [Closure("SC-1", "HH-2")]
    return site


def _pon() -> SitePon:
    return SitePon(
        [Olt("OLT-1", "HQ")],
        [Splitter("SP-1", "FDH-1", "OLT-1/1", ("F-1",), split="1:32")],
        [
            Ont("ONT-1", "Lab", "SP-1/1", ("F-2",), drop_m=25),
            Ont("ONT-2", "HH-2", "SP-1/2", ("F-2",)),
        ],
    )


def test_runs_follow_the_cables_marks_with_splices_at_reel_breaks():
    r = {x.name: x for x in runs(_site(), _pon())}
    assert (r["SP-1"].a, r["SP-1"].b, r["SP-1"].length_m) == ("HQ", "FDH-1", 133.0)
    assert r["SP-1"].pathways == ("D-1", "D-4")
    # F-2 is cut into 150 m reels at SC-1 (HH-2), so the run to Lab is spliced once more
    lab = r["ONT-1"]
    assert lab.pathways == ("D-4", "D-2", "D-3")
    assert (lab.length_m, lab.splices) == (30 + 100 + 100 + 25, 3)
    assert r["ONT-2"].splices == 2  # ends at the break: no splice passed


def test_a_run_over_two_cables_changes_at_their_junction():
    site, pon = _site(), _pon()
    site.cables.append(Placement("F-3", "loose-tube-72", ("D-2", "D-3")))
    pon.onts[0] = Ont("ONT-1", "Lab", "SP-1/1", ("F-1", "F-3"))  # back along F-1 to HH-1
    r = {x.name: x for x in runs(site, pon)}["ONT-1"]
    assert r.pathways == ("D-4", "D-2", "D-3")
    assert (r.length_m, r.splices) == (230.0, 3)  # splice at HH-1 where F-1 meets F-3


def test_odn_matches_one_built_by_hand():
    site, pon = _site(), _pon()
    [odn] = odns(site, pon).values()
    hand = Odn("OLT-1/1", site="HQ", kind="co", name="OLT-1/1")
    hand.splitter("SP-1", "OLT-1/1", length_m=133.0, split="1:32", kind="cabinet",
                  site="FDH-1", splices=2, connectors=1)  # fmt: skip
    hand.ont("ONT-1", "SP-1", length_m=255.0, port=1, kind="premises", site="Lab", splices=3,
             connectors=1)  # fmt: skip
    hand.ont("ONT-2", "SP-1", length_m=130.0, port=2, kind="terminal", site="HH-2", splices=2,
             connectors=1)  # fmt: skip
    assert odn == hand
    want = ont_budgets(hand.graph, "OLT-1/1", pon_class="xgs-pon-n1")
    got = budgets(site, pon)
    assert {k: v.max_loss_db for k, v in got.items()} == {
        k: v.max_loss_db for k, v in want.items()}  # fmt: skip
    assert got["ONT-1"].length_m == pytest.approx(388.0)


def test_check_finds_what_does_not_fit():
    site, pon = _site(), _pon()
    pon.splitters.append(Splitter("SP-2", "Nowhere", "OLT-1/1", ("F-1",)))
    pon.onts += [
        Ont("ONT-3", "Lab", "SP-1/40", ("F-2",)),
        Ont("ONT-4", "Lab", "OLT-1/2", ("F-2",)),
        Ont("ONT-5", "HQ", "SP-1/3", ("F-2",)),
        Ont("ONT-1", "Lab", "SP-1/4", ("F-2",)),
    ]
    kinds = sorted((p.kind, p.refs[0]) for p in check(site, pon))
    assert kinds == [
        ("cable", "ONT-4"), ("cable", "ONT-5"), ("feed", "ONT-4"), ("name", "ONT-1"),
        ("place", "SP-2"), ("port", "ONT-3"), ("port", "SP-2"),
    ]  # fmt: skip
    with pytest.raises(PonError):
        odns(site, pon)


def test_ports_trace_the_pathways_their_fibers_ride():
    assert port_pathways(_site(), _pon()) == {"OLT-1/1": ("D-1", "D-4", "D-2", "D-3")}
    assert parse_feed("OLT-1/12") == ("OLT-1", 12)
    with pytest.raises(PonError, match="part and a port"):
        parse_feed("OLT-1")
    with pytest.raises(PonError, match="at least one port"):
        Olt("OLT-9", "HQ", ports=0)


def test_the_schematic_draws_the_pon_on_its_own_layer():
    from ictdesign.draw.svg import to_svg
    from ictdesign.spaces.site_schematic import pathway_schematic

    site, pon = _site(), _pon()
    d = pathway_schematic(site, pon=pon)
    pon_text = [t.text for t in d.items if getattr(t, "style", "") == "psch-pon"]
    assert sorted(pon_text) == [
        "OLT-1 · 16 ports · XGS-PON N1",
        "ONT-1 ← SP-1",
        "ONT-2 ← SP-1",
        "SP-1 1:32 ← OLT-1/1",
    ]
    traces = [it for it in d.items if getattr(it, "layer", "") == "pon" and
              type(it).__name__ == "Polyline"]  # fmt: skip
    assert len(traces) == 4  # one along each pathway OLT-1/1's fibers ride
    assert d.layer_of(traces[0]) == "pon"
    assert 'inkscape:label="PON"' in to_svg(d)
    # without the layer, nothing of the PON is drawn and the layout closes up
    bare = pathway_schematic(site, pon=pon, layers=("cables",))
    assert not [it for it in bare.items if bare.layer_of(it).startswith("pon")]
    note = next(t.text for t in bare.items if getattr(t, "style", "") == "psch-note")
    assert "Layers: Pathways, Cables." in note


def test_schematic_layers_are_checked_and_cables_can_be_left_out():
    from ictdesign.spaces.site_schematic import SchematicError, pathway_schematic

    site = _site()
    with pytest.raises(SchematicError, match="No schematic layer"):
        pathway_schematic(site, layers=("fibers",))
    d = pathway_schematic(site, layers=())
    assert not [t for t in d.items if getattr(t, "style", "") in ("psch-cables",
                                                                  "psch-cable-info")]  # fmt: skip


def test_a_pon_problem_is_written_on_the_checks_layer():
    from ictdesign.spaces.site_schematic import pathway_schematic

    site, pon = _site(), _pon()
    pon.onts.append(Ont("ONT-9", "Lab", "SP-1/1", ("F-2",)))
    d = pathway_schematic(site, pon=pon)
    checks = [t.text for t in d.items if getattr(t, "style", "") == "psch-check"]
    assert any("both fed from SP-1/1" in c for c in checks)
