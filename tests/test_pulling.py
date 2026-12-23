"""The pulling head on a pre-connectorized assembly (#971)."""

import math

import pytest

from ictdesign.cabling.assemblies import (
    Assembly,
    AssemblyError,
    PullingHead,
    assembly,
    assembly_drawing,
    spec,
)
from ictdesign.cabling.build import BuildError, describe, parse
from ictdesign.cabling.catalog import spec_sheet
from ictdesign.cabling.pulling import _packed, head_drawing, plug_mm, pulling_head
from ictdesign.draw.svg import to_svg
from ictdesign.pathways.grips import grip_od_mm, published_grips
from ictdesign.routing.tray_study import TrayAssembly

ENDS = "{n} × MPO-12/APC/unpinned → {n} × MPO-12/APC/unpinned, OS2, 20 m"
TRUNK = ENDS.format(n=12) + ", od 10.7 mm"


@pytest.mark.parametrize(("head", "want"), [
    ("head A", PullingHead("A")),
    ("head b 50.8 mm", PullingHead("B", 50.8)),
    ("head A 2 in", PullingHead("A", 50.8)),
    ("head A in 6 stations", PullingHead("A", None, 6)),
    ("head=B 41 mm in 2 stations", PullingHead("B", 41.0, 2)),
])  # fmt: skip
def test_a_line_carries_the_head_and_reads_back(head, want):
    asm = parse(f"{TRUNK}, {head}")
    assert (asm.head, asm.cable_od_mm, asm.od_mm) == (want, 10.7, 10.7)
    assert parse(describe(asm)) == asm
    assert Assembly.from_dict(asm.to_dict()) == asm
    assert asm.part_number == parse(TRUNK).part_number


@pytest.mark.parametrize(("bad", "why"), [
    ("head C", "not a pulling head"),
    ("head A 50 m", "not a head diameter"),
    ("head A 5 mm", "narrower than the cable"),
    ("head A in 0 stations", "one station or more"),
])  # fmt: skip
def test_a_head_the_line_cannot_use_says_why(bad, why):
    with pytest.raises(BuildError, match=why):
        parse(f"{TRUNK}, {bad}")


def test_an_estimate_needs_the_cables_diameter():
    with pytest.raises(BuildError, match="needs the cable's diameter"):
        parse(ENDS.format(n=12) + ", head A")
    assert parse(ENDS.format(n=12) + ", head A 50.8 mm").od_mm is None
    with pytest.raises(AssemblyError, match="needs the cable's diameter"):
        pulling_head(assembly("mpo12-trunk-om4-15m"))


def test_a_hybrid_cable_has_no_head_yet():
    with pytest.raises(BuildError, match="not modeled yet"):
        parse("LC/UPC → LC/UPC, OS2 + 2 × 16 AWG Cu, 20 m, head A 30 mm")


def test_the_estimate_by_hand():
    """Twelve 104 mm² plugs at 0.75 and a 10.7 mm cable, in a 2 mm wall."""
    area = math.pi / 4 * 10.7**2 + 12 * 104 / 0.75
    h = pulling_head(parse(TRUNK))
    assert h.od_mm == pytest.approx(2 * math.sqrt(area / math.pi) + 4, abs=0.05)
    assert h.estimated and h.checked and h.clear_mm == pytest.approx(4 / 3 * h.od_mm)


@pytest.mark.parametrize("n", [1, 2, 4, 8, 12, 24])
def test_mpo_heads_agree_with_the_published_check(n):
    h = pulling_head(parse(ENDS.format(n=n) + ", od 9 mm"))
    assert h.od_mm == pytest.approx(grip_od_mm(12 * n, 9), abs=0.05)
    assert h.published == published_grips(12 * n)


def test_the_makers_figure_wins_until_another_arrangement_is_asked_for():
    asm = parse(f"{TRUNK}, head A 50.8 mm")
    assert (pulling_head(asm).od_mm, pulling_head(asm).estimated) == (50.8, False)
    assert pulling_head(asm, stations=3).estimated
    assert pulling_head(asm, end="B").estimated
    widths = [pulling_head(asm, stations=s).od_mm for s in (1, 2, 3)]
    assert widths == sorted(widths, reverse=True) and widths[0] > widths[-1]


def test_other_plugs_are_estimated_from_their_housings_and_say_so():
    asm = parse("MPO-8/APC/pinned → 4 × LC/UPC + 4 × SC/UPC, OS2, 5 m, legs 0.5 m, od 3 mm, head B")
    h = pulling_head(asm)
    lc, sc = (math.prod(plug_mm(e)) for e, _ in h.plugs)
    area = math.pi / 4 * 9 + 4 * (lc + sc) / 0.75
    assert h.od_mm == pytest.approx(2 * math.sqrt(area / math.pi) + 4, abs=0.05)
    assert h.count == 8 and not h.checked and h.published == ()
    cat = pulling_head(parse("RJ45 → RJ45, Cat6A, 3 m, head A"))
    assert cat.cable_od_mm == pytest.approx(7.62) and cat.od_mm > cat.cable_od_mm


def test_plugs_are_drawn_inside_the_grip_and_apart():
    for n in (1, 3, 8, 12, 24):
        placed, k = _packed([(12.4, 8.0)] * n, 47.3 * math.sqrt(max(n, 12) / 12))
        assert len(placed) == n and k > 0.85
        for x, y, w, h in placed:
            corner = math.hypot(abs(x) + w / 2, abs(y) + h / 2)
            assert corner <= 47.3 / 2 * math.sqrt(max(n, 12) / 12) + 0.01


def test_the_record_shows_its_head_only_when_it_has_one():
    bare, headed = parse(TRUNK), parse(f"{TRUNK}, head A")
    assert not any("head" in k.lower() for k, _ in spec(bare))
    assert dict(spec(headed))["Pulling head, end A"] == "51.3 mm, estimated"
    assert "Pulling head" not in to_svg(assembly_drawing(bare))
    for d in (assembly_drawing(headed), spec_sheet(headed), head_drawing(bare)):
        svg = to_svg(d)
        assert "Pulling head, end A, 1:1: about 51.3 mm across" in svg
        assert "makers publish 50.8 to 63.5 mm for 144 fibers" in svg
    assert "maker's size" in to_svg(head_drawing(parse(f"{TRUNK}, head B 50.8 mm")))
    assert to_svg(head_drawing(parse("SFP28 → SFP28, dac-passive, 3 m, od 5 mm, head A")))


def test_a_tray_study_reads_the_head_from_the_record():
    assert TrayAssembly.of(parse(f"{TRUNK}, head A 50.8 mm")).grip_od_mm == 50.8
    t = TrayAssembly.of(parse(f"{TRUNK}, head A"))
    assert (t.grip_od_mm, t.cable.od_mm) == (51.3, 10.7)
    assert TrayAssembly.of(parse(TRUNK)).grip_od_mm is None
