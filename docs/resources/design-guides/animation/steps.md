# Keeping the steps as data

This page settles how the animation is kept. A `Timeline` is code, and it is fine for something you show once. An
explanation that goes with a design should last as long as the design does, and then it is better kept as data.

## A step has a caption and some actions

A [`Sequence`](../../../reference/draw/sequence.md) holds the script almost as you wrote it. Each `Step` has a name, its
caption and its actions, and an `Action` is a step of a timeline written as data. Here are the two middle rows of [the
script](story.md#the-script):

```pycon
>>> from ictdesign.draw.sequence import Action, Sequence, Step, check, moments, timeline
>>> from ictdesign.draw.store import load
>>> scene = load("new-link.json").drawing
>>> story = Sequence(
...     "A new link",
...     (
...         Step(
...             "ends",
...             "The new link joins A2 and B2.",
...             (
...                 # stay="step" keeps the light on them until the step ends
...                 Action("spotlight", ("*:A2", "*:B2"), stay="step"),
...                 Action("point_at", ("rack:A2",), text="From here", stay_s=1.5),
...                 Action("point_at", ("rack:B2",), text="To here", stay_s=1.5),
...             ),
...         ),
...         Step(
...             "cable",
...             "Its cable follows the tray, 9.8 m from end to end.",
...             (
...                 Action("draw_in", ("cable",), for_s=3),
...                 Action("show", layer="cabling/labels"),  # its length, once it is there
...             ),
...         ),
...     ),
... )
>>> played = timeline(story, scene)
>>> svg = played.svg()
```

<!-- output: svg as two-steps.svg -->
![Animated, with a caption under the plan: everything dims but cabinets A2 and B2 while arrows point at each, then the cable draws itself through the tray and its length appears](images/two-steps.svg)

There is no time from the start anywhere in it. An action begins when the one before it ends, `start="with"` begins it
together with the one before, and `delay_s` waits first. So you can make one action longer and everything after it moves
along. `moments` says when each step plays:

```pycon
>>> for m in moments(story, scene):
...     print(f"{m.step}: {m.start_s:.1f} to {m.end_s:.1f} s")
ends: 0.0 to 6.9 s
cable: 7.2 to 12.1 s
```

## When the design changes

The steps name parts and don't say where those are. Move a cabinet, draw the plan again, and the same steps play on the new
plan. What they can't survive on their own is a part that is gone. Here cabinet B2 gets another name:

```pycon
>>> from dataclasses import replace
>>> # The same room, where B2 is now called B7
>>> def renamed(item):
...     if item.meta.id.endswith(":B2"):
...         return replace(item, meta=replace(item.meta, id=item.meta.id.replace("B2", "B7")))
...     return item
>>> changed = replace(scene, items=[renamed(item) for item in scene.items])
>>> # An empty list would mean that every step finds its parts
>>> for problem in check(story, changed):
...     print(problem.message)
Step 'ends', spotlight: No part of the drawing has id '*:B2'.
Step 'ends', point_at: No part of the drawing has id 'rack:B2'.
```

<!-- output: none (the same room as above; only ids in it changed) -->

Run `check` whenever the drawing is made again, in the same place where you run the design's other checks.

!!! warning "What check can't see"

    `check` finds parts that are missing. It can't know that the link now goes to B3 while B2 is still there, or that the
    cable is 12 m and the caption says 9.8. Write numbers into captions from the design, as in
    `f"Its cable follows the tray, {cable.length_m:.1f} m from end to end."`, and watch it once after every change.

## Change a step without touching the rest

[`draw.directing`](../../../reference/draw/directing.md) changes a sequence by small edits, all of them or none. They are data
too, so a page, a script and an AI agent can all make them:

```pycon
>>> from ictdesign.draw.directing import edit, mark, say
>>> # B2 is now B7: mend the two actions that named it
>>> mended = edit(
...     story,
...     [
...         {"op": "change-action", "step": "ends", "index": 0, "to": {"parts": ["*:A2", "*:B7"]}},
...         {"op": "change-action", "step": "ends", "index": 2, "to": {"parts": ["rack:B7"]}},
...         {"op": "change-step", "name": "ends", "caption": "The new link joins A2 and B7."},
...     ],
... )
>>> check(mended, changed)
[]
```

## Say it with a mark

It is often easier to draw on the plan than to look up an id. `mark` reads what somebody drew, finds the part they meant
and gives the action for it:

```pycon
>>> # An arrow drawn by hand, from its tail to its head on the tray
>>> arrow = mark("arrow", [(5200, 2600), (5000, 1630)], scene, text="Tray")
>>> say(arrow)
'Arrow to pathway:Tray:1: “Tray”'
>>> # It goes into the cable's step, before the cable comes
>>> with_tray = edit(story, [{"op": "add-action", "step": "cable", "action": arrow, "index": 0}])
>>> [say(a) for a in with_tray.step("cable").actions]
['Arrow to pathway:Tray:1: “Tray”', 'Draw cable', 'Show layer cabling/labels']
```

Read back what it understood, as `say` does here, before you use it. A circle becomes a `ring`, a box a `zoom`, and a path a
`travel`.

## Keep it with the design

A sequence is a [record](../../../standards/records.md) of its own, beside the design and not in it. Take it out and the
design is the same:

```pycon
>>> from ictdesign import serialize
>>> text = serialize.dumps(story)
>>> serialize.loads(text) == story
True
```

[Explain a design step by step](../../../howto/explain-in-steps.md#keep-it-with-the-design) puts it into the design's
package.

## Code or data?

| | `Timeline` | `Sequence` |
| --- | --- | --- |
| Good for | A figure, a quick look, something very particular | An explanation that is kept, changed and printed |
| When a step starts | After the one before, or at a time you give | After the one before, or with it |
| Captions | You place each one | Written under the drawing, one for each step |
| When a part is gone | An error | A list of problems, before you play it |
| Stills and a script for print | One moment at a time | One for each step |

## What goes wrong

**The SVG is kept and the steps are lost.** Six months later a cabinet has moved and nobody can change the film. Keep the
sequence and the design, and make the SVG, the GIF and the video from them each time.

## Try it

- Add `Action("zoom", ("*:B2",))` to the second step, and a `zoom` without parts to go back. Where do they belong?
- Give a step a clause: `cites=(Cite("ANSI/TIA-569-E"),)`, with `Cite` from the same module. Then print `script(story)`.

---

© 2027 ictdesign.dev · CC BY 4.0
