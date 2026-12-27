"""J-hooks: counts by maker, loads on the hook and its fastener, trees, whole layouts."""

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.pathways.components import product, products
from ictdesign.pathways.jhooks import (
    HookError,
    check_hook,
    check_hooks,
    check_open,
    check_tree,
    fastener,
    holds,
    holds_open,
    hook_count,
    hook_ratings,
    open_supports,
    sizes_in,
    trees,
)
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.units import in_to_mm


def cables(kind: str, count: int) -> list[CableLine]:
    return [CableLine.of(kind, count)]


def kinds(found) -> list[str]:
    return [p.kind for p in found.problems]


def test_every_size_on_file_is_a_product_and_the_other_way_round():
    widths = {p.width_mm for p in products().values() if p.slug.startswith("jhook-")}
    assert widths == {round(in_to_mm(s), 3) for s in sizes_in()}


@pytest.mark.parametrize(
    ("size_in", "cable", "counts"),
    [  # nVent, Panduit, Eaton
        (2, "cat5e", (90, 55, 80)),
        (2, "cat6a", (35, 30, 25)),
        (4, "cat6", (220, 180, 185)),
        (4, "cat6a", (140, 115, 98)),
    ],
)
def test_with_no_maker_the_lowest_count_holds(size_in, cable, counts):
    each = tuple(hook_count(size_in, cable, m) for m in ("nvent", "panduit", "eaton"))
    assert each == counts
    assert hook_count(size_in, cable) == min(counts)


def test_a_maker_that_lists_no_count_is_left_out():
    assert hook_count(0.75, "cat6a", "eaton") is None
    assert hook_count(0.75, "cat6a") == 5  # Panduit's


def test_a_mix_takes_its_share_of_each_count():
    mix = [CableLine.of("cat6", 23), CableLine.of("cat6a", 15)]
    assert holds(2, mix, "panduit") == 38  # 23/46 + 15/30 is just full


def test_a_cable_no_maker_lists_fills_40_percent():
    # 40 % of a 2 in circle is 1.2566 in2; a 1/2 in cable takes 0.19635 in2.
    assert holds(2, [CableLine.custom(12.7, 1)]) == 6
    assert holds(2, cables("cat6a", 1), fill_pct=25) == 11  # (2 / 0.30)² x 0.25


def test_the_load_by_hand():
    found = check_hook(4, cables("cat5e", 300), 1.524, maker="eaton")
    assert found.cable_kg == pytest.approx(300 * 0.022 * 5 * 0.45359, abs=0.02)  # 33 lb
    assert found.hook_kg == pytest.approx(30 * 0.45359, abs=0.01)
    assert found.cables == found.holds == 300  # its count, and still too heavy
    assert kinds(found) == ["hook-load", "fastener-load"]
    assert kinds(check_hook(4, cables("cat5e", 300), maker="eaton")) == []  # 26.4 lb at 4 ft


def test_the_weaker_of_two_ratings_for_a_fastener():
    lines = cables("cat5e", 330)  # 29 lb at 4 ft
    assert kinds(check_hook(4, lines, fastener="beam-clamp", maker="nvent")) == []
    found = check_hook(4, lines, fastener="pedestal-clamp", maker="nvent")
    assert kinds(found) == ["fastener-load"]  # 15 lb alone, 60 lb with a hook
    assert fastener("pedestal-clamp").higher_kg > found.cable_kg > found.fastener_kg


def test_a_fastener_not_made_for_the_hook():
    assert "hook-fastener" in kinds(check_hook(3, [], fastener="rod-clip"))
    assert kinds(check_hook(2, [], fastener="rod-clip")) == []
    assert kinds(check_hook(2, [], fastener="grid-clip")) == ["hook-fastener", "hook-wire"]


def test_count_spacing_and_unknown_weight():
    lines = [CableLine.custom(12.7, 7)]
    assert kinds(check_hook(2, lines, 2.0)) == ["cable-weight", "hook-count", "hook-spacing"]


def test_names_nobody_has():
    for call in (lambda: hook_ratings(5), lambda: hook_ratings(3, "eaton"),
                 lambda: hook_ratings(2, "acme"), lambda: fastener("glue"),
                 lambda: check_tree("palm", [])):  # fmt: skip
        with pytest.raises(HookError):
            call()


@pytest.mark.parametrize(
    ("tree", "hooks", "lb"),
    [("ceiling-3/8", 8, 480), ("ceiling-3/16", 2, 120), ("ceiling-3/16", 8, 180), ("wall", 3, 180)],
)
def test_what_a_whole_tree_may_carry(tree, hooks, lb):
    assert trees()[tree].load_kg(hooks) == pytest.approx(lb * 0.45359, rel=0.001)


def test_a_tree_can_be_over_with_every_hook_within():
    tier = [(4, cables("cat6a", 98))] * 2
    found = check_tree("ceiling-3/16", [tier] * 4, 1.524, maker="nvent")
    assert all(not h.problems for h in found.hooks)
    assert found.cable_kg == pytest.approx(8 * 98 * 0.040 * 5 * 0.45359, abs=0.05)  # 157 lb
    assert found.problems == ()
    full = check_tree("ceiling-3/16", [[(4, cables("cat6a", 140))] * 2] * 4, maker="nvent")
    assert all(not h.problems for h in full.hooks)
    assert kinds(full) == []  # 8 x 140 x 0.16 lb is 179 lb, just within 180
    over = check_tree("ceiling-3/16", [[(4, cables("cat6a", 140))] * 2] * 4, 1.3, maker="nvent")
    assert kinds(over) == ["tree-load"]


def test_a_tree_no_one_makes():
    assert kinds(check_tree("wall", [[(2, []), (2, [])]])) == ["tree-size"]
    assert kinds(check_tree("beam", [[(2, [])]] * 5)) == ["tree-size"]


def room(*runs) -> Layout:
    lay = Layout(Floor("Office", rect(0, 0, 20000, 6000), ceiling_mm=3500))
    for name, y, z, made in runs:
        lay.pathways.append(Pathway(name, ((1000, y), (13192, y)), product=made,
                                    elevation_mm=z))  # fmt: skip
    return lay


def test_every_hook_pathway_of_a_layout():
    lay = room(("A", 1000, 2900, "generic:jhook-2"), ("B", 3000, 2900, "generic:jhook-4"))
    a, b = check_hooks(lay, {"A": cables("cat6a", 26)})
    assert (a.name, a.size_in, a.cables, a.holds, a.spacing_m) == ("A", 2, 26, 25, 1.219)
    assert kinds(a) == ["hook-count"] and a.problems[0].refs == ("A",)
    assert (b.name, b.cables, b.problems) == ("B", 0, ())
    with pytest.raises(HookError, match="Tray"):
        check_hooks(lay, {"Tray": []})


def test_hooks_that_line_up_share_a_bracket():
    lay = room(("Data", 1000, 2900, "generic:jhook-4"), ("Security", 1000, 2700, "generic:jhook-4"))
    load = {"Data": cables("cat5e", 200), "Security": cables("cat5e", 200)}  # 17.6 lb each
    alone = check_hooks(lay, {"Data": load["Data"]}, fastener="rod-clip", maker="eaton")
    assert kinds(alone[0]) == []
    both = check_hooks(lay, load, fastener="rod-clip", maker="eaton")
    assert [kinds(h) for h in both] == [["fastener-load"]] * 2  # 35 lb on a 25 lb clip
    assert both[0].problems[0].refs == ("Data", "Security")
    assert [kinds(h) for h in check_hooks(lay, load)] == [[], []]  # a tree's bracket holds 120 lb


def test_a_fastener_for_each_pathway():
    lay = room(("A", 1000, 2900, "generic:jhook-4"), ("B", 3000, 2900, "generic:jhook-4"))
    load = {"A": cables("cat5e", 200), "B": cables("cat5e", 200)}
    a, b = check_hooks(lay, load, fastener={"B": "pedestal-clamp"})
    assert (kinds(a), kinds(b)) == ([], ["fastener-load"])


# --- loops, U-hooks, slings and bridle rings (#1095) --------------------------------------------


def _run(slug: str, name: str = "A", y: float = 3000) -> Pathway:
    return Pathway(name, ((1000, y), (9000, y)), product=f"generic:{slug}", elevation_mm=2700)


def test_every_open_support_is_a_product():
    for slug, one in open_supports().items():
        p = product(f"generic:{slug}")
        assert p.carrier == "jhook" and p.width_mm == pytest.approx(one.width_in * 25.4)
        assert one.load_kg is None or one.load_kg > 0


def test_a_sling_by_hand():
    # 210 Cat 6A at 0.0595 kg/m over 4 ft is 15.2 kg: 100 lb holds it; past 50 lb on a pedestal
    # only with heavier cable
    full = [CableLine.of("cat6a", 210)]
    each = full[0].weight_kg_per_m
    ok = check_open("sling-6x4", full)
    assert ok.cable_kg == pytest.approx(210 * each * 1.2192, abs=0.01) and not ok.problems
    heavy = [CableLine.custom(6.0, 180, weight_kg_per_m=0.12)]
    assert not check_open("sling-6x4", heavy).problems
    assert [p.kind for p in check_open("sling-6x4-pedestal", heavy).problems] == ["hook-load"]
    assert [p.kind for p in check_open("sling-6x4", [CableLine.of("cat6a", 211)]).problems] == [
        "hook-count"
    ]


def test_no_published_load_is_said():
    (p,) = check_open("u-hook-12", [CableLine.of("cat6", 470)], name="U-1").problems
    assert p.kind == "load-unknown" and p.warning and p.refs == ("U-1",)
    assert not check_open("u-hook-12", []).problems


def test_a_ring_with_no_count_fills_by_area():
    # a 2 in ring at 40 %: 0.4 x 2027 mm2 over a 6.0 mm cable's 28.3 mm2 is 28
    assert holds_open("bridle-ring-2", [CableLine.custom(6.0, 1)]) == 28
    over = check_open("bridle-ring-2", [CableLine.custom(6.0, 40)])
    assert kinds(over) == ["cable-weight", "hook-count"]
    with pytest.raises(HookError, match="No open cable support"):
        check_open("rope", [])


def test_a_layout_with_hooks_and_loops_side_by_side():
    lay = Layout(Floor("TR", rect(0, 0, 10000, 6000), ceiling_mm=3500))
    lay.pathways += [_run("jhook-4", "Hooks"), _run("loop-2", "Loops")]
    cables = {"Hooks": [CableLine.of("cat6a", 98)], "Loops": [CableLine.of("cat5e", 61)]}
    hooks, loops = check_hooks(lay, cables, maker="eaton")
    assert (hooks.name, hooks.holds, hooks.problems) == ("Hooks", 98, ())
    assert (loops.name, loops.holds) == ("Loops", 60)
    assert [p.kind for p in loops.problems] == ["hook-count"]
