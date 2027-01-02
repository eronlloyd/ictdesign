# The marks, one by one

Each tool on the Animation page's toolbar makes one kind of action. This page has all of them: how to draw it, what it becomes and when to
use it. The animations come from the library, with the same points you would draw.

| Tool | Key | Draw | It becomes |
| --- | --- | --- | --- |
| Arrow | `A` | From where the words go, to the part | `point_at` |
| Circle | `C` | From corner to corner around the part | `ring` |
| Label | `L` | A click on the part | `label` |
| Path | `P` | The way a part goes, or the way it comes in | `travel`, or `tour` with words |
| Zoom | `Z` | From corner to corner around what to show | `zoom` |
| Set camera here | | Nothing. Zoom in yourself first | `zoom` |
| Zoom out | | Nothing | `zoom`, back to all of it |
| Note | `N` | A click on what it is about | Nothing that plays: a note for your agent |

`Escape` puts a tool down. Every mark goes the same way: draw it, check the part, give it words if it takes any, press **Add**.

The code on this page plays one mark at a time on the design of [the page before](workbench.md):

```pycon
>>> from ictdesign import package
>>> from ictdesign.design import cross_connect
>>> from ictdesign.draw.directing import mark, meant
>>> from ictdesign.draw.sequence import Action, Sequence, Step, timeline
>>> racks = cross_connect(package.load("link-racks.ict").only("design")).drawing()
>>> def play(*actions, on=racks):
...     return timeline(Sequence("Marks", (Step("one", actions=actions),)), on).svg()
```

<!-- output: none (the drawing that the next blocks mark) -->

## Arrow

Use it to say *this one*, with a few words. The arrow comes from the side you start on, and its words stand at its tail. So
start where there is room for them. It stays until its step ends.

```pycon
>>> arrow = play(mark("arrow", [(380, 330), (380, 226)], racks, part="device:FP-A2", text="Panel"))
```

<!-- output: arrow as wb-mark-arrow.svg -->
![Animated: an arrow with the word Panel comes from below and points at fiber panel FP-A2](images/wb-mark-arrow.svg)

Words are up to 120 characters here, but [three or four words](attention.md) are what people read beside an arrow.

## Circle

Use it for something small, such as a port. It takes no words, so let the caption say what it is. The page picks the part that fits
your circle best: a tight circle means the port, a wide one the switch.

```pycon
>>> # The likeliest part first
>>> meant("circle", [(545, 40), (575, 72)], racks)[:3]
('port:SW-A2:front:uplink1', 'port:SW-A2:front:uplink3', 'device:SW-A2')
>>> circle = play(mark("circle", [(545, 40), (575, 72)], racks))
```

<!-- output: circle as wb-mark-circle.svg -->
![Animated: a ring is drawn around one uplink port of switch SW-A2](images/wb-mark-circle.svg)

## Label

Use it to name a part for as long as its step lasts. A label must have words.

```pycon
>>> label = play(mark("label", [(400, 380)], racks, text="Cabinet A2"))
```

<!-- output: label as wb-mark-label.svg -->
![Animated: the words Cabinet A2 appear on the left cabinet](images/wb-mark-label.svg)

## Path

Use it for something that is carried. The direction decides what it means:

- **Start on the part** and it leaves along your line.
- **End on the part** and it comes in along your line, to the place it has in the design.

With words the part stops at the end of the path and shows them. Your hand's small shakes are taken out of the line. Here cabinet B2 is
brought in, in a design that has no cables yet:

```pycon
>>> from ictdesign.design import from_text
>>> empty = cross_connect(
...     from_text("""
... cross-connect Before the cables
... rack A2, generic-wall-cabinet-12u
... rack B2, generic-wall-cabinet-12u
... """)
... ).drawing()
>>> # It starts outside the drawing at the right and ends on the cabinet
>>> path = play(mark("path", [(1750, 300), (1400, 300), (1040, 300)], empty), on=empty)
```

<!-- output: path as wb-mark-path.svg -->
![Animated: cabinet B2 comes in from the right and stops beside cabinet A2](images/wb-mark-path.svg)

!!! warning "Move whole cabinets, not devices"

    Today a path moves only what is drawn under the part's own name. Move a device and its box goes, while its ports, its name and its
    cables stay behind. Show a device going in with an arrow and a caption, or ask your agent for `slide_in` on the device and its ports.

## Zoom

Use it when people have to see something that is too small on the whole drawing. Drag a box around it. The camera goes there and
**stays there**, through the next steps too, until another zoom.

![A dashed box drawn around the top right corner of cabinet B2. The page says: the camera goes to this area, pick a part to have it follow that instead](images/wb-zoom.png)

The list over the drawing offers *this area* first. Leave that for a place that stays where it is. Pick a part, and the camera finds the
part again after the design has changed.

**Zoom out** takes the camera back to the whole drawing at the moment the slider shows. End on it, so that people see the link and not one
port.

```pycon
>>> # A box from corner to corner, then Zoom out
>>> zoom = play(mark("box", [(1020, 10), (1367, 267)], racks), Action("zoom", delay_s=1.5))
```

<!-- output: zoom as wb-mark-zoom.svg -->
![Animated: the camera goes to the switch and panel of cabinet B2 with the cord between them, waits, and goes back to both cabinets](images/wb-mark-zoom.svg)

## Set camera here

The same camera, set by eye. Zoom in on the page with the wheel or `+`, drag the drawing to where you want it, and press **Set camera
here**. What you are looking at becomes the picture. If you haven't zoomed in, the page asks you to do that first.

Use Zoom when you know the part, and Set camera here when you are choosing a picture.

## Note

A note changes nothing in the animation. It pins a request to a place and a moment, for your agent to act on. [With your
agent](workbench-agent.md) has the rest.

## Marks inside a zoom

You can draw while the camera is close. Here the circle goes around one uplink port, after the zoom of the same step:

![The camera is close on switch SW-B2 and panel FP-B2. A small dashed circle is around one port, and the page says: this is about SW-B2 port uplink1](images/wb-circle.png)

Small parts are far easier to hit this way, and the mark is stored in the design's own millimeters, so it is right at any size.

## What the marks can't do

Six marks cover pointing, naming, moving and the camera. A cable that draws itself, light along it, a lamp that changes, dimming the rest,
parts that appear or go: those have no button. Your agent adds them, or you do [in code](workbench-files.md#finish-it-in-code).

## Try it

- Draw a circle around a port, then a wide one around the whole switch. What does the list offer first each time?
- Zoom to *this area* and to *device SW-B2* in two animations. Then move the switch in the design. Which camera still shows it?

---

© 2027 ictdesign.dev · CC BY 4.0
