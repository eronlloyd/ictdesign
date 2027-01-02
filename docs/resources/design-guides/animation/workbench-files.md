# Out of the workbench, and back

The workbench gives two files: one to play, and one to keep. This page uses both, and makes from the second what the workbench has no button for.

![The finished animation on the page: its steps Ends and Cable at the right, with the arrows, the cable that is drawn in and the light along it, and Download as SVG over them](images/wb-done.png)

## Two downloads

| Press | You get | For |
| --- | --- | --- |
| **Download as SVG**, over the steps | The animation, which plays by itself | A web page, or to send |
| **Download**, at the top | The `.ict` file: the design, the steps, your notes and any versions | Keeping, and going on with it |

Keep the `.ict`. The SVG can't be turned back into steps, and the `.ict` gives you the SVG again at any time.

!!! warning "Before you send the .ict"

    Your notes and the agent's answers are in it. For somebody outside, send the SVG.

## Play the file in Python

The steps are a [`Sequence`](../../../reference/draw/sequence.md), the same kind that [page 12](steps.md) writes by hand. This is the
[finished file](../../../blog/files/link-racks-animated.ict) of these pages:

```pycon
>>> from ictdesign import package
>>> from ictdesign.design import cross_connect
>>> from ictdesign.draw.sequence import check, script, stills, timeline
>>> made = package.load("link-racks-animated.ict")
>>> list(made.records)
['design.ict.json', 'markups.ict.json', 'sequence.ict.json']
>>> story = made.only("sequence")
>>> # The drawing isn't stored: it is drawn from the design each time
>>> racks = cross_connect(made.only("design")).drawing()
>>> check(story, racks)
[]
>>> svg = timeline(story, racks).svg()
```

<!-- output: svg as wb-finished.svg -->
![Animated, with a caption under each step: arrows point at panels FP-A2 and FP-B2, the cable draws itself between them and light runs along it, the camera goes to cabinet B2 where a ring marks the switch's uplink port, and it goes back to both cabinets](images/wb-finished.svg)

## Finish it in code

What the page has no button for is one edit away. This gives the captions [their time](workbench-steps.md#does-every-caption-get-its-time), and dims the rest of the
drawing while the cable goes in:

```pycon
>>> from ictdesign.draw.directing import edit
>>> cable = "cable:FP-A2:front:11>FP-B2:front:11"
>>> dim = {"do": "spotlight", "parts": [cable], "stay": "step", "start": "with"}
>>> better = edit(
...     story,
...     [
...         {"op": "change-step", "name": "Ends", "pause_s": 2.2},
...         {"op": "change-step", "name": "Switch", "pause_s": 2.2},
...         {"op": "change-step", "name": "Whole", "pause_s": 2.5},
...         {"op": "add-action", "step": "Cable", "index": 1, "action": dim},
...     ],
... )
>>> film = timeline(better, racks)
>>> final = film.svg()
```

<!-- output: final as wb-final.svg -->
![Animated: the same four steps, a little slower, and the cabinets dim while the cable draws itself and the light runs](images/wb-final.svg)

Put the steps back into the file, and the workbench opens it with the change in it:

```pycon
>>> from dataclasses import replace
>>> _ = package.save(replace(made, records=made.records | {"sequence.ict.json": better}), "better.ict")
>>> package.load("better.ict").only("sequence") == better
True
```

## A GIF, a video, paper

The page saves an SVG only. The library [makes the rest](outputs.md):

```pycon
>>> _ = film.save("link-racks.gif", width_px=640, fps=10)
```

<!-- output: none (the animation above, as a GIF) -->

`film.save("link-racks.mp4")` makes the video for a talk. For a handout, take a still of each step and the captions as text:

```pycon
>>> _, switch = stills(better, racks)[2]  # the third step
>>> print(script(better))
1. A new link joins A2 and B2.
2. The cable goes in, and light runs along it.
3. The patch cord takes it on to the switch.
4. Two cords and one cable make the link.
```

<!-- output: switch as wb-still.svg -->
![The still of the third step: close on cabinet B2, with a ring around the switch's uplink port](images/wb-still.svg)

## By hand, by agent or in code?

| | The workbench | With an agent | Code |
| --- | --- | --- | --- |
| Best at | Pointing at the right thing, and seeing it at once | First drafts, many small changes, and what has no button | Numbers from the design, the same film for many designs |
| Weak at | Repeating it for ten links | Knowing when to stop | Choosing a picture by eye |
| You need | A design in a `.ict` file | The same, and your agent | Python and the part ids |

They work on the same steps, so you can change from one to another at any point. Draw the first draft, let the agent do the cable, and finish in
code what has to come out the same every time.

## Try it

- Open `better.ict` in the workbench and take the spotlight out again with **Remove**.
- Change `FP-B2` to another rack unit in the design and play the same steps. What followed by itself, and what didn't?

---

© 2027 ictdesign.dev · CC BY 4.0
