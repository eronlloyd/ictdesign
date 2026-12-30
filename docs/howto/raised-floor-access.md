---
index: 137
group: "Spaces and data halls"
summary: "get heavy racks from the door to their place over a raised floor: which panels they cross and how often, which of those have to be stronger, a ramp where the door opens at the slab, and a tile grid that starts where walls, columns and doors cut the fewest panels."
---

# Bring racks in over a raised floor

A heavy rack is hardest on a raised floor while it rolls in: one wheel can carry half of it. This
recipe follows ten GPU cabinets from the dock door to their places, finds the panels their wheels
cross and lays stronger ones only there. It uses
[`spaces.raised_floor_access`](../reference/spaces/raised_floor_access.md) with the floor of
[Frame a raised floor and check its loads](raised-floor.md) and the ways of
[Check equipment routes](equipment-routes.md).

The floor's maker and the structural engineer decide what a floor may carry. Use the results to know
what to ask them.

## Start the tiles where they suit the room

The hall is 14.7 m by 9.3 m, with a building column and a dock door in its west wall. Its floor is
300 mm over the slab:

```pycon
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, PlacedRack, RackGroup, Structure, rect
>>> from ictdesign.spaces.raised_floor import RaisedFloor
>>> from ictdesign.spaces.raised_floor_access import fit_grid
>>> # A room with a dock door and a column
>>> door = Keepout("Dock", rect(0, 1500, 100, 1800), "door", 0, 2500)
>>> column = Keepout("C1", rect(7000, 4500, 500, 500), "column")
>>> hall = Floor(
...     "Hall 1",
...     rect(0, 0, 14_700, 9300),
...     [door, column],
...     Structure(raised_floor_mm=300, tile_mm=600),
...     ceiling_mm=3500,
... )
>>> # Lay the tiles from the corner: how many must be cut?
>>> plain = RaisedFloor.of(Layout(hall))
>>> sum(t.cut for t in plain.tiles)
44
>>> # Shift the grid, so that no cut tile lies at the door
>>> fit = fit_grid(plain, doors=[(0, 1500, 100, 3300)])
>>> fit.cut, fit.cut_at_doors, fit.narrowest_mm
(42, 0, 300)
>>> fit.floor.grid.origin_mm
(0, -300)
```

The room is half a tile over both ways, so a row and a column of tiles are always cut. `fit_grid`
puts the cut row at the wall where the building column then cuts two tiles, not four, and keeps cut
tiles out of the doorway. It also avoids strips narrower than 150 mm, which are hard to cut and to
hold. A floor that is already there keeps its grid.

## Put a ramp inside the door

The door opens at the slab. A ramp of 1:12, as the ADA standards and IBM's site guide have it, takes
12 mm of floor for each 1 mm it rises, after a level landing at the door:

```pycon
>>> from ictdesign.spaces.raised_floor_access import ramp_at, with_ramps
>>> # A ramp up from the dock
>>> ramp = ramp_at(fit.floor, "Dock", (0, 1500, 100, 3300))
>>> ramp.length_mm, ramp.problems(fit.floor)
(5400.0, [])
>>> # The tiles it takes the place of
>>> floor = with_ramps(fit.floor, [ramp])
>>> len(fit.floor.tiles) - len(floor.tiles)
27
```

That is 27 tiles of the room for a floor only 300 mm high. Under a 600 mm floor the same door needs
over 8.7 m, and `problems` says when the room is too short. The ramp then has to go outside the room,
or a lift takes its place. No ramp is needed where the slab is set down and the floor is level with
the corridor.

The landing is a little longer than it has to be, so that the ramp ends on a tile line and no panel
at its top is cut.

## Follow the cabinets in

Two rows of five cabinets face away from each other. The ramp's `rails` go in the layout too, so that
a route goes up the ramp and doesn't turn on it:

```pycon
>>> from ictdesign.planning.floor.equipment import Load, equipment_routes
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # Two rows of racks
>>> kind = rack_type("generic-cabinet-42u-600x1070")
>>> racks = [
...     PlacedRack(
...         Rack(kind, name=f"R{n}-{i + 1}"),
...         9000 + 600 * i,
...         y_mm,
...         facing,
...         RackGroup(f"row-{n}", f"Row {n}"),
...     )
...     for n, y_mm, facing in ((1, 3900, "north"), (2, 6200, "south"))
...     for i in range(5)
... ]
>>> # Keep clear of the ramp's sides
>>> hall.keepouts.extend(ramp.rails())
>>> layout = Layout(hall, racks=racks)
>>> # The heaviest cabinet, and its longest way in
>>> cabinet = Load("GPU cabinet", 1200, 600, 2300, 1470, side_mm=100)
>>> routes = equipment_routes(layout, cabinet, "Dock")
>>> routes.longest.rack, round(routes.longest.length_m, 1)
('R2-5', 17.0)
```

Each route becomes a `Way` that ends in its cabinet's place. Every tile the cabinet passes over
counts, since a wheel may be anywhere under it, and each cabinet rolls over a tile twice, with its
front wheels and its rear ones:

```pycon
>>> from ictdesign.spaces.raised_floor_access import Way, access_plan, check_way_in
>>> # The way to each place
>>> ways = [Way(routes.to_rack(r).points, r.box_mm) for r in racks]
>>> found = check_way_in(floor, cabinet, ways)
>>> # The tiles rolled over, and how often at most
>>> len(floor.tiles), len(found.passes), len(found.weak), max(found.passes.values())
(373, 81, 81, 20)
>>> # What the panels can't take
>>> for problem in found.problems:
...     print(problem.message)
GPU cabinet: one wheel may carry 7.21 kN (1,620 lb), over the 4.45 kN (1,000 lb) the panel takes for up to 10 passes, at 75 tiles on the way (AM04, AN04, AO04, AP05 and 71 more).
GPU cabinet: one wheel may carry 7.21 kN (1,620 lb), over the 3.56 kN (800 lb) the panel takes for up to 10,000 passes, at 6 tiles on the way (AJ05, AK05, AL05, AM05 and 2 more).
>>> d = access_plan(floor, found, [ramp], places=[r.box_mm for r in racks], title="The way in")
```

<!-- output: d as raised-floor-way-in.svg -->
![The hall's floor in plan: a ramp from the door on the left, dashed ways from its top to two rows of five cabinets, and the 81 tiles on those ways in red](images/raised-floor-way-in.svg)

About a fifth of the floor is on the way in, so the rest can stay as it is.

A panel's higher rating holds for ten passes, which is five cabinets. All ten cross the panels at the
head of the ramp, so only the lower rating counts there. It is for 10,000 passes, the next number
makers test: ask them about one in between.

## Lay stronger panels only there

`strengthen` lays the lightest rated panel that takes the wheel as often as it comes by. Name another
panel to use the one your floor's maker has:

```pycon
>>> # Use stronger panels along the way
>>> strong = found.strengthen()
>>> for part, count in strong.parts()[:2]:
...     print(count, part)
292 Steel panel filled with concrete, 1,250 lb
81 Steel panel filled with concrete, 2,500 lb
>>> # Check again, and nothing is wrong
>>> again = check_way_in(strong, cabinet, ways)
>>> again.problems
()
>>> d = access_plan(strong, again, [ramp], places=[r.box_mm for r in racks], title="Stronger panels")
```

<!-- output: d as raised-floor-way-strong.svg -->
![The same floor with the 81 tiles in green, laid with stronger panels, and the rest as it was](images/raised-floor-way-strong.svg)

The other way is to lay plates over the panels for the move. They aren't in this check, so ask the
floor's maker which ones to use.

## Learn more

- [Frame a raised floor and check its loads](raised-floor.md): what the cabinets put on the panels
  and pedestals once they stand.
- [Check equipment routes](equipment-routes.md): doors, heights and turns on the way.
- [Fit rows of cabinets around a room's columns](rows-around-columns.md).
- [Put a hall plan on a raised floor](raised-floor-hall.md): these checks on a planned hall.
- [Fit a cage onto an existing raised floor](raised-floor-retrofit.md): all of these checks on one job, in the
  order of the work.
