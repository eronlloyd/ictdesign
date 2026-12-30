---
index: 406
group: "Drawings and sheets"
summary: "parts that appear, slide in, draw themselves and change state in one SVG file that plays by itself, and the same animation as a GIF or a video."
---

# Animate a drawing

An animation shows an order that a still drawing can't: which cable goes in first, which way the
light travels, what changes when a link comes up. This guide turns a finished drawing into one with
[`draw.animate`](../reference/draw/animate.md). You write when each part comes in, and the same
few lines give an SVG that plays on a web page, a GIF for a chat and a video for a talk.

## Start from the finished drawing

Draw the end of the story first, and give an `id` to each part you want to move. Here a switch
and a router are joined by a fiber, with a link light on each:

```pycon
>>> from ictdesign.draw import Circle, Curve, Drawing, Group, Meta, Rect, Style, Text
>>> styles = {
...     "box": Style(fill="#d9d7cf", stroke="#52514e", width=0.5),
...     "fiber": Style(stroke="#e8c33d", width=2.4),
...     "led": Style(fill="#7a7872"),  # the light when it is off
...     "led:up": Style(fill="#2e9e44"),  # and when the link is up
... }
>>> def device(name, x, led_x):
...     return Group(
...         (
...             Rect(x, 20, 44, 24, rx=1.5, style="box"),
...             Text(x + 22, 32, name, 6),
...             Circle(led_x, 25, 1.6, style="led", meta=Meta(f"{name}-led")),
...         ),
...         meta=Meta(name, "device"),
...     )
>>> d = Drawing(view=(0, 0, 200, 80), title="A link comes up", styles=styles).add(
...     Rect(0, 0, 200, 80, fill="#ffffff"),  # a white page, to read on a dark one too
...     device("Switch", 8, 47),
...     device("Router", 148, 153),
...     Curve(((52, 34), (90, 34), (110, 66), (148, 34)), style="fiber", meta=Meta("fiber")),
...     Text(100, 72, "Link up", 5.5, meta=Meta("caption")),
... )

```

<!-- output: d as animate-finished.svg -->
![The finished drawing: a switch and a router joined by a yellow fiber, their link lights gray, with the words Link up under it](images/animate-finished.svg)

## Say when each part comes in

A `Timeline` holds the drawing and its steps. Each step starts when the one before it ends:

```pycon
>>> from ictdesign.draw.animate import Timeline
>>> story = (
...     Timeline(d)
...     .show(kind="device", each_s=0.3)  # the two devices fade in, one after the other
...     .draw_in("fiber", for_s=1.2)  # the fiber is run from the switch to the router
...     .flow("fiber", for_s=2)  # light travels along it, twice
...     .set_state("*-led", state="up", label="Link up")  # both link lights turn green
...     .show("caption")
... )
>>> round(story.end_s, 2), round(story.duration_s, 2)  # the second holds the end for 2 s
(4.3, 6.3)
>>> svg = story.svg()  # one file, with no script in it

```

<!-- output: svg as animate-link.svg -->
![Animated: the switch and the router appear, a yellow fiber draws itself between them, light runs along it, both link lights turn green and the words Link up appear](images/animate-link.svg)

`story.svg()` gives the file's bytes and `story.save("link.svg")` writes them. The file plays in a
browser and wherever a page shows it as an image (`<img src="link.svg">`). It stays sharp at any
size. A reader who has asked their system for less motion sees the finished drawing, still.

These are the steps:

| Step | What the parts do |
| --- | --- |
| `show`, `hide` | Fade in or out, or appear and go at once with `for_s=0` |
| `draw_in` | Lines draw themselves from their start, as a cable is run |
| `slide_in` | Slide to their place from `dx` and `dy` away |
| `travel` | Are carried `along` a path, and stay at its end |
| `flow` | A dash runs along their lines: light, power or air |
| `set_state` | Change [state](live-equipment.md): a light, a door, a port |
| `wait` | Nothing new, for time to read |

Every step takes its parts by id (`"*-led"` is every id that ends so), or by `kind`, `style` or
`layer`. `for_s` is how long it takes, `each_s` starts the parts one after another, and `at_s` sets
a start time of its own, so that two steps can run together.

## Animate a drawing the library made

The library's own drawings already name their parts. This rack elevation gives each device the
kind `device`, so one step slides them all into the frame, from the bottom up:

```pycon
>>> from ictdesign.spaces.fitted_racks import fitted_elevation, fitted_rack
>>> rack = fitted_elevation(fitted_rack("mgx-1.2-example"))
>>> rack.items.insert(0, Rect(*rack.view, fill="#ffffff"))  # a white page behind it
>>> loading = (
...     Timeline(rack, hold_s=3)
...     .slide_in(kind="device", dx=900, for_s=0.6, each_s=0.12)  # from the right
...     .show(layer="notes", for_s=0.8)  # then the load of each device
... )
>>> svg = loading.svg()

```

<!-- output: svg as animate-rack.svg -->
![Animated: power shelves, compute trays and switches slide into an empty 48-unit rack one after another from the bottom, then each one's load in kilowatts appears beside it](images/animate-rack.svg)

A plan works the same way. Here a cable is routed through the tray by
[`spaces.routes`](../reference/spaces/routes.md), and the plan builds up in the order the work is
done: cabinets, tray, cable.

```pycon
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.floor_plan import floor_plan
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> from ictdesign.spaces.routes import route
>>> room = Layout(Floor("Equipment room", rect(0, 0, 9600, 6000)))
>>> cabinet = Rack(rack_type("generic-cabinet-42u-600x1070"))
>>> a, b = room.place(cabinet, 1200, 1200), room.place(cabinet, 7200, 3600)
>>> room.pathways.append(Pathway("Tray", ((600, 1735), (7500, 1735), (7500, 5400)), 300, 2700))
>>> cable = route(room, a, b)  # the shortest way through the tray
>>> plan = floor_plan(room, routes=[cable])
>>> plan.items.insert(0, Rect(*plan.view, fill="#ffffff"))
>>> build = (
...     Timeline(plan)
...     .show(kind="rack", each_s=0.4)
...     .show(kind="pathway-run", for_s=0.8)
...     .draw_in(style="route-0", for_s=2.5)  # the cable, along its real route
...     .show(layer="cabling/labels")  # its length, once it is there
... )
>>> svg = build.svg()

```

<!-- output: svg as animate-route.svg -->
![Animated: two cabinets appear on a floor plan, then the tray that joins them, then a cable draws itself from one to the other through the tray and its length, 9.9 m, appears](images/animate-route.svg)

## Make a GIF or a video

Chats, slides and video editors often take no SVG. [`draw.movie`](../reference/draw/movie.md) draws
the same timeline frame by frame. An animated image needs only the `png` extra
(`pip install "ictdesign[png]"`):

```pycon
>>> from ictdesign.draw.movie import animated
>>> gif = animated(story, "gif", width_px=600, fps=12)

```

<!-- output: gif as animate-link.gif -->
![The same animation of the link as a GIF](images/animate-link.gif)

`story.save` writes a file, and the ending of its name chooses the kind: `.svg`, `.gif`, `.png`,
`.webp`, `.mp4`, `.mov` or `.webm`. The last three are video, which needs
[FFmpeg](https://ffmpeg.org), a program you install yourself. `story.save("link.mp4")` makes one
1920 pixels wide at 30 frames a second, and `width_px=3840` makes it 4K.

With the timeline in a file, here `link.py`, `ictutils animate` does the same from the command
line. It takes the `Timeline` named `story`, or the one you name with `--name`:

```console
$ ictutils animate link.py --out link.mp4
link.mp4: 6.3 s, 69 kB
```

## Use one moment

`story.at` gives the drawing as it is at a moment. It is an ordinary `Drawing`, so it goes on a
sheet, in a PDF or in a printed guide:

```pycon
>>> halfway = story.at(1.3)  # seconds from the start

```

<!-- output: halfway as animate-moment.svg -->
![The drawing 1.3 seconds in: both devices are there and the fiber is half way from the switch to the router](images/animate-moment.svg)

## Good to know

- An SVG animation plays on and on. Where it sits beside text that people read, let it play once:
  `story.svg(loops=1)`.
- Say in the picture's alt text what happens, for people who can't see it.
- PDF and DXF files don't move. They take a drawing from `story.at`.
- To step through whole drawings instead of moving parts, such as the frames of a routing run, give
  [`svg_frames`](../reference/draw/svg.md) or `animated` a list of them.

## Learn more

- [`draw.animate`](../reference/draw/animate.md) and [`draw.movie`](../reference/draw/movie.md), the
  reference pages
- [Draw equipment for a live page](live-equipment.md): the same states on a page that a server or a
  script changes
- [The live equipment post](../blog/posts/2026-12-12-live-equipment.md)
