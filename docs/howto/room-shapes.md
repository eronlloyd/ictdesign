---
index: 149
group: "Spaces and data halls"
summary: "plan a data hall in an L-shaped or stepped room or one with slanted walls, and estimate its columns from a longest span while there is no building model."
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

`at_most` is the limit for the whole rectangle around the room. It is never too low, but an L-shaped room
usually can't reach it.

## Plan a room with slanted walls

A wall may run at any angle. Cabinets, rows and trays stay square to the building, and each row ends where
its last cabinet leaves the clear way along the slanted wall, measured square to that wall:

```pycon
>>> # The east wall slants in toward the south
>>> slanted = loads(
...     before
...     + """[room]
... outline = [[0, 0], [50000, 0], [42000, 26000], [0, 26000]]
... ceiling_mm = 4000
... door = [
...     {name = "Way in", x_mm = 0, y_mm = 800, width_mm = 100, depth_mm = 1800},
...     {name = "Exit", x_mm = 40000, y_mm = 25900, width_mm = 1200, depth_mm = 100},
... ]
... """
...     + after
... )
>>> best = search(**slanted.request(rules)).best
>>> len(best.plan.pods)
9
>>> # Where the last place on each line ends, from north to south
>>> ends = {}
>>> for line, row, place, (x0, y0, x1, y1) in best.plan.rows.positions():
...     ends[line] = max(ends.get(line, 0), x1)
>>> list(ends.values())
[47200, 46600, 45400, 44800, 43600, 43000, 41800, 39370]
>>> # Draw it
>>> d = plan(slanted, best, finish(slanted, [best], rules)[0])
```

<!-- output: d as room-shapes-slanted.svg -->
![A hall of nine pods whose east wall slants in toward the south. The rows beside that wall get shorter line by line and follow it at an even distance, and the exit is in the south wall near the corner](images/room-shapes-slanted.svg)

The sizes that only have to be safe, such as the largest open area and the lanes past a door, take a slanted
wall in steps of up to 100 mm inside it, so they never come out too large. The floor area is the room's own.

A door in a slanted wall comes from a building model. Its width is measured along its wall, and it opens onto
the floor straight ahead of it. [Equipment routes](equipment-routes.md) may use it, with a warning: whether a
load can turn through a door at an angle isn't checked.

Walls that cross and a hole in the outline are errors that name the wall:

```pycon
>>> from ictdesign.planning.floor.outline import check_walls
>>> from ictdesign.planning.floor.rules import RuleError
>>> try:
...     # Two corners are in the wrong order
...     check_walls([(0, 0), (50000, 0), (0, 26000), (42000, 26000)])
... except RuleError as e:
...     print(e)
The wall from (50,000 mm, 0 mm) to (0 mm, 26,000 mm) meets the wall from (42,000 mm, 26,000 mm) to (0 mm, 0 mm). A room has one outline, whose walls meet only at its corners, and no holes.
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

### Size the columns

Name what carries the building in `framing`, and the results also say about how large the columns are and how
deep the girders and the members between them come, which is height the trays can't have. The systems are
`joist-roof`, `multistory-steel` and `precast`:

```pycon
>>> from ictdesign.planning.floor.hall_results import results
>>> # A joist roof on those columns, with snow on it
>>> framed = loads(
...     before
...     + estimated.replace("= 12000}", '= 12000, framing = "joist-roof", snow_kn_m2 = 1.5}')
...     + after
... )
>>> sizes = results(framed, rules, search(**framed.request(rules)))["column_sizes"]
>>> # The busiest column, and the steel over it
>>> sizes["load_kn"], sizes["column"], sizes["finished_mm"]
(529.9, 'HSS 152 x 152 x 6.4 mm', 252.4)
>>> sizes["girder_depth_mm"], sizes["beam_depth_mm"]
(850.0, 500.0)
```

The load that may hang from the structure is `hanging_kn_m2` of `[structure]`, or the value assumed for every
hall. Give `floors_above` and `floor_live_kn_m2` for a hall with floors over it, `height_mm` for columns taller
than the ceiling, and `min_column_mm` for the smallest column to take. Every load nobody gave is in the
[list of what is still assumed](structural-loads.md#list-what-is-still-assumed). [The column grid guide](column-grid.md#start-from-a-framing-system)
explains the systems and what the estimate leaves out.

!!! warning "Estimated columns are an assumption"

    The plan and the notes say so, and give the spans. The structural engineer has to confirm where the
    columns stand and how large they are. Replace `column_grid` with the building model as soon as there is
    one.

## From the command line

[`ictutils hall-plan`](plan-a-hall.md) reads the same `[room]`. The results list each assumed column by its
center under `columns`, so that you can send them to the structural engineer.
