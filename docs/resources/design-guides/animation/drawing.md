# The drawing it ends on

This page settles what the animation has to work with: a finished drawing with little in it, and a name on every part
that the story mentions. It is ordinary drawing work, and it decides how easy everything after it will be.

## Start at the end

An animation made with [`draw.animate`](../../../reference/draw/animate.md) ends on a finished drawing. Each step says
how a part of it arrives. So you never draw the same thing twice, the last moment is always right, and a reader who can't
or won't watch still gets the whole drawing.

The library plans the room and finds the cable's way through the tray:

```pycon
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> from ictdesign.spaces.floor_plan import floor_plan
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> from ictdesign.spaces.routes import route
>>> # A room with a door, two rows of three cabinets and a tray
>>> door = Keepout("Door", rect(600, 5900, 900, 100), "door", hinge="west", opens="north")
>>> room = Layout(Floor("Equipment room", rect(0, 0, 9600, 6000), keepouts=[door]))
>>> cabinet = Rack(rack_type("generic-cabinet-42u-600x1070"))
>>> for row, x_mm, y_mm in (("A", 1200, 1200), ("B", 6600, 3600)):
...     for n in range(3):
...         _ = room.place(cabinet, x_mm + 600 * n, y_mm, facility_id=f"{row}{n + 1}")
>>> tray = ((600, 1480), (7750, 1480), (7750, 5400))
>>> room.pathways.append(Pathway("Tray", tray, 300, 2700))
>>> # The new link: the shortest way through the tray from A2 to B2
>>> cable = route(room, room.racks[1], room.racks[4])
>>> plan = floor_plan(room, routes=[cable])
>>> f"{cable.length_m:.1f} m"
'9.8 m'
```

<!-- output: plan as plan.svg -->
![The library's floor plan of an equipment room: two rows of three cabinets, a tray over them, a cable from one row to the other, a door, dimensions, a north arrow, a scale and a legend](images/plan.svg)

## Take out what the story doesn't use

That is a good plan, and too much for an animation. A reader can study a still plan for as long as they like. In an
animation they have seconds, and everything on the page asks for some of them. The story is about a link, so the
dimensions, the scale and the legend go:

```pycon
>>> # What is on these layers isn't in the story
>>> extra = ("notes", "spaces/dimensions")
>>> kept = [item for item in plan.items if plan.layer_of(item) not in extra]
>>> len(plan.items), len(kept)
(40, 19)
```

The door stays. It tells people which way round the room is when they stand in it.

## Name every part in the script

A step finds its parts by what the drawing says about them: an `id`, a `kind`, a `style` or a `layer`. The library's own
drawings name most parts already:

```pycon
>>> named = [item.meta for item in kept if item.meta.id]
>>> print(*[meta.id for meta in named], sep="\n")
keepout:Door
rack:A1
rack:A2
rack:A3
rack:B1
rack:B2
rack:B3
pathway:Tray
```

Go through the script's **What changes** column. The cabinets and the tray have names. The cable has none yet, and the
link lights aren't drawn at all. A cabinet's name on the plan has to be a part too, so that it can stay bright with its
cabinet. So the finished drawing adds these, on a white page that reads well in dark mode too:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.draw import Circle, Meta, Rect, Style, Text
>>> # The cable gets an id; everything else stays as it is
>>> cable_id = Meta("cable", "cable")
>>> kept = [replace(i, meta=cable_id) if getattr(i, "style", "") == "route-0" else i for i in kept]
>>> # Each cabinet's name, in white. The layer "notes" is drawn over the others
>>> names = [
...     Text(r.x_mm + 300, r.y_mm + 725, r.facility_id, 230, color="#ffffff", layer="notes",
...          meta=Meta(f"name:{r.facility_id}"))
...     for r in room.racks
... ]  # fmt: skip
>>> # A link light on the two cabinets that the link joins
>>> lights = [
...     Circle(r.x_mm + 300, r.y_mm + 950, 75, style="led", layer="notes",
...            meta=Meta(f"light:{r.facility_id}"))
...     for r in (room.racks[1], room.racks[4])
... ]  # fmt: skip
>>> # How a light looks when it is off, and when the link is up
>>> looks = {
...     "led": Style(fill="#c9c7bf", stroke="#ffffff", width=24),
...     "led:up": Style(fill="#35c759"),
... }
>>> view = (-300, -300, 10200, 6660)
>>> notice = Text(9600, 6270, "© 2027 ictdesign.dev · CC BY 4.0", 150, color="#52514e",
...               anchor="end", layer="notes")  # fmt: skip
>>> scene = replace(
...     plan,
...     title="A new link, from A2 to B2",
...     view=view,
...     styles=plan.styles | looks,
...     items=[Rect(*view, fill="#ffffff"), *kept, *names, *lights, notice],
... )
```

<!-- output: scene as scene.svg -->
![The same room with less on it: two rows of cabinets with their names, a tray over them, a cable from A2 to B2, a gray light on each of those two cabinets, and a door](images/scene.svg)

The lights are drawn **off**, because a state is what a part starts in. The story turns them on.

Names follow a pattern on purpose. `rack:A2`, `name:A2` and `light:A2` all end the same way, so one step can take all
three as `"*:A2"`, where `*` stands for any characters.

!!! tip "Names that last"

    Name a part after what it is in the design, such as `rack:A2`, and not after its place in the drawing, such as
    `box-7`. The design will change, and [the steps](steps.md) should still find their parts when it does.

## Keep a copy

The pages after this one start from this drawing. [`draw.store`](../../../reference/draw/store.md) keeps it in a file. Here is
[the file to download](../../../blog/files/new-link.json), and proof that it is the same drawing:

```pycon
>>> from ictdesign.draw.store import content_hash, load
>>> load("new-link.json").hash == content_hash(scene)
True
```

Put it in the folder you work in. Each page's first lines read it.

## What goes wrong

**The whole drawing set is animated.** Somebody takes the finished sheet, with its title block, notes and forty tags, and
brings it in layer by layer. People watch tags appear. Cut the drawing down first. If the story needs two views, that is
often two animations.

**A part has no name, so the step takes a style instead.** `style="route-0"` works today and takes two cables when the
next design has two. Give the part an id while you are drawing it.

## Try it

- Print `plan.layer_of(item)` for each item, and take out the door's layers too. Is the room still easy to place?
- Give one of your own drawings to `Timeline` and list its ids as above. What would your story need that has no name?

---

© 2027 ictdesign.dev · CC BY 4.0
