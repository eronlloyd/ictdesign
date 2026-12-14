"""The home page's hero drawing (examples/home/hero.py) and the two library helpers it uses to
draw over a 3D view: ``ifc.view.projection`` and the text color of ``draw.styles.legend``."""

import importlib.util
from pathlib import Path

import pytest

from ictdesign.draw import Drawing, Polygon, Text
from ictdesign.draw.styles import apply_style, builtin_style, legend
from ictdesign.ifc.model import ifc_model
from ictdesign.ifc.view import model_view, projection
from ictdesign.refsheets.layout import YEAR, notice
from ictdesign.spaces.floor import Floor, Layout, rect
from ictdesign.spaces.racks import Rack, rack_type

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def hero():
    file = ROOT / "examples/home/hero.py"
    spec = importlib.util.spec_from_file_location("hero", file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_projection_places_points_where_model_view_draws_them():
    lay = Layout(Floor("TR", rect(0, 0, 3000, 2000), ceiling_mm=3000))
    lay.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name="A01"), 1000, 500)
    d = model_view(ifc_model(lay), azimuth_deg=20.0, elevation_deg=40.0, labels=False)
    to_view = projection(20.0, 40.0, plan=True)
    corners = [p for it in d.items if isinstance(it, Polygon) for p in it.points]
    # the cabinet's top front-left corner, from its plan box and height, is a drawn vertex
    x0, _, _, y1 = lay.racks[0].box_mm
    u, v, _ = to_view((x0, y1, 2000.0))
    assert min((u - a) ** 2 + (v - b) ** 2 for a, b in corners) < 1.0


def test_projection_from_above_is_the_plan():
    to_view = projection(0.0, 90.0, plan=True)
    assert [round(c) for c in to_view((1000.0, 2000.0, 2700.0))] == [1000, 2000, -2700]
    model = projection(0.0, 90.0)  # the model's y runs north, up the page
    assert [round(c) for c in model((1000.0, 2000.0, 0.0))] == [1000, -2000, 0]


def test_legend_text_takes_a_color():
    sheet = builtin_style("tray-fill")
    d = apply_style(Drawing(), sheet)
    texts = [it for it in legend(sheet, d, 0, 0, color="#e2e8f0") if isinstance(it, Text)]
    assert texts and {t.color for t in texts} == {"#e2e8f0"}
    assert {t.color for t in legend(sheet, d, 0, 0) if isinstance(t, Text)} == {"#0b0b0b"}


def test_hero_is_drawn_from_the_routed_model(hero):
    _, plan = hero.hall()
    assert len(plan.cables) == 16 and sum(c.cable.line.count for c in plan.cables) == 208
    d = hero.hero("light")
    kinds = [it.meta.kind for it in d.items if getattr(it, "meta", None)]
    assert kinds.count("bundle") == 16  # one line for each routed bundle
    fills = [it for it in d.items if getattr(it, "meta", None) and it.meta.kind == "fill"]
    stretches = [t for s in plan.segments for t in s.stretches if t.cables]
    assert len(fills) == len(stretches)
    # the style file's renderers gave each a look, by its data
    assert all(it.style.startswith("Tray fill") for it in fills)
    texts = {it.text for it in d.items if isinstance(it, Text)}
    assert "Dense: 33 % past 4.8 m" in texts and "MDA: 208 cables" in texts
    assert notice(YEAR) in texts


@pytest.mark.parametrize(("azimuth_deg", "elevation_deg"), [(28, 30), (16, 20), (38, 42)])
def test_hero_places_every_callout_from_other_angles(hero, azimuth_deg, elevation_deg):
    d = hero.hero("dark", azimuth_deg=azimuth_deg, elevation_deg=elevation_deg)
    assert sum(it.layer == "labels" for it in d.items if isinstance(it, Text)) >= 6


def test_hero_files_carry_the_credit_and_are_the_same_each_run(hero):
    first, second = hero.files(), hero.files()
    assert sorted(first) == ["hero-dark.svg", "hero-light.svg"]
    assert first == second
    for data in first.values():
        svg = data.decode()
        assert "ictdesign.dev" in svg and "CC BY 4.0" in svg
        assert "creativecommons.org/licenses/by/4.0/" in svg
