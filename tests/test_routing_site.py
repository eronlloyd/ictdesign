"""Routing on a site's outside plant graph (routing.site, #670 phase 4)."""

import pytest

from ictdesign.cabling.osp import length_m
from ictdesign.pathways.aerial import Span
from ictdesign.pathways.structures import Pole, Structure
from ictdesign.pathways.systems import PathwaySystem
from ictdesign.pathways.underground import DuctRoute
from ictdesign.routing import build as build_floor
from ictdesign.routing.catalog import hall
from ictdesign.routing.diverse import diverse
from ictdesign.routing.graph import RoutingError
from ictdesign.routing.search import shortest
from ictdesign.routing.site import build, diverse_routes, node_id, path, placement, route
from ictdesign.spaces.site import Site, SiteBuilding

HH = "handhole-30x48x36-t22"


def _site() -> Site:
    """Two buildings joined by a north duct bank through HH-1, HH-2 and a south path through
    HH-3 and a pole line P-1 to P-2."""
    site = Site("Campus",
                buildings=[SiteBuilding("Library", ((-20000, -10000), (-5000, -10000),
                                                    (-5000, 10000), (-20000, 10000))),
                           SiteBuilding("Lab", ((405000, -10000), (420000, -10000),
                                                (420000, 10000), (405000, 10000)))],
                structures=[Structure("HH-1", 0, 0, HH), Structure("HH-2", 200000, 0, HH),
                            Structure("HH-3", 0, 100000, HH)],
                poles=[Pole("P-1", 100000, 100000, length_m=12.2),
                       Pole("P-2", 300000, 100000, length_m=12.2)])  # fmt: skip
    site.pathways += [
        DuctRoute("D-1", ((-12500, 0), (0, 0)), a="Library", b="HH-1", elevation_mm=-610),
        DuctRoute("D-2", ((0, 0), (200000, 0)), a="HH-1", b="HH-2", elevation_mm=-610),
        DuctRoute("D-3", ((200000, 0), (412500, 0)), a="HH-2", b="Lab", elevation_mm=-610),
        DuctRoute("D-4", ((-12500, 0), (0, 100000)), a="Library", b="HH-3", elevation_mm=-610),
        DuctRoute("D-5", ((0, 100000), (100000, 100000)), a="HH-3", b="P-1", elevation_mm=-610),
        Span("S-1", ((100000, 100000), (300000, 100000)), a="P-1", b="P-2"),
        DuctRoute("D-6", ((300000, 100000), (412500, 0)), a="P-2", b="Lab", elevation_mm=-610),
    ]  # fmt: skip
    site.systems += [PathwaySystem("North bank", ["D-2", "D-3"]),
                     PathwaySystem("Pole line A", ["S-1"])]  # fmt: skip
    return site


def test_graph_nodes_and_edges():
    g = build(_site())
    kinds = {n.id.split(":")[0] for n in g.nodes.values()}
    assert kinds == {"building", "structure", "pole"}
    assert all(n.kind == "structure" for n in g.nodes.values())
    e = next(e for e in g.edges if e.pathway == "S-1")
    assert (e.a, e.b, e.kind, e.key, e.length_mm) == ("pole:P-1", "pole:P-2", "run",
                                                      "pathway:S-1", 200000)  # fmt: skip
    assert e.risks == ("span:S-1", "system:Pole line A")
    d2 = next(e for e in g.edges if e.pathway == "D-2")
    assert d2.points[0][2] == -610 and d2.risks == ("duct-route:D-2", "system:North bank")
    assert build(_site()).stamp == g.stamp  # the same site, the same graph


def test_a_pathway_off_the_site_is_left_out():
    site = _site()
    site.pathways.append(DuctRoute("D-9", ((0, 0), (5000, 5000)), a="HH-1", b="MH-9"))
    assert "D-9" not in {e.pathway for e in build(site).edges}


def test_route_between_buildings_turns_at_structures():
    site = _site()
    r = route(site, "Library", "Lab")
    assert path(r) == ("D-1", "D-2", "D-3")
    assert r.length_mm == 12500 + 200000 + 212500
    assert r.nodes[0] == "building:Library" and r.nodes[-1] == "building:Lab"
    # avoiding the north bank's first duct sends it the south way, round the corner at HH-3
    south = route(site, "Library", "Lab", avoid=frozenset({"pathway:D-2"}))
    assert path(south) == ("D-4", "D-5", "S-1", "D-6")


def test_names_and_errors():
    site = _site()
    assert node_id(site, "HH-1") == "structure:HH-1" and node_id(site, "P-2") == "pole:P-2"
    with pytest.raises(RoutingError, match="not a structure"):
        node_id(site, "MH-9")
    lone = Site("S", structures=[Structure("HH-1", 0, 0, HH), Structure("HH-2", 9000, 0, HH)])
    with pytest.raises(RoutingError, match="No pathway route"):
        route(lone, "HH-1", "HH-2")


def test_diverse_routes_by_pathway_structure_and_system():
    site = _site()
    for by in ("edge", "node", "risk"):
        d = diverse_routes(site, "Library", "Lab", by=by, exact=False)
        assert [path(x) for x in d.routes] == [("D-1", "D-2", "D-3"),
                                               ("D-4", "D-5", "S-1", "D-6")], by  # fmt: skip
        assert d.shared == ()
    # a single duct bank shared by both ways is a shared risk
    site.systems.append(PathwaySystem("Entrance", ["D-1", "D-4"]))
    d = diverse_routes(site, "Library", "Lab", by="risk", exact=False)
    assert "system:Entrance" in d.shared


def test_a_cable_doubles_back_nowhere():
    site = _site()
    r = route(site, "HH-1", "HH-2")
    assert path(r) == ("D-2",)
    assert len(set(r.nodes)) == len(r.nodes)


def test_placement_along_the_route():
    site = _site()
    p = placement(site, "F-1", "loose-tube-144", "Library", "Lab", reel_m=2000)
    assert p.path == ("D-1", "D-2", "D-3") and p.a == "Library"
    site.cables.append(p)
    assert length_m(site, p) == pytest.approx(425.0)


def test_floor_routing_is_unchanged():
    lay = hall(1, 3)
    g = build_floor(lay)
    r = shortest(g, "rack:R000", "rack:R002")
    assert r.a == "rack:R000"
    with pytest.raises(RoutingError, match="has no pathway"):
        diverse(g, "rack:R000", "nope")


def test_edge_diverse_routes_take_parallel_routes_into_the_same_end():
    # two duct routes run side by side from MH-2 into the building: edge-diverse routes take
    # one each instead of sharing one where they arrive (they come into MH-2 from two ways)
    hh = "handhole-30x48x36-t22"
    site = Site("Parallel", structures=[Structure("MH-1", 100000, 0, hh),
                                         Structure("MH-2", 200000, 0, hh),
                                         Structure("HH-3", 100000, 60000, hh)])  # fmt: skip
    site.buildings += [SiteBuilding("A", ((0, -5000), (0, 5000), (-10000, 5000), (-10000, -5000))),
                       SiteBuilding("B", ((300000, -5000), (310000, -5000), (310000, 5000),
                                          (300000, 5000)))]  # fmt: skip
    site.pathways += [
        DuctRoute("D-1", ((0, 0), (100000, 0)), a="A", b="MH-1"),
        DuctRoute("D-2", ((100000, 0), (200000, 0)), a="MH-1", b="MH-2"),
        DuctRoute("D-4", ((0, 1000), (100000, 60000)), a="A", b="HH-3"),
        DuctRoute("D-5", ((100000, 60000), (200000, 0)), a="HH-3", b="MH-2"),
        DuctRoute("D-3", ((200000, 0), (300000, 0)), a="MH-2", b="B"),
        DuctRoute("D-8", ((200000, 1000), (300000, 1000)), a="MH-2", b="B"),
    ]
    d = diverse_routes(site, "A", "B", by="edge")
    assert sorted(path(r)[-1] for r in d.routes) == ["D-3", "D-8"] and d.shared == ()
