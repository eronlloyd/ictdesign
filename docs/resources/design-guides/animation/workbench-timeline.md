# The timeline

In the design workbench the animation is made where the design is. A timeline sits under the drawing. You go to a moment, pick a
part and say what it does, or you turn on Record and drag it. This page makes a whole animation that way, with no code.

!!! note "Early access"

    The design workbench is in early access. On the tools site it opens for people who have been given access, after they
    sign in. Everything it makes is the library's own, so the code on these pages runs without it.

## What is where

Download [`link-racks.ict`](../../../blog/files/link-racks.ict), the link of this guide seen from the front, and open it in the
workbench. It opens on the **Design** page. Click switch SW-B2.

![The Design page with two cabinets. Under the drawing is an empty timeline from 0 to 10 seconds with Play and Record. At the right, under the switch's own settings, are ten buttons for what it does in the animation](images/wb-timeline-pick.png)

| Where | What it is for |
| --- | --- |
| The slider | The moment you are at. What you add starts there, and the drawing shows that moment |
| *In the animation*, at the right | What the picked part can do. A cable can also draw itself in, and have light run along it |
| **Record** | While it is on, dragging a part makes it move in the animation |
| **Back to the design** | Shows the design again, as it is |
| The two arrows | Undo and redo for the animation. The design has its own, at the top |

## Bring a part in

The story is short: a switch goes into its cabinet, and a cord joins it to the panel. Start with the switch.

1. Leave the slider at 0 and press **Record**. The drawing gets a red border.
2. Drag SW-B2 out of its cabinet, to where it should come from, and let go.
3. The switch now moves *out*, to where you dropped it. Press **It comes in from there instead**.
4. Press **Record** again to turn it off.

![Record is on, and the drawing has a red border. Switch SW-B2 is being dragged up and to the left out of cabinet B2, and a dashed line shows the way it goes](images/wb-timeline-record.png)

The ports and the name go along with the switch, and its cord waits out of sight until it has arrived.

!!! tip "Look for the red border"

    With Record on, a drag changes the animation and the design stays as it is. With Record off, the same drag changes the design. Undo
    takes back either.

## Say what happens

Each step has a caption, and the first one was made for you. Click its bar in the **Captions** row and write `Switch SW-B2 goes into
its place.` Then press **Add a caption** and write the second step: `Its patch cord joins it to the panel.`

## Add to a moment

1. Move the slider to 3.8 s, where the second caption starts.
2. Click the cord from FP-B2 to SW-B2 and press **Draws itself in**.
3. Move the slider to 5.6 s, when the cord is there, and press **Light runs along it**.
4. Press **Play**.

![The timeline at 6.0 seconds with three rows: two captions, the switch that moves from 0 to 2 seconds, and the cord that draws itself in at 3.8 and has light from 5.6 to 8.6. At the right are the picked bar's start and length in seconds](images/wb-timeline-made.png)

Each part has a row, and each thing it does is a bar. The bars are the animation: read them from left to right and you have the script.

## Change the timing

| To do | Do this |
| --- | --- |
| Move something in time | Drag its bar. The other bars stay where they are |
| Make it longer or shorter | Drag one of its ends |
| Give an exact time | Click the bar and type the seconds at the right |
| Use the keys | The arrow keys move the bar you are on. With `Shift` they move its end, and `Delete` removes it |
| Leave a caption up longer | Drag the right end of its bar |

How long each thing should take is a question of its own: see [setting the pace](pace.md).

## Move the camera

Zoom in on the drawing with the wheel, open **Views**, give what you see a name and press **Save**. The view stays with the animation. At
the moment you want it, press **Camera goes there**, and later **Camera goes back to all of it**. To have the camera find one part, pick
the part and press **The camera goes to it**.

## What you have made

**Download as SVG** under the timeline gives the animation as one file that plays in a browser. **Download** at the top gives the
`.ict` with the design and its steps, here
[`link-racks-timeline.ict`](../../../blog/files/link-racks-timeline.ict). Python plays the same file:

```pycon
>>> from ictdesign import package
>>> from ictdesign.design import cross_connect
>>> from ictdesign.draw.sequence import moments, timeline
>>> made = package.load("link-racks-timeline.ict")
>>> racks = cross_connect(made.only("design")).drawing()
>>> story = made.only("sequence")
>>> # When each caption is up, in seconds
>>> [(m.start_s, m.end_s) for m in moments(story, racks)]
[(0.0, 3.5), (3.8, 10.1)]
>>> film = timeline(story, racks).svg()
```

<!-- output: film as wb-timeline.svg -->
![Animated, with a caption for each step: switch SW-B2 comes in from the upper left and stops in cabinet B2, then its patch cord draws itself to the panel and light runs along it](images/wb-timeline.svg)

## When to use the Animation page

The timeline does most of it. Go to the [Animation page](workbench.md), by the link *Marks, notes and steps* under the timeline or by
the tab at the top,
to draw an arrow or a path freehand, to put the steps in another order, or to ask your agent for a change. Both pages show the same
animation.

## What goes wrong

**The design changed instead of the animation.** Record was off. Undo it with the arrows over the drawing, turn on Record and drag again.

**The part goes away instead of coming in.** A recorded part goes to where you drop it. Click its bar and press **It comes in from there
instead**.

**There is no timeline.** The design was opened from a `.json` or a `.plan`, which has no place for the steps. Download it from the
workbench, which gives a `.ict`, and open that.

## Try it

- Drag the light's bar so that it starts while the cord is still on its way. What does the animation say now?
- Bring panel FP-B2 in too, before the switch. Which caption does it need?

---

© 2027 ictdesign.dev · CC BY 4.0
