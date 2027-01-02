---
index: 407
group: "Drawings and sheets"
summary: "an explanation of a design in steps, kept as data beside it: one animation, a still for each step and a list of the steps to print."
---

# Explain a design step by step

A finished plan shows everything at once. To explain it, you bring its parts in one step at a time,
with a line of text for each. A [`Sequence`](../reference/draw/sequence.md) holds those steps as
data, so you can keep them with the design, change one line, and draw them again when the design
changes. This guide explains a planned data hall in five steps.

## Start from the finished drawing

This is the example hall from [plan a data hall](plan-a-hall.md), planned from its file:

```pycon
>>> from tempfile import mkdtemp
>>> from ictdesign.draw import Rect
>>> from ictdesign.planning.floor.hall_file import load, write_example
>>> from ictdesign.planning.floor.hall_results import plan
>>> from ictdesign.planning.floor.search import search
>>> folder = mkdtemp()
>>> _ = write_example(folder)
>>> hall = load(folder + "/hall.toml")
>>> best = search(**hall.request()).best  # the layout that the planner ranks first
>>> drawing = plan(hall, best)
>>> drawing.items.insert(0, Rect(*drawing.view, fill="#ffffff"))  # a white page behind it

```

<!-- output: drawing as explain-finished.svg -->
![The planned hall: two main distribution areas across the middle, pods above and below them, and trays over the rows shaded by how full they are](images/explain-finished.svg)

Steps name parts by what the drawing already says about them: an `id`, a `kind`, a `style` or a
`layer`. List them to see what you can use:

```pycon
>>> named = [  # the ids of the drawing's parts
...     i.meta.id for i in drawing.items if getattr(i, "meta", None) and i.meta.id
... ]
>>> print(*[n for n in named if n.startswith("keepout:")], sep="\n")
keepout:A1
keepout:A2
keepout:A3
keepout:Way in
keepout:Exit

```

## Write the steps

Each `Step` has a name, a caption and its actions. An `Action` is one step of a
[`Timeline`](animate.md), such as `show`, `point_at` or `draw_in`, and says which parts it is for:

```pycon
>>> from ictdesign.draw.sequence import Action, Sequence, Step, check, script, stills, timeline
>>> story = Sequence(
...     "How the hall is laid out",
...     (
...         Step(
...             "room",
...             "Start with the room: its walls, its doors and what already stands in it",
...             (
...                 # stay="step" keeps an arrow or a ring until the step ends
...                 Action("point_at", ("keepout:Way in",), text="Way in", stay="step"),
...                 Action("point_at", ("keepout:Exit",), text="Exit", stay="step", start="with"),
...                 Action("ring", ("keepout:A*",), stay="step"),  # * stands for any characters
...             ),
...         ),
...         Step(
...             "mda",
...             "Put in the two main distribution areas (MDAs)",
...             (
...                 Action("show", ("space:MDA*",), each_s=0.3),  # one after another
...             ),
...         ),
...         Step(
...             "pods",
...             "Fit the pods around them, with hot and cold aisles between the rows",
...             (
...                 Action("show", ("space:Pod*",), each_s=0.2),
...                 Action("show", style="*-aisle-label", start="with"),  # together with the pods
...                 Action("show", layer="spaces/dimensions"),
...             ),
...         ),
...         Step(
...             "trays",
...             "Hang the trays over the rows, and join them across the aisles",
...             (Action("show", kind="pathway-run", each_s=0.08),),
...         ),
...         Step(
...             "cables",
...             "Route the cables: the darker a tray, the fuller it is",
...             (Action("show", layer="fills", for_s=1.5),),
...         ),
...     ),
... )

```

Actions follow one another. `start="with"` starts one together with the action before it, and
`delay_s` waits first. You never write a time from the start, so making one action longer moves
everything after it.

## Play it

`timeline` makes the animation, with each caption under the drawing:

```pycon
>>> played = timeline(story, drawing)
>>> svg = played.svg()  # one file, with no script in it

```

<!-- output: svg as explain-hall.svg -->
![The empty hall with arrows to its way in and exit and rings around its three keepouts, then the main distribution areas, the pods, the trays and the cable fill come in one after another, each with its caption](images/explain-hall.svg)

It is an ordinary `Timeline`, so `played.save("hall.mp4")` makes a video and `played.save("hall.gif")`
a GIF, as in [animate a drawing](animate.md#make-a-gif-or-a-video).

## Print it

`stills` gives the drawing as each step leaves it, and `script` the steps as text, for a handout and
for a reader who can't watch the animation:

```pycon
>>> steps = stills(story, drawing)
>>> pods = steps[2][1]  # the third step's drawing
>>> print(script(story))
1. Start with the room: its walls, its doors and what already stands in it
2. Put in the two main distribution areas (MDAs)
3. Fit the pods around them, with hot and cold aisles between the rows
4. Hang the trays over the rows, and join them across the aisles
5. Route the cables: the darker a tray, the fuller it is

```

<!-- output: pods as explain-hall-pods.svg -->
![The hall as the third step leaves it: the main distribution areas and the pods with their aisles, and no trays yet](images/explain-hall-pods.svg)

A step can also cite what it rests on, as `cites=(Cite("ANSI/TIA-942-C", "6.3"),)` with the document
and the clause you used, and `script` writes that after the caption.

## Ask about it

A question can be answered on the drawing itself: a person picks the parts, and
[`draw.questions`](../reference/draw/questions.md) says whether they are the right ones. The answer is
given the way a step names its parts, so it still holds after the design changes. `among` says what
kind of part can be picked:

```pycon
>>> from ictdesign.draw.questions import Question, answer
>>> mda = Question(
...     "mda",
...     "Where are the main distribution areas?",
...     parts=("space:MDA*",),
...     kind="space",  # not what stands in them
...     among="space",
... )
>>> given = answer(mda, drawing, ["space:MDA A"])
>>> given.right, given.missed
(False, ('space:MDA B',))

```

## Keep it with the design

A sequence is a [record](../standards/records.md) of its own. In a [package](../standards/format.md)
it is one more file beside the design, and taking it out changes nothing else:

```pycon
>>> from ictdesign import package
>>> with_story = package.package("Hall 1", story)
>>> list(package.contents(with_story))
['ictdesign.toml', 'sequence.ict.json']

```

## After the design changes

A step may name a part that is gone. `check` lists those, with the step to mend:

```pycon
>>> from dataclasses import replace
>>> smaller = replace(
...     drawing,
...     items=[  # the hall without its MDAs
...         i
...         for i in drawing.items
...         if not (getattr(i, "meta", None) and i.meta.id.startswith("space:MDA"))
...     ],
... )
>>> for problem in check(story, smaller):
...     print(problem.message)
Step 'mda', show: No part of the drawing has id 'space:MDA*'.

```

<!-- output: none (the hall above without its MDAs) -->

## Learn more

- [Designing an animation](../resources/design-guides/animation/index.md): the design guide on writing the
  story, the pace and the review of a first draft
- [`draw.sequence`](../reference/draw/sequence.md), the reference page, lists every field
- [Animate a drawing](animate.md) shows each action, written straight on a timeline
- [Plan a data hall](plan-a-hall.md) explains the hall's file and how its layout is chosen
