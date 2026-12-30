---
index: 144
group: "Spaces and data halls"
summary: "fit a colocation cage onto a raised floor that is already there: measure the floor, find the panels to change for the cabinets and their way in, add trays, airflow panels and bonding, and hand it over as an IFC model."
---

# Fit a cage onto an existing raised floor

Colocation halls are often older than the cabinets that go into them. This recipe fits a cage for twelve
1,300 kg cabinets onto a floor that is already there, and changes as little of it as it can. It follows
the order of the work: measure the floor, check the cabinets, get them in, and only then cut panels and lay
airflow panels. It ends with an IFC model of the floor ([`ifc.raised`](../reference/ifc/raised.md)).

The ratings here come from makers' documents that still need a second check. The floor's maker, the
building's owner and the structural engineer decide what this floor may carry. Use the results to know what
to ask them.

## Measure the floor you have

Bring back from the site:

- the height from the slab to the top of the panels;
- the panel's maker and rating, often on a label on its underside;
- the place of one tile corner, and which way the hall's tile names run;
- what is under the floor already: trays, pipes, and the bonding grid.

Draw more than the cage: the bay around it, as far as the door the cabinets come in by. Here all places are
measured from a tile corner, and the bay's walls are 250 mm and 150 mm outside the tile lines. The cage's
fence stands along tile lines, so that the panels on both sides of it can still be lifted:

```pycon
>>> from ictdesign.spaces.floor import (
...     Floor,
...     Grid,
...     Keepout,
...     Layout,
...     Pathway,
...     PlacedRack,
...     RackGroup,
...     Structure,
...     rect,
... )
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # A cage in a hall that already has a floor
>>> sides = {
...     "north": rect(4800, 1200, 6000, 50),
...     "south": rect(4800, 6550, 6000, 50),
...     "east": rect(10_750, 1250, 50, 5300),
...     "west, by the gate": rect(4800, 1250, 50, 1750),
...     "west, past the gate": rect(4800, 4800, 50, 1750),
... }
>>> fence = [Keepout(f"Fence, {side}", box, "wall", 0, 2400) for side, box in sides.items()]
>>> bay = Floor(
...     "Hall 2, bay C",
...     rect(-250, -150, 12_250, 7950),
...     [Keepout("Dock", rect(-250, 3000, 100, 1800), "door", 0, 2500), *fence],
...     Structure(raised_floor_mm=600, tile_mm=600),
...     ceiling_mm=3200,
...     grids=(Grid(origin_mm=(0, 0)),),
... )
>>> # The racks to bring in
>>> kind = rack_type("generic-cabinet-42u-600x1070")
>>> racks = [
...     PlacedRack(
...         Rack(kind, name=f"R{n}-{i + 1}"),
...         6000 + 600 * i,
...         y_mm,
...         facing,
...         RackGroup(f"row-{n}", f"Row {n}"),
...     )
...     for n, y_mm, facing in ((1, 1930, "south"), (2, 4800, "north"))
...     for i in range(6)
... ]
>>> # A neighbor's tray, and two of ours
>>> def tray(name, start, end, height_mm):
...     return Pathway(
...         name,
...         (start, end),
...         304.8,
...         height_mm,
...         "underfloor",
...         depth_mm=101.6,
...         product="generic:basket-12x4",
...     )
>>> trays = [
...     tray("Neighbor's tray", (5700, -150), (5700, 7800), -450),
...     tray("Row 1", (5400, 1930), (9600, 1930), -240),
...     tray("Row 2", (5400, 5870), (9600, 5870), -240),
... ]
>>> layout = Layout(bay, racks=racks, pathways=trays)
```

Then lay the floor as it is, here with 1,250 lb panels:

```pycon
>>> from ictdesign.spaces.raised_floor import RaisedFloor
>>> # The floor as it is today
>>> today = RaisedFloor.of(layout, panel_slug="concrete-1250")
>>> len(today.tiles), len(today.pedestals)
(294, 330)
```

When nobody knows the maker, take the least rated panel you could have and `under_slug="va-least"`, the
least that the US Department of Veterans Affairs asks of a floor's pedestals and stringers.

## Stand the cabinets on it

```pycon
>>> from ictdesign.spaces.raised_floor import check_loads, rack_load
>>> # Will it hold the racks?
>>> loads = [rack_load(r, r.rack.name, 1300) for r in racks]
>>> standing = check_loads(today, loads)
>>> standing.ok, len(standing.problems)
(True, 24)
>>> # The feet of one rack are too much for one panel
>>> print(standing.problems[0].message)
AL05: the feet of R1-1 may add up to 7.08 kN (1,592 lb); the panel is rated for 5.56 kN (1,250 lb) on one spot. Ask its maker, or lay a stronger one.
>>> # The pedestals are strong enough
>>> standing.heaviest.load_kn, round(today.under.pedestal_kn, 1)
(7.26, 26.7)
```

No foot is over the panel's rating, but two on one panel are together. The pedestals have plenty left. The
slab is the engineer's: give them `standing.pedestals`, the load at each pedestal.

## Bring them in

One wheel may carry half a cabinet, so the way in asks more of the floor than the cabinet's place does:

```pycon
>>> from ictdesign.planning.floor.equipment import Load, equipment_routes
>>> from ictdesign.spaces.raised_floor_access import Way, access_plan, check_way_in
>>> # Can the cabinets get in?
>>> cabinet = Load("Cabinet", 1200, 600, 2150, 1300, side_mm=100)
>>> routes = equipment_routes(layout, cabinet, "Dock")
>>> routes.cut_off
()
>>> ways = [Way(routes.to_rack(r).points, r.box_mm) for r in racks]
>>> # What the wheels do to the panels on the way
>>> moving = check_way_in(today, cabinet, ways)
>>> for problem in moving.problems:
...     print(problem.message)
Cabinet: one wheel may carry 6.37 kN (1,433 lb), over the 4.45 kN (1,000 lb) the panel takes for up to 10 passes, at 38 tiles on the way (AL05, AM05, AN05, AO05 and 34 more).
Cabinet: one wheel may carry 6.37 kN (1,433 lb), over the 3.56 kN (800 lb) the panel takes for up to 10,000 passes, at 16 tiles on the way (AA08, AB08, AC08, AD08 and 12 more).
Cabinet rolls over 1 cut panel (AA08), which no rating covers. Ask the floor's maker how to support them.
>>> # Change those panels, and only one cut panel is left
>>> stronger = moving.strengthen()
>>> after = check_way_in(stronger, cabinet, ways)
>>> [p.message for p in after.problems]
["Cabinet rolls over 1 cut panel (AA08), which no rating covers. Ask the floor's maker how to support them."]
>>> len(check_loads(stronger, loads).problems)
0
```

The cut panel is at the wall, just inside the dock door: put a plate over it, or a pedestal more under it. The
stronger panels on the way in also carry the cabinets where they stand:

```pycon
>>> # Mark the panels to change
>>> places = [r.box_mm for r in racks]
>>> d = access_plan(stronger, after, places=places, title="Panels to change")
```

<!-- output: d as raised-floor-retrofit-panels.svg -->
![Plan of the bay with dashed ways from the dock door on the left through the cage's gate to two rows of six cabinets, and the tiles on those ways in green](images/raised-floor-retrofit-panels.svg)

The panels outside the cage are the building's. Ask whether they may be changed, or whether plates over
them for the day of the move will do. `moving.weak` names every tile to ask about.

## Fit the trays between the pedestals

The new trays were drawn along the backs of the cabinets, where the pedestals are. The neighbor's tray stays
where it is, and the new ones move to the nearest lane:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.pathways.underfloor import between_posts, check_underfloor
>>> # Our trays run into the pedestals
>>> for problem in check_underfloor(stronger, trays):
...     print(problem.message)
Row 1 runs into 8 pedestals (P99, P100, P101, P102 and 4 more). Move it: see between_posts.
Row 2 runs into 8 pedestals (P253, P254, P255, P256 and 4 more). Move it: see between_posts.
>>> # Move them between, and the list is empty
>>> fitted = [trays[0], *between_posts(stronger, trays[1:])]
>>> check_underfloor(stronger, fitted)
[]
>>> layout = replace(layout, pathways=fitted)
```

[Run trays under a raised floor](underfloor-pathways.md) checks the crossings, the brackets and the distance
to power as well.

## Then cut panels and lay the airflow

Do this once the cabinets are in. A cut panel has no rating, and the perforated panel used here has no
rolling load from its maker, so neither should be on the way in. With 4 kW of heat in each cabinet:

```pycon
>>> from ictdesign.pathways.underfloor import check_cutouts, cutout, with_cutouts
>>> from ictdesign.spaces.raised_floor_airflow import check_airflow, lay_airflow
>>> # Air for the racks, and holes for their cables
>>> heat_kw = {"R*": 4}
>>> cooled = lay_airflow(stronger, layout, heat_kw)
>>> behind = [(r.box_mm[0] + 300, 2100 if r.group.name == "Row 1" else 5700) for r in racks]
>>> floor = with_cutouts(cooled, [cutout(cooled, cooled.tile_at(at).name) for at in behind])
>>> check_cutouts(floor)
[]
>>> # There is enough air
>>> air = check_airflow(floor, layout, heat_kw)
>>> air.problems, f"{air.supply_m3_per_h:,} m³/h"
((), '16,914 m³/h')
>>> # One rack now stands on a cut panel
>>> print(check_loads(floor, loads).problems[0].message)
AL05: R1-1 stands on a cut panel, which has no rating.
```

The air is what the hall's cooling units have to send to this bay, with the leaks. Ask the building
whether it is there, and at what pressure. The message is about the cable cutouts: each cabinet has two feet
on a panel with one, so ask the floor's maker whether those need a pedestal more.

In a hall that stays live, [the order of work](raised-floor-work.md) matters as much as the result: how many
panels may be open at once, and which openings have to be cut before a cabinet stands on them.

## List what changes

```pycon
>>> from collections import Counter
>>> # What to change in the floor
>>> was = {t.name: t for t in today.tiles}
>>> changes = Counter(
...     t.panel.label + (", with a cutout" if t.cut and not was[t.name].cut else "")
...     for t in floor.tiles
...     if (t.panel, t.cut) != (was[t.name].panel, was[t.name].cut)
... )
>>> for what, count in changes.most_common():
...     print(count, what)
28 Steel panel filled with concrete, 2,500 lb
14 Perforated steel panel, 25% open, 1,250 lb
12 Steel panel filled with concrete, 2,500 lb, with a cutout
>>> # The tiles that stay as they are
>>> len(floor.tiles) - changes.total()
240
```

The last number is the panels that stay as they are. The panels that come out are the building's, for its
spares.

## Hand over a model

[`bonding_grid`](raised-floor-bonding.md) lays a conductor at most four tiles apart. If the hall already has
a grid, give the lines you found under the floor to `BondingGrid` instead. `ifc_model` writes the floor with
the cabinets, trays and grid:

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.spaces.raised_floor_bonding import bonding_grid
>>> # The floor as a building model
>>> grid = bonding_grid(floor)
>>> model = ifc_model(layout, raised_floor=floor, bonding_grid=grid)
>>> pieces = Counter(e.ifc_class for e in model.elements if e.parent == "raised-floor")
>>> sorted(pieces.items())
[('IfcCovering', 294), ('IfcMember', 953)]
```

Each panel is an `IfcCovering` with its tile's name as its tag, and its type has the maker's ratings. Each
pedestal and stringer is an `IfcMember`. Here is the model without Row 2 and the panels from there on, to look
under the floor:

```pycon
>>> from ictdesign.ifc.view import model_view
>>> # Take off half the panels to see under them
>>> lifted = [
...     e
...     for e in model.elements
...     if e.ifc_class not in ("IfcCovering", "IfcFurniture") or -e.origin[1] < 4800
... ]
>>> under = replace(model, elements=lifted, spaces=[])
>>> d = model_view(under, title="Cage on the existing floor", labels=False)
```

<!-- output: d as raised-floor-retrofit-model.svg -->
![The floor from above at an angle: panels in the back half, blue airflow panels in front of a row of six cabinets, and in the front half the open pedestals and stringers with a yellow tray over the neighbor's tray; thin red lines show the fence and the dock door](images/raised-floor-retrofit-model.svg)

`write_ifc(layout, "cage.ifc", raised_floor=floor, bonding_grid=grid)` writes the file for a BIM tool. It
needs the `ifc` extra (`pip install "ictdesign[ifc]"`). `to_ifc` makes the same file in memory, and the floor
comes back from it as it was:

```pycon
>>> from ictdesign.ifc import to_ifc
>>> from ictdesign.ifc.raised import read_raised_floor
>>> from ictdesign.ifc.read import from_ifc
>>> # Save it, and read it back the same
>>> file = to_ifc(layout, raised_floor=floor, bonding_grid=grid)
>>> read_raised_floor(from_ifc(file)) == floor
True
```

The pieces have simple shapes: a pedestal is a plate and a post, and heads, screws and gaskets are left out.
The bonds from the grid to the cabinets and the busbar are in the layout's
[bonding schedule](raised-floor-bonding.md), not in the model.

## Ask before you build

This recipe doesn't check:

- how the floor is braced against earthquakes, and whether the fence may be fixed to panels;
- whether the cage needs a barrier under the floor, below the fence, and how air gets past it;
- smoke detection and fire suppression under the floor, and the rating of cables in its air;
- the slab, and the pedestals' state: rust, loose heads and missing stringers.

## Learn more

- [Frame a raised floor and check its loads](raised-floor.md).
- [Bring racks in over a raised floor](raised-floor-access.md).
- [Work on a raised floor in a live room](raised-floor-work.md): the same change, step by step.
- [Cool a room through a raised floor](raised-floor-airflow.md).
- [Model a telecom room in IFC](ifc.md): the rest of the model, and how to read it back.
