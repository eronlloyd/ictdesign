# The finished animation

This is the whole of it: one drawing, four steps and the files that come out. Each choice links to the page that
explains it.

## The code

```pycon
>>> from ictdesign.draw.sequence import Action, Sequence, Step, check, moments, script, timeline
>>> from ictdesign.draw.store import load
>>> scene = load("new-link.json").drawing
>>> story = Sequence(
...     "A new link, from A2 to B2",
...     (
...         # The room was there before, so nothing moves: only time to look around
...         Step("room", "Two rows of cabinets, and one tray between them.", pause_s=4),
...         # The two ends, in the order the link runs
...         Step(
...             "ends",
...             "The new link joins A2 and B2.",
...             (
...                 Action("spotlight", ("*:A2", "*:B2"), stay="step"),
...                 Action("point_at", ("rack:A2",), text="From here", stay_s=1.3),
...                 Action("point_at", ("rack:B2",), text="To here", stay_s=1.3),
...             ),
...             pause_s=0.3,
...         ),
...         # The one thing that is new gets the most time
...         Step(
...             "cable",
...             "Its cable follows the tray, 9.8 m from end to end.",
...             (
...                 Action("draw_in", ("cable",), for_s=3),
...                 Action("show", layer="cabling/labels"),
...             ),
...         ),
...         # First the cause, then the effect
...         Step(
...             "light",
...             "Light gets through, and both lights turn green.",
...             (
...                 Action("flow", ("cable",), for_s=2, color="#ffd23f"),
...                 Action("set_state", ("light:*",), state="up", text="Link up"),
...             ),
...             pause_s=2,
...         ),
...     ),
...     hold_s=3,
... )
>>> film = timeline(story, scene)
>>> svg = film.svg()
```

<!-- output: svg as finished.svg -->
![Animated, with a caption under each step: the room stands still, everything dims but cabinets A2 and B2 while an arrow points at each, the cable draws itself through the tray and its length appears, yellow light runs along it and both link lights turn green](images/finished.svg)

## Does it hold up?

The checks from [the review](review.md), on the finished steps:

```pycon
>>> # Every step finds its parts
>>> check(story, scene)
[]
>>> # And every caption stays long enough to read
>>> needs = [1 + len(step.caption.split()) / 3 for step in story.steps]
>>> lasts = [m.end_s - m.start_s for m in moments(story, scene)]
>>> [f"{has:.1f} of {need:.1f} s" for has, need in zip(lasts, needs)]
['4.0 of 4.0 s', '5.3 of 3.3 s', '4.9 of 4.7 s', '4.0 of 3.7 s']
>>> f"{film.duration_s:.0f} s, with the hold"
'22 s, with the hold'
```

## What each choice rests on

| Choice | Because | Settled in |
| --- | --- | --- |
| The room stands still | It isn't new | [The story first](story.md#the-script) |
| The room is there before the link | People have to know where they are | [The story first](story.md#start-from-what-people-know) |
| No dimensions and no legend | The story doesn't use them | [The drawing](drawing.md#take-out-what-the-story-doesnt-use) |
| The cable draws itself from A2 | It is pulled from there | [Choosing the motion](motions.md#in-this-animation) |
| The lights change after the light | The one causes the other | [Reviewing it](review.md#what-the-review-found) |
| One arrow at a time, over a dimmed room | One thing to look at | [Leading the eye](attention.md#one-thing-at-a-time) |
| The camera stays where it is | The lights can be seen from there | [Leading the eye](attention.md#move-the-camera-for-a-detail) |
| Four to five seconds a step | The captions need it | [Setting the pace](pace.md#time-to-read) |

## For print, and for people who can't watch

```pycon
>>> print(script(story))
1. Two rows of cabinets, and one tray between them.
2. The new link joins A2 and B2.
3. Its cable follows the tray, 9.8 m from end to end.
4. Light gets through, and both lights turn green.
```

```pycon
>>> # The last moment is what less motion shows, and what people remember
>>> last = film.at(film.end_s)
```

<!-- output: last as last.svg -->
![The last moment: the cable runs from A2 to B2 with its length beside it, and both link lights are green](images/last.svg)

## The files

Keep the first two with the design. Make the others from them whenever you need them:

```pycon
>>> from pathlib import Path
>>> from ictdesign import serialize
>>> # The steps, as data
>>> _ = Path("new-link-story.json").write_text(serialize.dumps(story), encoding="utf-8")
>>> # For a page
>>> _ = film.save("new-link.svg")
>>> # Read the steps back, and they are the same
>>> serialize.loads(Path("new-link-story.json").read_text(encoding="utf-8")) == story
True
```

1. `new-link.json`, the drawing.
2. `new-link-story.json`, the steps.
3. `new-link.svg` for a page, and a GIF or a video [for other places](outputs.md).

## Your own

Take a drawing that you have had to explain more than twice. Write its question at the top, then three to six sentences. The rest
is in the [quick reference](quick-reference.md).

---

© 2027 ictdesign.dev · CC BY 4.0
