---
index: 400
group: "Drawings and sheets"
summary: "ports and lights that change state, ports as connection points with connections checked, cords that hang to their length, device screens, and one part redrawn for a page to swap."
---

# Draw equipment for a live page

A web page that shows equipment as it is, with link lights that come on when a cord is
patched, a transceiver seated or not, a button pressed, needs drawings that know what state
each part can be in. This recipe draws them with the [drawing engine](../reference/draw/index.md),
so the same drawing writes a live SVG for the page and a still PDF, PNG or DXF for a spec
sheet. The whole script is
[`examples/live/equipment.py`](https://github.com/eronlloyd/ictdesign/blob/main/examples/live/equipment.py).

The library draws the equipment and writes what a page needs as data; the app decides what
state each part is in, keeps track of it and handles input. Nothing here runs in the browser
beyond the optional [`interactive_script()`](../reference/draw/assets.md), and nothing is
written inline, so the page keeps a strict Content-Security-Policy.

![A four-port module: port 1 with its link light green, port 2 green and blinking, port 3 amber, port 4 with no module and its light off](images/port-states.svg)

## Parts that change state

A part's state is its `Meta`'s `state`, on a shape, a group or a placed component. Each state
looks like a style of its own, named `"<style>:<state>"`, that goes over the shape's named
style. A style can also hide its shapes (`visible=False`) or animate them:

```pycon
>>> from ictdesign.draw import Circle, Component, Drawing, Meta, Rect, Style, Use, translate
>>> # How each part looks, and how it changes with its state
>>> styles = {
...     "cage": Style(fill="#3a3936"),
...     "cage:empty": Style(fill="#f4f3ef"),
...     "module": Style(fill="#b8b6ae"),
...     "module:empty": Style(visible=False),
...     "led": Style(fill="#7a7872"),
...     "led:up": Style(fill="#2e9e44"),
...     "led:fault": Style(fill="#e8a33d", animation="blink-fast"),
... }
>>> # One port: the cage, the module and the light
>>> port = Component(
...     "sfp-port",
...     (
...         Rect(0, 4, 14, 10, style="cage"),
...         Rect(1.5, 5.5, 11, 7, style="module"),
...         Circle(7, 1.5, 1.1, style="led"),
...     ),
... )
>>> # Two ports, each with a state of its own
>>> d = Drawing(styles=styles).add(
...     Use(port, meta=Meta.of("port-1", "port", state="up", state_label="Link up")),
...     Use(port, translate(20, 0), meta=Meta.of("port-2", "port", state="empty")),
... )
>>> # The color of the light in two states
>>> led = port.items[2]
>>> d.style(led, state="up").fill, d.style(led, state="off").fill
('#2e9e44', '#7a7872')

```

<!-- output: d as port-led-states.svg -->
![The two ports drawn from the code: port 1 up, with a seated plug and a green light, and port 2 off, empty with a gray light](images/port-led-states.svg)

A state with no look of its own, here `"off"`, keeps the style's. Every output draws each
part in its state: the PDF of this drawing shows port 1's light green and port 2 empty.
[`draw.states.animations()`](../reference/draw/states.md) lists the animations a style can
name; outputs other than a live page draw them still.

## The state as data and as words

The SVG carries each part's state as `data-state`, and says it in words in the part's title,
from `state_label` or else the state's name, so it is never told by color alone:

```pycon
>>> from ictdesign.draw import to_svg
>>> # The state is written into the SVG
>>> svg = to_svg(d, classes=True, interactive=True)
>>> svg[svg.index('<g data-id="port-1"') :].split("<rect")[0]
'<g data-id="port-1" data-kind="port" data-state="up" data-state-label="Link up"><title>Link up</title>'

```

<!-- output: none (the SVG of the drawing above) -->

A component placed in a state is drawn in place rather than as a `<use>` of its one copy in
`<defs>`, so its parts can take that state's look. With `interactive=True` and the
[interactive script](../reference/draw/assets.md) on the page, the title is each port's
accessible name and tooltip.

## Show another state without a redraw

[`state_css`](../reference/draw/states.md) gives a stylesheet with every state's look, for a
drawing written with `classes=True`. A page then shows another state by changing a part's
`data-state` alone, or by swapping in the part as the server draws it:

```pycon
>>> from ictdesign.draw.states import state_css
>>> # The same looks as CSS, for a web page
>>> css = state_css(d)
>>> print(css.splitlines()[0])
@keyframes ictdraw-blink-fast { 50% { opacity: 0.15; } }
>>> print([line for line in css.splitlines() if line.startswith('[data-state="up"]')][0])
[data-state="up"] .d-led:not(text), .d-led[data-state="up"]:not(text) { fill: #2e9e44; animation: none; }

```

Serve it as a file (`<link rel="stylesheet" href="/static/equipment.css">`), not in a
`<style>` element, to keep `style-src 'self'`. A page that prefers reduced motion gets the
still look of each state. A state's color must have one on its style to go back to, so
`state_css` refuses `"led:up"` setting a fill when `"led"` has none.

For an image shown on its own, in docs or a slide, `svg_file(d, animate=True)` writes the
same rules into the file, and [`svg_frames`](../reference/draw/svg.md) shows several drawings
in turn, a module seated and then its link up, as one animated SVG that is still for reduced
motion. The [live equipment post](../blog/posts/2026-12-12-live-equipment.md) shows them
moving:

```pycon
>>> from ictdesign.draw import svg_file, svg_frames
>>> from ictdesign.draw.states import with_states
>>> # Give one port a fault, and its light blinks
>>> faulty = with_states(d, {"port-2": "fault"})
>>> b"@keyframes ictdraw-blink-fast" in svg_file(faulty, animate=True)
True
>>> # Or show the change as an animation
>>> anim = svg_frames([d, faulty], frame_s=1.5)
>>> anim.count(b'class="ictdraw-frame ')
2

```

<!-- output: faulty as port-faulty.svg -->
![The faulty drawing from the code: port 1 up with a green light, and port 2 seated with an amber light for its fault](images/port-faulty.svg)

## A spec sheet with every link up

For a still drawing in a chosen state, [`with_states`](../reference/draw/states.md) sets
parts by their ids, here every port up for a datasheet:

```pycon
>>> from ictdesign.draw.states import with_states
>>> # A state can have words of its own
>>> sheet = with_states(d, {"port-1": "up", "port-2": ("up", "Link up")})
>>> [it.meta.state for it in sheet.items]
['up', 'up']

```

<!-- output: sheet as port-with-states.svg -->
![The ports drawn with their states set by id: both up, each with a seated plug and a green light](images/port-with-states.svg)

Write it with `pdf_file`, `png_file` or `to_dxf` like any drawing. The [drawing engine
post](../blog/posts/2026-12-07-drawing-engine.md) has the outputs, and
[`draw.svg`](../reference/draw/svg.md) the SVG options.

## Ports as connection points

An [`Anchor`](../reference/draw/shapes.md) marks where a plug or cord connects to a part: its
position, the direction a plug leaves it, its connector by NetBox port type, its gender and,
for a duplex position, its polarity. A [`Slot`](../reference/draw/shapes.md) marks where a
part goes, a transceiver cage or a rack unit, and the kinds it takes. Both go in a part's items
like shapes, so they move and turn with it, and draw nothing; SVG writes them as data
(`data-anchor`, `data-slot`) for a page to find:

```pycon
>>> from ictdesign.draw import Anchor, Slot
>>> # A cage that says which modules it takes
>>> cage = Component(
...     "sfp-cage",
...     (
...         Rect(0, 4, 14, 10, style="cage"),
...         Slot("cage", 0, 4, 14, 10, accepts=("sfp", "sfp+", "sfp28")),
...         Anchor("lc", 7, 12.5, 270, connector="lc-upc", gender="female"),
...     ),
... )
>>> sw = Drawing(styles=styles).add(
...     *(Use(cage, translate(20 * i, 0), meta=Meta.of(f"sw1-{i + 1}", "port")) for i in range(2))
... )
>>> # The empty places are marked in the SVG
>>> '<circle cx="7" cy="12.5" r="0" fill="none" data-anchor="lc"' in to_svg(sw)
True

```

<!-- output: sw as switch-anchors.svg -->
![The switch drawn from the code: two transceiver cages, whose anchors and slots are data in the SVG and draw nothing](images/switch-anchors.svg)

The server finds them in drawing coordinates with
[`draw.anchors`](../reference/draw/anchors.md), each named by the id of its part and its own
name, to draw a cord from one to another:

```pycon
>>> from ictdesign.draw.anchors import anchors, find
>>> # Where a plug can go
>>> [a.ref for a in anchors(sw)]
['sw1-1:lc', 'sw1-2:lc']
>>> # One of them: its place, and the way it faces
>>> port = find(sw, "sw1-2:lc")
>>> port.x, port.y, port.direction
(27.0, 12.5, 270.0)

```

Before it draws a cord, the server checks the connection, and each problem says what to
change: here an APC cord end meets a UPC port, and a QSFP28 module meets an SFP cage:

```pycon
>>> from ictdesign.draw.anchors import check_connection, check_fit, slots
>>> # The wrong polish, and the wrong module
>>> cord_end = Anchor("a", 0, 0, 90, connector="lc-apc", gender="male")
>>> for p in check_connection(port, cord_end):
...     print(p.kind, "-", p.message)
polish - An APC end face (lc-apc) meets a UPC one (lc-upc): angled and flat polish must not be mated.
>>> [p.message for p in check_fit(slots(sw)[0], "qsfp28")]
['cage takes sfp, sfp+, sfp28, not qsfp28.']

```

Dragging a part to a slot, a cord end to a port, and the keyboard path to do the same, are
the page's; so is keeping track of what is connected. A page that is HTMX-first can do
without dragging: click a port, click another, and the server checks and draws the cord.

## Cords that look like cords

In a front-of-rack view a cord should hang as one does. A
[`Curve`](../reference/draw/shapes.md) is a smooth path of cubic Bézier pieces, drawn as a
curve in SVG and PDF, through short lines in PNG and as a spline in DXF.
[`draw.cords`](../reference/draw/cords.md) routes a cord as one: it leaves each port the way
its plug does, runs straight through the points it is dressed through with each turn
rounded, and hangs its slack until it is the cord's length, here a half-meter OS2 cord from
the [cable assembly catalog](../reference/cabling/catalog.md), checked against the bend
radius of its fiber from [`optical.media`](../reference/optical/media.md):

```pycon
>>> from ictdesign.cabling.catalog import from_part_number
>>> from ictdesign.draw.cords import cord
>>> from ictdesign.optical.media import fiber
>>> # A real cord: its length, and how tightly it may bend
>>> length_mm = from_part_number("2LCU-2LCU-OS2-0.5M-B").length_m * 1000
>>> bend_mm = fiber("g657a1").min_bend_radius_mm
>>> # From one port to the other, through the manager
>>> a, b = (46.5, 27.0, 270.0), (331.5, 71.45, 270.0)
>>> manager = ((a[0], 111.1), (b[0], 111.1))
>>> c = cord(a, b, manager, length_mm=length_mm, bend_radius_mm=bend_mm, style="cord")
>>> # Its length, its tightest bend, and whether it is allowed
>>> round(c.length_mm), round(c.min_radius_mm), c.passes
(500, 20, True)

```

Each end can be an anchor found with `find`, so a cord leaves the port it plugs into. A cord
that is too short for its route, or that bends tighter than it may, says so:

```pycon
>>> # Too short a cord
>>> short = cord(a, b, manager, length_mm=300, bend_radius_mm=bend_mm)
>>> [p.message for p in short.problems]
['The route takes 391.7 mm and the cord is 300 mm: use a longer cord, or dress it a shorter way.']

```

![Three units of a rack from the front, a patch panel, a switch and a cable manager, with two yellow cords dropped into the manager, run along it, hanging their slack below and rising to the switch, and a red cord that is too short for its route](images/patched-rack.svg)

Add the cord's `curve` to the drawing like any shape. A cord that leaves the front of one
panel and enters the rear of another is drawn in each view up to the panel it passes
through; the views share its ends by anchor.

## Screens

A device's display shows a drawing of its own: a trace, a fiber view, a menu.
[`draw.screens`](../reference/draw/screens.md) puts one in a box on a part, fitted and
clipped to the box, with its styles renamed under the screen's id so they can't clash with the
device's. `screen_text` sets lines of readings to fit a display, cutting short any that are
too long:

```pycon
>>> from ictdesign.draw import Line, Text
>>> from ictdesign.draw.screens import screen, screen_text
>>> # What the tester's screen shows
>>> trace = Drawing(view=(0, 0, 160, 100), styles={"trace": Style(stroke="#7ee08a")})
>>> trace.add(
...     Line(0, 12, 140, 50, style="trace"),
...     *screen_text(["RANGE 2 km   PULSE 30 ns"], (4, 80, 152, 16)),
... )
Drawing(...)
>>> # The tester, with the screen in its place
>>> tester = Drawing().add(Rect(0, 0, 120, 110, fill="#e8a33d"))
>>> panel = screen(
...     tester, trace, (12, 12, 96, 62), background="#0b0b0b", meta=Meta.of("tester-screen", "screen")
... )
>>> panel.clip, sorted(tester.styles)
((12, 12, 96, 62), ['tester-screen/trace'])

```

<!-- output: trace as screen-trace.svg -->
<!-- output: tester as tester-body.svg -->
![The trace drawn from the code: a green OTDR trace falling left to right, and the status line RANGE 2 km PULS… cut to fit](images/screen-trace.svg)
![The tester drawn from the code: an orange case with the trace screen placed in its window, clipped to it](images/tester-body.svg)

![A generic handheld fiber tester: a screen with a trace falling with distance, a step at a splice and a reflection at the end, three lines of readings, and four keys, Test pressed](images/instrument.svg)

## Redraw one part

When a reading changes, the server redraws the drawing and sends only the part that changed.
[`to_svg_fragment`](../reference/draw/svg.md) writes one part, by its `Meta` id, exactly as
`to_svg` with the same options writes it in the whole drawing, with the same transforms,
classes and clip ids, so it drops in where the old one was:

```pycon
>>> from ictdesign.draw import to_svg_fragment
>>> # Only the screen, to refresh by itself
>>> part = to_svg_fragment(tester, "tester-screen")
>>> part in to_svg(tester), part[:46]
(True, '<g data-id="tester-screen" data-kind="screen">')

```

With HTMX, ask for it with `wrap=True`, which puts it in an `<svg>` element so the browser
parses it as SVG rather than HTML, and pick the part out of the response:

```html
<button hx-get="/tester/screen" hx-target='[data-id="tester-screen"]'
        hx-select='[data-id="tester-screen"]' hx-swap="outerHTML">Test</button>
```

The [interactive script](../reference/draw/assets.md) sets up a part swapped in this way, as it
does the drawing it is in. A part written in pieces, a group whose shapes are on several
layers, can't be swapped as one: keep a part you redraw on one layer.

To make a file that plays a whole story by itself, with cords that draw themselves and lights that
come on in turn, see [Animate a drawing](animate.md).
