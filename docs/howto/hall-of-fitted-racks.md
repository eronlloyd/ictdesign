---
index: 192
group: "Spaces and data halls"
summary: "whole racks placed on a floor as one product each, by hand or by the hall planner, with power, cooling, connections and materials summed for the building's trades."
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

## Let the planner place them

You placed the rows by hand above. [The hall planner](hall-brief.md) can search for the layout instead,
by the size, load and cables of its cabinets, and
[`planning.fitted_planner`](../reference/planning/fitted_planner.md) reads those from a fitted rack. Say
which kind of cabinet stands at the far end of the rack's own cables, and describe the network
cabinets:

```pycon
>>> from ictdesign.planning.fitted_planner import compute_cabinet, deployments
>>> from ictdesign.planning.floor.hall_brief import BriefDoor, HallBrief
>>> from ictdesign.planning.floor.hall_cabinets import HallCabinets, NetworkCabinet
>>> from ictdesign.spaces.fitted_racks import fitted_rack
>>> mgx = fitted_rack("mgx-1.2-cabled")
>>> # Its cables to the leaf switches go to LEAF cabinets
>>> gpu = compute_cabinet(mgx, "GPU", {"leaf switches": "LEAF"}, gpus=72)
>>> gpu.it_kw, gpu.liquid_pct, gpu.cables
(490.72, 85.0, {'LEAF': 72})
>>> # A leaf cabinet for every 8 racks, and two core cabinets for every 32
>>> leaf = NetworkCabinet("LEAF", count=1, serves=8, cables={"CORE": 64})
>>> core = NetworkCabinet("CORE", count=2, serves=32)
>>> own = HallCabinets(gpu, (leaf, core))
```

Every layout the search finds keeps the limits of [its rules](layout-rules.md): aisles, corridors, the
fill of the trays and the walk to a door. `deployments` puts the fitted racks in each one and holds them
against what the building has. Here it can feed 50 MW:

```pycon
>>> doors = (BriefDoor.read("west 0.8 m"), BriefDoor.read("east 23.4 m"))
>>> brief = HallBrief(length_mm=50_000, width_mm=26_000, column_rows=1, doors=doors, cabinets=own)
>>> found = brief.search()
>>> # Layouts that fit first, then the most racks, then the least cable
>>> ranked = deployments(found.designs, {"GPU": mgx}, power_kw=50_000, rise_c=18)
>>> for x in ranked[:3]:
...     print(x.racks, "racks,", round(x.cable_m / 1000), "km of cable, fits:", x.fits)
96 racks, 43 km of cable, fits: True
128 racks, 55 km of cable, fits: False
128 racks, 56 km of cable, fits: False
>>> print(ranked[1].problems[0])
error (power): The racks take 62,812 kW of power and there is 50,000: enough for 101 of the 128.
```

The hall has the floor for 128 racks and the power for 101, so the layout with one pod less comes first.
`air_kw` and `flow_lpm` do the same for the heat left to the room and for the coolant. The first layout
is a hall of fitted racks like the one above, with everything to count and check:

```pycon
>>> best = ranked[0]
>>> total = best.hall.total()
>>> print(f"{total.it_kw:,.0f} kW, {total.flow_lpm:,.0f} l/min of coolant")
47,109 kW, 32,966 l/min of coolant
>>> # The plan, as the planner draws it
>>> from ictdesign.planning.floor.hall_results import plan
>>> d = plan(brief.hall(), best.design)
```

<!-- output: d as hall-of-fitted-racks-planned.svg -->
![The planned hall: three pods of fitted racks with their network cabinets either side of the corridors, two distribution areas and the places kept for cooling units](images/hall-of-fitted-racks-planned.svg)

The draw of the network cabinets is not in these sums, since they are no fitted racks here. Describe
them with `network_cabinet` and name them in `deployments` to count them too.

See also [Specify a rack as a product](rack-products.md), for a cabinet filled with ordinary
equipment.
