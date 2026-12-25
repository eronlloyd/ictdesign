"""Routing through a hall read from another tool's IFC: two stacked tray tiers (#969)."""

from __future__ import annotations

import re
from dataclasses import replace
from itertools import pairwise

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.pathways.components import WATERFALL_LIP_MM, check_waterfalls, components
from ictdesign.routing import build
from ictdesign.routing.assign import Request, assign
from ictdesign.routing.tray_study import Load, TrayAssembly, TrayRoute, tray_nodes, tray_study
from ictdesign.routing.verify import verify, verify_assignment
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.spaces.keys import find_rack
from ictdesign.spaces.racks import Rack, rack_type

from .ifc_room import needs_ifc

NAMES = [f"{r}{k}" for r in "ABC" for k in range(1, 7)]
CAT = CableLine.of("cat6a", 96)


def native(tiers=(2500, 2850)) -> Layout:
    """The same hall drawn with the library, to compare the import with."""
    lay = Layout(Floor("Level 1", rect(0, 0, 13600, 12600), ceiling_mm=4200))
    cab = rack_type("generic-cabinet-42u-600x1070")
    out = 609.6 / 2 + WATERFALL_LIP_MM
    rows = {"A": (1935, "south"), "B": (5935, "north"), "C": (9935, "south")}
    for name, row, x in [("HDA", "A", 1900), ("MDA", "B", 1900)] + [
        (n, n[0], 3600 + 1000 * int(n[1])) for n in NAMES
    ]:
        y, facing = rows[row]
        lay.place(Rack(cab, name=name), x, y + out - 1070 if facing == "south" else y - out,
                  facing=facing)  # fmt: skip
    for t, z in enumerate(tiers, 1):
        for name, points, width in (
            ("MDA feed", ((1500, 5935), (3400, 5935)), 609.6),
            ("Row A", ((1500, 1935), (11700, 1935)), 609.6),
            ("Row B", ((3400, 5935), (11700, 5935)), 609.6),
            ("Row C", ((3400, 9935), (11700, 9935)), 609.6),
            ("West avenue", ((3400, 1935), (3400, 10900)), 762),
            ("East avenue", ((11700, 1000), (11700, 10900)), 762),
        ):
            lay.pathways.append(Pathway(f"{name} T{t}", points, width, z, carrier="ladder"))
    return lay


@pytest.fixture(scope="module")
def site():
    from ictdesign.ifc.read import from_ifc
    from ictdesign.ifc.site import site_layout

    from .ifc_hall import hall

    return site_layout(from_ifc(hall()), racks=True)


def _study(lay: Layout, *names: str):
    """Each cabinet reached from the MDA by the lower tray tier and by the upper."""
    graph = build(lay)
    ids = {n.id: k for k, n in tray_nodes(graph).items()}

    def up(rack):
        return next(k for i, k in ids.items()
                    if i.startswith(find_rack(lay, rack) + "@") and "T2/" in i)  # fmt: skip

    routes = [TrayRoute(f"{n} low", "MDA", n) for n in names]
    routes += [TrayRoute(f"{n} up", "MDA", n, (up("MDA"), up(n))) for n in names]
    one = TrayAssembly("Cat 6A", CableLine.of("cat6a", 1), 20.0)
    return tray_study(lay, [one], routes, [Load("Cat 6A", r.name, 12) for r in routes], graph=graph)


def _tiers(route) -> set[str]:
    return {e.pathway[-2:] for e in route.edges if e.pathway}


@needs_ifc
@pytest.mark.parametrize("schema", ["IFC4X3_ADD2", "IFC4"])
def test_the_hall_is_valid_ifc(schema):
    import ifcopenshell.validate

    from .ifc_hall import hall

    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(hall(schema), log, express_rules=True)
    assert log.statements == []


@needs_ifc
def test_cabinets_come_with_their_marks_sizes_and_fronts(site):
    want = {p.rack.name: (p.x_mm, round(p.y_mm, 1), p.facing) for p in native().racks}
    assert {p.rack.name: (p.x_mm, p.y_mm, p.facing) for p in site.racks} == want
    kind = site.racks[0].rack.rack_type
    assert (kind.u_height, kind.outer_width_mm, kind.outer_depth_mm) == (42, 600.0, 1070.0)
    assert all(p.source_id.startswith("ifc:") for p in site.racks)
    assert check_waterfalls(site) == [] and site.check() == []


@needs_ifc
def test_sections_and_fittings_join_into_whole_trays(site):
    def ways(lay):
        return {(p.name, frozenset(p.points), p.width_mm, p.elevation_mm) for p in lay.pathways}

    assert ways(site) == ways(native())


@needs_ifc
def test_every_route_is_as_long_as_through_the_hall_drawn_here(site):
    ours, theirs = _study(native(), *NAMES), _study(site, *NAMES)
    for name, r in theirs.routes.items():
        assert r.length_mm == pytest.approx(ours.routes[name].length_mm, abs=1), name
        assert _tiers(r) == {"T1" if name.endswith("low") else "T2"}
        assert verify(r, site) == []
    assert [f.fill_pct for f in theirs.fills()] == [f.fill_pct for f in ours.fills()]


@needs_ifc
def test_drawings_call_imported_cabinets_by_name(site):
    from ictdesign.draw.svg import to_svg
    from ictdesign.routing.branch_views import branch_diagram, branch_plan
    from ictdesign.routing.views import iso

    study = _study(site, "B2")
    tree = study.branches("MDA")
    drawn = (branch_plan(site, tree), branch_diagram(tree),
             iso(study.graph, list(study.routes.values())))  # fmt: skip
    for d in drawn:
        shown = re.findall(r"<text[^>]*>(?:<[^>]*>)*([^<]*)", to_svg(d))
        assert any("MDA" in t for t in shown) and not any(t.startswith("ifc:") for t in shown)


@needs_ifc
def test_cabinets_are_read_only_when_asked_for():
    from ictdesign.ifc.read import from_ifc
    from ictdesign.ifc.site import site_layout

    from .ifc_hall import hall

    model = from_ifc(hall())
    assert site_layout(model).racks == []
    assert site_layout(model, racks="no such family").racks == []


@needs_ifc
@pytest.mark.parametrize(("name", "read"), [
    ("Lateral file cabinet", 0), ("Cabinet_Filing-4 Drawer", 0), ("Coat Rack", 0),
    ("Bicycle rack", 0), ("Fire Extinguisher Cabinet", 0),
    ("Wall cabinet 12U", 1), ("File server rack", 1), ("Storage enclosure", 1),
])  # fmt: skip
def test_furniture_called_a_cabinet_or_a_rack_is_not_read_as_one(name, read):
    from ictdesign.ifc.read import from_ifc
    from ictdesign.ifc.site import RACK_CLASSES, site_layout

    from .ifc_hall import hall

    model = from_ifc(hall())
    i = next(i for i, e in enumerate(model.elements) if e.ifc_class in RACK_CLASSES)
    one = replace(model.elements[i], name=name, object_type="", description="", type_key="",
                  geometry=model.elements[i].geometry)  # fmt: skip
    shape = next(t for t in model.types if t.key == model.elements[i].type_key).geometry
    model.elements[:] = [replace(one, geometry=one.geometry or shape)]
    assert len(site_layout(model, racks=True).racks) == read
    assert len(site_layout(model, racks="cabinet|rack|enclosure").racks) == 1


@needs_ifc
def test_a_tray_modeled_across_its_own_axis_lies_where_it_is():
    from ictdesign.ifc.model import Element, Geometry, IfcModel
    from ictdesign.ifc.site import site_layout

    ring = [(0.0, 0.0), (300.0, 0.0), (300.0, 4000.0), (0.0, 4000.0)]
    pts = tuple((x, y, z) for z in (0.0, 100.0) for x, y in ring)
    faces = (((0, 1, 2, 3),), ((4, 5, 6, 7),))
    e = Element("ifc:x", "IfcCableCarrierSegment", "CABLETRAYSEGMENT", "", "T",
                (1000.0, 500.0, 2500.0),
                geometry=(Geometry("mesh", points=pts, faces=faces),))  # fmt: skip
    model = IfcModel("IFC4", "P", "S", "B", "Level 1", "story:1", 0.0, elements=[e])
    (w,) = site_layout(model).pathways
    assert (set(w.points), w.width_mm) == ({(1150.0, -500.0), (1150.0, -4500.0)}, 300.0)


def test_the_upper_tray_is_reached_and_costs_the_climb_at_both_ends():
    study = _study(native(), "B4")
    low, up = study.routes["B4 low"].length_mm, study.routes["B4 up"].length_mm
    assert up - low == 2 * 350


def test_no_riser_joins_stacked_trays_that_end_together():
    kinds = {c.kind for c in components(native())}
    assert "riser" not in kinds and "vertical-outside-bend" not in kinds


def test_an_upper_tray_narrower_than_the_lower_has_no_waterfall():
    """Its cables would land on the lower tray's rail."""
    lay = native()
    lay.pathways = [replace(p, width_mm=300) if p.name == "Row B T2" else p for p in lay.pathways]
    falls = {c.pathway for c in components(lay) if c.kind == "waterfall"}
    assert "Row B T1" in falls and "Row B T2" not in falls


def test_the_engine_fills_the_second_tier_when_the_first_is_full():
    """96 cords are 7.2% of a 610 x 100 tray, so the feed takes six bundles in each tier."""
    for tiers, placed in (((2500,), 6), ((2500, 2850), 12)):
        lay = native(tiers)
        asked = [Request(n, "rack:MDA", f"rack:{n}", CAT) for n in NAMES]
        got = assign(build(lay), lay, asked)
        assert verify_assignment(got, lay) == []
        routes = [p.route for p in got.placed if p.route]
        assert len(routes) == placed
        assert set().union(*map(_tiers, routes)) == {f"T{k + 1}" for k in range(len(tiers))}


def _tray_boxes(d) -> list[tuple[float, float, float, float]]:
    shapes = [it.points for it, _, _ in d.walk()
              if getattr(it, "style", "") == "branch-tray" and hasattr(it, "points")]  # fmt: skip
    return [(min(x for x, _ in p), min(y for _, y in p), max(x for x, _ in p),
             max(y for _, y in p)) for p in shapes]  # fmt: skip


@needs_ifc
def test_the_branch_plan_draws_every_tray_whole(site):
    """Past the last cabinet and on the avenue no cable takes, with no dashed outlines."""
    from ictdesign.routing.branch_views import branch_plan

    d = branch_plan(site, _study(site, "A6").branches("MDA"), sections=False, width_factor=1.0)
    boxes = _tray_boxes(d)
    assert not any(getattr(it, "style", "") == "overhead" for it, _, _ in d.walk())
    # row A runs in one piece from the west tee to the east one, over A6 (9.6 to 10.2 m)
    row = next(b for b in boxes if b[0] < 9600 and b[2] > 10200 and b[1] < 1935 < b[3])
    assert row[3] - row[1] == pytest.approx(609.6)
    # the east avenue, x = 11.7 m, from end to end with no gap
    east = sorted((b[1], b[3]) for b in boxes if b[0] < 11700 < b[2])
    assert (round(east[0][0]), round(max(b for _, b in east))) == (1000, 10900)
    assert all(b[0] <= a[1] + 1 for a, b in pairwise(east))
    assert len({tuple(map(round, b)) for b in boxes}) == len(boxes)  # a stack is one outline


@needs_ifc
def test_the_branch_plan_starts_as_wide_as_the_tray_and_says_trays_are_stacked(site):
    from ictdesign.routing.branch_views import branch_plan

    d = branch_plan(site, _study(site, "A6", "B6").branches("MDA"), sections=False)
    names = [it.text for it, _, _ in d.walk() if hasattr(it, "text")]
    assert "Trays stacked one over another: each section is one tray of the stack," in names
    # the flow up from the MDA is one even band: the widths at its two ends agree
    (first, *_) = [it.points for it, _, layer in d.walk()
                   if "/flows/" in layer and getattr(it, "title", "") == "Cat 6A"]  # fmt: skip
    n = len(first) // 2
    start = abs(first[0][0] - first[-1][0])  # it leaves the cabinet's front going south
    end = abs(first[n - 1][1] - first[n][1])  # and goes east along the tray
    assert start == pytest.approx(end, rel=0.01)


@needs_ifc
def test_the_floor_plan_draws_an_imported_tray_whole(site):
    """A tray cut by tees was drawn as its first piece only."""
    from ictdesign.spaces.floor_plan import floor_plan

    rects = [it for it, _, _ in floor_plan(site).walk()
             if getattr(it, "style", "") == "overhead" and getattr(it, "title", "") == "Row A T1"
             and hasattr(it, "w")]  # fmt: skip
    assert [(round(r.x), round(r.x + r.w)) for r in rects] == [(1500, 11014)]
