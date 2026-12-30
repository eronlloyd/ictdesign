---
index: 370
group: "Drawings and sheets"
summary: "a vertical cut drawn flat with stretched heights, lines of sight stopped at what is in their way, and heights dimensioned by their real value."
---

# Draw a section with lines of sight

A section is a vertical cut through a room or a site, drawn flat: distance along the cut across
the page and elevation up it. [`draw.section`](../reference/draw/section.md) draws one from
section coordinates in millimeters, stretches heights when a shallow slope needs it, stops each
line of sight at the first thing in its way, and dimensions heights by their real value. A/V
sightlines over a seating rake ([`av.sightlines`](../reference/av/sightlines.md)) and camera
sections are both drawn with it.

## Floor, eyes and heads

A `Section` maps a point `(x, z)`, mm along the cut and mm up, to the page. Here a rake of
four rows climbs away from a screen at `x = 0`: `profile` draws the floor, `mark` each eye,
and each head in front is a box that a line of sight may hit:

```pycon
>>> from ictdesign.draw import Drawing, Style, Text
>>> from ictdesign.draw.section import Section
>>> # Stretch heights by half, to show small steps
>>> s = Section(vertical_scale=1.5)
>>> rows = [(3000, 0), (4000, 130), (5000, 290), (6000, 480)]  # distance, floor
>>> # Build the stepped floor
>>> floor = [(0, 0)]
>>> for x, z in rows:
...     floor += [(x - 500, floor[-1][1]), (x - 500, z)]
>>> floor.append((6500, 480))
>>> # Eyes are 1.2 m above each step
>>> eyes = [(x, z + 1200) for x, z in rows]
>>> # Each head is a box around the eyes
>>> heads = [(x - 90, z + 1200, x + 90, z + 1300) for x, z in rows]
>>> screen = [(0, 1300), (0, 3300)]
>>> # An empty drawing with its styles
>>> d = Drawing(
...     stroke=12,
...     font=110,
...     styles={
...         "floor": Style(stroke="#444444", width=24),
...         "screen": Style(stroke="#1f5fa8", width=40),
...         "eye": Style(fill="#ffffff", stroke="#333333"),
...         "head": Style(stroke="#8a8a8a"),
...         "sight": Style(stroke="#2e7d32"),
...         "blocked": Style(stroke="#c62828", dash=True),
...     },
... )
>>> # The floor and the screen
>>> _ = d.add(s.profile(floor, style="floor"), s.profile(screen, style="screen"))
>>> # A dot for each eye
>>> _ = d.add(*(s.mark(x, z, 45, style="eye") for x, z in eyes))
>>> # A box for each head
>>> _ = d.add(
...     *(s.profile([(a, b), (c, b), (c, e), (a, e), (a, b)], style="head") for a, b, c, e in heads)
... )
```

<!-- output: none (shown after the next block) -->

## Lines of sight and their clearance

`ray` draws a line of sight from an eye to the bottom of the screen and stops it at the first
head in its way, returning where it stopped. Every row here clears the head in front, so each
ray reaches the screen; `level` dimensions the clearance over the eye in front (the C-value),
reading the real height whatever the vertical scale:

```pycon
>>> from dataclasses import replace
>>> # A line from each eye to the bottom of the screen
>>> for i, eye in enumerate(eyes):
...     # It stops where it hits a head in front
...     ray, hit = s.ray(eye, (0, 1300), obstacles=heads[:i], style="sight")
...     _ = d.add(ray if hit is None else replace(ray, style="blocked"))
...     if i:
...         x, z = eyes[i - 1]
...         crossing = 1300 + (eye[1] - 1300) * x / eye[0]
...         _ = d.add(s.level(x, z, crossing, offset=-200))
>>> # Add a caption
>>> _ = d.add(
...     Text(*s.page(3250, 3200), "Lines of sight to the screen's bottom edge", 130, anchor="start")
... )
>>> # Fit the page around it
>>> d = d.fit(300)
```

<!-- output: d as section-sightlines.svg -->
![A section through four raked rows: the floor stepping up away from a blue screen, an eye circle and the head above it in each row, green lines of sight from each eye to the screen's bottom edge clearing the eye in front, and the clearance at each row dimensioned in millimeters](images/section-sightlines.svg)

A ray that meets an obstruction gives a `Hit`, with the point and the index of what it hit;
`clip_ray` answers the same question without drawing anything, for a check:

```pycon
>>> from ictdesign.draw.section import clip_ray
>>> # On a flat floor, the head in front
>>> flat_heads = [(2910, 1200, 3090, 1320)]
>>> # It blocks the view at this point
>>> clip_ray((4000, 1200), (0, 1300), flat_heads).point
(3090.0, 1222.75)
```

## Sightlines from a seating plan

[`av.sightlines.section`](../reference/av/sightlines.md) draws the same view from a seating
plan and a display: the rows from [`av.seating`](../reference/av/seating.md), the image from
[`av.display`](../reference/av/display.md), and each row's floor from `rake`. Every row clears
the head in front here, and each C-value is dimensioned over the eyes in front:

```pycon
>>> from ictdesign.av.display import Display, Image
>>> from ictdesign.av.rooms import Room
>>> from ictdesign.av.seating import arrange
>>> from ictdesign.av.sightlines import distances, rake, section
>>> from ictdesign.spaces.floor import rect
>>> # A lecture hall with 160 seats
>>> hall = Room("Lecture 0.10", rect(0, 0, 14000, 16000), type="lecture-hall", seats=160)
>>> # Place the seats
>>> plan = arrange(hall)
>>> # A 150 in screen
>>> screen = Display("Screen", Image.from_diagonal(diagonal_in=150), bottom_mm=1220)
>>> # How high each row must be to see over the next
>>> floors = rake(distances(plan, screen), focus_mm=1220, c_mm=120, step_mm=10)
>>> # The last row is 2.07 m up
>>> floors[-1]
2070.0
>>> # Draw it from the side
>>> d = section(plan, screen, floors=floors)
```

<!-- output: d as section-lecture-hall.svg -->
![A section through a lecture hall's ten rows: the floor stepping up away from the screen on the front wall, an eye and the head above it in each row, a green line of sight from each eye to the screen's bottom edge, and each row's C-value dimensioned, all between 120 and 130 mm](images/section-lecture-hall.svg)

On a flat floor the same rows look through the heads in front: each line of sight stops,
dashed, at the head it meets, which is what `av.sightlines.check` reports as `blocked`.
`vertical_scale` stretches the heights so the few millimeters of clearance can be seen:

```pycon
>>> from ictdesign.av.sightlines import check
>>> # With a flat floor, nine things are wrong
>>> len(check(plan, screen))
9
>>> # Draw that too
>>> d = section(plan, screen, vertical_scale=1.5)
```

<!-- output: d as section-lecture-hall-flat.svg -->
![The same rows on a flat floor: every line of sight but the front row's is dashed red, stopped at the head of the row in front, and the C-values dimensioned are under 5 mm](images/section-lecture-hall-flat.svg)
