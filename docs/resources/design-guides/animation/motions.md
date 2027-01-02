# Choosing the motion

This page settles what each part does. The library has a dozen kinds of step, and each says something different. Choose
the one that matches what really happens.

## Six motions and what they say

```pycon
>>> from ictdesign.draw import Circle, Drawing, Line, Meta, Rect, Style, Text
>>> from ictdesign.draw.animate import Timeline
>>> # Six panels, each with one part to move
>>> says = {
...     "show": "It is there now",
...     "slide_in": "Somebody puts it in",
...     "draw_in": "It is run from here to there",
...     "travel": "It goes from here to there",
...     "flow": "Something moves through it",
...     "set_state": "It was this, and now it is that",
... }
>>> looks = {"led": Style(fill="#c9c7bf"), "led:up": Style(fill="#2e9e44")}
>>> blue = "#1b64be"
>>> panels = Drawing(view=(0, 0, 210, 112), title="Six motions", styles=looks)
>>> _ = panels.add(Rect(*panels.view, fill="#ffffff"))
>>> for n, (name, words) in enumerate(says.items()):
...     x, y = 2 + 70 * (n % 3), 2 + 52 * (n // 3)
...     _ = panels.add(
...         Rect(x, y, 66, 48, fill="#f6f8fb", stroke="#c9d3de", width=0.3),
...         Text(x + 33, y + 37, name, 4.6, color="#0e2a47"),
...         Text(x + 33, y + 43, words, 3.4, color="#52514e"),
...     )
>>> _ = panels.add(
...     Rect(28, 10, 14, 18, fill=blue, meta=Meta("show")),
...     Rect(98, 10, 14, 18, fill=blue, meta=Meta("slide_in")),
...     Line(150, 19, 200, 19, stroke=blue, width=1.6, meta=Meta("draw_in")),
...     Line(10, 72, 60, 72, stroke="#c9d3de", width=0.6),
...     Rect(6, 68, 8, 8, fill=blue, meta=Meta("travel")),
...     Line(80, 72, 130, 72, stroke=blue, width=1.6, meta=Meta("flow")),
...     Circle(175, 72, 5, style="led", meta=Meta("set_state")),
...     Text(208, 110, "© 2027 ictdesign.dev · CC BY 4.0", 2.6, color="#52514e", anchor="end"),
... )
>>> # One after another, so that you can look at each
>>> six = (
...     Timeline(panels)
...     .show("show", for_s=0.6)
...     .wait(0.6)
...     .slide_in("slide_in", dx=16, for_s=0.9)
...     .wait(0.6)
...     .draw_in("draw_in", for_s=1.4)
...     .wait(0.6)
...     .travel("travel", along=((10, 72), (60, 72)), for_s=1.6)
...     .wait(0.6)
...     .flow("flow", for_s=2.4, every_s=1.2, color="#ffd23f", width=1)
...     .wait(0.6)
...     .set_state("set_state", state="up")
...     .wait(0.6)
... )
>>> svg = six.svg()
```

<!-- output: svg as six-motions.svg -->
![Animated: six panels play one after another. A box fades in, a box slides in from the right, a line draws itself, a box is carried along a line, a yellow dash runs along a line and a gray light turns green](images/six-motions.svg)

Two more leave the parts as they were. `hide` takes a part away: an old cable that is pulled out. `pulse` makes one blink
a few times: this one, here. The steps that point at things are on [a page of their own](attention.md).

## What a real thing does

| On site | Motion | Detail that matters |
| --- | --- | --- |
| A cable is pulled | `draw_in` | From the end where the reel stands. `reverse=True` turns it round |
| A switch goes into its cabinet | `slide_in` | From the front, which is the side it goes in from |
| A cabinet is rolled in | `travel` or `tour` | `along` the way it really takes, door first |
| A module is plugged in | `slide_in` | A short way, because a module is small |
| A fiber carries light | `flow` | From the transmitter to the receiver |
| A link comes up, a door unlocks | `set_state` | At once. A light doesn't fade from gray to green |
| A tray was installed last month | None | It is there from the start |
| A measurement or a note | `show` | It doesn't exist on site, so it only appears |

The last row is easy to miss. Things that people could touch move as they would. Words, lengths and colors only fade in.

## The same part, three meanings

Here one cabinet comes into a row in three ways. The drawing ends the same each time:

```pycon
>>> from ictdesign.draw import Polyline
>>> # Three rows of cabinets with a gap, and a new cabinet for each gap
>>> rows = Drawing(view=(0, 0, 200, 116), title="One cabinet, three ways")
>>> _ = rows.add(Rect(*rows.view, fill="#ffffff"))
>>> for name, y, words in (
...     ("fade", 6, "show: it is in the design now"),
...     ("slide", 38, "slide_in: it is pushed into the row"),
...     ("carry", 70, "travel: it comes along the aisle"),
... ):
...     _ = rows.add(
...         *(Rect(x, y, 11, 15, fill="#c9ced6", stroke="#52514e") for x in (70, 82, 106, 118)),
...         Rect(94, y, 11, 15, fill=blue, stroke="#52514e", meta=Meta(name)),
...         Text(4, y + 8, words, 3.6, color="#0e2a47", anchor="start"),
...     )
>>> aisle = ((190, 99), (99.5, 99), (99.5, 77.5))  # down the aisle, then in
>>> _ = rows.add(Polyline(aisle[:2], stroke="#eceae3", width=18))
>>> _ = rows.add(
...     Text(198, 114, "© 2027 ictdesign.dev · CC BY 4.0", 2.6, color="#52514e", anchor="end"),
... )
>>> ways = (
...     Timeline(rows)
...     .show("fade", for_s=0.6)
...     .wait(0.8)
...     .slide_in("slide", dy=17, for_s=1)
...     .wait(0.8)
...     .travel("carry", along=aisle, into_place=True, for_s=2.4)
... )
>>> svg = ways.svg()
```

<!-- output: svg as three-ways.svg -->
![Animated: the same blue cabinet fills a gap in three rows. In the first it fades in, in the second it slides up into the row, and in the third it comes along an aisle and turns into its place](images/three-ways.svg)

The first is for a design review: one option has a cabinet here. The second is for the crew. The third is for whoever
has to keep the aisle clear. None of them is better. Each answers its own question.

## In this animation

From [the script](story.md#the-script), each change gets its motion:

| What changes | Motion | Why |
| --- | --- | --- |
| The cable | `draw_in` from A2 | It is pulled from there |
| Its length | `show` | A number, not a thing |
| Light | `flow` | It runs from A2 to B2 |
| The two lights | `set_state` | They change at once, and together |

## What goes wrong

**Everything fades in.** A fade is the easiest step and it says the least. An animation made only of fades is a slide
show with worse timing. Ask of each fade: would this thing really just appear?

**The direction is wrong.** A cable that draws itself from the far end, or a switch that slides in from the side, is a
mistake that installers see at once, and they trust the rest a little less.

## Try it

- Give `draw_in` a `reverse=True`. What does it say now?
- In the last example, let the cabinet `travel` along a path that cuts through the row. It is as easy to write. Would
  you notice in a review?

---

© 2027 ictdesign.dev · CC BY 4.0
