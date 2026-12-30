---
index: 392
group: "A/V"
summary: "coverage circles at ear height, spacing patterns on square and hexagonal grids, the direct level at every listener, a coverage plot, and taps."
---

# Lay out ceiling speakers for even coverage

[`av.audio`](../reference/av/audio.md) spaces ceiling loudspeakers over a room, works out the
direct level each listener hears and checks how evenly the layout covers the room. The
loudspeaker classes, spacing patterns and coverage targets are rows of
[`av_speakers.toml`](../reference/data/av_speakers.md). They are planning values, and every
one is pending validation (#411). For a real design, use the maker's sensitivity and coverage
angle.

## Coverage at ear height

A ceiling loudspeaker covers a cone. At ear height its coverage angle (6 dB down at the edge)
gives a circle, and the circle grows with the drop from the ceiling to the ears. How far apart
the loudspeakers go is a multiple of that radius: edge to edge, minimum overlap or center to
center, on a square or hexagonal grid. In a 3.6 m ceiling over seated ears at 1.2 m:

```pycon
>>> from ictdesign.av.audio import coverage_radius_mm, spacing_mm, speaker
>>> # How loud the speaker is, and how wide it spreads
>>> sp = speaker("ceiling-6in")
>>> sp.sensitivity_db, sp.coverage_deg
(89.0, 110.0)
>>> # The circle it covers at ear height under a 3.6 m ceiling
>>> coverage_radius_mm(3600, sp)
3427.6
>>> # How far apart: circles that overlap, or only touch
>>> spacing_mm(3600, sp), spacing_mm(3600, sp, overlap="edge")
(4847.3, 6855.2)

```

## Space them over the room

`layout` puts the loudspeakers on that grid, centered in the room. Spaced edge to edge, six
loudspeakers cover a 12 m by 15 m room, but the level falls away between them. `check` sums
the direct level from every loudspeaker at each point of the floor clear of the walls, and
finds that the spread is too wide for speech:

```pycon
>>> from ictdesign.av.audio import check, coverage, coverage_plot, layout
>>> from ictdesign.av.rooms import Room
>>> from ictdesign.spaces.floor import rect
>>> # First try circles that only touch
>>> room = Room("Multipurpose 1.40", rect(0, 0, 12000, 15000), ceiling_mm=3600, type="training")
>>> sparse = layout(room, sp, overlap="edge")
>>> len(sparse)
6
>>> for p in check(room, sparse):
...     print(p)  # doctest: +NORMALIZE_WHITESPACE
error (coverage-uniformity): Multipurpose 1.40: the direct level varies 8.8 dB over the
listening area (72.6 to 81.4 dB), over the 6 dB speech reinforcement and program allows.
Space the loudspeakers closer (minimum overlap).
>>> d = coverage_plot(coverage(room, sparse), sparse)

```

<!-- output: d as av-speakers-edge.svg -->
![Multipurpose 1.40 in plan with six loudspeakers SPK-1 to SPK-6, each with its dashed coverage circle at ear height: the floor is dark blue under each loudspeaker and pales to light blue between them, and the caption gives the direct level from 72.6 to 81.4 dB, an 8.8 dB spread against the 6 dB speech allows](images/av-speakers-edge.svg)

At minimum overlap the circles leave no gaps. Twelve loudspeakers keep the spread under 6 dB:

```pycon
>>> # The default overlap needs more speakers, and passes
>>> placed = layout(room, sp)
>>> len(placed), check(room, placed)
(12, [])
>>> # The quietest seat, the loudest, and the difference
>>> cov = coverage(room, placed)
>>> cov.min_spl_db, cov.max_spl_db, cov.variation_db
(77.1, 82.0, 4.9)
>>> d = coverage_plot(cov, placed)

```

<!-- output: d as av-speakers-minimum.svg -->
![The same room with twelve loudspeakers at minimum overlap: the coverage circles overlap, the floor is mostly the two darkest blues, and the caption gives 77.1 to 82.0 dB, a 4.9 dB spread](images/av-speakers-minimum.svg)

## Taps and level

Each loudspeaker is driven at its tap on a constant-voltage line (`power_w`, 1 W by default).
Doubling the power raises the level 3 dB everywhere. `check` warns about a tap the
loudspeaker doesn't have and reports an error for power over its rating:

```pycon
>>> from ictdesign.av.audio import PlacedSpeaker
>>> # Twice the power adds 3 dB
>>> louder = layout(room, sp, power_w=2)
>>> coverage(room, louder).min_spl_db
80.2
>>> # One speaker at a power it has no tap for
>>> odd = [PlacedSpeaker("SPK-1", (6000, 7500), sp, power_w=3)]
>>> [p.kind for p in check(room, odd)]
['speaker-tap']

```

Other uses have their own targets: `check(room, placed, use="paging")` allows a wider spread
for background music, and `use="critical"` a tighter one for conferencing. Pass a seating
plan as `seats=` to check the level at each seat instead of a grid over the floor.

The levels are direct sound only, from the inverse square law and a planning model of the
loudspeaker's directivity. Reflections in a real room raise them and even them out. For
detailed prediction with measured polar data, use a dedicated acoustic modeling tool. The
[A/V topic guide](../topics/av.md) shows where loudspeakers fit with the rest of the room.
