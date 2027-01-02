# Reviewing it

This page settles whether it works. A first draft never does, and the person who made it is the last to see why. So look at it
in three ways: as stills, with a stopwatch, and through somebody else's eyes.

## A first draft

Here is the whole story as it came out the first time. It has the right steps in the right order:

```pycon
>>> from ictdesign.draw.sequence import Action, Sequence, Step, moments, stills, timeline
>>> from ictdesign.draw.store import load
>>> scene = load("new-link.json").drawing
>>> draft = Sequence(
...     "A new link, first draft",
...     (
...         Step(
...             "room",
...             "This equipment room has two rows of three cabinets, which are joined by one overhead tray.",
...             (
...                 Action("show", kind="rack"),
...                 Action("ring", ("pathway:Tray",), stay="step", start="with"),
...             ),
...             pause_s=0.5,
...         ),
...         Step(
...             "ends",
...             "The new link joins A2 and B2.",
...             (
...                 Action("point_at", ("rack:A2",), text="From here", stay="step"),
...                 Action("point_at", ("rack:B2",), text="To here", stay="step", start="with"),
...             ),
...             pause_s=0.5,
...         ),
...         Step(
...             "cable",
...             "The cable is run.",
...             (Action("show", ("cable",)), Action("show", layer="cabling/labels", start="with")),
...             pause_s=0.5,
...         ),
...         Step(
...             "light",
...             "Light gets through, and both lights turn green.",
...             (
...                 Action("flow", ("cable",), for_s=1),
...                 Action("set_state", ("light:*",), state="up", start="with"),
...             ),
...             pause_s=0.5,
...         ),
...     ),
... )
>>> # The same drawing that the finished animation ends on
>>> svg = timeline(draft, scene).svg()
```

<!-- output: svg as draft.svg -->
![Animated, and hurried: the cabinets fade in under a large orange box, two arrows come and go, the cable appears all at once, and the lights are green before the light has run through the cable](images/draft.svg)

## With a stopwatch

[The pace page](pace.md) gave every caption a time to read. `moments` says how long each step really lasts, so code can
compare the two:

```pycon
>>> def reading_s(text):
...     """How long a caption has to stay: a third of a second a word, and one to find it."""
...     return 1 + len(text.split()) / 3
>>> def hurried(sequence, drawing):
...     """The steps that end before their caption has been read: name, seconds, seconds needed."""
...     lasts = [m.end_s - m.start_s for m in moments(sequence, drawing)]
...     return [
...         (step.name, round(has, 1), round(reading_s(step.caption), 1))
...         for step, has in zip(sequence.steps, lasts)
...         if has < reading_s(step.caption)
...     ]
>>> # No lines here would mean that every caption can be read
>>> for name, has, needs in hurried(draft, scene):
...     print(f"{name}: {has} s, and its caption needs {needs} s")
room: 1.1 s, and its caption needs 6.3 s
ends: 1.1 s, and its caption needs 3.3 s
cable: 0.9 s, and its caption needs 2.3 s
light: 1.5 s, and its caption needs 3.7 s
```

Every step is too short. It looked fine to its author, who knew the sentences by heart.

## The storyboard

`stills` gives the drawing as each step leaves it. Side by side on one sheet they show what a playing animation hides, and a
reviewer can write on them:

```pycon
>>> from ictdesign.draw import Drawing, Group, Rect, Text, scale, translate
>>> def storyboard(sequence, drawing, across=2, width=150):
...     """A sheet with a still of every step, numbered."""
...     shots = stills(sequence, drawing)
...     x, y, w, h = shots[0][1].view
...     # How much smaller each still is, and how far apart the rows are
...     k, high = width / w, width * h / w + 12
...     rows = -(-len(shots) // across)
...     board = Drawing(
...         view=(0, 0, across * (width + 8) + 8, rows * high + 8),
...         title=f"Storyboard: {sequence.name}",
...         styles=drawing.styles,
...         layers=drawing.layers,
...     )
...     for n, (step, still) in enumerate(shots):
...         left, top = 8 + (n % across) * (width + 8), 10 + (n // across) * high
...         place = translate(left - k * x, top - k * y) @ scale(k)
...         _ = board.add(
...             Rect(left, top, width, k * h, stroke="#c9d3de", width=0.3),
...             Text(left, top - 3.5, f"{n + 1}. {step.name}", 4, anchor="start"),
...             Group(tuple(still.items), place),
...         )
...     return board
>>> first = storyboard(draft, scene)
```

<!-- output: first as storyboard-draft.svg -->
![Four stills of the first draft. In the first a large orange box runs across the cabinets and the tray, in the second the arrows point at two cabinets that look like the others, and in the third and fourth the plan hardly differs](images/storyboard-draft.svg)

## What the review found

| Step | What is wrong | Seen in | Put right |
| --- | --- | --- | --- |
| 1 | The cabinets fade in, as if they were new | Playing | [Only what is new moves in](story.md#the-script) |
| 1 | The box around the tray is a box around the room | Still | [No ring around a part that turns](attention.md#too-much-at-once) |
| 1 | The caption has sixteen words | Stopwatch | Nine are enough |
| 2 | A2 and B2 look like their neighbors | Still | [Dim the rest](attention.md#one-thing-at-a-time) |
| 2 | Both arrows come at once | Playing | A2 first, since the link starts there |
| 3 | The cable just appears | Playing | [Draw it in](motions.md#what-a-real-thing-does) |
| 3 | The caption says nothing about the way or the length | Still | Say both |
| 4 | The lights are green before the light gets there | Playing | One after the other: cause first, then effect |
| All | Every step is too short | Stopwatch | Pauses for reading |

The one in step 4 matters most. An animation makes a claim about cause and order even when nobody meant it to. Here it claimed that
the lights turn on by themselves.

## With somebody else

Show it once to a person who doesn't know the design. Say nothing. Then ask three questions:

1. What did it show?
2. What came first, and what came last?
3. What did you look at when you weren't sure?

If the first answer isn't your question from [the story page](story.md#one-question-one-reader), change the story and not the
effects. The answers to the third tell you which callout is missing, or which one is too many.

## What goes wrong

**It is reviewed as a film and not as a drawing.** People say that it looks nice. Send the storyboard with it, and ask for marks
on the stills: a wrong cabinet name is found there and not in the film.

## Try it

- Mend the draft yourself before you turn the page. Start with the pauses and run `hurried` after each change.
- Draw a storyboard with `across=4`. Would it fit across the foot of one of your sheets?

---

© 2027 ictdesign.dev · CC BY 4.0
