# The hall and its cable routes

Twelve racks fit in a small room, but their order decides how long 508 fiber cords are and how full
the trays get. This page lays out a hall for one scalable unit, tries two arrangements, routes every
cord through the trays and picks one.

## The room and the rows

The hall is this guide's own: 9.6 × 8.4 m, with two rows of six cabinets standing back to back over
a contained hot aisle. Trays run above each row and cross between them. The order of the racks and
the place of the cross tray are what we want to compare, so they are the function's arguments. The
compute and network racks hold their equipment for the compute fabric, so its weight counts against
the floor, which is rated here at 12 kN/m²:

```pycon
>>> from ictdesign.spaces.clearances import clearance
>>> from ictdesign.spaces.floor import (
...     Floor,
...     Grid,
...     Layout,
...     Pathway,
...     RackGroup,
...     RackRole,
...     Structure,
...     rect,
... )
>>> from ictdesign.spaces.hall import Containment
>>> from ictdesign.spaces.racks import Device, Rack, RackType, device_type
>>> cabinet = RackType(
...     "Cabinet, 48U, 800 × 1200 mm",
...     48,
...     outer_width_mm=800,
...     outer_height_mm=2286,
...     outer_depth_mm=1200,
...     mounting_depth_mm=1000,
...     weight_kg=158,
...     max_weight_kg=1500,
... )
>>> # Fill a cabinet by the first two letters of its name
>>> def rack(name):
...     units = {"CR": (3, 11, 22, 30), "NR": range(38, 44)}.get(name[:2], ())
...     units = units[:3] if name == "CR-08" else units  # the fabric manager took its fourth
...     kind = device_type("nvidia-dgx-h100" if name[:2] == "CR" else "nvidia-qm9700")
...     return Rack(cabinet, [Device(kind, unit) for unit in units], name=name)
>>> roles = {
...     "CR": RackRole("compute", "Compute", "#6250d6"),
...     "NR": RackRole("network", "Network", "#1baf7a"),
...     "MR": RackRole("management", "Management", "#2a78d6"),
...     "SR": RackRole("storage", "Storage", "#eda100"),
... }
>>> # The same hall for any order of cabinets, so two can be compared
>>> def suite(row_a, row_b, cross_x_mm):
...     outline = rect(0, 0, 9600, 8400)
...     floor = Floor("SU-1", outline, ceiling_mm=4500, grids=(Grid(),), structure=Structure(12.0))
...     hall = Layout(floor, name="SU-1")
...     rows = (("A", row_a, 2400, "north"), ("B", row_b, 4800, "south"))
...     for row, names, y, facing in rows:
...         group = RackGroup(f"row-{row.lower()}", row)
...         for i, name in enumerate(names.split()):
...             hall.place(
...                 rack(name),
...                 2400 + 800 * i,
...                 y,
...                 facing=facing,
...                 group=group,
...                 role=roles[name[:2]],
...                 clearance=clearance("generic-cold-aisle"),
...             )
...         hall.pathways.append(Pathway(f"Tray {row}", ((2400, y + 600), (9300, y + 600)), 600))
...     hall.pathways.append(Pathway("Cross", ((cross_x_mm, 5400), (cross_x_mm, 300)), 600))
...     # Close the aisle between the two rows as a hot aisle
...     hall.containment = [Containment("row-a", "row-b", "hot")]
...     return hall
```

The first arrangement puts the network racks at the end of their rows, where people often leave
them. The second puts them in the middle:

```pycon
>>> # Network racks at the end of each row, or in the middle
>>> end = suite("CR-01 CR-02 CR-03 CR-04 NR-01 MR-01", "CR-05 CR-06 CR-07 CR-08 NR-02 SR-01", 6000)
>>> middle = suite("CR-01 CR-02 NR-01 MR-01 CR-03 CR-04", "CR-05 CR-06 NR-02 SR-01 CR-07 CR-08", 4400)
>>> end.check(), middle.check()
([], [])
```

No problems in either: every cabinet has its clearance and nothing overlaps.

## Every cord

The eight leaves are split between the two network racks, rails 1 to 4 in one and 5 to 8 in the
other, and so are the four spines. Each compute rack sends 16 cords to each network rack, and rack
8, with three nodes, sends 12. Half of the leaf-to-spine cords also cross from one network rack to
the other. The cord is 3 mm thick and weighs 9 g a meter:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.routing import Cable, route_cables
>>> # One bundle of cords, with 3 m of slack on each
>>> def cords(name, a, b, count):
...     return Cable(name, a, b, CableLine("MPO cord", 3.0, count, 0.009), slack_m=3)
>>> # Four cords from each node: two to each network rack
>>> cables = [
...     cords(f"CR-0{n} to NR-0{m}", f"CR-0{n}", f"NR-0{m}", 12 if n == 8 else 16)
...     for n in range(1, 9)
...     for m in (1, 2)
... ]
>>> cables += [cords(f"UFM to NR-0{m}", "MR-01", f"NR-0{m}", 2) for m in (1, 2)]
>>> cables.append(cords("NR-01 to NR-02", "NR-01", "NR-02", 128))
>>> sum(c.line.count for c in cables)
380
```

That is the 252 cords to the leaves and the 128 that cross. The other 128 leaf-to-spine cords stay
inside their rack.

## Compare the two

`route_cables` finds each group's shortest way through the trays, with 3 m of slack for the two
ends:

```pycon
>>> # Route the same cords through both halls
>>> for name, hall in (("end", end), ("middle", middle)):
...     plan = route_cables(hall, cables)
...     longest = max(c.length_m for c in plan.cables)
...     total = sum(c.length_m * c.cable.line.count for c in plan.cables)
...     fullest = max(s.fill_pct for s in plan.segments)
...     print(
...         f"{name:6} longest {longest:.1f} m, all cords {total:,.0f} m, fullest tray {fullest:.1f} %"
...     )
end    longest 12.8 m, all cords 3,906 m, fullest tray 3.0 %
middle longest 12.0 m, all cords 3,791 m, fullest tray 3.0 %
```

In the middle, the network racks take cords from both sides, so the cords are shorter. In a room
this small the gain is only a few percent, and either would do. In a row of twenty racks it is many
meters, and the optics allow only 50, so the habit is worth having.

## The plan

The chosen hall, drawn with its dimensions. The trays are left out here because they are above the
racks, and shown on the next drawing. The door is a 1.2 m leaf that swings out, wide enough for a
crated node on its lift:

```pycon
>>> from ictdesign.spaces.floor import floor_plan
>>> from ictdesign.spaces.walls import WallOpening, plan_shapes, walls
>>> # Take the trays off the plan while it is drawn, then put them back
>>> trays, middle.pathways = middle.pathways, []
>>> d = floor_plan(middle, dimensions=True, title="SU-1: one H100 scalable unit")
>>> door = WallOpening(4, width_mm=1200, height_mm=2400, name="Door 1", swing="out", hinge="start")
>>> _ = d.add(*plan_shapes(walls(middle.floor.outline), [door]))
>>> middle.pathways = trays
```

<!-- output: d as hall-plan.svg -->
![Floor plan of the hall: rows A and B of six cabinets each, the network racks third in their rows, over a contained hot aisle of 1.2 m, with cold aisles outside them, a door in the west wall and every dimension](images/hall-plan.svg)

Row A from its cold aisle, with the network rack third from the end. Its six switches are four
leaves and two spines, near the tray that their cords come from:

```pycon
>>> from ictdesign.spaces.hall import row_elevation
>>> # One row seen from the front, and later cut across both
>>> d = row_elevation(middle, "row-a", title="Row A, front", drops=False)
```

<!-- output: d as row-elevation.svg -->
![Front elevation of row A: two compute racks of four DGX H100, the network rack with six switches near its top, the management rack and two more compute racks, with the tray above](images/row-elevation.svg)

## The trays, shaded by fill

`fill_plan` shades every stretch of tray by how full it is with the compute fabric's cords:

```pycon
>>> from ictdesign.pathways.routing import fill_plan
>>> # How full each stretch of tray is
>>> plan = route_cables(middle, cables)
>>> d = fill_plan(middle, plan, title="SU-1: tray fill, compute fabric")
>>> for s in plan.segments:
...     print(f"{s.key}: {s.count} cords, {s.fill_pct:.1f} %, {s.status}")
pathway:Tray A:1:1: 32 cords, 0.4 %, ok
pathway:Tray A:1:2: 64 cords, 0.8 %, ok
pathway:Tray B:1:1: 32 cords, 0.4 %, ok
pathway:Tray B:1:2: 56 cords, 0.7 %, ok
pathway:Cross:1:1: 254 cords, 3.0 %, ok
```

<!-- output: d as tray-fill.svg -->
![The same hall with its trays over the racks shaded by fill: the row trays fill toward the network racks, and the cross tray between the two network racks is the fullest](images/tray-fill.svg)

The usual practice is to fill a new tray to no more than a quarter, and this is far below it: fiber
cords are thin. The 600 mm trays leave room for the storage and in-band cords, copper, and the cords
of the SUs to come. For this SU alone, narrower ones would do. Both the row trays and the cross tray
run on past the racks, east and north, to meet the trays of the hall around them.

The plan numbers five warnings, one for each rack that stands under or next to a place where the
cross tray meets a row tray:

```pycon
>>> [(p.kind, p.severity) for p in plan.problems]  # doctest: +NORMALIZE_WHITESPACE
[('drop', 'warning'), ('drop', 'warning'), ('drop', 'warning'), ('drop', 'warning'),
 ('drop', 'warning')]
```

Cords drop straight out of the cross tray there, and nothing yet carries them over the tray's edge.
The largest bundles are at the two network racks. Put a *waterfall*, a curved lip that keeps the
cords from bending too sharply, over each of the five.

## The section

Cut across both rows, the hall shows the heights that have to agree:

```pycon
>>> from ictdesign.spaces.hall import SectionLine, section
>>> # Cut the hall across both rows
>>> d = section(middle, SectionLine("A", (2800, 1200), (2800, 7200)))
```

<!-- output: d as hall-section.svg -->
![Section across the two rows: cabinets 2,286 mm high either side of the contained hot aisle, a tray at 2,700 mm over each row, and the ceiling at 4,500 mm](images/hall-section.svg)

The space above the trays is for power busways, sprinklers, lighting and the return air, each with
its own clearances. The next page takes the lengths found here to choose the [optics and
cords](cabling.md).

## Sources

The cord's diameter and weight, and the 50 m limit, are from NVIDIA's [data center design guide for
DGX
H100](https://docs.nvidia.com/dgx-superpod/design-guides/dgx-superpod-data-center-design-h100/latest/planning.html).
The aisle clearance is a row of [`clearances.toml`](../../../reference/data/clearances.md), and the
initial tray fill is TIA-569 and BICSI practice, pending validation in the library. To go further,
see [Lay out a data hall](../../../howto/floor-plan.md) and [Route cables through a data hall's
trays](../../../howto/tray-routing.md).

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
