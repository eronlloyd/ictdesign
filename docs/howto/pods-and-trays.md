---
index: 107
group: "Spaces and data halls"
summary: "whole pods and the MDAs dealt onto the rows fitted to a room, with the row, backbone and cross trays laid over them clear of the columns, the most pods the hall can hold, how full its cables make each tray, the walk out and the open floor, and all of it as a layout to draw, check and route cables in."
---

# Deal pods, MDAs and trays onto the rows

Once [the rows fit around the room's columns](rows-around-columns.md), they are only empty
positions. This recipe fills them with
[`planning.floor.pods`](../reference/planning/floor/pods.md): whole pods, the main distribution areas
(MDAs) that serve them, and the cable trays that join it all.

The words have one meaning each here. A **pod** is the scalable units (SUs) that share one compute
fabric. A **row** runs from one corridor to the next, and a **main corridor** has a pod's rows on both
sides. A **row tray** runs over a row, a **backbone tray** over a main corridor, and a **cross tray**
joins the backbone trays.

## Say what a pod is made of

`PodRacks` names the cabinets of one SU in the order they stand, from the main corridor outward, how
many SUs make a pod, and the network racks they share. This pod is a small one: eight SUs, each a
network cabinet and four of GPUs, and four spine racks. Two MDAs of eight racks serve the hall:

```pycon
>>> from ictdesign.planning.floor.pods import PodRacks
>>> # What one pod is made of, and the racks in it
>>> racks = PodRacks(
...     su=("NET", "GPU1", "GPU2", "GPU3", "GPU4"), sus=8, network=(("SPINE", 4),), mda=8, mdas=2
... )
>>> racks.racks
44
```

## Fit rows that suit the pods

The hall is 50 by 26 m, with three columns down its middle, a way in and an exit. Pods stand in pairs
of rows, so ask for `pairs`. `racks.worth` counts the whole SUs a row holds, and gives a little for
each position left over, because the network racks need somewhere to stand too:

```pycon
>>> from ictdesign.planning.floor.rows import Room, Spacing, row_plans
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, floor_plan, rect
>>> from ictdesign.spaces.structural import ColumnGrid
>>> # A room with columns and two doors
>>> grid = ColumnGrid.even(50000, 26000, max_span_x_mm=13000, max_span_y_mm=13500, column_mm=400)
>>> doors = [
...     Keepout("Way in", rect(0, 800, 100, 1800), "door"),
...     Keepout("Exit", rect(49900, 23400, 100, 1200), "door"),
... ]
>>> floor = Floor("Hall 1", rect(0, 0, 50000, 26000), grid.keepouts() + doors, ceiling_mm=4000)
>>> hall = Layout(floor)
>>> # How wide the aisles are, and how long the rows
>>> sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
>>> # The ways to set out the rows
>>> rows = row_plans(Room.of(hall), sizes, pairs=True, worth=racks.worth)
>>> for r in rows:
...     print(len(r.lines), "lines,", [q.cabinets for q in r.rows], "a line,", r.lost, "lost")
7 lines, [10, 20, 25, 15] a line, 4 lost
6 lines, [10, 10, 25, 25] a line, 0 lost
```

## Deal the pods

`pod_plans` tries every line the MDAs can stand on, and puts the plans with the most pods first:

```pycon
>>> from ictdesign.planning.floor.pods import pod_plans
>>> # Fill each with pods, and keep the one with the most
>>> plan = max((pod_plans(r, racks)[0] for r in rows), key=lambda p: len(p.pods))
>>> len(plan.pods), plan.sus, plan.open
(6, 48, 206)
>>> # Where the two MDAs stand
>>> for m in plan.mdas:
...     print("MDA", m.letter, "beside main corridor", m.corridor + 1, "on line", m.lines[0] + 1)
MDA A beside main corridor 1 on line 3
MDA B beside main corridor 2 on line 3
```

A pod takes both rows beside one main corridor, on as many lines as it needs. Its network racks stand
nearest the corridor, spread over its rows, and each SU stands side by side in one row. The MDAs take
the middle main corridors, and their lines hold nothing else. `open` counts the positions left empty.

## See it on the floor

`place` puts the cabinets, the trays and an area for each pod and MDA on the hall's layout:

```pycon
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # Put the racks in the room
>>> placed = plan.place(hall, Rack(rack_type("generic-cabinet-42u-600x1070")))
>>> placed.racks[0].rack.name, placed.racks[-1].rack.name
('MDA-A-01', 'P06-SU08-GPU4')
>>> d = floor_plan(placed, clearances=False, problems=False)
```

<!-- output: d as pods-and-trays.svg -->
![The hall in plan: six pods in green and amber on either side of two main corridors, the two MDAs in blue on the third line, a tray over every row, a backbone tray along each main corridor and two cross trays between them, over the aisles beside the MDAs](images/pods-and-trays.svg)

Every tray keeps clear of the columns. The two cross trays hang over the aisles either side of the
MDAs, so a cut or a full tray on one side leaves the other. A cross tray needs room for its fittings:
where it meets a backbone tray, it stays far enough from the nearest row tray for both fittings and a
short straight piece between them.

```pycon
>>> from ictdesign.pathways.components import check_fittings
>>> # An empty list: every tray joins the next
>>> check_fittings(placed)
[]
>>> [p.message for p in placed.check() if p.kind in ("floor", "keepout", "overlap", "pathway")]
[]
```

`PodTrays` sets the trays' sizes, height and kind, and whether one cross tray is enough. Where the
hall has to have diverse paths, `backbone_trays=2` lays
[a second backbone tray](diverse-trunks.md#lay-a-second-backbone-tray) over each main corridor.

No cable has been routed yet, so a tray in this plan can still be too full:
[fill the trays](#fill-the-trays) to find out. The layout is an ordinary one, so the
[tray study](tray-study-file.md) and the [routing engine](tray-routing.md) read it like any other.

## Give a pod a second way between its rows

Cables between a pod's rows all pass over the main corridor. A **row crossing** is a tray across the
rows between their ends, and takes some of them off the backbone tray. It goes as near the middle of
the rows as the columns and the backbone tray's fittings allow:

```pycon
>>> # Add a tray across the rows of the first pod
>>> crossed = plan.with_row_crossing(pod=1, side=1)
>>> crossed.crossings[0].x_mm
15030.0
>>> [w.name for w in crossed.pathways()][-1]
'Pod 1 row crossing B'
>>> cabinet = Rack(rack_type("generic-cabinet-42u-600x1070"))
>>> d = floor_plan(crossed.place(hall, cabinet), clearances=False, problems=False)
```

<!-- output: d as row-crossing.svg -->
![The hall in plan with six pods. A short tray crosses the two rows of the first pod east of the main corridor, over the hot aisle between them, with a cross fitting where it meets the cross tray there](images/row-crossing.svg)

At the row trays' height it meets each of them at a fitting, so any cable in those rows can turn onto it.

### Keep it apart from the row trays

Give the crossing a tray tier of its own, and it passes 300 mm over the row trays with no fitting between
them. It then needs no room for fittings, and serves only the cabinets under it. A cable comes up past the
edge of the row tray, goes over, and drops to a cabinet in another row:

```pycon
>>> from ictdesign.pathways.components import components
>>> from ictdesign.routing import build, shortest
>>> # The same crossing, one tray tier up
>>> over = plan.with_row_crossing(pod=1, side=1, tray_tier=2)
>>> tray = [w for w in over.pathways() if "row crossing" in w.name][0]
>>> tray.elevation_mm, over.trays.elevation_mm
(3000.0, 2700.0)
>>> # The cabinets whose cables reach it
>>> raised = over.place(hall, cabinet)
>>> falls = [c for c in components(raised) if c.kind == "waterfall" and c.pathway == tray.name]
>>> under = sorted(c.mount for c in falls)
>>> under
['rack:P01-SU02-GPU2', 'rack:P01-SU02-GPU3', 'rack:P01-SU06-GPU4', 'rack:P01-SU07-NET']
>>> # A cable from the first to the last, over the crossing
>>> route = shortest(build(raised), under[0], under[-1])
>>> f"{route.length_mm / 1000:.1f} m"
'4.7 m'
```

Look at it from the side before you settle on it. This cut runs beside the crossing, from one row to the
other:

```pycon
>>> from ictdesign.planning.floor.overhead import overhead_section
>>> from ictdesign.spaces.hall import SectionLine
>>> # Cut 400 mm west of the crossing, and look at what hangs there
>>> (x, top), (_, bottom) = tray.points
>>> line = SectionLine("A", (x - 400, top - 1500), (x - 400, bottom + 1500))
>>> d = overhead_section(raised, line)
```

<!-- output: d as row-crossing-section.svg -->
![A section across two rows of cabinets and the hot aisle between them. Three trays hang at 2,700 mm, and the row crossing passes over all three at 3,000 mm. The hangers of the three trays stand behind the crossing, clear of it, and the drawing says that no problems were found](images/row-crossing-section.svg)

The trays under the crossing hang either side of it, because their rods can't go up through it. Each hanger
moves the least it can along its own tray, and where that leaves too long a span, one more goes in between.
[The overhead section](overhead-section.md) explains the drawing and its checks, which name a hanger that
has no room to move, and a ceiling or a busway in the crossing's way.

## Find the most pods the hall can hold

The rows with the most cabinets don't always hold the most pods: the hall above has 206 positions left
over, but no whole pod's worth of lines beside either corridor.
[`planning.floor.pod_fit`](../reference/planning/floor/pod_fit.md) picks the rows for the pods they will
hold, and deals them:

```pycon
>>> from ictdesign.planning.floor.pod_fit import fit_pods
>>> # Look for more pods than that
>>> fit = fit_pods(Room.of(hall), sizes, racks)
>>> best = fit.best
>>> [q.cabinets for q in best.rows.rows], len(best.pods), best.open
([10, 12, 18, 26], 8, 89)
>>> fuller = best.place(hall, Rack(rack_type("generic-cabinet-42u-600x1070")))
>>> d = floor_plan(fuller, clearances=False, problems=False)
```

<!-- output: d as most-pods.svg -->
![The same hall with eight pods: two beside the short rows on the left and six beside the longer rows on the right, the MDAs on one line across the hall](images/most-pods.svg)

It also gives a limit: how many pods no layout of this hall can pass under the same sizes.

```pycon
>>> # At most nine could fit; eight were found
>>> fit.at_most, fit.proven
(9, False)
```

Eight pods fit, and ten never will, whatever the arrangement. `proven` is True when the best plan
reaches the limit, so there is nothing left to look for. When it is False, as here, one more pod may
fit or may not: the limit leaves out a few rules that can only lower the count, such as that a pod's
lines are next to each other. To raise the limit itself, change a size or the pod.

## Fill the trays

[`planning.floor.pod_cables`](../reference/planning/floor/pod_cables.md) lays the pods' cables in the
plan's trays, each the shortest way. A `PodCable` says which cabinets send how many of which assembly
to which others. `within` keeps it to one SU, one pod or the whole hall, `in_turn` deals the far ends
round instead of joining every one, and `tray_tier` picks the tray, 1 the lowest. The quantities here
are made up:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.planning.floor.pod_cables import PodCable, add_fills, cabling
>>> from ictdesign.routing.tray_study import TrayAssembly
>>> # The cables, and what each one joins
>>> cord = TrayAssembly("MPO cord", CableLine.custom(3.0, 1, label="MPO cord"))
>>> trunk = TrayAssembly("144F trunk", CableLine.custom(10.7, 1, label="144F trunk"))
>>> cables = [
...     PodCable(cord, "GPU*", "NET", 72, within="su"),
...     PodCable(cord, "NET", "SPINE", 144),
...     PodCable(trunk, "SPINE", "MDA-A-*", 12, within="hall", in_turn=True, tray_tier=2),
...     PodCable(trunk, "SPINE", "MDA-B-*", 12, within="hall", in_turn=True, tray_tier=2),
... ]
>>> # Route them all, and find the fullest tray
>>> filled = cabling(best, fuller, cables, slack_mm=2000)
>>> top = max(filled.fills(), key=lambda f: f.fill_pct)
>>> f"{top.pathway}, tray tier {top.tier}: {top.fill_pct:.0f} % full, limit {top.limit_pct:.0f} %"
'Corridor 2 backbone tray, tray tier 2: 22 % full, limit 50 %'
>>> # The longest cable
>>> f"{max(r.length_mm for r in filled.routes.values()) / 1000:.1f} m"
'41.4 m'
>>> d = add_fills(floor_plan(fuller, clearances=False, problems=False), filled)
```

<!-- output: d as tray-fills.svg -->
![The hall with eight pods, its trays shaded by the share of their fill limit in use: up to a quarter along most rows, and up to a half where the cables gather at the corridors and in the upper cross tray](images/tray-fills.svg)

Each tray shows the tier nearest its limit, and `tray_tier` picks one. The fills are the ones the
[tray study](tray-study-file.md) finds, without its search for each way, so a whole hall takes
under a second instead of minutes. That is fast enough to compare many plans. The lengths take
each turn square, so they run a little long. For a plan you have chosen, `filled.study()` hands the
same cables to the tray study, which draws them and lets you move them. Name some cabinets to study
only their cables:

```pycon
>>> # Only the cables from one group of racks
>>> study = filled.study("P01-SPINE*")
>>> len(study.routes), len(filled.routes)
(40, 576)
```

A [rule file](layout-rules.md) judges `filled` as it does a study, so it can hold the fill, the longest
cord and the number of pods at once, and [a search](search-a-hall.md) can try hundreds of plans against
it. A plan with a row crossing gives its cables more than one way: study that one with the routing
engine.

Where an intersection is congested, [a cable bridge](cable-bridges.md) is an optional accessory that
keeps the flows apart. [Check that two MDAs' trunks run apart](diverse-trunks.md) shows which trays carry
both.

## Tell the corridors apart

An aisle runs along the rows. A corridor runs across them, or round them, and where it lies says what
kind it is: a **main** corridor has a backbone tray, a **side** corridor lies between two rows and has
none, a **middle** corridor is a side corridor with a door at its end, which makes it a way out to keep
clear, and a **perimeter** corridor lies along a wall.
[`planning.floor.corridors`](../reference/planning/floor/corridors.md) finds them from where things
stand, and names them on the plan:

```pycon
>>> from ictdesign.planning.floor.corridors import add_corridors, corridors
>>> # Each corridor, its kind and its width at the narrowest
>>> for c in corridors(fuller):
...     print(f"{c.name}: {c.kind}, {c.width_mm:,.0f} mm")
Corridor 1: main, 1,830 mm
Corridor 2: main, 1,830 mm
Side corridor 1: side, 1,830 mm
West perimeter corridor: perimeter, 1,200 mm
North perimeter corridor: perimeter, 2,804 mm
East perimeter corridor: perimeter, 3,710 mm
South perimeter corridor: perimeter, 4,732 mm
>>> d = add_corridors(floor_plan(fuller, clearances=False, problems=False), fuller)
```

<!-- output: d as kinds-of-corridor.svg -->
![The hall with eight pods and the name of each corridor: two main corridors under the backbone trays, a side corridor between the ends of the rows, and a perimeter corridor along each wall](images/kinds-of-corridor.svg)

`check_fronts` looks along each row for a cabinet whose front isn't by its tray's edge as it should be, so
that its cables can't drop straight down in front of it:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.planning.floor.corridors import check_fronts
>>> # Every cabinet is in line: nothing to say
>>> check_fronts(fuller)
[]
>>> # Push one 100 mm back from its tray
>>> back = 100 if fuller.racks[0].facing == "north" else -100
>>> moved = [replace(fuller.racks[0], y_mm=fuller.racks[0].y_mm + back), *fuller.racks[1:]]
>>> print(check_fronts(replace(fuller, racks=moved))[0].message)
MDA-A-01 in Row 13 stands 100 mm behind its place by the front edge of Row 13 tray: move it there, so that its cables go straight down its front.
```

## Measure the walk out and the open floor

[`planning.floor.walks`](../reference/planning/floor/walks.md) measures how far people walk from the
farthest place in the hall to the nearest door, square to the building and around everything that
stands on the floor. It works on any layout, not only one made here:

```pycon
>>> from ictdesign.planning.floor.walks import add_walk, walks
>>> # The longest walk to a door
>>> out = walks(fuller)
>>> f"{out.longest.length_m:.1f} m to the {out.longest.door}"
'37.7 m to the Way in'
>>> # If one door can't be used
>>> f"{out.without('Exit').longest.length_m:.1f} m with the exit blocked"
'73.4 m with the exit blocked'
>>> # An empty result: nobody is cut off
>>> out.cut_off
()
>>> d = add_walk(floor_plan(fuller, clearances=False, problems=False), out.longest)
```

<!-- output: d as longest-walk.svg -->
![The hall with eight pods and its longest walk dashed in orange: from the bottom wall under the left-hand rows, along the aisle and the west wall to the way in](images/longest-walk.svg)

`cut_off` names any racks that no walk reaches. People need a way 915 mm wide here; `way_mm` changes
it. A building code limits the longest walk by occupancy and sprinklers (IBC Table 1017.2), and the
architect says which limit applies.

[`open_floor`](../reference/planning/floor/open_floor.md) finds the largest rectangle that no rack,
working floor, column, corridor or door needs, for a lift or a staging area. This one is asked to be at
least 4 m each way:

```pycon
>>> from ictdesign.planning.floor.open_floor import open_floor
>>> # The largest open area, at least 4 m wide
>>> x0, y0, x1, y1 = open_floor(fuller, shortest_side_mm=4000)
>>> f"{(x1 - x0) / 1000:.1f} by {(y1 - y0) / 1000:.1f} m"
'7.2 by 6.4 m'
```

[A rule file](layout-rules.md#measure-something-new) can hold a limit or a goal for both.

## When nothing fits

The error says what stands in the way:

```pycon
>>> from ictdesign.planning.floor.rules import RuleError
>>> # Too many cabinets asked for, and it says why
>>> try:
...     pod_plans(rows[0], replace(racks, mda=200))
... except RuleError as e:
...     print(e)
No 1 or 2 lines beside the middle corridors have 200 positions for an MDA.
```

When the building has a second hall, [mirror the rows into it](mirror-a-hall.md) and deal the same pods
there: they come out as the mirror image, with the same names.

When the pods aren't all alike, [mix kinds of block in one hall](mixed-halls.md).
