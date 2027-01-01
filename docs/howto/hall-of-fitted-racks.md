---
index: 192
group: "Spaces and data halls"
summary: "whole racks placed on a floor as one product each, with power, cooling, connections and materials summed for the building's trades."
---

# Count a hall of fitted racks

A rack that ships with its equipment in it is one product. Define it once, and the floor plan, the
power and cooling loads, the connections each trade has to bring and the bill of materials all come
from that definition. This guide places racks from [Build a rack from its parts](fitted-racks.md) on
a floor and sums the hall with [`planning.fitted_hall`](../reference/planning/fitted_hall.md).

## Place the racks

`as_rack` gives a fitted rack to [`Layout`](../reference/spaces/floor.md), which places it like any
other, with a device for each piece in it:

```pycon
>>> from ictdesign.spaces.fitted_racks import fitted_rack
>>> from ictdesign.spaces.floor import Floor, Layout, RackGroup, rect
>>> from ictdesign.spaces.floor_plan import floor_plan
>>> # Two rows of eight, front to front across a cold aisle
>>> mgx = fitted_rack("mgx-1.2-cabled")
>>> room = Layout(Floor("Hall 1", rect(0, 0, 8400, 6600), ceiling_mm=4500))
>>> for row, y_mm, facing in (("A", 1200, "south"), ("B", 4200, "north")):
...     racks = [mgx.as_rack(f"{row}{i:02}") for i in range(1, 9)]
...     placed = room.row(racks, (1800, y_mm), facing=facing, group=RackGroup(row, f"Row {row}"))
>>> d = floor_plan(room, labels="name", clearances=False)
```

<!-- output: d as hall-of-fitted-racks.svg -->
![Plan of a hall with two rows of eight racks whose fronts face each other across an aisle](images/hall-of-fitted-racks.svg)

The rack type of each has the slug of its product. A floor saved as a record and read back still
says which product stands where.

## Sum what they take

`fitted_hall` finds the fitted racks on the floor and works out the coolant loop of each kind. The
rise from supply to return is your choice, as it is for one rack:

```pycon
>>> from ictdesign.planning.fitted_hall import fitted_hall
>>> # The load, the heat and the coolant of each row, then of the hall
>>> hall = fitted_hall(room, rise_c=18)
>>> for demand in (*hall.by_row(), hall.total()):
...     print(demand.name, demand.racks, demand.it_kw, demand.liquid_kw, demand.air_kw)
Row A 8 3925.8 3336.8 588.8
Row B 8 3925.8 3336.8 588.8
Hall 1 16 7851.5 6673.6 1177.6
>>> # The coolant flow in L/min, and the cooling units with one to spare
>>> hall.total().flow_lpm, hall.cdus(spare=1)
(5494.4, 5)
```

`by_space` and `by_product` sum the same racks by room and by product. `rack_loads` hands each
rack's load to [`planning.power_cooling`](power-and-cooling.md), which places the cooling units and
busways on the plan.

## List what each trade brings

`connections` is the schedule for the trades: power inlets for the electrician, coolant hoses for the
pipefitter, and the cables that leave each rack. What the rack's own busbar and manifolds feed is
inside it, so it isn't listed:

```pycon
>>> # What goes to each rack, and how many the hall takes
>>> for c in hall.connections():
...     print(f"{c.trade}: {c.each} x {c.racks} = {c.total} {c.what}, {c.spec}")
cooling: 2 x 16 = 32 Coolant hose to the rack's manifold, supply or return
telecom: 72 x 16 = 1152 MPO-16/APC/unpinned–MPO-16/APC/unpinned trunk, OS2, 15 m, to leaf switches
telecom: 2 x 16 = 32 LC/UPC–LC/UPC duplex cord, OM4, 15 m, to management spine
```

The cable lengths are the product's own, an example here. The
[hall's cabling](../reference/planning/floor/cable_bom.md) gives the real ones, rack by rack.

`schedule` draws it as a table for a sheet, and its `csv` is the same rows for a spreadsheet:

```pycon
>>> from ictdesign.draw import Drawing
>>> # The same rows as a schedule
>>> table = hall.schedule()
>>> d = Drawing(view=(0, 0, table.width, table.height()), units="mm", stroke=0.25, font=2.0)
>>> d = d.add(*table.draw(0, 0))
```

<!-- output: d as hall-of-fitted-racks-schedule.svg -->
![Schedule of rack connections under the headings Cooling and Telecom, with how many each rack and the hall take, and notes on what is left out](images/hall-of-fitted-racks-schedule.svg)

## See what is left out

A sum is only as good as its parts. `check` has every problem of each product once, with the number
of racks it concerns. This published example names no power inlet for its shelves, so the
schedule has no electrical lines:

```pycon
>>> # What is wrong, and what no document gives
>>> for kind in dict.fromkeys(p.kind for p in hall.check()):
...     print(kind, [p.severity for p in hall.check() if p.kind == kind])
busbar ['error']
power ['warning']
weight ['warning', 'warning']
heat ['error']
air ['warning']
inlet ['warning']
>>> print(next(p for p in hall.check() if p.kind == "inlet"))
warning (inlet): MGX 1.2 example rack, cabled (16 racks): no power inlet is given for Power shelf, 1 RU, for an MGX rack, so the electrical schedule leaves it out.
```

`Layout.check` still covers the floor: overlaps, clearances, aisles and floor load. Weights that no
document gives are left out of the floor load too, so put your own on each
[`Placed`](../reference/spaces/fitted_racks.md) piece before you rely on it.

## Count the materials

`bom` counts every frame, tray, transceiver and cable of the hall:

```pycon
>>> # The first lines of the bill
>>> for quantity, unit, slug, name, level in hall.bom()[:5]:
...     print(quantity, name)
16 MGX rack frame, on the Open Rack V3 frame
192 Power shelf, 1 RU, for an MGX rack
288 Compute tray, 1 RU, liquid cooled
144 Interconnect switch tray, 1 RU, liquid cooled
32 Management switch, 1 RU
```

Give your own racks in `fitted_hall(layout, catalog={"my-rack": my_rack})`, where each key is the
rack's own `slug`.

See also [Specify a rack as a product](rack-products.md), for a cabinet filled with ordinary
equipment.
