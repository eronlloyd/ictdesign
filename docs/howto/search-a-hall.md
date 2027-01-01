---
index: 109
group: "Spaces and data halls"
summary: "the best layouts of a room under a rule file, found by trying hundreds of them: rows, pods, MDAs and trays placed, the cables laid and every limit checked, with progress, a stop and results kept for the next time."
---

# Search for a hall's best layout

[Pods and trays](pods-and-trays.md) shows one layout of a hall at a time.
[`planning.floor.search`](../reference/planning/floor/search.md) makes hundreds, checks each against
[your rule file](layout-rules.md) and returns the best. Give it the empty room, the rules, what a pod
is made of and what its cabinets send to each other. To do it with no Python, from one file, see
[plan a hall from one command](plan-a-hall.md).

## Write the rules

The settings are the sizes the search works within. A limit rules a layout out, and the goals say
which of the rest is best, the first one first. This file asks for the most pods, then the emptiest
trays. The values are examples:

```pycon
>>> from ictdesign.planning.floor.rules import loads
>>> # Write one rule as text
>>> def setting(name, value, unit="mm"):
...     return f"""
... [[setting]]
... id = "{name}"
... name = "{name}"
... value = {value}
... unit = "{unit}"
... basis = "engineering"
... tied_to = "an example"
... why = "To show the search"
... ask = "owner"
... """
>>> # The sizes to stay between, in mm
>>> sizes = {"aisle-min": 1829, "aisle-max": 2440, "corridor-min": 1830, "corridor-max": 3050}
>>> # Read them as one set of rules
>>> rules = loads(
...     'format = "ictdesign.layout-rules"\nschema = 1\nname = "Hall 1"\n'
...     + "".join(setting(k, v) for k, v in sizes.items())
...     + setting("row-min", 10, "cabinets")
...     + setting("row-max", 26, "cabinets")
...     + """
... [[limit]]
... id = "tray-fill"
... name = "Fullest tray"
... measure = "tray_fill_pct"
... at_most = 20
... basis = "owner"
... tied_to = "ANSI/TIA-569, 50 % maximum fill: stricter"
... why = "Room to grow"
... ask = "owner"
... [[limit]]
... id = "walk"
... name = "Longest walk to a door"
... measure = "walk_m"
... at_most = 45
... basis = "owner"
... tied_to = "IBC Table 1017.2: stricter"
... why = "The architect's figure for this hall"
... ask = "architect"
... [[goal]]
... id = "pods"
... name = "Pods"
... measure = "areas"
... args = {name = "Pod *"}
... want = "most"
... [[goal]]
... id = "tray-room"
... name = "Fullest tray"
... measure = "tray_fill_pct"
... want = "least"
... """
... )
```

## Say what stands in the hall

The room here is 50 by 26 m, with three columns, a way in and an exit. A real one comes
[from the building's model](one-hall.md). The pods and cables are those of
[the pods guide](pods-and-trays.md#fill-the-trays), and the quantities are made up:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.planning.floor.pod_cables import PodCable, add_fills
>>> from ictdesign.planning.floor.pods import PodRacks
>>> from ictdesign.routing.tray_study import TrayAssembly
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, floor_plan, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> from ictdesign.spaces.structural import ColumnGrid
>>> # Columns, spread evenly
>>> grid = ColumnGrid.even(50000, 26000, max_span_x_mm=13000, max_span_y_mm=13500, column_mm=400)
>>> # Two doors
>>> doors = [
...     Keepout("Way in", rect(0, 800, 100, 1800), "door"),
...     Keepout("Exit", rect(49900, 23400, 100, 1200), "door"),
... ]
>>> # The empty hall
>>> hall = Layout(Floor("Hall 1", rect(0, 0, 50000, 26000), grid.keepouts() + doors, ceiling_mm=4000))
>>> # What a pod is made of
>>> pod = PodRacks(
...     su=("NET", "GPU1", "GPU2", "GPU3", "GPU4"), sus=8, network=(("SPINE", 4),), mda=8, mdas=2
... )
>>> # The cables: a thin cord and a thick trunk
>>> cord = TrayAssembly("MPO cord", CableLine.custom(3.0, 1, label="MPO cord"))
>>> trunk = TrayAssembly("144F trunk", CableLine.custom(10.7, 1, label="144F trunk"))
>>> # What connects to what, and how many
>>> cables = [
...     PodCable(cord, "GPU*", "NET", 72, within="su"),
...     PodCable(cord, "NET", "SPINE", 144),
...     PodCable(trunk, "SPINE", "MDA-A-*", 12, within="hall", in_turn=True, tray_tier=2),
...     PodCable(trunk, "SPINE", "MDA-B-*", 12, within="hall", in_turn=True, tray_tier=2),
... ]
```

## Search

```pycon
>>> from ictdesign.planning.floor.search import search
>>> # Pick a cabinet
>>> cabinet = Rack(rack_type("generic-cabinet-42u-600x1070"))
>>> # Try every layout, and keep the best
>>> found = search(hall, rules, pod, cables, cabinet, rows_along="x", folder="layouts")
>>> # It tried all 11
>>> found.finished, found.total
(True, 11)
>>> # The best one: what it reached, and its limits
>>> best = found.best
>>> best.goals, best.limits
({'pods': 7, 'tray-room': 19.72}, {'tray-fill': 19.72, 'walk': 37.6925})
>>> # Draw it with the trays' fill
>>> d = add_fills(floor_plan(best.layout, clearances=False, problems=False), best.cabling)
```

<!-- output: d as best-layout.svg -->
![The hall with seven pods: rows of green and amber cabinets either side of two main corridors, the two MDAs in blue on the middle pair of lines, and every tray shaded as less than half way to its fill limit](images/best-layout.svg)

`found.designs` holds up to five layouts, best first, and `keep` changes how many. Two that
differ only in where a line stands count as one. Each has its
`plan`, its `layout` to draw, check or [export](ifc.md), and its `cabling`. None breaks a
limit. When a tray is too full or a cable too long with every pod in place, the search leaves out the
pods that add most to it, and `left_out` says how many.

```pycon
>>> # The two best: pods, left out, and how each began
>>> [(q.goals["pods"], q.left_out, q.start) for q in found.designs[:2]]
[(7, 0, "rows along x, the rules' own sizes"), (7, 0, "rows along x, the rules' own sizes")]
>>> # The most it could hold, and what ruled out layouts
>>> found.at_most, found.broken
(9, {'tray-fill': 128})
```

`at_most` is the most pods any layout could hold under these sizes, so it shows how much a longer
search could still find. `broken` counts the plans each limit ruled out: it is the first place to look
when a hall holds fewer pods than you need. The next is to
[ask what would reach your goal](reach-a-goal.md), which tests the changes your rules allow.

A `start` is one set of sizes to fit the rows with: those of the rules, then some a little tighter.
Rows that hold the most cabinets don't always hold the most pods or leave the emptiest trays.
With a `target_value`, the search looks only for layouts whose first goal measures that or better,
which is much faster.
`rows_along` turns the rows along `"x"`, `"y"` or, by default, tries both.

## Move a row yourself

A layout is a start: you may want a row further from a wall, or the spare floor somewhere else.
[`planning.floor.moving`](../reference/planning/floor/moving.md) moves a row and the rows in line with
it, lays the trays and cables again and measures every rule again. A place is the low side of the
row's cabinets, in millimeters from the room's north wall here:

```pycon
>>> from ictdesign.planning.floor.moving import move_rows, row_places
>>> # What the search was asked
>>> request = {"room": hall, "rules": rules, "racks": pod, "cables": cables, "rack": cabinet}
>>> # Where could Row 28, by the south wall, stop?
>>> for place in row_places(best, 28, rules):
...     print(f"{place.at_mm:g}: {place.why}")
20198: where it stands
20809: 2,440 mm, the widest aisle, to rows 21 to 24
21649: halfway from rows 21 to 24 to the wall
23730: 1,200 mm, the least way, to the wall
>>> # Put it at the widest aisle: the rows in line with it go along, and no rule is broken
>>> moved = move_rows(best, {28: 20809}, request)
>>> moved.by_mm, moved.problems
({25: 611, 26: 611, 27: 611, 28: 611}, ())
>>> # Draw the new layout with the trays' fill
>>> d = add_fills(
...     floor_plan(moved.design.layout, clearances=False, problems=False), moved.design.cabling
... )
```

<!-- output: d as moved-row.svg -->
![The same hall with its last line of rows further south, and a wider aisle before it](images/moved-row.svg)

A move that breaks a rule isn't refused. `problems` says which rule, and who has to agree:

```pycon
>>> # Too close to the rows before it
>>> print(move_rows(best, {28: 19898}, request).problems[0].message)
The aisle from rows 21 to 24 to rows 25 to 28 is 1,529 mm wide; the least is 1,829 mm. To change it, ask: owner.
```

It refuses only what can't be built, such as a row inside another one.

## Watch it, stop it and go on

A large hall takes minutes. `workers=4` shares the work between four processors and finds the same
layouts. `progress` is called as each start ends, and `stop` is asked whether to end early:

```pycon
>>> from dataclasses import replace
>>> # Try more cables
>>> longer = replace(cables[0], quantity=90)
>>> # Stop after two layouts
>>> ends = []
>>> some = search(
...     hall, rules, pod, [longer, *cables[1:]], cabinet, rows_along="x", folder="layouts",
...     progress=ends.append, stop=lambda: len(ends) == 2,
... )  # fmt: skip
>>> # Not finished, but it has an answer already
>>> some.finished, some.done, ends[-1].best["pods"]
(False, 2, 7)
```

It gives the best so far, marked as not finished. With a `folder`, each start is kept in a JSON file
named by a fingerprint of everything you asked for. Ask for the same again, and the search goes on
where it stopped, or only reads the answer if it had ended. Change a rule, a column or a cable and it
is a new search.

When no layout meets every limit, `found.designs` is empty and `found.best` raises a `RuleError` that
counts the plans each limit ruled out. The error for a room too small for one pod says that instead.

In a script that you run directly, keep a search with more than one worker under
`if __name__ == "__main__":`, because each worker reads the script again.
