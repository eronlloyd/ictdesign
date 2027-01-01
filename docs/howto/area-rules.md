---
index: 127
group: "Spaces and data halls"
summary: "keep the MDA to the first rows of a pod, or any distribution area to rows you choose, compare the hall with and without the rule, and set two MDAs a least distance apart or fix where one stands."
---

# Say which rows each area may use

The racks of a data hall belong to **distribution areas**: the main (MDA), intermediate (IDA),
horizontal (HDA), zone (ZDA) and equipment (EDA) areas. A design often says where each may stand: "the
MDA is in the first four rows of the first pod". [`planning.floor.distribution`](../reference/planning/floor/distribution.md)
holds such rules, and the [search for a hall's layout](plan-a-hall.md) keeps to them.

## Plan the hall without a rule

Here is the made-up example hall, laid out for the most [pods](pods-and-trays.md):

```pycon
>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.pod_fit import fit_pods
>>> from ictdesign.planning.floor.rows import Room, Spacing
>>> # The example hall, and what it asks the planner for
>>> hall = example()
>>> ask = hall.request()
>>> sizes = Spacing.of(ask["rules"])
>>> # The best plan for these racks, and the rows an area stands in
>>> def best(racks):
...     return fit_pods(Room.of(ask["room"]), sizes, racks, ask["trays"]).best
>>> def rows(plan, area):
...     mine = [c for c in plan.cabinets() if plan.racks.area(c.kind) == area]
...     return sorted({plan.rows.row_number(c.line, c.row) for c in mine})
>>> # Without rules, the MDA's cabinets land in several rows
>>> plain = best(ask["racks"])
>>> len(plain.pods), rows(plain, "MDA")
(8, [13, 14, 15, 16])
```

Each MDA stands beside a main corridor of its own, near the middle of the hall.

## Give the MDA the first rows of a pod

```pycon
>>> from dataclasses import replace
>>> from ictdesign.planning.floor.distribution import AreaRule, AreaRules
>>> # Keep the MDA to rows 1 to 4 of the first pod
>>> first = AreaRule("MDA", "1-4", pod=1)
>>> rules = AreaRules(rule=(first,), racks=(("SPINE", "HDA"),))
>>> ruled = best(replace(ask["racks"], areas=rules))
>>> len(ruled.pods), rows(ruled, "MDA"), ruled.pods[0].lines
(8, [1, 2, 5, 6], (2, 3, 4))
```

A pod's rows are counted from its first, line by line on both sides of its main corridor, so its first
four rows are rows 1, 2, 5 and 6 of a hall with four rows to a line. The MDA has them to itself, and
pod 1 keeps all its cabinets in the lines that follow.

Each area has a color of its own on the plan:

```pycon
>>> from ictdesign.spaces.floor_plan import floor_plan
>>> # Draw the plan that follows the rule
>>> d = floor_plan(ruled.place(ask["room"], ask["rack"]), clearances=False, problems=False)
```

<!-- output: d as area-rules.svg -->
![The example hall with both MDAs in blue in the first two lines beside the left main corridor, and the pods below them and beside the right corridor, their spine racks in yellow for the HDA and their other cabinets in green for the EDA](images/area-rules.svg)

A rule can also find more pods. Without one, each MDA takes a main corridor of its own, so that no
single corridor's trays carry every trunk. This rule puts both beside one corridor. Weigh the pods
against the trunks that then share one backbone tray, and against
[the routes that no longer run apart](diverse-trunks.md). In [a large hall](plan-a-large-hall.md#put-both-mdas-in-the-first-pod)
that tray would be more than three times too full.

## Use the hall's own row numbers

Leave `pod` out and the numbers are the hall's, as the plan shows them. This is the same rule:

```pycon
>>> # Rows can be listed, with ranges and commas
>>> same = AreaRules(rule=(AreaRule("MDA", "1-2, 5-6"),), racks=rules.racks)
>>> rows(best(replace(ask["racks"], areas=same)), "MDA") == rows(ruled, "MDA")
True
```

An MDA takes the rows on both sides of a main corridor, so its rows are given in pairs.

## Keep the other areas to their rows

Every pod has racks of the other areas, so their rules count from the first row of **each** pod
(`pod="*"`) or give the hall's rows. Here every pod's spines stand in its first two rows:

```pycon
>>> # pod="*" applies a rule to every pod
>>> spines = AreaRule("HDA", "1-2", pod="*")
>>> plan = best(replace(ask["racks"], areas=AreaRules((first, spines))))
>>> pod = plan.pods[0]
>>> {c.line - pod.lines[0] for c in plan.cabinets() if c.pod == 1 and c.kind == "SPINE"}
{0}
```

An area shares its rows with the others unless `alone=True`; the MDA has its rows to itself unless
`alone=False`. An area with no rule may stand in any row that no other has to itself.

## Set two MDAs apart

`apart_mm` is the least distance between two MDAs, cabinet to cabinet. When the rows can't give it, the
message says how far apart they get:

```pycon
>>> from ictdesign.planning.floor.pods import pod_plans
>>> # A rule that can't be met raises an error that says why
>>> far = AreaRules((replace(first, apart_mm=5000),))
>>> try:
...     pod_plans(ruled.rows, replace(ask["racks"], areas=far))
... except ValueError as e:
...     print(e)
MDA in rows 1-4 of pod 1: two MDAs stand 1,829 mm apart at most, and the rule needs 5,000 mm.
```

Two rules, one for a pod at each end of the hall, keep them further apart.

## Fix where one MDA stands

A rule says where any MDA may stand. An `MdaPlace` is for one of them, by its letter: the one that has to
be near the carriers' entrance, for example. Give its main corridor, its rows, the part of the room
that holds all its cabinets, or more than one of these:

```pycon
>>> from ictdesign.planning.floor.distribution import MdaPlace
>>> # MDA A in the corner by the way in, 15 m across and 8 m down; MDA B in the last two rows
>>> corner = MdaPlace("A", box_mm=(0, 0, 15000, 8000))
>>> fixed = AreaRules(place=(corner, MdaPlace("B", rows="27-28")))
>>> placed = best(replace(ask["racks"], areas=fixed))
>>> len(placed.pods), [(m.letter, m.corridor + 1, m.lines) for m in placed.mdas]
(7, [('A', 1, (1,)), ('B', 2, (6,))])
>>> # Draw the plan with both where they were put
>>> d = floor_plan(placed.place(ask["room"], ask["rack"]), clearances=False, problems=False)
```

<!-- output: d as area-rules-places.svg -->
![The example hall with MDA A in blue in row 5 and row 6, in the corner by the way in, and MDA B in blue in rows 27 and 28 at the far end, with seven pods around them](images/area-rules-places.svg)

An MDA with rows of its own takes all of them, and no other rack stands there. Leave one MDA without a
place and the search finds the best one for it, at any `apart_mm` a rule asks for. A place that
can't be is refused, with the reason:

```pycon
>>> # Eight cabinets need more than this
>>> small = AreaRules(place=(MdaPlace("A", box_mm=(0, 0, 3000, 2000)),))
>>> try:
...     best(replace(ask["racks"], areas=small))
... except ValueError as e:
...     print(e)
MDA A: the lines it may take, inside its part of the room, have 0 positions at most, clear of columns, doors and reserved areas, and it needs 8.
```

## Ask for it in the hall's file

With a `[distribution]` table in `hall.toml`, [`ictutils hall-plan`](plan-a-hall.md) does all of this
and lays the cables too:

```toml
[distribution]
racks = {SPINE = "HDA"}

[[distribution.rule]]
area = "MDA"
rows = "1-4"
pod = 1
```

Or fix an MDA in place of the rule, with `corridor`, `rows`, or a `corner` and a `size` across and down the
plan from the room's top left corner:

```toml
[[distribution.mda]]
name = "A"
corner = [0, 0]
size = ["15 m", "8 m"]

[[distribution.mda]]
name = "B"
rows = "27-28"
```

A place that no layout can give is refused with the line of the file it is on. The MDA keeps its place
in [a hall planned from a saved layout](layout-as-a-template.md) and in [one that opens in
phases](open-a-hall-in-phases.md), and [the check of separate paths](diverse-trunks.md) starts from it.

The rules hold in [a hall that mixes kinds of pod](mixed-halls.md#give-a-block-its-rows) too, where a kind can also
have rows of its own.

A kind of rack that `racks` leaves out has the usual area: a pod's shared network racks are HDA, and the
cabinets of an SU are EDA. The notes under the results say which those are, and which rows each ruled
area got. A rule that puts too many cables in one tray is named too, with the fill and the limit, and
the search looks for a layout with fewer pods that keeps it.
