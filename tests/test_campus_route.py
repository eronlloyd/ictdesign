"""Building to building through the outside plant (routing.site.campus_route, #670 phase 4)."""

import pytest

from ictdesign.cabling.osp import Placement, length_m
from ictdesign.pathways.structures import Structure
from ictdesign.pathways.underground import DuctRoute
from ictdesign.routing.graph import RoutingError
from ictdesign.routing.site import campus_route
from ictdesign.spaces.entrance import EntranceConduit
from ictdesign.spaces.floor import Floor, Layout, Space, rect
from ictdesign.spaces.site import Site, SiteBuilding

HH = "handhole-30x48x36-t22"


def _building(name, x0, *, conduits) -> SiteBuilding:
    """A 15 x 20 m building with its south-west corner at (x0, -10 m) and an entrance room."""
    er = Space("entrance-room", f"ER-{name}", rect(0, 6000, 4000, 14000))
    lay = Layout(Floor("Level 1", rect(0, 0, 15000, 20000)), spaces=[er])
    lay.entrance += conduits
    return SiteBuilding(name, ((x0, -10000), (x0 + 15000, -10000), (x0 + 15000, 10000),
                               (x0, 10000)), origin_mm=(x0, -10000), layouts=[lay])  # fmt: skip


def _site(*, lib_conduits=None, lab_conduits=None) -> Site:
    # the Library's point of entrance is on its east wall at y = 0, the Lab's on its west wall
    lib = (
        lib_conduits
        if lib_conduits is not None
        else [
            EntranceConduit("EC-1", ((15000, 10000), (4000, 10000))),
            EntranceConduit("EC-2", ((15000, 11000), (4000, 11000)), spare=True),
        ]
    )
    lab = (
        lab_conduits
        if lab_conduits is not None
        else [
            EntranceConduit("EC-1", ((0, 10000), (2000, 10000)), provider="Telco"),
            EntranceConduit("EC-2", ((0, 10000), (3000, 10000))),
        ]
    )
    site = Site("Campus", buildings=[_building("Library", -20000, conduits=lib),
                                     _building("Lab", 400000, conduits=lab)],
                structures=[Structure("HH-1", 200000, 0, HH)])  # fmt: skip
    site.pathways += [
        DuctRoute("D-1", ((-5000, 0), (200000, 0)), a="Library", b="HH-1", elevation_mm=-610),
        DuctRoute("D-2", ((200000, 0), (400000, 0)), a="HH-1", b="Lab", elevation_mm=-610),
    ]  # fmt: skip
    return site


def test_entrance_room_to_entrance_room():
    c = campus_route(_site(), "Library", "Lab", cable="loose-tube-144")
    assert [(x.where, x.through) for x in c.legs] == [("Library", ("EC-1",)),
                                                      ("site", ("D-1", "D-2")),
                                                      ("Lab", ("EC-2",))]  # fmt: skip
    assert [x.length_m for x in c.legs] == [11.0, 405.0, 3.0]
    assert c.length_m == 419.0 and c.problems == ()
    assert c.path == ("D-1", "D-2")
    site = _site()
    site.cables.append(Placement("F-1", "loose-tube-144", c.path, a="Library"))
    assert length_m(site, site.cables[0]) == 405.0


def test_chosen_conduits_and_the_unlisted_limit():
    lib = [EntranceConduit("EC-9", ((15000, 10000), (0, 10000), (0, 2000)))]
    c = campus_route(_site(lib_conduits=lib), "Library", "Lab", b_conduit="EC-1",
                     cable="loose-tube-144")  # fmt: skip
    assert c.legs[-1].through == ("EC-1",)
    (p,) = c.problems
    assert p.kind == "unlisted" and "23 m inside Library" in p.message and p.source
    # no cable named, no limit checked
    assert campus_route(_site(lib_conduits=lib), "Library", "Lab").problems == ()


def test_missing_and_misplaced_entrances():
    away = [EntranceConduit("EC-1", ((15000, 18000), (4000, 18000)))]
    c = campus_route(_site(lib_conduits=away, lab_conduits=[]), "Library", "Lab")
    kinds = [(p.kind, p.severity, p.refs[0]) for p in c.problems]
    assert ("entrance", "warning", "Library") in kinds  # 8 m from where D-1 arrives
    assert ("entrance", "error", "Lab") in kinds
    assert [x.where for x in c.legs] == ["Library", "site"]
    with pytest.raises(RoutingError, match="not a building"):
        campus_route(_site(), "Library", "HH-1")
    (p,) = campus_route(_site(), "Library", "Lab", a_conduit="EC-7").problems
    assert "no entrance conduit EC-7" in p.message
