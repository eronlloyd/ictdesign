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

## Take the numbers from the design

A number typed into a caption is wrong as soon as the design changes. Give the step a
[`Value`](../reference/draw/sequence.md) in its place: it says which parts to ask and what for, and
`{name}` in the caption stands for the answer. `of` makes one value of many parts: their `count`,
`sum`, `min` or `max`.

The plan's trays don't carry their fill as data, so it comes from a table, by the parts' ids.
[`tray_data`](../reference/planning/floor/cable_story.md) makes that table for a hall's trays:

```pycon
>>> from ictdesign.draw.sequence import Value
>>> from ictdesign.planning.floor.cable_story import tray_data
>>> trays = tray_data(best.cabling)
>>> trays["pathway:Row 1 tray"]
{'cables': 1152, 'fill_pct': 8.77, 'limit_pct': 50.0, 'used_pct': 17.5}
>>> full = Step(
...     "full",
...     "The fullest of the {n} trays has {most} % of its area in use, and {limit} % is allowed",
...     (Action("show", layer="fills"),),
...     values=(
...         Value("n", kind="pathway-run", of="count"),
...         Value("most", "fill_pct", tuple(trays), of="max", digits=0),
...         Value("limit", "limit_pct", tuple(trays)),  # the same for them all
...     ),
... )
>>> print(script(Sequence(steps=(full,)), drawing, trays))
1. The fullest of the 28 trays has 22 % of its area in use, and 50 % is allowed

```

Any limit or clause that you put in the table can be said the same way, so a caption can show what a
check compared with. `timeline`, `stills` and `check` take the table as `data=trays`, and `check` lists
a value that no longer has an answer.

## Change the look in a step

A step's `look` names a [style file](style-files.md) that the whole drawing takes as the step
starts, and keeps until another step changes it. The rules stay in the style file, so the sequence
says only when they apply. Here the trays turn the color of their fill, then go back with
`look="own"`:

```pycon
>>> from ictdesign.draw.styles import loads_style
>>> by_fill = loads_style("""
... [style]
... name = "Trays by fill"
... schema = 1
... renderers_merge = "over"  # keep what a rule doesn't set, such as the layer
... [[renderers]]
... name = "fill"
... type = "graduated"
... applies = "kind = 'pathway' and used_pct is not null"
... value = "used_pct"
... ranges = [
...   { lower = 0, upper = 25, style = { fill = "#a5d8ff", stroke = "#1971c2" } },
...   { lower = 25, upper = 40, style = { fill = "#ffd43b", stroke = "#e67700" } },
...   { lower = 40, style = { fill = "#ff8787", stroke = "#c92a2a" } },
... ]
... """)
>>> colored = Sequence(
...     "Which trays are fullest",
...     (
...         Step("plan", "The hall as planned", (Action("hide", layer="fills", for_s=0),)),
...         Step(
...             "used",
...             "Blue has used under 25 % of its limit, yellow under 40 %, red more",
...             look="by-fill",
...             pause_s=4,
...         ),
...         Step("back", "And as planned again", look="own"),
...     ),
... )
>>> steps = stills(colored, drawing, data=trays, looks={"by-fill": by_fill})
>>> by_step = steps[1][1]  # the second step's drawing; timeline takes the same

```

<!-- output: by_step as explain-hall-looks.svg -->
![The hall's trays over the racks in three colors: one corridor's backbone tray is red, most row trays yellow, and four row trays and a cross tray blue](images/explain-hall-looks.svg)

`looks` maps the names to the style files. A name that isn't in it is a built-in style, such as
`monochrome`. A style file's label rules are left out here, because a label would show before its part
does.

## Show where the cables go

This hall has 56,064 cables, too many to draw one by one.
[`cable_story`](../reference/planning/floor/cable_story.md) draws one line for each route, which is a
pair of cabinets and every cable between them, and writes the steps for you: the bundles of each pod,
how full they make the trays, then one route traced from end to end:

```pycon
>>> from ictdesign.planning.floor.cable_story import add_routes, distribution
>>> routed = add_routes(plan(hall, best), best.cabling)
>>> routed.items.insert(0, Rect(*routed.view, fill="#ffffff"))
>>> cables = distribution(best.cabling)
>>> print(script(cables, routed, trays))
1. The trays are up, with no cables in them yet
2. Pods 1 and 2: 14,016 cables in 144 bundles, one for each route
3. Pods 3 and 4: 14,016 cables in 144 bundles, one for each route
4. Pods 5 and 6: 14,016 cables in 144 bundles, one for each route
5. Pods 7 and 8: 14,016 cables in 144 bundles, one for each route
6. All 56,064 cables are in: the fullest tray has used 45 % of its limit
7. One of them, from P08-SPINE3 to MDA-A-07: 37.39 m, in a bundle of 12
>>> svg = timeline(cables, routed, data=trays).svg()

```

<!-- output: svg as explain-hall-cables.svg -->
![Animated: blue lines run along the trays two pods at a time until they cover the hall, the trays are shaded by how full they are, then one orange line goes from spine cabinet P08-SPINE3 to MDA-A-07 with a name at each end](images/explain-hall-cables.svg)

It traces the longest route unless you name another, to both functions: `trace="P01-SU01-GPU1 to
P01-SU01-NET"`. What you get is an ordinary `Sequence`, so you can change a caption, drop a step or
add your own.

## Let the planner explain its result

The steps above are yours to write. To see what a search found and what is wrong with it, the planner writes them:
[`explain`](../reference/planning/floor/explain.md) shows the result, what limits it, how near each rule it is, every
kind of problem with the parts it is about, and how many values are still to confirm. What must be fixed comes before
what is only worth a look:

```pycon
>>> from ictdesign.planning.floor.explain import explain
>>> # Steps, captions and marks all come from the result
>>> explained = explain(hall, search(**hall.request()))
>>> print(explained.script())
1. Hall 1: 8 pods and 368 cabinets. No layout of this room can hold more than 9 pods
2. What limits the count: the doors. With none to keep clear, no more than 10 pods
3. Fullest tray: 22.3 %, where the rule is at most 50 %
4. Longest walk to a door: 37.69 m, where the rule is at most 45 m
5. To review: the trunks of MDA A and MDA B share 99.6 m of tray
6. One cut in the red trays takes a pod off both. That can happen to 7 of the 8 pods
7. Still to confirm: 25 assumed values, 13 of them by the telecom designer
>>> svg = explained.svg()

```

<!-- output: svg as explain-hall-result.svg -->
![Animated: the plan of the hall with its pods lit in turn, rings around the two doors that limit the count, the trays shaded by how full they are with an arrow at the fullest, the longest walk to a door, then the trays that both MDAs share in red and purple](images/explain-hall-result.svg)

It is made anew from each result, so it can't fall behind the design. `explained.sequence` is an ordinary `Sequence`, to
change or to keep with the hall. From the command line, `ictutils hall-plan hall.toml -o layouts --explain` writes the
same animation as `layout-1-explained.svg` and prints the steps.

[`problems`](../reference/planning/floor/hall_results.md) gives the findings themselves, each with its `severity`, its
`message` and the names of its parts (`refs`).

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
