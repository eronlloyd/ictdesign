# Leading the eye

This page settles where people look. They can follow one thing at a time, so at every moment there should be one thing to
look at, and it should be plain which one it is.

## Four ways to say "look here"

| Step | What it does | Use it for |
| --- | --- | --- |
| `spotlight` | Everything else dims | Which parts this is about |
| `point_at` | An arrow, with words | One exact place, and its name |
| `ring` | A line around a part | A small thing that is easy to miss |
| `zoom` | The camera moves in | A detail too small to see in the whole |

They come, they stay for a while and they go, so the drawing ends clean. `label` and `caption` add words in the same way.

## Too much at once

Here is a first try at the second caption, "The new link joins A2 and B2". Everything that could help is there:

```pycon
>>> from ictdesign.draw.animate import Timeline
>>> from ictdesign.draw.store import load
>>> scene = load("new-link.json").drawing
>>> # Five callouts that all start at the same time
>>> crowded = (
...     Timeline(scene)
...     .ring("pathway:Tray", at_s=0.5)
...     .point_at("rack:A2", text="From here", at_s=0.5)
...     .point_at("rack:B2", text="To here", at_s=0.5)
...     .point_at("cable", text="New cable", at_s=0.5)
...     .ring("keepout:Door", at_s=0.5)
... )
>>> svg = crowded.svg()
```

<!-- output: svg as crowded.svg -->
![Animated: three arrows with words and two boxes come over the plan at the same time, all in orange, and one box runs across the cabinets](images/crowded.svg)

Nobody can read that in two seconds, and each callout takes something away from the others. The box around the tray is the
worst: the tray turns a corner, so a box around it is a box around half of the room.

## One thing at a time

The sentence names two cabinets. So light those two, and point at one and then at the other, in the order the link runs:

```pycon
>>> # "*:A2" takes the cabinet, its name and its light
>>> ends = (
...     Timeline(scene)
...     .show(layer="cabling", at_s=7.4)  # not yet: it has a step of its own
...     .spotlight("*:A2", "*:B2", at_s=0.5, stay_s=5.5)
...     .point_at("rack:A2", text="From here", at_s=1.2, stay_s=1.8)
...     .point_at("rack:B2", text="To here", at_s=3.8, stay_s=1.8)
... )
>>> svg = ends.svg()
```

<!-- output: svg as ends.svg -->
![Animated: the room dims but for cabinets A2 and B2, an arrow says From here at A2 and goes, then an arrow says To here at B2, and the room comes back with the cable in it](images/ends.svg)

It has fewer callouts and takes longer, and people can tell you afterwards what it said.

## Move the camera for a detail

The link lights are small. When the last step says that they turn green, the camera can go there:

```pycon
>>> # Close to B2 for the change, then back to the whole room
>>> proof = (
...     Timeline(scene)
...     .zoom("*:B2", margin=1.2, for_s=1.5)
...     .wait(0.5)
...     .set_state("light:B2", state="up", label="Link up")
...     .ring("light:B2", stay_s=1.5)
...     .zoom(for_s=1.5)
...     .set_state("light:A2", state="up", label="Link up")
... )
>>> svg = proof.svg()
```

<!-- output: svg as proof.svg -->
![Animated: the view moves in on cabinet B2, its light turns green and gets a ring, then the view goes back to the whole room, where the light on A2 is green too](images/proof.svg)

Two rules for the camera:

- **Out again.** Somebody who arrives in the middle has to see where they are. End on the whole drawing.
- **Move the camera or the parts, not both.** When both move, people can't tell which one did.

The finished animation stays wide. Its lights are large enough to see from there, and a camera move that isn't needed is
one more thing to follow.

## One color that means "look"

All callouts share one dark orange, which nothing else on the drawing has. Keep it so. If your drawing uses orange for
something, give the callouts another color with `color=`, and the same one each time.

The dashes of light have a color of their own: yellow, which stands out more on this cable than the usual white.

## Words on the drawing

- **A callout has two or three words.** It names a thing. The caption has the sentence.
- **Put words beside what they name.** Every trip between a legend and a part costs time that people don't have.
- **Say it in one place.** If the caption says "9.8 m" and a tag shows it, no arrow has to.

## What goes wrong

**The ring is around the wrong thing.** `ring` draws a circle or a box around everything that a part covers. That suits a light or a
cabinet. For a long part that turns, such as a tray or a cable, use `point_at`, which takes a place on it, or `draw_in`.

**The callout hides what it points at.** An arrow picks the side where it hides the least. Look at it all the same, and give
it a `side` when you know better.

## Try it

- In `ends`, leave out the spotlight. Do the arrows do the job alone? Then leave out the arrows instead.
- Zoom to the tray's corner with `.zoom(to=((6400, 900), (8600, 2400)))`. What is the smallest area in which you still know where
  you are?

---

© 2027 ictdesign.dev · CC BY 4.0
