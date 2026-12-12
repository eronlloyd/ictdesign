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
>>> styles = {
...     "cage": Style(fill="#3a3936"),
...     "cage:empty": Style(fill="#f4f3ef"),
...     "module": Style(fill="#b8b6ae"),
...     "module:empty": Style(visible=False),
...     "led": Style(fill="#7a7872"),
...     "led:up": Style(fill="#2e9e44"),
...     "led:fault": Style(fill="#e8a33d", animation="blink-fast"),
... }
>>> port = Component(
...     "sfp-port",
...     (
...         Rect(0, 4, 14, 10, style="cage"),
...         Rect(1.5, 5.5, 11, 7, style="module"),
...         Circle(7, 1.5, 1.1, style="led"),
...     ),
... )
>>> d = Drawing(styles=styles).add(
...     Use(port, meta=Meta.of("port-1", "port", state="up", state_label="Link up")),
...     Use(port, translate(20, 0), meta=Meta.of("port-2", "port", state="empty")),
... )
>>> led = port.items[2]
>>> d.style(led, state="up").fill, d.style(led, state="off").fill
('#2e9e44', '#7a7872')

```

A state with no look of its own, here `"off"`, keeps the style's. Every output draws each
part in its state: the PDF of this drawing shows port 1's light green and port 2 empty.
[`draw.states.animations()`](../reference/draw/states.md) lists the animations a style can
name; outputs other than a live page draw them still.

## The state as data and as words

The SVG carries each part's state as `data-state`, and says it in words in the part's title,
from `state_label` or else the state's name, so it is never told by color alone:

```pycon
>>> from ictdesign.draw import to_svg
>>> svg = to_svg(d, classes=True, interactive=True)
>>> svg[svg.index('<g data-id="port-1"') :].split("<rect")[0]
'<g data-id="port-1" data-kind="port" data-state="up" data-state-label="Link up"><title>Link up</title>'

```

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

## A spec sheet with every link up

For a still drawing in a chosen state, [`with_states`](../reference/draw/states.md) sets
parts by their ids, here every port up for a datasheet:

```pycon
>>> from ictdesign.draw.states import with_states
>>> sheet = with_states(d, {"port-1": "up", "port-2": ("up", "Link up")})
>>> [it.meta.state for it in sheet.items]
['up', 'up']

```

Write it with `pdf_file`, `png_file` or `to_dxf` like any drawing. The [drawing engine
post](../blog/posts/2026-12-07-drawing-engine.md) has the outputs, and
[`draw.svg`](../reference/draw/svg.md) the SVG options.
