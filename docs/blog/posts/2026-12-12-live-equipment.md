---
date: 2026-12-12T20:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: live-equipment
description: "Equipment drawn as it is: link lights that come on when a module is seated, cords that hang to their length and tester screens that show a trace."
card: ../images/module-states.svg
tags:
  - draw
---

# Live equipment drawings: lights that blink, cords that hang and screens that change

A drawing of a switch usually shows it switched off. Version 0.5.1
teaches [the drawing engine](2026-12-07-drawing-engine.md) to draw equipment as it is: link
lights that come on when a module is seated, cords that hang to their length and say when
they're too short, and a tester's screen that shows its trace. The same drawing writes a live
SVG for a web page and a still PDF or DXF for a spec sheet, and now an animated SVG for a page
like this one.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. The features came in 0.5.1:
    `pip install ictdesign==0.5.1`.

## Who it's for

Anyone building a page that shows equipment in a state: a monitoring view, a patching
exercise, a configurator. The library draws each part and every state it can be in, and
writes the state as data. Which state a part is in, keeping track of it and handling clicks
is the app's work, so the drawings stay the same whether a page uses HTMX, a framework or no
script at all. The how-to guide
[*Draw equipment for a live page*](../../howto/live-equipment.md) walks through each piece;
this post shows them moving.

## Lights that show their state

A part's state is its `Meta`'s `state`, and each state looks like a style of its own, named
`"<style>:<state>"`. A state's style can hide its shapes, as a module pulled from its cage, or
animate them, as a light blinking with traffic. Here are three SFP ports, one up, one passing
traffic and one empty:

```pycon
>>> from ictdesign.draw import Circle, Component, Drawing, Meta, Rect, Style, Use, translate
>>> # How each part looks in each state
>>> styles = {
...     "cage": Style(fill="#3a3936"),
...     "cage:empty": Style(fill="#f4f3ef"),
...     "module": Style(fill="#b8b6ae"),
...     "module:empty": Style(visible=False),
...     "led": Style(fill="#7a7872"),
...     "led:up": Style(fill="#2e9e44"),
...     "led:activity": Style(fill="#2e9e44", animation="blink"),
... }
>>> # Draw the port once
>>> port = Component(
...     "sfp-port",
...     (
...         Rect(0, 4, 14, 10, style="cage"),
...         Rect(1.5, 5.5, 11, 7, style="module"),
...         Circle(7, 1.5, 1.1, style="led"),
...     ),
... )
>>> # Three ports, each with its own state
>>> def module(states):
...     d = Drawing(view=(-2, -1, 60, 18), styles=styles)
...     for n, state in enumerate(states, 1):
...         meta = Meta.of(f"port-{n}", "port", state=state)
...         d.add(Use(port, translate(20 * (n - 1), 0), meta=meta))
...     return d

```

On a live page, [`state_css`](../../reference/draw/states.md) gives a stylesheet with every
state's look, served as a file so the page keeps a strict Content-Security-Policy. For an
image on its own, such as this page's, `svg_file(animate=True)` writes the same rules into
the file:

```pycon
>>> from ictdesign.draw import svg_file
>>> # Make an SVG that moves
>>> svg = svg_file(module(["up", "activity", "empty"]), animate=True).decode()
>>> # It blinks, with one style sheet for all the ports
>>> "@keyframes ictdraw-blink" in svg, svg.count("<style>")
(True, 1)

```

A viewer that prefers reduced motion gets each state's still look, and every other output,
PDF, PNG and DXF, draws the state still.

## A sequence as one SVG

Showing a change, a module seated and its link coming up, takes more than one drawing.
[`svg_frames`](../../reference/draw/svg.md) puts several drawings in one file and shows them
in turn, with pure SVG and CSS: no script, no GIF, and it stays sharp at any size. Give each
frame a time in seconds, `frame_s`, or one for all:

```pycon
>>> from ictdesign.draw import svg_frames
>>> # Three pictures, one after the other
>>> frames = [module(s) for s in (["up", "up", "empty"], ["up", "up", "up"], ["up", "activity", "up"])]
>>> # How long each one shows, in seconds
>>> anim = svg_frames(frames, frame_s=[1.5, 1.5, 3]).decode()
>>> anim.count('class="ictdraw-frame ')
3
>>> # The rule that shows the first one
>>> print(anim.split("<style>")[1].splitlines()[1])
@keyframes ictdraw-frame-1 { 0% { visibility: hidden; } 25% { visibility: visible; } 50% { visibility: hidden; } }

```

Each frame keeps its own states' animations, and a viewer that prefers reduced motion sees
one frame, the last by default (`still=` picks another), so the file is a fair still image
too. The four-port module from the how-to guide, as a module is seated in port 4, its link
comes up, a fault on port 3 clears and port 2's module is pulled:

![A four-port module, animated: port 4 empty, then seated with its light off, then green; port 3's flashing amber light turns green; port 2, blinking green with traffic until then, has its module pulled and its cage shows empty](../images/port-states-live.svg){ width="600" }

## Cords that hang, and say when they don't fit

An [`Anchor`](../../reference/draw/shapes.md) marks where a plug goes in, and
[`draw.anchors`](../../reference/draw/anchors.md) checks a connection before a cord is
drawn: here an angled (APC) cord end meets a flat (UPC) port.

```pycon
>>> from ictdesign.draw import Anchor
>>> from ictdesign.draw.anchors import check_connection
>>> # A port, and an angled plug that doesn't belong in it
>>> port_lc = Anchor("lc", 7, 12.5, 270, connector="lc-upc", gender="female")
>>> cord_end = Anchor("a", 0, 0, 90, connector="lc-apc", gender="male")
>>> # It says what doesn't match
>>> [p.kind for p in check_connection(port_lc, cord_end)]
['polish']

```

[`draw.cords`](../../reference/draw/cords.md) routes a cord from port to port through the
points it's dressed through, rounds each turn, and hangs its slack until it is the cord's
length. A cord too short for its route says so instead:

```pycon
>>> from ictdesign.draw.cords import cord
>>> # Two ports, and the cable manager below them
>>> a, b = (46.5, 27.0, 270.0), (331.5, 71.45, 270.0)
>>> manager = ((a[0], 111.1), (b[0], 111.1))
>>> # A 500 mm cord is long enough
>>> cord(a, b, manager, length_mm=500, bend_radius_mm=10).passes
True
>>> # A 300 mm cord isn't
>>> [p.message for p in cord(a, b, manager, length_mm=300, bend_radius_mm=10).problems]
['The route takes 391.7 mm and the cord is 300 mm: use a longer cord, or dress it a shorter way.']

```

The rack from the guide, patched one cord at a time with
[catalog](../../reference/cabling/catalog.md) cords: the third is too short and is drawn red,
then swapped for a half-meter cord that fits:

![Three rack units from the front, a patch panel, a switch and a cable manager. Yellow cords are added one at a time, dropping into the manager and hanging their slack below it; a red cord that is too short is replaced by a yellow one](../images/patching-live.svg)

## Screens

A device's display is a drawing of its own, fitted and clipped to the screen by
[`draw.screens`](../../reference/draw/screens.md). A generic fiber tester, before a test,
with Test pressed, then switched to the 5 km range:

![A generic orange fiber tester. Its screen first asks to press Test; the Test key goes down and a trace appears, falling with distance with a step at a splice and a spike at the far end; then Range is pressed and the trace shrinks to the 5 km range](../images/tester-live.svg){ width="420" }

## In a browser

The animations above are files. On a live page the server keeps track of each part's state
and, when one changes, sends only that part:
[`to_svg_fragment`](../../reference/draw/svg.md) writes one part, by its id, exactly as it is
in the whole drawing, for HTMX to swap in place.

```pycon
>>> from ictdesign.draw import to_svg_fragment
>>> # Draw the ports again
>>> d = module(["up", "up", "empty"])
>>> # Send only the one that changed
>>> to_svg_fragment(d, "port-3", classes=True)[:63]
'<g transform="translate(40 0)" data-id="port-3" data-kind="port'

```

<!-- output: d as module-states.svg -->
![The module drawn from the code with its ports up, up and empty: two seated transceivers with green lights, and an empty cage with a gray light](../images/module-states.svg)

These recordings are of a small test page in Chromium, each button an `hx-get` that swaps one
port. Hovering a part shows its state in words, from the
[interactive script](../../reference/draw/assets.md), so it's never told by color alone:

![A browser page with the four-port module and a row of buttons. Each click swaps one port: port 4 is seated and comes up, port 3's fault clears, port 1 starts blinking with traffic, port 2 faults and is then emptied. Hovering ports 1 and 2 shows tooltips with their states](../images/htmx-port-states.gif)

Patching works the same way without dragging: click a panel port, then a switch port, and
the server checks the connection and draws the cord, or says why it won't:

![A browser page with the rack. Clicking panel port 8 then switch port 11 draws a yellow cord that fits. A 0.3 m cord from panel port 1 to switch port 10 is drawn red as too short. With LC/APC ends picked, the next try is refused because angled and flat polish must not be mated. With a 0.5 m LC/UPC cord, the cord is drawn yellow and fits](../images/htmx-patching.gif)

Recording these turned up one fix: htmx 4 no longer fires `htmx:load`, so the interactive
script now also listens for `htmx:after:process`, and a swapped part keeps its tooltip.

## Where this is going

These pieces are for the apps built on the library. The web tools at
https://ictdesign.tools already compute from a form and redraw with HTMX; this is the conduit
fill calculator, drawing the bore to scale as the cables and trade size change:

![The conduit fill calculator in a browser: six Cat 6 cables in a 1 inch EMT bore are within the limit, fourteen are over it, and in a 1-1/2 inch bore they fit again, with the drawing and fill bar redrawn each time](../images/tools-conduit-fill.gif)

The live drawings point further. One direction we're exploring is a virtual rack workbench:
equipment drawn from the library, ports and slots that check what goes into them, cords
patched by clicking two ports. The same checks could make training exercises, where a learner
patches a rack or reads a tester's trace and every mistake comes back with what to change.
Nothing there is scheduled yet; the drawings come first, and they're here.

## Learn more

- [*Draw equipment for a live page*](../../howto/live-equipment.md), the how-to guide, and
  its script, `examples/live/equipment.py`, which draws every image in this post
- [`draw.states`](../../reference/draw/states.md): states, their looks and `state_css`
- [`draw.svg`](../../reference/draw/svg.md): `svg_file(animate=True)`, `svg_frames` and
  `to_svg_fragment`
- [`draw.anchors`](../../reference/draw/anchors.md), [`draw.cords`](../../reference/draw/cords.md)
  and [`draw.screens`](../../reference/draw/screens.md)
- [The drawing engine](2026-12-07-drawing-engine.md) and
  [0.5: the library is now ictdesign](2026-12-12-0-5-ictdesign.md)
