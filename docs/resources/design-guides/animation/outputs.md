# Where it plays

This page settles the file. The same timeline gives all of them, so the question is only where people will see it.

## Which file for which place

| Where | File | Why |
| --- | --- | --- |
| A web page | SVG | Sharp at any size, small, and its text stays text |
| A chat, an email, a ticket | GIF | It plays nearly everywhere, in 256 colors |
| A talk or a video call | MP4 | Slides and video tools take it, and you can pause |
| A video with a voice over it | MP4, or MOV | An editor takes it as a clip |
| Paper, a PDF, a drawing set | Stills | Paper doesn't move, and neither should a sheet with a revision |

## Make them

`save` looks at the ending of the name. An SVG needs nothing more, a GIF the `png` extra, and a video
[FFmpeg](https://ffmpeg.org), a program that you install yourself:

```pycon
>>> from pathlib import Path
>>> from ictdesign.draw.animate import Timeline
>>> from ictdesign.draw.store import load
>>> scene = load("new-link.json").drawing
>>> # A short one, for a chat: the cable and the lights
>>> story = (
...     Timeline(scene, hold_s=2)
...     .draw_in("cable", for_s=2)
...     .show(layer="cabling/labels")
...     .set_state("light:*", state="up", label="Link up")
... )
>>> _ = story.save("link.svg")
>>> _ = story.save("link.gif", width_px=640, fps=10)
>>> # The GIF is the larger of the two, though it is less sharp
>>> Path("link.gif").stat().st_size > Path("link.svg").stat().st_size
True
>>> gif = Path("link.gif").read_bytes()
```

<!-- output: gif as link.gif -->
![The GIF: the cable draws itself from cabinet A2 to B2, its length appears and both link lights turn green](images/link.gif)

For a talk, `story.save("link.mp4")` makes a video 1,920 pixels wide at 30 frames a second. Give it `width_px=3840` for a 4K
screen.

## Settings that matter

| Setting | Start with | Change it when |
| --- | --- | --- |
| `hold_s` of the timeline | 2 to 3 s | It loops in a chat: 3 s or more, so that people see where it ends |
| `width_px` of a GIF | 640 to 960 | The file is too large. Make it narrower before you make it jerky |
| `fps` of a GIF | 10 to 15 | Something moves far and fast |
| `loops` of an SVG | `loops=1` beside text | It is on a page of its own |

Text has to be readable at the size people will see. A plan 640 pixels wide is about a hand's width on a phone. Look at it there
before you send it.

## One moment for paper

`at` gives the drawing as it is at any time. It is an ordinary drawing, so it goes on a sheet or into a PDF:

```pycon
>>> halfway = story.at(1.0)  # the cable is half way
```

<!-- output: halfway as halfway.svg -->
![The plan one second in: the cable has left cabinet A2 and is half way along the tray, and both lights are still gray](images/halfway.svg)

For a handout, take one still for each step, as [the storyboard](review.md#the-storyboard) does.

## Say whose it is

An animation is passed on without the page around it. Put the notice on the drawing, where a screenshot keeps it, and in the file's own
data:

```pycon
>>> svg = story.svg(
...     metadata={
...         "title": "A new link, from A2 to B2",
...         "creator": "ictdesign.dev",
...         "rights": "© 2027 ictdesign.dev · CC BY 4.0",
...         "license": "https://creativecommons.org/licenses/by/4.0/",
...     }
... )
>>> "© 2027 ictdesign.dev".encode() in svg
True
```

<!-- output: none (the animation above, with its notice in the file) -->

Use your own name and notice for your own work.

## On a page that people use

A player lets people stop after each step, go back and look closer. The library makes the animation; playing it on a page is a page's own
work. [`draw.questions`](../../../reference/draw/questions.md) can also ask the viewer to pick the right part, which [explain a design
step by step](../../../howto/explain-in-steps.md#ask-about-it) shows.

## What goes wrong

**A GIF goes into the handover package.** It can't be printed, searched or measured, and it will be out of date first. Hand over
the sheets and the script, and link to the animation.

**The video is uploaded with the wrong first frame.** Many places show the first frame until somebody presses play. Here that is the
room without the link, which is fine. If yours is an empty page, start with the drawing instead.

## Try it

- Save the GIF with `fps=5` and with `fps=20`. Where does it stop looking better, and how large is each file?
- Open `link.svg` in a browser and zoom in as far as it goes. Then do that with the GIF.

---

© 2027 ictdesign.dev · CC BY 4.0
