import math
import re

import pytest

from ictdesign import data
from ictdesign.cabling import bends
from ictdesign.cabling.bends import (
    BendError,
    bend_drawing,
    bend_gauge,
    bend_radii,
    bend_rule,
    bend_rules,
    length_text,
    sagitta_mm,
    straightedge_mm,
)
from ictdesign.draw import Dim, Polygon, Text, svg_file
from ictdesign.units import in_to_mm


def test_every_rule_loads_with_a_source_and_family():
    rules = bend_rules()
    assert len(rules) == len(data.rows("bend_radius", "rule"))
    for r in rules:
        assert r.family in bends.FAMILIES
        assert r.source.strip()
        assert "needs validation" in r.source
        radius, _ = r.installed.radius_for(r.example_od_mm)
        assert radius > 0
        if r.pulling is not None:  # pulled at least as wide as installed
            assert r.pulling.radius_for(r.example_od_mm)[0] >= radius


def test_slugs_are_unique():
    slugs = [r.slug for r in bend_rules()]
    assert len(slugs) == len(set(slugs))


def test_osp_fiber_by_hand():
    r = bend_radii("fiber-osp", 10.5)
    assert r.installed.radius_mm == pytest.approx(105.0)  # 10 × 10.5
    assert r.pulling.radius_mm == pytest.approx(210.0)  # 20 × 10.5
    assert r.pulling.inside_diameter_mm == pytest.approx(420.0)
    assert r.pulling.outside_diameter_mm == pytest.approx(441.0)  # 2 × 210 + 2 × 10.5
    assert r.pulling.centerline_radius_mm == pytest.approx(215.25)
    assert r.pulling.multiple == pytest.approx(20.0)


def test_fixed_radius_and_bands():
    small = bend_radii("fiber-indoor-2-4", 3.0)
    assert (small.installed.radius_mm, small.pulling.radius_mm) == (25.0, 50.0)
    assert small.installed.basis == "25 mm"
    # NEC 336.24 bands: up to 1 in, over 1 in up to 2 in, over 2 in.
    assert bend_radii("power-tc", in_to_mm(1.0)).installed.basis == "4 × OD"
    assert bend_radii("power-tc", in_to_mm(1.5)).installed.basis == "5 × OD"
    assert bend_radii("power-tc", in_to_mm(2.5)).installed.basis == "6 × OD"


def test_multiples_given_replace_the_rule():
    r = bend_radii("utp-4pair", 7.6, installed_multiple=6, pulling_multiple=10)
    assert r.installed.radius_mm == pytest.approx(45.6)
    assert r.pulling.radius_mm == pytest.approx(76.0)
    assert "replace the rule's" in r.source
    assert bend_radii("power-mc").pulling is None
    assert bend_radii("power-mc", pulling_multiple=12).pulling.radius_mm == pytest.approx(152.4)


def test_custom_cable():
    c = bend_radii(None, 12.0, installed_multiple=8, label="Hybrid")
    assert (c.label, c.family, c.rule, c.installed.radius_mm, c.pulling) == (
        "Hybrid", "custom", "", 96.0, None)  # fmt: skip
    with pytest.raises(BendError, match="custom cable needs"):
        bend_radii(None, 12.0)


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({"rule": "nope"}, "No bend radius rule"),
        ({"od_mm": 0.1}, "outside diameter"),
        ({"od_mm": math.nan}, "outside diameter"),
        ({"installed_multiple": 0.5}, "installed multiple"),
        ({"pulling_multiple": 99}, "pulling multiple"),
        ({"od_mm": 150, "pulling_multiple": 50}, "more than this draws"),
    ],
)
def test_bad_input(kwargs, match):
    with pytest.raises(BendError, match=match):
        bend_radii(**kwargs)


def test_bend_rule_lookup():
    assert bend_rule("coax-drop").family == "coax"


def test_sagitta_by_hand():
    # r - sqrt(r² - (c/2)²): r 100, c 120 -> 100 - 80 = 20.
    assert sagitta_mm(100, 120) == pytest.approx(20.0)
    assert sagitta_mm(100, 200) == pytest.approx(100.0)
    assert sagitta_mm(100, 201) is None
    with pytest.raises(BendError):
        sagitta_mm(0, 10)


def test_straightedge_choice():
    assert straightedge_mm(305) == pytest.approx(304.8)  # 12 in
    assert straightedge_mm(300) == pytest.approx(152.4)  # 6 in
    assert straightedge_mm(5) == pytest.approx(25.4)  # never shorter than 1 in


def test_length_text():
    assert length_text(30.4) == "30.4 mm (1.20 in)"
    assert length_text(25.0) == "25 mm (0.98 in)"
    assert length_text(441.0) == "441 mm (17.36 in)"


def _texts(d):
    return [it.text for it in d.items if isinstance(it, (Text, Dim))]


@pytest.mark.parametrize("slug", [r.slug for r in bend_rules()])
def test_drawing_dimensions_every_bend(slug):
    r = bend_radii(slug)
    d = bend_drawing(r)
    texts = " | ".join(_texts(d))
    for b in r.bends:
        assert f"R {length_text(b.radius_mm)}" in texts
        assert f"Inside ⌀ {length_text(b.inside_diameter_mm)}" in texts
        assert f"Outside ⌀ {length_text(b.outside_diameter_mm)}" in texts
        assert f"OD {length_text(b.od_mm)}" in texts
        assert b.label in texts
    assert "Credit card, to scale" in texts
    assert bends.NOTICE in texts
    assert "Source:" in texts
    if r.pulling is None:
        assert "no value is published" in texts
    # Everything sits inside the view.
    x0, y0, w, h = d.view
    for it in d.items:
        if isinstance(it, Polygon):
            assert all(x0 - 1e-6 <= x <= x0 + w + 1e-6 and y0 <= y <= y0 + h for x, y in it.points)


def test_drawing_is_to_scale():
    r = bend_radii("fiber-osp", 10.5)
    d = bend_drawing(r)
    loops = [it for it in d.items if isinstance(it, Polygon) and it.style == "cable"]
    assert len(loops) == 2
    for loop, b in zip(loops, r.bends, strict=True):
        xs = [x for x, _ in loop.points]
        assert max(xs) - min(xs) == pytest.approx(b.outside_diameter_mm, abs=1e-3)


def test_drawing_is_deterministic_and_carries_metadata():
    r = bend_radii("utp-4pair")
    a = svg_file(bend_drawing(r), metadata=bends.metadata(r))
    assert a == svg_file(bend_drawing(r), metadata=bends.metadata(r))
    assert b"CC BY 4.0" in a
    assert b"ictdesign.dev" in a


@pytest.mark.parametrize(("slug", "paper"), [("utp-4pair", "letter"), ("fiber-osp", "a4"),
                                             ("power-mv", "letter")])  # fmt: skip
def test_gauge_fits_the_page_at_full_size(slug, paper):
    r = bend_radii(slug)
    for b in r.bends:
        g = bend_gauge(b, label=r.label, paper=paper)
        assert g.view[2:] == bends.PAPERS_MM[paper]
        arc = next(it for it in g.items if isinstance(it, Polygon))
        xs = [x for x, _ in arc.points]
        ys = [y for _, y in arc.points]
        assert min(xs) >= 12.7 - 1e-6 and max(xs) <= g.view[2] - 12.7 + 1e-6
        # The arc is a true arc of R about one center: the top point is R above it.
        top = min(ys)
        center_y = top + b.radius_mm
        cx = g.view[2] / 2
        on_arc = [(x, y) for x, y in arc.points[:-2]]
        for x, y in on_arc:
            assert math.hypot(x - cx, y - center_y) == pytest.approx(b.radius_mm, abs=1e-3)


def test_gauge_rejects_unknown_paper():
    with pytest.raises(BendError, match="Paper"):
        bend_gauge(bend_radii().installed, paper="legal")


def test_gauge_pdf_has_a_page_per_bend_and_the_notice():
    pytest.importorskip("reportlab")
    pdf = bends.gauge_pdf(bend_radii("fiber-osp"))
    assert len(re.findall(rb"/Type\s*/Page[^s]", pdf)) == 2
    assert b"ictdesign.dev" in pdf
    assert pdf == bends.gauge_pdf(bend_radii("fiber-osp"))
