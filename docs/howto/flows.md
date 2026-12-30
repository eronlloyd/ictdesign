---
index: 323
group: "Drawings and sheets"
summary: "power, heat and fiber as bands as wide as their amounts, checked so that what goes into a step comes out, and laid along their routes on a plan or an elevation."
---

# Draw flows as a Sankey diagram, or on the plan

Where does the power go between the utility and the racks, and how much of it is lost on the way?
A Sankey diagram answers at a glance: each step is a box, and each flow is a band as wide as its
amount. This recipe draws them with [`draw.sankey`](../reference/draw/sankey.md), for power, heat
and fiber, then lays the same bands directly on a floor plan and on an elevation.

## Power, with its losses

A `Flow` has a source, a target and an amount. Here a UPS feeds two busways, and
[`power.ups`](../reference/power/ups.md) gives what it draws and loses at that load. The loads and
the efficiency curve are samples:

```pycon
>>> from ictdesign.draw.sankey import Flow, SankeyChart, differences
>>> from ictdesign.power.ups import Ups, calculate
>>> # How efficient the UPS is at each share of its load
>>> curve = ((0.25, 0.92), (0.5, 0.945), (0.75, 0.95), (1.0, 0.95))
>>> ups = Ups("UPS A", module_kw=250, module_kva=250, modules=3, redundancy="N+1", efficiency=curve)
>>> # What it draws to give 375 kW
>>> r = calculate(ups, [375_000])
>>> drawn_kw = round(r.input_w / 1000)
>>> # Each flow: from, to and how much
>>> power = [
...     Flow("Utility", "Switchgear", drawn_kw + 90),
...     Flow("Switchgear", "UPS A", drawn_kw),
...     Flow("Switchgear", "Cooling", 90),
...     Flow("UPS A", "Busway 1", 220),
...     Flow("UPS A", "Busway 2", 155),
...     Flow("Busway 1", "Row A", 130),
...     Flow("Busway 1", "Row B", 90),
...     Flow("Busway 2", "Row B", 40),
...     Flow("Busway 2", "Row C", 115),
... ]
>>> # What goes in and doesn't come out
>>> differences(power)
{'UPS A': 22}
```

`differences` compares what goes into each step with what comes out. Name the `losses` and the
chart draws them as a gray band; leave the name out and a note under the chart states them. More
coming out than going in is always stated, since that is an error in the figures:

```pycon
>>> # Draw that difference as heat
>>> chart = SankeyChart(
...     power,
...     unit="kW",
...     losses="Lost as heat",
...     title="Power from the utility to the rows",
...     width_mm=200,
... )
>>> d = chart.drawing()
```

<!-- output: d as flows-power.svg -->
![A Sankey diagram from the utility through the switchgear, the UPS and two busways to three rows, with a gray band of losses leaving the UPS](images/flows-power.svg)

The boxes are in columns, each one past the last step that feeds it, and ordered so that few bands
cross. `stages` names the columns, one name for each.

## Heat, to liquid and to air

A `kind` colors a flow and puts it on a layer of its own. The heat of the
[example MGX rack](fitted-racks.md) comes from [its coolant loop](../reference/spaces/rack_cooling.md):

```pycon
>>> from ictdesign.spaces.fitted_racks import fitted_rack
>>> from ictdesign.spaces.rack_cooling import rack_loop
>>> # How much heat the coolant takes
>>> loop = rack_loop(fitted_rack("mgx-1.2-example"))
>>> switches = sum(b.liquid_kw for b in loop.branches if b.name.startswith("Interconnect"))
>>> # Where the heat of one rack goes
>>> heat = [
...     Flow("Compute trays", "Coolant loop", round(loop.liquid_kw - switches, 1), kind="Liquid"),
...     Flow("Switch trays", "Coolant loop", round(switches, 1), kind="Liquid"),
...     Flow("The rack’s heat to air", "Room air", loop.air_kw, kind="Air"),
... ]
>>> d = SankeyChart(heat, unit="kW", title="Heat of one rack", height_mm=70).drawing()
```

<!-- output: d as flows-heat.svg -->
![Compute and switch trays send their heat to the coolant loop in one color, and a smaller band goes to the room air in another](images/flows-heat.svg)

## Fiber, with its spares

Anything that adds up can flow. Strands come in on two trunks, and what no switch takes is a flow
to the spares, so the panel balances:

```pycon
>>> # Strands in, strands lit, strands spare
>>> strands = [
...     Flow("Trunk 1", "Panel", 144, kind="Trunk"),
...     Flow("Trunk 2", "Panel", 144, kind="Trunk"),
...     Flow("Panel", "Spine 1", 96, kind="Lit"),
...     Flow("Panel", "Spine 2", 96, kind="Lit"),
...     Flow("Panel", "Management", 24, kind="Lit"),
...     Flow("Panel", "Spare", 72, kind="Dark"),
... ]
>>> # An empty result: every strand is counted
>>> differences(strands)
{}
>>> d = SankeyChart(strands, unit="strands", title="Fiber strands", height_mm=80).drawing()
```

<!-- output: d as flows-fiber.svg -->
![Two trunks of 144 strands meet at a panel, which feeds two spines and the management switches in one color and leaves 72 spare strands in another](images/flows-fiber.svg)

## The same flows on the plan

A `FlowMap` lays the bands where they run. Each flow takes its `points`, and the ones here come
from the [routing engine](tray-routing.md): `corners` turns a cable's route, with every sweep of its
fittings, into the corners of its way.

```pycon
>>> from ictdesign.draw.sankey import FlowMap, corners
>>> from ictdesign.pathways.components import sweep_radius
>>> from ictdesign.routing import build
>>> from ictdesign.routing.search import shortest
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.floor_plan import floor_plan
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # A hall with three rows, and trays to each
>>> hall = Layout(Floor("Hall 1", rect(0, 0, 11000, 9000), ceiling_mm=3600))
>>> cabinet = rack_type("generic-cabinet-42u-600x1070")
>>> tops_mm = {"A": 900, "B": 3900, "C": 6900}
>>> _ = hall.place(Rack(cabinet, name="MDA"), 700, 3900, facing="south")
>>> for row, y_mm in tops_mm.items():
...     for k in range(1, 5):
...         _ = hall.place(Rack(cabinet, name=f"{row}{k}"), 2200 + 1700 * k, y_mm, facing="south")
>>> hall.pathways += [
...     Pathway("Feed", ((700, 4570), (2600, 4570)), 600),
...     Pathway("Main", ((2600, 1570), (2600, 7570)), 600),
...     Pathway("Row A", ((2600, 1570), (10300, 1570)), 600),
...     Pathway("Row B", ((2600, 4570), (10300, 4570)), 600),
...     Pathway("Row C", ((2600, 7570), (10300, 7570)), 600),
... ]
>>> # The way to each cabinet through the trays
>>> graph = build(hall)
>>> fibers = {"A": (24, 24, 48, 48), "B": (24, 48, 48, 96), "C": (12, 12, 24, 24)}
>>> flows = []
>>> for row, counts in fibers.items():
...     for k, n in enumerate(counts, 1):
...         route = shortest(graph, "rack:MDA", f"rack:{row}{k}")
...         way = corners(route.points(), 500)
...         flows.append(Flow("MDA", f"{row}{k}", n, kind=f"Row {row}", points=way))
>>> # One route, as points on the plan
>>> flows[0].points
((1000, 4970), (1000, 4570), (2600, 4570), (2600, 1570), (4200, 1570), (4200, 1970))
>>> # Round the corners as the tray does
>>> bend_mm = sweep_radius(hall.pathways[0])[0] + 600 / 2
>>> fiber_map = FlowMap(flows, unit="fibers", title="Fibers from the MDA", bend=bend_mm)
>>> # The most fibers in one place
>>> fiber_map.most()
432
>>> d = fiber_map.onto(floor_plan(hall, clearances=False, problems=False))
```

<!-- output: d as flows-plan.svg -->
![The hall in plan with fiber bands from the MDA along the trays to twelve cabinets, one color to a row, each narrower as cabinets take their share, with a label at each end and a key](images/flows-plan.svg)

Flows that share a tray lie side by side, the first to turn off outermost, so none crosses another.
They turn at `bend`, measured on the middle of the way: here the radius that the
[trays' own bends](tray-routing.md) sweep at, plus half a tray's width. A tray's tag that the bands
would cover moves beside it. All the trays are one width, so no bend needs a reducer;
[`check_widths`](../reference/pathways/components.md) warns of one that nobody asked for.

The bands are to one scale, given in the key, not to the trays': to see how full each tray is, use
the [branch plans](tray-branches.md). `onto` leaves the plan as it was and returns a new drawing,
with the bands of each kind on a layer of their own.

## On an elevation

The points are in the drawing's own coordinates, so any drawing will do. Here is a building's
backbone, from the main cross-connect up the riser to each floor:

```pycon
>>> from ictdesign.draw import Drawing, Line, Text
>>> # The floors of a building
>>> tall = Drawing(view=(0, 0, 14000, 13000), title="Backbone")
>>> backbone = []
>>> for level, n in {1: 48, 2: 24, 3: 24, 4: 12}.items():
...     floor_y = 13000 - 3000 * (level - 1) - 400
...     _ = tall.add(
...         Line(600, floor_y, 13400, floor_y, stroke="#52514e", width=60),
...         Text(1000, floor_y - 2300, f"Level {level}", 260, anchor="start"),
...     )
...     way = ((3000, 11600), (5000, 11600), (5000, floor_y - 1000), (9000, floor_y - 1000))
...     if level == 1:
...         way = ((3000, 11600), (9000, 11600))
...     backbone.append(Flow("Main cross-connect", f"TR {level}", n, points=way))
>>> # Draw the flows up the riser
>>> d = FlowMap(backbone, unit="strands", title="Backbone fiber").onto(tall)
```

<!-- output: d as flows-riser.svg -->
![An elevation of four levels with bands of backbone fiber from the main cross-connect on level 1 up the riser, one turning off to the telecommunications room on each level](images/flows-riser.svg)

`widest` sets how wide the fullest place is drawn and `font` the size of the labels, both in the
drawing's units, and `avoid` keeps the labels out of any boxes you name.
