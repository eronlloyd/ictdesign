---
index: 149
group: "Spaces and data halls"
summary: "plan a data hall in an L-shaped or stepped room, and estimate its columns from a longest span while there is no building model."
---

# Plan a room that isn't a rectangle, or whose columns aren't known

Start from the building model when there is one: it has the walls, doors and columns, whatever the room's
shape. This guide is for the weeks before that. [The hall's file](plan-a-hall.md) can describe a room with a
corner missing, and assume a column grid from the longest span the structure may have.

## Give the room's corners

`outline` takes the place of `length_mm` and `width_mm`. List the corners in order, in millimeters, east and
south of the room's northwest corner:

```pycon
>>> from ictdesign.planning.floor.hall_file import example_texts, loads
>>> from ictdesign.planning.floor.rules import loads as rules_of
>>> # Start from the example hall
>>> text, rules_text = example_texts()
>>> rules = rules_of(rules_text)
>>> # Keep everything but its room
>>> before = text[: text.index("\n[room]\n") + 1]
>>> after = text[text.index("# What a pod is made of") :]
>>> # Put in an L-shaped room, corner by corner
>>> hall = loads(
...     before
...     + """[room]
... outline = [
...     [0, 0], [50000, 0], [50000, 26000], [30000, 26000], [30000, 42000], [0, 42000],
... ]
... ceiling_mm = 4000
... door = [
...     {name = "Way in", x_mm = 0, y_mm = 800, width_mm = 100, depth_mm = 1800},
...     {name = "East exit", x_mm = 49900, y_mm = 23400, width_mm = 100, depth_mm = 1200},
...     {name = "South exit", x_mm = 0, y_mm = 39400, width_mm = 100, depth_mm = 1200},
... ]
... """
...     + after
... )
>>> from ictdesign.planning.floor.hall_results import finish, plan
>>> from ictdesign.planning.floor.search import search
>>> # Search for the best layout
>>> found = search(**hall.request(rules))
>>> # Pods placed, and the most it could hold
>>> len(found.best.plan.pods), found.at_most
(12, 16)
>>> # Draw it
>>> d = plan(hall, found.best, finish(hall, [found.best], rules)[0])
```

<!-- output: d as room-shapes.svg -->
![An L-shaped hall whose southeast corner is missing, with the way in and an exit on the west wall and an exit on the east wall. Rows of cabinets fill the wide north part in two blocks and the narrower south part in one, and every row, tray and corridor stays inside the walls](images/room-shapes.svg)

Rows, trays, corridors, reserved areas, floor tiles and lights all stay inside the walls. A row that meets an
inner wall ends where the rules' clear way along a wall begins, and a pod with fewer places on one line takes
places on the next. Walks go around the inner corner, and only floor inside the walls counts as open.

Two things to know:

- `at_most` is the limit for the whole rectangle around the room. It is never too low, but an L-shaped room
  usually can't reach it.
- Every wall has to be square to the others. A slanted wall, walls that cross and a hole in the outline are
  errors that name the wall.

```pycon
>>> from ictdesign.planning.floor.outline import check_walls
>>> from ictdesign.planning.floor.rules import RuleError
>>> try:
...     # This wall is slanted
...     check_walls([(0, 0), (50000, 0), (42000, 26000), (0, 26000)])
... except RuleError as e:
...     print(e)
The wall from (50,000 mm, 0 mm) to (42,000 mm, 26,000 mm) is slanted. Only rooms with square walls are planned.
```

A room read from a building model works the same way: a space with a corner missing needs no `outline`.

## Estimate the columns

Without a column list, give the longest span, from the center of one column to the next or to a wall:

```pycon
>>> # Columns we don't know yet: only how far apart they may be
>>> estimated = """[room]
... length_mm = 50000
... width_mm = 24000
... ceiling_mm = 4000
... column_grid = {longest_span_mm = 12000}
... door = [
...     {name = "Way in", x_mm = 0, y_mm = 800, width_mm = 100, depth_mm = 1800},
...     {name = "Exit", x_mm = 49900, y_mm = 21400, width_mm = 100, depth_mm = 1200},
... ]
... """
>>> even = loads(before + estimated + after)
>>> # It guesses where they stand
>>> [k.name for k in even.layout().floor.keepouts if k.kind == "column"]
['A1', 'A2', 'A3', 'A4']
```

The planner uses the fewest lines that keep to the span, evenly spaced. Each column is 600 mm square with its
finishes, unless you set `size_mm`. [The column grid guide](column-grid.md) explains what decides a real one.

Even spacing can put a column where it costs a pod. With `move = true` the lines may shift within the longest
span, and they stay where they are unless more pods fit:

```pycon
>>> # Let it move the guessed columns
>>> moved = loads(before + estimated.replace("= 12000}", "= 12000, move = true}") + after)
>>> # Compare the two
>>> for each in (even, moved):
...     best = search(**each.request(rules)).best
...     print(len(best.plan.pods), "pods")
7 pods
8 pods
>>> # Draw the better one
>>> d = plan(moved, best, finish(moved, [best], rules)[0])
```

<!-- output: d as room-shapes-columns.svg -->
![A hall of eight pods with two lines of four assumed columns, A1 to A4 and B1 to B4, moved to where they take the fewest cabinet places. Words under the plan say that eight columns are assumed, with spans of up to 11.4 m by 11.93 m, and that the structural engineer has to confirm where they stand and their size](images/room-shapes-columns.svg)

Pods are counted before any cable is laid when the lines move. Moving takes seconds in a room this size and
over a minute in one of 15,000 m².

!!! warning "Estimated columns are an assumption"

    The plan and the notes say so, and give the spans. The structural engineer has to confirm where the
    columns stand and how large they are. Replace `column_grid` with the building model as soon as there is
    one.

## From the command line

[`ictutils hall-plan`](plan-a-hall.md) reads the same `[room]`. The results list each assumed column by its
center under `columns`, so that you can send them to the structural engineer.
