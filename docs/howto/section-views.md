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
>>> s = Section(vertical_scale=1.5)
>>> rows = [(3000, 0), (4000, 130), (5000, 290), (6000, 480)]  # distance, floor
>>> floor = [(0, 0)]
>>> for x, z in rows:
...     floor += [(x - 500, floor[-1][1]), (x - 500, z)]
>>> floor.append((6500, 480))
>>> eyes = [(x, z + 1200) for x, z in rows]
>>> heads = [(x - 90, z + 1200, x + 90, z + 1300) for x, z in rows]
>>> screen = [(0, 1300), (0, 3300)]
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
>>> _ = d.add(s.profile(floor, style="floor"), s.profile(screen, style="screen"))
>>> _ = d.add(*(s.mark(x, z, 45, style="eye") for x, z in eyes))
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
>>> for i, eye in enumerate(eyes):
...     ray, hit = s.ray(eye, (0, 1300), obstacles=heads[:i], style="sight")
...     _ = d.add(ray if hit is None else replace(ray, style="blocked"))
...     if i:
...         x, z = eyes[i - 1]
...         crossing = 1300 + (eye[1] - 1300) * x / eye[0]
...         _ = d.add(s.level(x, z, crossing, offset=-200))
>>> _ = d.add(
...     Text(*s.page(3250, 3200), "Lines of sight to the screen's bottom edge", 130, anchor="start")
... )
>>> d = d.fit(300)
```

<!-- output: d as section-sightlines.svg -->
![A section through four raked rows: the floor stepping up away from a blue screen, an eye circle and the head above it in each row, green lines of sight from each eye to the screen's bottom edge clearing the eye in front, and the clearance at each row dimensioned in millimeters](images/section-sightlines.svg)

A ray that meets an obstruction gives a `Hit`, with the point and the index of what it hit;
`clip_ray` answers the same question without drawing anything, for a check:

```pycon
>>> from ictdesign.draw.section import clip_ray
>>> flat_heads = [(2910, 1200, 3090, 1320)]
>>> clip_ray((4000, 1200), (0, 1300), flat_heads).point
(3090.0, 1222.75)
```
