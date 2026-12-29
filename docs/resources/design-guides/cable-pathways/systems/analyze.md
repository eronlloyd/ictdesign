# Analyze a system

The room from [Build a system](build.md), with its two systems:

```pycon
>>> from ictdesign.pathways import systems
>>> from ictdesign.pathways.arrays import conduit_array
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # The hall from the last page: a duct, three cabinets, three trays and three conduits
>>> duct = Keepout("Supply duct", rect(5000, 0, 700, 5000), "duct", 2950, 3350)
>>> room = Floor("North end", rect(0, 0, 12000, 5000), ceiling_mm=3900, keepouts=[duct])
>>> hall = Layout(room)
>>> cabinet = rack_type("generic-cabinet-42u-600x1070")
>>> for name, x, y in (("MDA", 700, 182), ("A1", 2700, 3700), ("B1", 7700, 3700)):
...     _ = hall.place(Rack(cabinet, name=name), x, y)
>>> def tray(name, *points):
...     return Pathway(name, points, 304.8, 2700, product="generic:ladder-12x4")
>>> def conduit(name, *points):
...     return Pathway(name, points, 55.8, 3100, product="conduit:emt-53")
>>> hall.pathways += [
...     tray("Main", (500, 1000), (11500, 1000)),
...     tray("Tray 12", (8000, 1000), (8000, 4500)),
...     tray("Tray 9", (3000, 1000), (3000, 4500)),
... ]
>>> first = conduit("C", (500, 1700), (10500, 1700), (10500, 4500))
>>> hall.pathways += conduit_array(first, columns=3, rows=1, spacing_mm=120)
>>> trays = systems.create(hall, "Trays", connected_to="Main")
>>> _ = trays.rename_pathways(trays.branch_names())
>>> backbone = systems.create(hall, "Backbone", ["C-A1", "C-A2", "C-A3"])
```

## Bends

Ask one conduit for its total, or for each bend:

```pycon
>>> from ictdesign.pathways.bends import bends, total_bend_deg
>>> # One number for the whole run, then each bend on its own
>>> total_bend_deg(hall, "C-A1")
90.0
>>> for bend in bends(hall, "C-A1"):
...     print(f"{bend.number}: {bend.turn_deg:g} {bend.way} at {bend.at[0]:.0f}, {bend.at[1]:.0f}")
1: 90 right at 10500, 1700
```

A system with no branches has the same two methods, and they take a start and an end, so you can count between any two points.
[Add up the bends of a conduit run](../../../../howto/total-bend.md) shows it with climbs.

## Pulls

What limits a conduit is the bends and the length **between pull points**. `pulls` finds the pull points and checks each section:

```pycon
>>> # A pull runs from box to box, or from end to end
>>> for pull in backbone.pulls():
...     print(f"{pull.start}: {pull.bends_deg:g} degrees, {pull.length_m:.1f} m, {pull.status}")
C-A1 start: 90 degrees, 12.8 m, ok
C-A2 start: 90 degrees, 12.6 m, ok
C-A3 start: 90 degrees, 12.3 m, ok
```

## Tension

Give the cables, and it works out how hard each pull is, from both ends:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> # The tension from either end, and the better end to feed from
>>> for pull in backbone.pull_tensions([CableLine.of("cat6a", 6)]):
...     n = pull.result
...     print(
...         f"{pull.section.start}: {n.forward_tension_n:.0f} N or {n.backward_tension_n:.0f} N, "
...         f"feed from {pull.feed_from}"
...     )
C-A1 start: 25 N or 18 N, feed from C-A1 end
C-A2 start: 24 N or 18 N, feed from C-A2 end
C-A3 start: 24 N or 17 N, feed from C-A3 end
```

The second is lower, though the conduit is the same. A bend multiplies the tension the cable already has, so feed from the
end nearest the bends.

## Fill

Route the real cables, and each stretch of tray knows how many it holds:

```pycon
>>> from ictdesign.pathways.routing import Cable, fill_plan, route_cables
>>> # Route two bundles from cabinet to cabinet, through whatever trays join them
>>> cables = route_cables(
...     hall,
...     [
...         Cable("Copper A", "MDA", "A1", CableLine.of("cat6a", 144)),
...         Cable("Copper B", "MDA", "B1", CableLine.of("cat6a", 96)),
...     ],
... )
>>> # Each stretch of tray, with its cables and fill
>>> for tray in cables.segments:
...     print(f"{tray.key}: {tray.count} cables, {tray.fill_pct:.0f} % full, {tray.status}")
pathway:Main:1:1: 240 cables, 35 % full, dense
pathway:Main:1:2: 96 cables, 14 % full, ok
pathway:Main-B2:1: 96 cables, 14 % full, ok
pathway:Main-B1:1: 144 cables, 21 % full, ok
>>> for problem in cables.problems:
...     print(problem)
warning (dense-fill): Main (pathway:Main:1:1) is 35.3 % full from 0.5 to 2.04 m along it, over the 25 % kept for the initial installation (TIA-569 / BICSI practice): route some of its 240 cables another way or use a wider tray.
>>> from ictdesign.draw.styles import StyleSheet, apply_style
>>> # Hide the usual tags, so the fill labels have room
>>> no_tags = StyleSheet("No tags", clear_labels=("pathways/labels",))
>>> plan = apply_style(fill_plan(hall, cables), no_tags)
```

<!-- output: plan as analyze-fill.svg -->
![A plan with each stretch of tray colored by how full it is and the cables' routes drawn along it](images/analyze-fill.svg)

## Review everything at once

`route` wraps a system, or any pathways you name, and `review` runs every check that applies to them: supports, loads, clashes,
bends, bonding and more. Each finding names the parts and says what to do:

```pycon
>>> from ictdesign.pathways.review import route
>>> # The review finds what is too close and what has too many bends
>>> for finding in route(hall, "Backbone").review():
...     print(finding.problem)
error (conduit-obstructed): C-A1 runs through Supply duct (duct): go around, over or under it.
error (conduit-obstructed): C-A2 runs through Supply duct (duct): go around, over or under it.
error (conduit-obstructed): C-A3 runs through Supply duct (duct): go around, over or under it.
```

The three conduits run straight through the duct. On a plan they only cross it.

## Put the answers in a table

`attributes` gives every part a row with what is known about it, so you can ask your own questions:

```pycon
>>> from ictdesign.spaces.attributes import attributes, where
>>> # Every part as a row of values, to ask questions of
>>> table = attributes(hall, cables=cables)
>>> # Tray stretches more than 25 % full
>>> where(table, "part = 'segment' and fill_pct > 25")
['pathway:Main:1', 'pathway:Main:1:1']
>>> # Total length of the conduits
>>> sum(
...     row["length_m"]
...     for row in table.values()
...     if row["part"] == "pathway" and row["carrier"] == "conduit"
... )
37.68
```

[Change it](change.md) comes next, and takes the conduits under the duct.

---

Sources: [`pathways.pull_status`](../../../../reference/pathways/pull_status.md) and [`pathways.tray`](../../../../reference/pathways/tray.md) for the limits. The example is made up. Its limits are defaults
and still to be validated: check them against the code and the standard your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
