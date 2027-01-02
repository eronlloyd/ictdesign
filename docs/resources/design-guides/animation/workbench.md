# The Animation page

In the design workbench you make an animation by hand: you draw on the design, and what you draw plays. This page opens it, shows
what is where, and makes a first step. You can skip every block of code in this part. They show what the page made, for people who want
to take it further.

!!! note "Early access"

    The design workbench is in early access. On the tools site it opens for people who have been given access, after they
    sign in. Everything it makes is the library's own, so the code on these pages runs without it.

## What you start with

The workbench animates a design, not a picture. This one is the link of this guide seen from the front: cabinets A2 and B2, a
switch and a fiber panel in each, a cable between the panels and a patch cord at each end.

```pycon
>>> from ictdesign import package
>>> from ictdesign.design import cross_connect, from_text
>>> design = from_text("""
... cross-connect New link
... rack A2, generic-wall-cabinet-12u
... U11 SW-A2, switch-48-1u
... U8 FP-A2, fiber-enclosure-1u
... rack B2, generic-wall-cabinet-12u
... U11 SW-B2, switch-48-1u
... U8 FP-B2, fiber-enclosure-1u
... SW-A2 uplink1 to FP-A2 1-2, lc-lc-duplex-om4-2m
... FP-A2 11-12 to FP-B2 11-12, 2 × LC/UPC → 2 × LC/UPC, OM4, 10 m
... FP-B2 1-2 to SW-B2 uplink1, lc-lc-duplex-om4-2m
... """)
>>> # The file to open in the workbench
>>> _ = package.save(package.package("New link", design), "my-link.ict")
>>> racks = cross_connect(design).drawing()
```

<!-- output: racks as wb-racks.svg -->
![The front of cabinets A2 and B2, each with a switch over a fiber panel. A cable joins the panels, and a patch cord joins each panel to its switch](images/wb-racks.svg)

No Python at hand? Download [`link-racks.ict`](../../../blog/files/link-racks.ict), which is the same design. Keep the ending `.ict`:
the steps are stored in that file, and a `.json` or `.plan` design has no place for them.

## What is where

Open the file in the workbench and choose **Animation** at the top.

![The Animation page before there are any steps: a toolbar over the drawing, a Play button and a slider under it, a line to tell your agent something, and at the right an empty list of steps and of notes](images/wb-empty.png)

| Where | What it is for |
| --- | --- |
| Toolbar | The marks: Arrow, Circle, Label, Path, Zoom and Note, then the two camera buttons. [The marks](workbench-marks.md) |
| At its right end | `−`, `+` and fit change what *you* see. They don't change the animation |
| The drawing | Where you draw, and where it plays |
| Play and the slider | Play, stop, or go to any moment. A mark goes in at the moment the slider shows |
| The line under it | Something to tell your agent about this moment. [With your agent](workbench-agent.md) |
| Steps, at the right | Each step's caption, its actions, their times and their order. [Steps and time](workbench-steps.md) |
| Notes, under them | What you asked your agent, and its answers |

## A first step

1. Press **Arrow**, or the key `A`.
2. Put the pointer under panel FP-A2, hold the button down, drag up to the panel and let go.
3. The page says what it took you to mean. Here the arrow's head landed on the cable that leaves the panel, and a thin line is
   easy to hit by accident. Pick **device FP-A2** in the list instead.
4. Type `Leaves here` and press **Add**.

![An arrow drawn up to panel FP-A2. Over the drawing the page says: this is about the cable from FP-A2 to FP-B2, pick another part if you meant one. Beside the list of parts is a box for words, with Add and Cancel](images/wb-arrow.png)

The first mark makes the first step, and the step plays at once. Draw a second arrow to FP-B2 with the words `Lands here`, and it
comes after the first. No agent is needed for any of this.

## What you have made

The step is an ordinary [`Step`](../../../reference/draw/sequence.md) with two [actions](steps.md), and `mark` is what the
workbench itself calls when you let go of the button:

```pycon
>>> from ictdesign.draw.directing import mark
>>> from ictdesign.draw.sequence import Sequence, Step, timeline
>>> # An arrow is its tail and its head, in mm on the drawing
>>> leaves = mark("arrow", [(380, 330), (380, 226)], racks, part="device:FP-A2", text="Leaves here")
>>> lands = mark("arrow", [(1023, 330), (1023, 226)], racks, part="device:FP-B2", text="Lands here")
>>> ends = Step("Ends", "A new link joins A2 and B2.", (leaves, lands))
>>> first = timeline(Sequence("New link", (ends,)), racks).svg()
```

<!-- output: first as wb-first.svg -->
![Animated: an arrow with the words Leaves here points up at panel FP-A2, then one with Lands here points at FP-B2, over the caption A new link joins A2 and B2](images/wb-first.svg)

## Which designs work

| Open in the workbench | On the Animation page |
| --- | --- |
| Racks with devices and cables | Racks, devices, ports and cables can all be marked |
| A room plan | The racks and equipment in it. Walls and doors have no names to mark |
| A floor of a building's model | Not there. The page shows your own design |

Look at the list of parts after your first mark. If the part you want isn't in it, the drawing has no name for it, and
[a name for every part](drawing.md) says what to do in code.

## What goes wrong

**Nothing can be added, and the message speaks of a `.ict` file.** The design was opened from a `.json` or a `.plan`. Download it from
the workbench, which gives a `.ict`, and open that.

**The arrow is about the wrong part.** It means the smallest thing under its head, and a cable before anything else. Change the part in
the list before you press Add, or zoom in with the wheel first.

## Try it

- Add the two arrows, then press **Undo** twice and **Redo** once.
- Draw the arrow from above the cabinet. Where do its words go?

---

© 2027 ictdesign.dev · CC BY 4.0
