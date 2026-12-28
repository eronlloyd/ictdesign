import doctest
from math import log10

import pytest

from ictdesign.av import audio
from ictdesign.av.audio import (
    AudioError,
    PlacedSpeaker,
    check,
    coverage,
    coverage_plot,
    coverage_radius_mm,
    layout,
    off_axis_db,
    spacing_mm,
    speaker,
    spl_db,
    target,
)
from ictdesign.av.rooms import Opening, Room
from ictdesign.av.seating import arrange
from ictdesign.draw import to_svg
from ictdesign.spaces.floor import rect


def test_module_doctests():
    assert doctest.testmod(audio, optionflags=doctest.NORMALIZE_WHITESPACE).failed == 0


def room(w=9000, d=12000, ceiling=2700):
    return Room("Training 1.20", rect(0, 0, w, d), ceiling_mm=ceiling, type="training")


def test_coverage_radius_and_spacing_by_hand():
    sp = speaker("ceiling-8in")  # 90 degrees: the radius equals the drop
    assert coverage_radius_mm(3000, sp) == pytest.approx(1800)
    assert coverage_radius_mm(3000, sp, ear_mm=1600) == pytest.approx(1400)
    assert spacing_mm(3000, sp, overlap="edge") == pytest.approx(3600)
    assert spacing_mm(3000, sp, overlap="center") == pytest.approx(1800)
    assert spacing_mm(3000, sp, grid="hexagonal") == pytest.approx(1800 * 1.7321, abs=0.1)
    with pytest.raises(AudioError):
        coverage_radius_mm(1000, sp)
    with pytest.raises(AudioError):
        spacing_mm(3000, sp, overlap="tight")


def test_level_under_a_loudspeaker_by_hand():
    sp = speaker("ceiling-6in")  # 89 dB at 1 W, 1 m
    s = PlacedSpeaker("S", (0, 0), sp, power_w=4)
    # 1.5 m straight down at 4 W: 89 + 10 log 4 - 20 log 1.5 = 89 + 6.02 - 3.52.
    assert spl_db(s, (0, 0), 2700) == pytest.approx(89 + 10 * log10(4) - 20 * log10(1.5))
    # At the edge of the coverage angle the level is 6 dB under the axis.
    assert off_axis_db(sp, sp.coverage_deg / 2) == pytest.approx(-6)
    assert off_axis_db(sp, 89) == pytest.approx(-6 * (89 / 55) ** 2, abs=0.01)
    assert off_axis_db(sp, 150) == -24.0


def test_a_layout_fills_the_room_and_passes_for_speech():
    r = room()
    placed = layout(r, speaker("ceiling-6in"))
    assert len(placed) == 12
    assert len({p.name for p in placed}) == 12
    assert check(r, placed) == []
    hexes = layout(r, speaker("ceiling-6in"), grid="hexagonal")
    rows = sorted({p.position[1] for p in hexes})
    # Odd rows sit half a spacing over from the rows either side.
    xs = [sorted(p.position[0] for p in hexes if p.position[1] == y) for y in rows[:2]]
    step = spacing_mm(2700, speaker("ceiling-6in"), grid="hexagonal")
    assert xs[1][0] - xs[0][0] == pytest.approx(step / 2, abs=0.1)


def test_checks_find_power_taps_level_and_spread():
    r = room()
    sp = speaker("ceiling-4in")
    over = [PlacedSpeaker("S1", (4500, 6000), sp, power_w=20)]
    assert [p.kind for p in check(r, over)] == ["speaker-power"]
    odd = [PlacedSpeaker("S1", (4500, 6000), sp, power_w=3)]
    assert [p.kind for p in check(r, odd)] == ["speaker-tap"]
    outside = [PlacedSpeaker("S1", (-100, 6000), sp)]
    assert [p.kind for p in check(r, outside)] == ["speaker-outside"]
    one = [PlacedSpeaker("S1", (4500, 6000), sp)]
    kinds = {p.kind for p in check(r, one)}
    assert kinds == {"coverage-uniformity", "coverage-level"}
    assert target("paging").max_variation_db > target("speech").max_variation_db


def test_coverage_at_seats_and_the_plot():
    r = Room("Lecture", rect(0, 0, 14000, 16000), ceiling_mm=4000, type="lecture-hall",
             seats=160)  # fmt: skip
    seats = arrange(r)
    placed = layout(r, speaker("ceiling-8in"), power_w=7.5)
    cov = coverage(r, placed, seats=seats)
    assert len(cov.listeners) == len(seats.seats)
    assert cov.cell_mm is None
    d = coverage_plot(coverage(r, placed), placed)
    assert d.title == "Lecture: loudspeaker coverage"
    with pytest.raises(AudioError):
        coverage(r, [])


def test_the_coverage_plot_swings_the_door():
    door = Opening(3, 915, 2135, offset_mm=800, hinge="start", swing="in")
    r = Room("Training", rect(0, 0, 9000, 9000), type="training", seats=12, openings=(door,))
    placed = layout(r, speaker("ceiling-8in"))
    d = coverage_plot(coverage(r, placed), placed)
    assert "spaces/doors" in [layer for _, _, layer in d.walk()]
    assert "Arc: door swing." in to_svg(d)
