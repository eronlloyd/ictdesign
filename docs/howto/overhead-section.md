---
index: 152
group: "Spaces and data halls"
summary: "a cut through a planned hall's row with every tray, busway, pipe, trapeze, light and closed aisle over it at its height, the clear height under them, and what runs into what."
---

# See what hangs over a row

A hall plan shows where the trays, busways and pipes run. It doesn't show whether they fit over each other,
or how much room is left above the cabinets. A section does.

[`planning.floor.overhead`](../reference/planning/floor/overhead.md) draws one from the layout itself, so
nothing is drawn by hand, and measures the clear height over every row and aisle of the hall.

## Fill the space over the rows

Start with the best layout for [the example hall](plan-a-hall.md) and put
[its busways](power-and-cooling.md) on it:

```pycon
>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.search import search
>>> from ictdesign.planning.power_cooling import RackLoad, open_places, power_and_cooling
>>> # Plan the example hall, with its power and cooling
>>> found = search(**example().request()).best
>>> loads = [RackLoad.of_system("*-GPU*", "dgx-gb200"), RackLoad.network("*")]
>>> hall = power_and_cooling(found.layout, loads, open_places(found.cabling.plan)).layout
```

Then [close the cold aisles](close-the-aisles.md), and run [two coolant pipes](services-over-a-row.md) over
Row 7:

```pycon
>>> from ictdesign.pathways.services import RowService, over_row
>>> from ictdesign.spaces.containment import close_aisles
>>> # Close the aisles, and hang things over one row
>>> hall = over_row(
...     close_aisles(hall, "cold"),
...     "Row 7",
...     [
...         RowService("coolant-supply", back_mm=800, elevation_mm=2350, size="dn100"),
...         RowService("coolant-return", back_mm=950, elevation_mm=2350, size="dn100"),
...     ],
... )
```

## Cut through a row

`overhead_section` cuts across the row you name, as far as the rows on both sides of it:

```pycon
>>> from ictdesign.planning.floor.overhead import overhead_section
>>> d = overhead_section(hall, row="Row 7")
```

<!-- output: d as overhead-section.svg -->
![Rows 3, 7 and 11 from the side: a tray on trapezes over each with four busways above it, two coolant pipes under the tray of Row 7, the closed cold aisle's roof, clear heights as dimensions, and tables of what is there and the clear heights](images/overhead-section.svg)

What the cut goes through is solid. What stands behind it is pale, up to `beyond_mm` back: here, the trapezes
that hold the trays and the busways. Each number is a line in the table below, with heights over the
finished floor. What a check finds is outlined in red; here it finds nothing.

Leave `row` out to cut the row with the most over it.

## Measure the clear heights

`clear_heights` finds what is lowest over each row, each aisle and the rest of the floor, over their whole
length and not only at the cut:

```pycon
>>> from ictdesign.planning.floor.overhead import clear_heights
>>> # Where there is the least room under them
>>> clear = clear_heights(hall)
>>> for c in sorted((c for c in clear if c.kind == "row"), key=lambda c: c.clear_mm)[:3]:
...     print(f"{c.place}: {c.clear_mm:g} mm under {c.lowest}")
Row 7: 258.7 mm under Trapeze under Row 7 coolant supply and return
Row 13: 608.7 mm under Trapeze under Row 13 tray
Row 14: 608.7 mm under Trapeze under Row 14 tray
```

Over a row it is measured from the top of the cabinets, because that is the room to lift a cable or a hose
into. Over an aisle it is measured from the floor. A trapeze counts too: its rods end below the tray.

## Check what runs into what

`check_overhead` runs the layout's own [height checks](hall-views.md), its checks of services, crossings and
[racking](hall-racking.md), and then tests the pairs that none of them does, such as a pipe against a light:

```pycon
>>> from ictdesign.planning.floor.overhead import check_overhead
>>> # An empty list: nothing runs into anything
>>> check_overhead(hall)
[]
```

Nothing does here. The planner places a row's tray and its busways separately, and their supports don't
always line up, so some trapezes hold the tray alone, under the busways. Where a rod of one would go up
through a busway, its strut is [wide enough to pass it](pathway-assemblies.md#trays-that-share-a-trapeze).

Now hang a light over Row 7, at the height of its pipes:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.spaces.floor import Keepout, rect
>>> # Put a light where the pipes are
>>> light = Keepout(
...     "Light 1", rect(20000, 5800, 1200, 300), kind="lighting", z_min_mm=2300, z_max_mm=2400
... )
>>> lit = replace(hall, floor=replace(hall.floor, keepouts=[*hall.floor.keepouts, light]))
>>> # Both pipes run into it
>>> for problem in check_overhead(lit):
...     print(problem)
error (overhead-clash): Row 7 coolant supply runs into Light 1.
error (overhead-clash): Row 7 coolant return runs into Light 1.
```

A trapeze in the way is a warning, because it can move. A run through a duct, a light or a pipe is an error.
`tray-access` warns of anything over a tray that leaves too little room to lay cables in it.

## Mark the cut on the plan

`section_across` gives the line it cuts along. It goes through the middle of a cabinet, clear of the
building's columns and through the rows across both aisles where it can. `floor_plan` marks it:

```pycon
>>> from ictdesign.planning.floor.overhead import section_across
>>> from ictdesign.spaces.floor import floor_plan
>>> # Mark on the plan where the section is cut
>>> line = section_across(hall, "Row 7", name="B")
>>> plan = floor_plan(hall, sections=[line], clearances=False, problems=False)
```

<!-- output: plan as overhead-section-plan.svg -->
![The example hall in plan, with section B marked across Rows 3, 7 and 11](images/overhead-section-plan.svg)

Any `SectionLine` will do in its place: `overhead_section(hall, line)` cuts there.

## Get it from the command

[`ictutils hall-plan`](plan-a-hall.md) writes the section of its best layout to `layout-1-overhead.svg` and
says in its notes what runs into what. With `--json`, `overhead` is the row with the least room over it.

## What it leaves out

- Pipes and DC busbars are shown without their hangers, which the layout doesn't hold.
- [Cameras and access points](hall-devices.md) are drawn, but not tested for clashes: their sizes aren't in the
  layout.
- Lights, sprinklers, ducts and beams are there only when the hall has them, as its keepouts or from its
  building model.
- [An expansion joint of the building](building-expansion-joints.md) is shown where the cut goes over it.
- It is a check of a plan. The trades still settle the overhead space in a shared model:
  [export the hall to IFC](ifc.md) for that.
