"""Editing a stretch of a pathway between two places, and what goes with it (#1220)."""

import pytest

from ictdesign.pathways import systems as ps
from ictdesign.pathways.arrays import conduit_array
from ictdesign.pathways.drops import PullBox, check
from ictdesign.pathways.moves import go_around, go_over
from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect

LINE = ((500, 1000), (6000, 1000), (6000, 4000), (11000, 4000))


def _run(**more):
    lay = Layout(Floor("Hall", rect(0, 0, 12000, 6000), ceiling_mm=3900))
    more = {"product": "conduit:emt-53"} | more
    lay.pathways.append(Pathway("C-1", LINE, 55.8, 2700, **more))
    return lay, ps.create(lay, "R", ["C-1"])


def test_a_stretch_round_a_corner_keeps_the_corner():
    _, run = _run()
    picked = run.between((4000, 1000), (6000, 2000))
    assert [(s.start, s.end) for s in picked] == [((4000, 1000), (6000, 1000)),
                                                  ((6000, 1000), (6000, 2000))]  # fmt: skip
    assert run.pathway_names == ("C-1",)
    assert run.total_bend_deg() == 180


def test_the_order_of_the_two_places_does_not_matter():
    _, run = _run()
    there = run.between((4000, 1000), (6000, 2000)).keys
    assert run.between((6000, 2000), (4000, 1000)).keys == there


def test_a_corner_or_an_end_gets_no_second_point():
    lay, run = _run()
    assert run.between((500, 1000), (6000, 1000)).keys == ("pathway:C-1:1",)
    assert lay.pathways[0].points == LINE


def test_a_place_beside_the_pathway_is_the_nearest_on_it():
    _, run = _run()
    (s,) = run.between((2000, 1100), (3000, 900))
    assert (s.start, s.end) == ((2000, 1000), (3000, 1000))


def test_places_that_give_no_stretch():
    _, run = _run()
    with pytest.raises(ps.SystemError, match="No one pathway of R passes both"):
        run.between((2000, 1000), (9000, 1000))
    with pytest.raises(ps.SystemError, match="one place on C-1"):
        run.between((2000, 1000), (2000, 1000))


def test_the_radius_of_each_turn_stays_with_it():
    lay, run = _run(corner_radii_mm=(400.0, 700.0))
    run.between((1000, 1000), (6000, 2000)).elevate(2400)
    assert [w.corner_radii_mm for w in lay.pathways] == [(), (400.0,), (700.0,)]
    assert run.total_bend_deg() > 180


def test_a_pull_box_is_on_the_piece_it_stands_on():
    lay, run = _run()
    lay.pathway_items.append(PullBox("PB", 9000, 4000, "C-1"))
    run[1].elevate(3000)
    assert lay.pathway_items[0].pathway == "C-1~3"
    assert not [p for p in check(lay) if p.kind == "pull-box"]


def test_a_pull_box_goes_with_the_section_it_is_on():
    lay, run = _run()
    lay.pathway_items += [PullBox("PB", 9000, 4000, "C-1"), PullBox("PA", 2000, 1000, "C-1")]
    run[2].move(dy_mm=500)
    assert [(b.x_mm, b.y_mm) for b in lay.pathway_items] == [(9000, 4500), (2000, 1000)]
    assert not [p for p in check(lay) if p.kind == "pull-box"]


def test_a_site_s_duct_is_cut_the_same_way():
    from ictdesign.pathways.underground import DuctRoute
    from ictdesign.spaces.site import Site

    site = Site("Campus", boundary=rect(0, 0, 200000, 100000))
    site.pathways.append(DuctRoute("D-1", ((1000, 1000), (90000, 1000), (90000, 50000))))
    ducts = ps.create(site, "D", ["D-1"])
    picked = ducts.between((20000, 1000), (30000, 1000)).isolate()
    assert [(s.start, s.end) for s in picked] == [((20000, 1000), (30000, 1000))]
    assert ducts.pathway_names == ("D-1", "D-1~2", "D-1~3")


def test_a_climb_is_bent_at_the_elbow_s_own_radius_not_at_that_of_a_turn():
    """Parallel conduits whose turns have growing radii all climb alike."""
    lay = Layout(Floor("Hall", rect(0, 0, 12000, 6000), ceiling_mm=3900))
    first = Pathway("C", ((500, 1700), (10500, 1700), (10500, 4500)), 55.8, 3100,
                    product="conduit:emt-53")  # fmt: skip
    lay.pathways += conduit_array(first, columns=3, rows=1, spacing_mm=120)
    bank = ps.create(lay, "Bank", ["C-A1", "C-A2", "C-A3"])
    for y in (1700, 1820, 1940):
        bank.between((4300, y), (6400, y)).elevate(2850)
    assert [p.bends_deg for p in bank.pulls()] == [270, 270, 270]


def test_a_conduit_with_a_radius_for_each_turn_can_make_every_move():
    way = _run(corner_radii_mm=(400.0, 700.0))[0].pathways[0]
    duct = Keepout("Duct", rect(3000, 0, 600, 2000), "duct", 2550, 2900)
    over = go_over(way, duct)
    assert [w.corner_radii_mm for w in over] == [(), (), (400.0, 700.0)]
    around = go_around(way, Keepout("Column", rect(3000, 900, 200, 200), "column", 0, None))
    assert len(around.corner_radii_mm) == len(around.points) - 2
    assert around.corner_radii_mm[-2:] == (400.0, 700.0)
