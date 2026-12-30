"""A PON defined on a site's outside plant: runs, checks, ODNs and budgets (#768)."""

import pytest

from ictdesign.cabling.osp import Closure, Mark, Placement, marks
from ictdesign.network.pon import Odn, ont_budgets
from ictdesign.network.pon.classes import PonError
from ictdesign.network.pon.osp import (
    Olt,
    Ont,
    SitePon,
    Splitter,
    assignments,
    budgets,
    check,
    ladder,
    odns,
    parse_feed,
    port_pathways,
    runs,
    splice_plans,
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


@pytest.mark.parametrize("direction", ["downstream", "upstream"])
def test_the_ladder_adds_up_to_the_budget(direction):
    site, pon = _site(), _pon()
    b = budgets(site, pon)["ONT-1"]
    steps = ladder(site, pon, "ONT-1", direction=direction)
    assert steps[-1].total_db == pytest.approx(b.link(direction).max_loss_db)
    assert sum(e.loss_db for e in steps) == pytest.approx(steps[-1].total_db)
    kinds = [e.kind for e in steps]
    # 3 splices on the run to Lab (one at the reel break at HH-2) and 2 on the feed
    assert kinds.count("splice") == 5
    assert kinds.count("splitter") == 1 and kinds[-1] == "margin"
    assert kinds.count("connector") == 2 + 1 + 2 + 1  # OLT and ODF, splitter, terminal, ONT
    breaks = [e for e in steps if e.label == "splice at a reel break"]
    assert [(e.place, e.at_m) for e in breaks] == [("HH-2", 133.0 + 130.0)]
    fiber = sum(e.length_m for e in steps if e.kind == "fiber")
    assert fiber == pytest.approx(b.length_m)
    assert steps[-1].at_m == pytest.approx(b.length_m)


def test_the_ladder_names_an_unlit_ont():
    site, pon = _site(), _pon()
    with pytest.raises(PonError, match="no lit ONT"):
        ladder(site, pon, "ONT-9")


def test_assignments_take_fibers_in_port_order_with_tia_598_colors():
    site, pon = _site(), _pon()
    found = [(a.cable, a.fiber, a.color, a.part, a.a, a.b) for a in assignments(site, pon)]
    assert found == [
        ("F-1", 1, "Blue", "SP-1", "HQ", "FDH-1"),
        ("F-2", 1, "Blue", "ONT-1", "FDH-1", "Lab"),
        ("F-2", 2, "Orange", "ONT-2", "FDH-1", "HH-2"),
    ]


def test_check_finds_a_cable_with_too_few_fibers():
    site, pon = _site(), _pon()
    site.cables[1] = Placement("F-2", "drop-flat-12", ("D-4", "D-2", "D-3"))
    pon.splitters[0] = Splitter("SP-1", "FDH-1", "OLT-1/1", ("F-1",), split="1:32")
    pon.onts = [Ont(f"ONT-{k}", "HH-2", f"SP-1/{k}", ("F-2",)) for k in range(1, 14)]
    found = check(site, pon)
    assert [p.kind for p in found] == ["fibers"]
    assert "F-2 has 12 fibers; ONT-13" in found[0].message
    with pytest.raises(PonError, match="12 fibers"):
        assignments(site, pon)


def test_the_pon_diagrams_draw_on_their_layers():
    from ictdesign.draw.sheets import Table
    from ictdesign.network.pon.osp_views import (
        assignment_diagram,
        assignment_table,
        loss_ladder,
        pon_tree,
    )

    site, pon = _site(), _pon()
    tree = pon_tree(site, pon)
    texts = [t.text for t in tree.items if hasattr(t, "text")]
    assert any(t.startswith("OLT-1/1 · XGS-PON N1 · 2 ONTs") for t in texts)
    assert "30 outputs spare" in texts and "F-2 · 255 m" in texts
    assert "ictdesign.dev" in tree.desc
    assert {i.layer for i in tree.items} <= {"pon", "labels", "legend"}
    with pytest.raises(PonError, match="lights no ODN"):
        pon_tree(site, pon, port="OLT-1/9")
    lad = loss_ladder(site, pon, "ONT-1")
    total = budgets(site, pon)["ONT-1"].downstream.max_loss_db
    assert f"{total:.2f} dB" in [t.text for t in lad.items if hasattr(t, "text")]
    table = assignment_table(site, pon)
    assert isinstance(table, Table) and len(table.rows) == 3
    diagram = assignment_diagram(site, pon)
    assert "F-2 · loose-tube-72 · 72 fibers · 2 used, 70 spare" in [
        t.text for t in diagram.items if hasattr(t, "text")
    ]


def test_splice_plans_join_the_pon_fibers_and_cut_the_straight_through():
    from ictdesign.cabling.splices import check as check_plan

    site, pon = _site(), _pon()
    plan = splice_plans(site, pon)["SC-1"]  # F-2 breaks onto its second reel at HH-2
    assert [i.name for i in plan.a] == ["F-2 reel 1"]
    assert [i.name for i in plan.b] == ["F-2 reel 2", "ONT-2 drop"]
    joins = {(s.a_cable, s.a_fiber): (s.b_cable, s.b_fiber) for s in plan.splices}
    assert joins["F-2 reel 1", 2] == ("ONT-2 drop", 1)  # ONT-2's fiber ends here
    assert joins["F-2 reel 1", 1] == ("F-2 reel 2", 1)  # ONT-1's runs on through the break
    assert len(plan.splices) == 72 and check_plan(plan) == []


def test_a_splitter_in_a_closure_is_fed_from_one_side_and_feeds_the_other():
    from ictdesign.cabling.splices import check as check_plan
    from ictdesign.cabling.splices import splice_diagram

    site, pon = _site(), _pon()
    site.closures.append(Closure("SC-2", "HH-1"))
    pon.splitters.append(Splitter("SP-2", "HH-1", "OLT-1/2", ("F-1",), split="1:4"))
    pon.onts.append(Ont("ONT-3", "Lab", "SP-2/1", ("F-2",)))
    plan = splice_plans(site, pon)["SC-2"]
    # F-1 arrives from HQ and feeds the input; F-2 leaves toward Lab from an output, so the
    # splitter is on both faces
    assert [i.name for i in plan.a] == ["F-1 toward HQ", "SP-2"]
    assert [i.name for i in plan.b] == ["SP-2", "F-2 reel 1 toward Lab"]
    rows = [(s.a_cable, s.a_fiber, s.b_cable, s.b_fiber) for s in plan.splices]
    assert rows == [("F-1 toward HQ", 2, "SP-2", 1), ("SP-2", 2, "F-2 reel 1 toward Lab", 3)]
    assert check_plan(plan) == []
    texts = [t.text for t in splice_diagram(plan).items if hasattr(t, "text")]
    assert "SC-2 at HH-1 · 2 splices in 1 tray" in texts
    assert texts.count("IN Blue") == 1 and texts.count("OUT 1 Blue") == 1  # one face each


def test_the_cable_schematic_counts_working_and_spare_fibers_per_stretch():
    from ictdesign.spaces.site_schematic import cable_schematic

    site, pon = _site(), _pon()
    d = cable_schematic(site, pon=pon)
    texts = [t.text for t in d.items if hasattr(t, "text")]
    assert "F-2 · loose-tube-72 · 72 fibers · 2 reels · 230 m" in texts
    assert "SC-1 · reel break" in texts
    # F-2: both ONT fibers from FDH-1 to HH-2, then ONT-1's alone to Lab
    assert texts.count("2 working · 70 spare") == 1 and "1 working · 71 spare" in texts
    assert "ictdesign.dev" in d.desc
    bare = cable_schematic(site)
    assert not any("working" in getattr(t, "text", "") for t in bare.items)


# a duct route's label lies over a hand hole's name on the plan
OVER = ["Pairs of texts that overlap: “HH-1” and “D-4 · 1 × 103 mm”."]


def test_the_sheet_set_gains_the_pon_sheets_and_its_fiber_schedule():
    from ictdesign.spaces.site_schematic import sheet_set

    site, pon = _site(), _pon()
    plain = [s.number for s in sheet_set(site, details=False).sheets]
    ss = sheet_set(site, details=False, pon=pon)
    numbers = [s.number for s in ss.sheets]
    assert numbers[: len(plain)] == plain
    added = ss.sheets[len(plain) :]
    assert [(s.number, s.title) for s in added] == [
        ("T-701", "PON tree"),
        ("T-702", "PON fiber cables and assignments"),
        ("T-703", "PON loss ladders"),
        ("T-704", "PON splice diagrams"),
    ]
    tables = [t[0].title for s in ss.sheets for t in s.tables]
    assert "PON fiber assignments" in tables
    assert [p.message for p in ss.check()] == OVER


def _measured(site: Site) -> Site:
    """The same site with its cables measured at their routed marks, as NetBox records them,
    and no pathways for them to follow."""
    site.cables[:] = [Placement(p.name, p.cable, (), reel_m=p.reel_m,
                                stations=tuple(marks(site, p))) for p in site.cables]  # fmt: skip
    return site


def test_a_pon_on_measured_cables_matches_the_routed_one():
    from ictdesign.cabling.osp import check as check_plant
    from ictdesign.spaces.site_schematic import cable_schematic, sheet_set

    routed, site, pon = _site(), _measured(_site()), _pon()
    assert check_plant(site) == [] and check(site, pon) == []
    want = {n: (b.length_m, b.max_loss_db) for n, b in budgets(routed, pon).items()}
    assert {n: (b.length_m, b.max_loss_db) for n, b in budgets(site, pon).items()} == want
    assert [(r.name, r.length_m, r.splices) for r in runs(site, pon)] == [
        (r.name, r.length_m, r.splices) for r in runs(routed, pon)
    ]
    assert all(r.pathways == () for r in runs(site, pon))
    assert splice_plans(site, pon)["SC-1"] == splice_plans(routed, pon)["SC-1"]
    assert [e.loss_db for e in ladder(site, pon, "ONT-1")] == [
        e.loss_db for e in ladder(routed, pon, "ONT-1")
    ]
    assert cable_schematic(site, pon=pon).items
    again = sheet_set(site, details=False, pon=pon)
    assert [p.message for p in again.check()] == OVER


def test_a_longer_measured_cable_costs_its_fiber_loss():
    site, pon = _measured(_site()), _pon()
    before = budgets(site, pon)["ONT-1"]
    f2 = site.cables[1]
    end = f2.stations[-1]
    longer = Mark("Lab", end.arrive_m + 100, end.leave_m + 100)
    site.cables[1] = Placement(f2.name, f2.cable, (), reel_m=f2.reel_m,
                               stations=(*f2.stations[:-1], longer))  # fmt: skip
    after = budgets(site, pon)["ONT-1"]
    assert after.length_m == pytest.approx(before.length_m + 100)
    assert after.max_loss_db > before.max_loss_db


def test_a_run_changes_cables_where_the_next_one_starts():
    """F-A passes HH-1 on its way to HH-2, where F-B starts and comes back through HH-1 to the
    cabinet: the fiber is spliced onto F-B at HH-2, not where the two first share a place."""
    site = _site()
    site.cables[:] = [Placement("F-A", "loose-tube-144", ("D-1", "D-2")),
                      Placement("F-B", "loose-tube-72", ("D-2", "D-4"), a="HH-2")]  # fmt: skip
    pon = SitePon(
        [Olt("OLT-1", "HQ")],
        [Splitter("SP-1", "FDH-1", "OLT-1/1", ("F-A", "F-B"), split="1:32")],
        [],
    )
    (run,) = runs(site, pon)
    assert run.pathways == ("D-1", "D-2", "D-2", "D-4")
    assert run.length_m == 103 + 100 + 100 + 30
