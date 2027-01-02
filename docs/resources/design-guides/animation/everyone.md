# Motion that everyone can follow

This page settles what people get who can't watch the animation, or shouldn't. Some get ill from things that move on a
screen. Some can't see them, and some can't tell red from green. And everybody sometimes prints a page.

## Less motion

People can ask their phone or computer for less motion. An SVG that the library makes carries a rule for that: it then shows
one still moment, which is the finished drawing unless you choose another:

```pycon
>>> from ictdesign.draw.animate import Timeline
>>> from ictdesign.draw.store import load
>>> scene = load("new-link.json").drawing
>>> story = (
...     Timeline(scene)
...     .draw_in("cable", for_s=2.5)
...     .show(layer="cabling/labels")
...     .set_state("light:*", state="up", label="Link up")
...     .pulse("light:*", times=2, for_s=1)
... )
>>> svg = story.svg(loops=1)  # it plays once and stays on the finished drawing
>>> b"prefers-reduced-motion" in svg
True
```

<!-- output: svg as once.svg -->
![Animated, one time only: the cable draws itself from A2 to B2, its length appears, and both link lights turn green and blink twice, slowly](images/once.svg)

So look at the last moment as a drawing of its own. Does it say what the animation said? Here it does: the cable is in, its length
is there and both lights are green. A GIF and a video can't do this, because they play whatever the reader has asked for.

!!! note "Check it where it is shown"

    Whether a browser passes the reader's wish on to an SVG inside an `<img>` has not been tested on every system. If it matters on your
    page, test it there, or show the still and let people press play.

## Stopping it

The Web Content Accessibility Guidelines (WCAG) ask that people can pause, stop or hide anything that starts by itself, moves for more than five
seconds and has other content beside it (success criterion 2.2.2). So on a page with text:

| The animation | What to do |
| --- | --- |
| Under five seconds | `loops=1`, and it is over in time |
| Longer, in an `<img>` | Show a still that links to the animation |
| Longer, and worth stepping through | A player with a pause button |
| On a page of its own | It can play on, since there is nothing beside it |

`loops=1` alone isn't enough for a long one: twenty seconds of movement beside a paragraph is still twenty seconds.

!!! note "This guide's own pages"

    The animations in this guide play on and on beside the text, so that you can look twice. They don't meet that criterion, and
    the guide's pages will need a player before they do.

## Nothing flashes

Fast flashes can cause seizures. WCAG's limit is three flashes in a second (2.3.1), and the library won't let `pulse` go
over it:

```pycon
>>> from ictdesign.draw.animate import TimelineError
>>> try:
...     Timeline(scene).pulse("light:*", for_s=0.2)
... except TimelineError as error:
...     print(error)
for_s must be at least a third of a second, not 0.2: faster flashes can harm people.
```

Stay far from the limit. One blink a second is enough to be seen. It can't check what you build from other steps, such as a `show`
and a `hide` of the whole page again and again, so don't.

## Not by color alone

Many people, most of them men, have trouble telling red from green. Gray and green differ in brightness too, which helps, but say it a
second way as well. Here the caption says that the lights turn green, and `label="Link up"` puts the state into words that a screen
reader can find:

```pycon
>>> b"Link up" in svg
True
```

## The same story in words

Write the picture's alternative text for somebody who won't see it. Say what happens, in order, and leave out how it is
made: "a cable draws itself from cabinet A2 to B2, and both link lights turn green", not "an animated diagram".

With [the steps kept as data](steps.md), the script is the text, and it costs nothing:

```pycon
>>> from ictdesign.draw.sequence import Sequence, Step, script
>>> captions = Sequence(
...     "A new link",
...     (
...         Step("room", "Two rows of cabinets, and one tray between them."),
...         Step("ends", "The new link joins A2 and B2."),
...         Step("cable", "Its cable follows the tray, 9.8 m from end to end."),
...         Step("light", "Light gets through, and both lights turn green."),
...     ),
... )
>>> print(script(captions))
1. Two rows of cabinets, and one tray between them.
2. The new link joins A2 and B2.
3. Its cable follows the tray, 9.8 m from end to end.
4. Light gets through, and both lights turn green.
```

Put that list under the animation. It serves people who can't watch, people who print and people who search.

## What goes wrong

**The still is the wrong moment.** An animation that ends zoomed in on one light leaves a still that explains nothing. End on the whole
drawing, or choose the moment with `story.svg(still_s=6.5)`.

## Try it

- Turn on "reduce motion" in your system's settings and open your file in a browser.
- Play your animation for a colleague with their back to the screen: read only the script aloud. What did they miss?

## Sources

[WCAG 2.2, success criterion 2.2.2](https://www.w3.org/WAI/WCAG22/Understanding/pause-stop-hide) and [2.3.1](https://www.w3.org/WAI/WCAG22/Understanding/three-flashes-or-below-threshold.html), as the W3C explains them.

---

© 2027 ictdesign.dev · CC BY 4.0
