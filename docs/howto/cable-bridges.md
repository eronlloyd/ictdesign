---
index: 117
summary: "a plate in a cross fitting that keeps two busy flows of cable apart: its fill over and under, routing spools, a drawing to scale, and where a hall needs one."
---

# Keep crossing cables apart with a cable bridge

Where two trays cross, the cables that go straight on lie over each other in the middle of the
fitting, and get harder to trace and to pull out with every one added. A **cable bridge** is a plate
set into the cross fitting, on the same tray tier. One tray's cables pass over it and the other's run
under it. Those that turn on top go round **routing spools** and drop off the plate's curved edges.

[`pathways.bridges`](../reference/pathways/bridges.md) checks one, and proposes one where it is
worth having.

## Let it propose a bridge

Describe the fitting and what runs through it. A `Flow` joins two of the fitting's arms. The counts
here are made up:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.bridges import Cross, Flow, propose
>>> def cords(count):
...     return CableLine.custom(3.0, count, label="MPO cord", min_bend_radius_mm=30)
>>> cross = Cross("Row 3", row_width_mm=610, backbone_width_mm=762, depth_mm=152.4, radius_mm=305)
>>> flows = [
...     Flow("Row cords", cords(2400), "west", "east"),
...     Flow("Backbone cords", cords(3600), "north", "south"),
...     Flow("Turning cords", cords(600), "west", "south"),
... ]
>>> got = propose(cross, flows)
>>> got.reason
'Two flows cross in Row 3 and fill its middle 40.2%, where 25% or more calls for a bridge.'
>>> got.works, got.bridge.under_mm, [f.side for f in got.bridge.flows]
(True, 62, ['under', 'over', 'over'])
```

Without a plate, the fills of the two flows that cross add up in the middle. The 25 % is
[the target for a new tray](../reference/pathways/tray.md) in TIA-569 practice. Change it with
`busy_pct`. Cables that only turn can keep to their own corners, so they never call for a bridge.

## Draw it

[`pathways.bridge_views`](../reference/pathways/bridge_views.md) draws the bridge to scale, in plan and
in a section along each tray:

```pycon
>>> from ictdesign.pathways.bridge_views import drawing
>>> d = drawing(got.bridge)
```

<!-- output: d as cable-bridge.svg -->
![A plate across a cross fitting in plan, the row's cords dashed under it, the backbone's over it, and turning cords round a black spool at the corner; two sections show the plate's height, and a table each side's fill](images/cable-bridge.svg)

## Know what a plate doesn't do

A plate keeps cables apart. It doesn't make room for more. The two sides share the tray's depth, less
the plate, so each is fuller than the tray was:

```pycon
>>> [(f.place, f.fill_pct) for f in got.before]
[('west', 22.81), ('east', 18.25), ('north', 21.91), ('south', 25.56), ('middle', 40.16)]
>>> [(f.side, f.place, f.fill_pct) for f in got.after if f.fill_pct > 40]
[('over', 'south', 44.58), ('under', 'west', 44.86), ('under', 'east', 44.86)]
```

When a cross is too full for any plate, the best one comes back with what is wrong with it. Use a wider
fitting or another tray tier there. If your product lets the cables on top ride above the rails, give
the height they may take as `over_mm`:

```pycon
>>> full = [
...     Flow("Row cords", cords(6000), "west", "east"),
...     Flow("Backbone cords", cords(6000), "north", "south"),
... ]
>>> propose(cross, full).works, propose(cross, full, over_mm=120).works
(False, True)
```

## Check a bridge of your own

Give `Bridge` the plate and the spools you have in mind. The plate is 3 mm thick unless you say
otherwise: that is a placeholder, so take the sizes from your product's sheet. A spool has to be at least
as large as the largest of the least bend radii that turn round it:

```pycon
>>> from ictdesign.pathways.bridges import Bridge, Spool
>>> mine = Bridge(cross, got.bridge.flows, under_mm=62, spools=[Spool(-400, 325, 20)])
>>> for problem in mine.check():
...     print(problem)
error (bend): Turning cords turns from west to south round a spool of 20.0 mm radius: it needs at least 30.0 mm.
>>> mine.with_spools().check()
[]
```

It also checks each side's fill, that every cable and pulling head is low enough for its side, the
bend over the plate's edges, and that the spools fit in the fitting and leave the straight cables their
width.

## Find where a hall needs them

[`planning.floor.pod_bridges`](../reference/planning/floor/pod_bridges.md) goes through every crossing of
a [hall plan with its cables laid](pods-and-trays.md#fill-the-trays):

```pycon
>>> from ictdesign.planning.floor.pod_bridges import add_bridges, bridges
>>> from ictdesign.planning.floor.pod_cables import PodCable, cabling
>>> from ictdesign.planning.floor.pod_fit import fit_pods
>>> from ictdesign.planning.floor.pods import PodRacks
>>> from ictdesign.planning.floor.rows import Room, Spacing
>>> from ictdesign.routing.tray_study import TrayAssembly
>>> from ictdesign.spaces.floor import Floor, Layout, floor_plan, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
>>> racks = PodRacks(su=("NET", "R1", "R2", "R3"), sus=8, network=(("SPINE", 4),), mda=8, mdas=1)
>>> plan = fit_pods(Room(30_000, 26_000), sizes, racks).best
>>> hall = plan.place(
...     Layout(Floor("Hall", rect(0, 0, 30_000, 26_000), ceiling_mm=4000)),
...     Rack(rack_type("generic-cabinet-42u-600x1070")),
... )
>>> cord = TrayAssembly("MPO cord", cords(1))
>>> laid = cabling(
...     plan,
...     hall,
...     [
...         PodCable(cord, "R*", "R*", 9),
...         PodCable(cord, "NET", "MDA-A-*", 18, within="hall"),
...     ],
... )
>>> found = bridges(laid)
>>> for b in found:
...     print(b.name, b.proposal.before[-1].fill_pct, b.proposal.works)
Corridor 1 at Rows 9 and 10 35.83 True
Corridor 1 at Rows 5 and 6 28.82 True
Corridor 1 at Rows 11 and 12 28.82 True
>>> d = add_bridges(floor_plan(laid.layout, clearances=False, problems=False), found)
```

<!-- output: d as cable-bridges-in-a-hall.svg -->
![A small hall of rows either side of one corridor, with numbered marks where three rows cross the backbone tray](images/cable-bridges-in-a-hall.svg)

Each `proposal.bridge` can be drawn as above.
