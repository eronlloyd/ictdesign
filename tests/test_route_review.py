"""One object around a whole route: every check run on it, and each issue in its place."""

import doctest
from dataclasses import replace

import pytest

from ictdesign.draw import to_svg
from ictdesign.ifc.model import ifc_model
from ictdesign.ifc.view import model_view, projection
from ictdesign.pathways import review, systems
from ictdesign.pathways.detail import pathway_plan
from ictdesign.pathways.firestop import RatedBarrier
from ictdesign.pathways.review import Carried, RouteError, issue_table, mark, route
from ictdesign.pathways.tray import LoadInput
from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect

LADDER = "generic:ladder-24x4"


def hall():
    duct = Keepout("Duct", rect(3000, 0, 600, 3400), "duct", 2500, 2900)
    lay = Layout(Floor("Hall", rect(0, 0, 14000, 7000), ceiling_mm=3800, keepouts=[duct]))
    lay.pathways += [
        Pathway("Main", ((500, 1500), (8000, 1500), (10000, 4000), (13500, 4000)), 609.6,
                product=LADDER, elevation_mm=2600),
        Pathway("Branch", ((6000, 1500), (6000, 6500)), 304.8, product="generic:ladder-12x4",
                elevation_mm=2600),
        Pathway("Other", ((500, 6800), (13000, 6200), (13500, 5000)), 304.8,
                product="generic:ladder-12x4", elevation_mm=2600),
    ]  # fmt: skip
    lay.barriers.append(RatedBarrier("Corridor wall", ((0, 5200), (9000, 5200)), 1))
    return lay


def test_doctests():
    assert doctest.testmod(review).failed == 0


def test_every_issue_is_in_its_place():
    lay = hall()
    issues = route(lay, ["Main", "Branch"]).review(Carried(kg_per_m={"Main": 110, "Branch": 30}))
    found = {(i.problem.kind, i.shape) for i in issues}
    assert found == {("tray-obstructed", "area"), ("sleeve", "point"), ("tray-load", "line"),
                     ("tray-angle", "area"), ("anchor-load", "point"),
                     ("tray-near-miss", "point")}  # Branch ends 46 mm short of Other  # fmt: skip
    assert [i.number for i in issues] == list(range(1, len(issues) + 1))
    severities = [i.problem.severity for i in issues]
    assert severities == sorted(severities)  # errors first
    where = {i.problem.kind: i for i in issues}
    xs, ys, _ = zip(*where["tray-obstructed"].points, strict=True)
    assert (min(xs), max(xs)) == (3000, 3600)  # as wide as the duct
    assert max(ys) - min(ys) == pytest.approx(609.6, abs=1)  # and as the tray
    assert where["sleeve"].at == (6000, 5200, 2600)
    assert where["tray-load"].points[0] == (500, 1500, 2600)
    # Both bends turn 51 degrees, and each is an issue of its own.
    assert sum(i.problem.kind == "tray-angle" for i in issues) == 2
    # Other's own issues are left out: only Branch's near miss names it.
    named = [i.problem for i in issues if "Other" in i.problem.message]
    assert [(p.kind, p.refs) for p in named] == [
        ("tray-near-miss", ("Branch:v1", "Branch", "Other"))
    ]


def test_a_route_can_be_a_pathway_a_list_or_a_system():
    lay = hall()
    systems.create(lay, "T-1", ["Main", "Branch"])
    whole = route(lay, "T-1")
    assert whole.name == "T-1" and [w.name for w in whole.pathways] == ["Main", "Branch"]
    assert route(lay, "Main").length_mm < whole.length_mm
    assert all({c.pathway, *c.pathways} & {"Main", "Branch"} for c in whole.parts)
    with pytest.raises(RouteError, match="No pathway or system is named Nope"):
        route(lay, "Nope")
    lay.pathways.append(Pathway("C-1", ((0, 100), (3000, 100)), carrier="conduit"))
    with pytest.raises(RouteError, match="made of conduit, ladder"):
        route(lay, ["Main", "C-1"])


def test_a_heavier_class_clears_the_overload_and_loads_its_trapezes():
    lay = hall()
    r = route(lay, "Main")
    carried = Carried(kg_per_m={"Main": 140}, rating=LoadInput(load_class="12C"))
    issues = r.review(carried)
    assert "tray-load" not in {i.problem.kind for i in issues}
    over = [i for i in issues if i.problem.kind == "anchor-load"]
    held = {c.points[-1][:2] for c in r.parts if c.kind == "support"}
    assert over and {i.shape for i in over} == {"point"}
    assert all(any(abs(i.at[0] - x) + abs(i.at[1] - y) < 1 for x, y in held) for i in over)
    # Trapezes no farther apart than the route's own spacing would hold it.
    assert r.spacing(140, rating=carried.rating)["Main"].governs == "the anchors"


def test_a_pathway_with_another_width_than_its_tray_is_told():
    lay = hall()
    lay.pathways[0] = replace(lay.pathways[0], width_mm=300)
    kinds = {i.problem.kind for i in route(lay, "Main").review()}
    assert "tray-width" in kinds
    assert "tray-width" not in {i.problem.kind for i in route(hall(), "Main").review()}


def test_marks_are_drawn_on_a_plan_and_a_3d_view():
    lay = hall()
    issues = route(lay, ["Main", "Branch"]).review()
    model = ifc_model(lay)
    for view, project in (
        (pathway_plan(lay), None),
        (model_view(model, azimuth_deg=25, labels=False), projection(25, plan=True)),
    ):
        d = mark(view, issues, project=project)
        svg = to_svg(d)
        assert all(i.problem.message in svg for i in issues)
    table = issue_table(issues)
    assert len(table.rows) == len(issues) and table.rows[0][1] == "Error"


def test_an_issue_is_plain_data_with_geojson():
    [first, *_] = route(hall(), "Main").review()
    rec = first.record()
    assert rec["geometry"]["type"] == "Polygon"
    ring = rec["geometry"]["coordinates"][0]
    assert ring[0] == ring[-1] and len(ring) == 5
