"""Pole attachment hardware: parts, assemblies, text lines, checks, drawings (#730 phase 1)."""

from dataclasses import replace

import pytest

from ictdesign.draw import svg_file
from ictdesign.lines import LineError
from ictdesign.pathways import pole_hardware as ph
from ictdesign.pathways.aerial import Span
from ictdesign.pathways.structures import Guy, Pole
from ictdesign.spaces import site_bom
from ictdesign.spaces.site import Site


def test_every_bolt_comes_in_its_stock_lengths_and_every_part_has_a_source():
    ps = ph.parts()
    assert ph.bolt_lengths_in("machine-bolt", 0.625)[:3] == (8.0, 10.0, 12.0)
    assert all(p.source for p in ps.values())
    b = ph.bolt("machine-bolt", 0.625, 14)
    assert b.length_mm == pytest.approx(14 * 25.4) and b.diameter_mm == pytest.approx(15.875)
    with pytest.raises(ph.HardwareError, match="comes 8, 10"):
        ph.bolt("machine-bolt", 0.625, 13)


def test_named_assemblies_pick_the_shortest_bolt_that_leaves_full_thread():
    a = ph.strand_suspension(pole_diameter_mm=305)
    # pole 305 + washer 6.35 + clamp 38.1 + nut 14.29 + locknut 9.53 + 12.7 projection = 386 mm
    assert a.needs_mm == pytest.approx(305 + 6.35 + 38.1 + 14.288 + 9.525 + 12.7, abs=0.01)
    assert a.head.length_mm == pytest.approx(16 * 25.4)  # 14 in (356 mm) is too short
    thin = ph.strand_suspension(pole_diameter_mm=200)
    assert thin.head.length_mm == pytest.approx(12 * 25.4)
    assert ph.check(a) == [] and ph.check(thin) == []


@pytest.mark.parametrize("slug", list(ph.ASSEMBLIES))
def test_every_named_assembly_reads_back_from_its_line_and_checks_clean(slug):
    a = ph.named(slug, strand="6m")
    assert replace(ph.parse(ph.describe(a)), name=a.name) == a
    assert ph.check(a) == []
    d = ph.assembly_drawing(a)
    assert d.view[2] > 0 and d.view[3] > 0
    assert svg_file(d).startswith(b"<?xml") or b"<svg" in svg_file(d)[:400]


def test_a_heavy_guy_gets_a_three_quarter_inch_eye_bolt():
    light, heavy = ph.guy_attachment(strand="10m"), ph.guy_attachment(strand="16m")
    assert light.head.diameter_mm == pytest.approx(15.875)
    assert heavy.head.diameter_mm == pytest.approx(19.05)
    assert [p.slug for p in heavy.hung] == ["guy-grip-16m"]


def test_check_finds_a_short_bolt_a_bare_head_and_no_locknut():
    a = ph.parse(
        "5/8 in × 12 in machine bolt + pole + 3-bolt strand clamp + square nut, pole 305 mm"
    )
    kinds = [(p.kind, p.severity) for p in ph.check(a)]
    assert kinds == [("length", "error"), ("washer", "error"), ("nut", "warning")]
    assert ph.check(a)[0].message.endswith("needs 370 mm: use 16 in.")


def test_check_finds_a_nut_on_the_wood_the_wrong_thread_and_the_wrong_strand():
    a = ph.parse("5/8 in × 16 in machine bolt + square curved washer + pole + square nut + locknut")
    assert [p.kind for p in ph.check(a)] == ["washer"]
    b = ph.PoleAssembly(ph.bolt("machine-bolt", 0.625, 16),
                        (ph.part("square-curved-washer-3-4in"),),
                        (ph.part("strand-clamp-3-bolt"), ph.part("square-nut-5-8in"),
                         ph.part("locknut-5-8in")), strand="25m")  # fmt: skip
    assert [p.kind for p in ph.check(b)] == ["thread", "strand"]


def test_an_eye_rated_below_the_strand_is_an_error():
    a = ph.parse("5/8 in × 14 in thimble eye bolt + pole + square curved washer + square nut + "
                 "locknut + guy grip 25M")  # fmt: skip
    (p,) = ph.check(a)
    assert p.kind == "strength" and "111.2 kN" in p.message  # 25,000 lbf strand


def test_a_double_arming_bolt_needs_a_nut_at_each_end():
    a = ph.parse("5/8 in × 14 in double-arming bolt + square curved washer + pole + square "
                 "curved washer + square nut + locknut")  # fmt: skip
    assert [p.kind for p in ph.check(a)] == ["nut"]


def test_lines_point_at_what_they_cannot_read():
    e = ph.diagnose("5/8 in × 14 in machine bolt + square nutt + pole, pole 12 ft")
    assert [x.message for x in e] == [
        "A pole's diameter is a length.",
        "“square nutt” is not a part.",
    ]
    with pytest.raises(LineError, match="Say where the bolt goes through the pole"):
        ph.parse("5/8 in × 14 in machine bolt + square nut")
    assert ph.parse("strand-suspension, pole 10 in").pole_diameter_mm == pytest.approx(254)


def test_bom_counts_parts_by_slug_with_bolts_first():
    rows = ph.bom([ph.strand_suspension(), ph.strand_suspension(), ph.guy_attachment()])
    assert rows[0] == (2, "machine-bolt-5-8in-x-16in", "5/8 in × 16 in machine bolt")
    assert {s: n for n, s, _ in rows}["square-nut-5-8in"] == 3


def _pole_line() -> Site:
    site = Site("Line")
    site.poles += [
        Pole("P-1", 0, 0, 12.2, guys=(Guy(6.4, 4.0, 180),)),
        Pole("P-2", 60000, 0, 12.2),
        Pole("P-3", 120000, 0, 12.2, guys=(Guy(6.4, 4.0, 0, strand="10m"),)),
    ]  # fmt: skip
    site.pathways += [Span("S-1", ((0, 0), (60000, 0)), a="P-1", b="P-2", heights_m=(6.5, 6.4)),
                      Span("S-2", ((60000, 0), (120000, 0)), a="P-2", b="P-3",
                           heights_m=(6.4, 6.5))]  # fmt: skip
    return site


def test_attachments_give_clamps_where_strand_passes_and_dead_ends_where_it_ends():
    hw = ph.attachments(_pole_line(), pole_diameter_mm={"P-2": 280})
    assert [(h.pole, h.role, h.serves, h.height_m) for h in hw] == [
        ("P-1", "dead-end", "S-1", 6.5), ("P-1", "guy", "guy 1", 6.4),
        ("P-2", "strand", "S-1 and S-2", 6.4),
        ("P-3", "dead-end", "S-2", 6.5), ("P-3", "guy", "guy 1", 6.4),
    ]  # fmt: skip
    assert hw[2].assembly.pole_diameter_mm == 280
    assert hw[4].assembly.hung[0].slug == "guy-grip-10m"


def test_the_site_bill_of_materials_counts_the_pole_hardware():
    rows = {r[2]: r[0] for r in site_bom.bom(_pole_line())}
    assert rows["generic:thimble-eye-bolt-5-8in-x-14in"] == 4  # two dead-ends, two guys
    assert rows["generic:machine-bolt-5-8in-x-16in"] == 1
    assert rows["generic:strand-clamp-3-bolt"] == 1
    assert rows["generic:square-nut-5-8in"] == 5


def test_parts_drawing_draws_one_of_each_kind():
    d = ph.parts_drawing()
    texts = {t.text for t in d.items if type(t).__name__ == "Group" for t in t.items
             if type(t).__name__ == "Text"}  # fmt: skip
    assert {"5/8 in × 12 in machine bolt", "guy hook, 5/8 in", "J-hook (drive hook)"} <= texts
