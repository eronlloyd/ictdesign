---
index: 404
group: "Pathways"
summary: "power, DC busbars, coolant pipes and telecom tray placed over a row wherever the design wants them, each joined to an opening in every cabinet's roof, and the racking checked under all of it."
---

# Bring power, coolant and data to every cabinet

A row of liquid-cooled cabinets has more over it than a tray: a busway or a DC busbar, a pipe that
brings coolant and one that takes it back. They compete for the same half meter, and each has to end at an
opening in every cabinet's roof.

[`pathways.services`](../reference/pathways/services.md) places them.
[`pathways.connections`](../reference/pathways/connections.md) finds the way from each one to each cabinet.

## Say what runs over the row

Start with a row of four cabinets:

```pycon
>>> from ictdesign.spaces.floor import Floor, Layout, PlacedRack, RackGroup, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # A row of cabinets
>>> cabinet = rack_type("generic-cabinet-42u-600x1070")
>>> row = RackGroup("row-1", "Row 1")
>>> racks = [
...     PlacedRack(Rack(cabinet, name=f"A{n}"), 1400 + 600 * n, 1500, "south", row) for n in range(1, 5)
... ]
>>> # The room, with nothing overhead yet
>>> room = Layout(Floor("Hall", rect(0, 0, 6400, 4200), ceiling_mm=4000), racks=racks)
```

Give each service its distance behind the front of the cabinets and the height of its underside. Neither is
fixed by the library, so power can run at the rear in one design and over the front in the next:

```pycon
>>> from ictdesign.pathways.services import RowService, check_services, over_row
>>> # Hang the services over the row
>>> room = over_row(
...     room,
...     "Row 1",
...     [
...         RowService("telecom-tray", back_mm=300, elevation_mm=3000, size="generic:ladder-18x4"),
...         RowService("dc-busbar", back_mm=560, elevation_mm=2600),
...         RowService("coolant-supply", back_mm=740, elevation_mm=2600, size="dn100"),
...         RowService("coolant-return", back_mm=900, elevation_mm=2600, size="dn100"),
...     ],
... )
>>> # An empty list: nothing is in the way
>>> check_services(room)
[]
```

`check_services` finds services that run into each other, leave no room for a hand between them, or put a
pipe over power or telecom with no drip pan:

```pycon
>>> from dataclasses import replace
>>> # Put the coolant pipe straight over the busbar
>>> bar, supply, back = room.service_runs
>>> # Then check again
>>> wet = replace(room, service_runs=[bar, replace(supply, points=bar.points, elevation_mm=2860)])
>>> for p in check_services(wet):
...     print(p.message)
Row 1 coolant supply runs over Row 1 DC busbar with no drip pan.
```

Pipe and busway sizes are in [`data/row_services.toml`](../reference/data/row_services.md) and
[`data/busway.toml`](../reference/data/busway.md). The DC busbar's size is a stand-in, because no data sheet
with sizes for one was found.

## Join each one to the cabinets

A cabinet's openings are part of its rack type. The generic cabinets have one in each corner of the roof:

```pycon
>>> # The openings in the cabinet's roof, and what may use them
>>> for o in cabinet.openings:
...     print(f"{o.name}: {o.width_mm:g} x {o.depth_mm:g} mm, for {', '.join(o.takes)}")
front left: 100 x 225 mm, for telecom, power, coolant
front right: 100 x 225 mm, for telecom, power, coolant
rear left: 100 x 225 mm, for telecom, power, coolant
rear right: 100 x 225 mm, for telecom, power, coolant
```

`connect` routes a hose or a whip from every service to an opening in every cabinet under it. These cabinets
have no vertical cable managers, so the telecom cables flow over the front instead. Each
bends no tighter than it may, goes round trays, pipes and beams, and stays over its own cabinet:

```pycon
>>> from ictdesign.pathways.connections import check_connections, connect
>>> # Connect every service to every cabinet
>>> room = connect(room)
>>> # The first few, with their length
>>> for c in room.connections[:4]:
...     print(f"{c.run} into {c.rack}, {c.opening}: {c.length_mm / 1000:.2f} m")
Row 1 coolant supply into A1, rear left: 0.69 m
Row 1 coolant return into A1, rear left: 0.66 m
Row 1 DC busbar into A1, rear right: 0.82 m
Row 1 telecom tray into A1, over the front: 1.48 m
>>> # An empty list: every connection fits
>>> check_connections(room)
[]
```

Coolant, power and telecom get openings of their own while there are enough.

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> # Make a 3D model
>>> model = ifc_model(room)
>>> # Leave the room's shape out, to see inside
>>> model.spaces = []
>>> # Look at it from the back
>>> d = model_view(model, azimuth_deg=215, elevation_deg=28, labels=False)
```

<!-- output: d as services-over-a-row.svg -->
![Four cabinets from the rear with a tray, a busbar and two pipes over them; a black whip, a blue and a light blue hose come down into openings in each roof, and a bundle of cables goes over the front](images/services-over-a-row.svg)

The hose, whip and bundle sizes are stand-ins too. Give yours as `links`. What doesn't fit is told:

```pycon
>>> from ictdesign.pathways.connections import Link
>>> # Try a pipe that is too thick
>>> big = connect(room, links={"coolant": Link(od_mm=110, bend_radius_mm=440)})
>>> for p in check_connections(big)[:2]:
...     print(p.message)
No way was found from Row 1 coolant supply into A1: something is in the way, or its bends have no room.
No way was found from Row 1 coolant return into A1: something is in the way, or its bends have no room.
```

## Say where the cables go in

Give a cabinet vertical cable managers and the telecom goes to them, shared evenly between the two.
[`with_managers`](../reference/spaces/racks.md) adds a pair inside the cabinet, under the roof openings, or
`outside` at its sides. The Open Rack V3 has a cable zone at each side of its front already:

```pycon
>>> # This open rack has cable managers on its sides
>>> open_rack = rack_type("ocp-orv3-44ou")
>>> for m in open_rack.managers:
...     print(f"{m.name}: {m.width_mm:g} x {m.depth_mm:g} mm")
front left manager: 28.3 x 110 mm
front right manager: 28.3 x 110 mm
>>> # A row of them
>>> four = Layout(
...     Floor("Hall", rect(0, 0, 6400, 4200), ceiling_mm=4000),
...     racks=[
...         PlacedRack(Rack(open_rack, name=f"A{n}"), 1400 + 600 * n, 1500, "south", row)
...         for n in range(1, 5)
...     ],
... )
>>> # The same services, connected
>>> four = connect(
...     over_row(
...         four,
...         "Row 1",
...         [
...             RowService("telecom-tray", back_mm=300, elevation_mm=3000, size="generic:ladder-18x4"),
...             RowService("dc-busbar", back_mm=560, elevation_mm=2600),
...         ],
...     )
... )
>>> # Now the cables go into the managers
>>> for c in four.connections[:3]:
...     print(f"{c.name}, {c.opening}, {c.od_mm:g} mm")
Row 1 DC busbar to A1, rear left, 32 mm
Row 1 telecom tray to A1, front left, 25.5 mm
Row 1 telecom tray to A1, bundle 2, front right, 25.5 mm
>>> # An empty list: every connection fits
>>> check_connections(four)
[]
>>> # Look at it from the front
>>> model = ifc_model(four)
>>> model.spaces = []
>>> racks_from_the_front = model_view(model, azimuth_deg=30, elevation_deg=25, labels=False)
```

<!-- output: racks_from_the_front as services-open-rack.svg -->
![Four Open Racks from the front, with a thin bundle of cables going down into an opening at the left and the right of each](images/services-open-rack.svg)

With no vertical managers, the cables come down the front in one bundle for each horizontal manager in the
rack, at the left and the right by turns. The zone's area is Open Rack's; the sizes of its openings are
estimates, noted in [`data/racks.toml`](../reference/data/racks.md).

## Check the racking under all of it

When [racking](pod-racking.md) carries the trays, it carries these as well. `check_racking` adds each at its
own weight, a pipe full of coolant:

```pycon
>>> from ictdesign.pathways.racking import check_racking, put_up
>>> from ictdesign.supports.racking import Racking
>>> # A steel frame standing over the row
>>> steel = Racking("Row 1", (1900, 4500), (1450, 2620), (2600, 3000), plate_mm=(101.6, 250))
>>> # Is it strong enough?
>>> [(_, result)] = check_racking(put_up(room, steel))
>>> # Empty: no problems
>>> result.problems
()
>>> # The most weight on one post, in kg
>>> max(p.down_kg for p in result.posts)
200.4
```

[Power and cooling](power-and-cooling.md) works out how much of each a hall needs.
[See what hangs over a row](overhead-section.md) cuts through it all and gives the clear height left.
