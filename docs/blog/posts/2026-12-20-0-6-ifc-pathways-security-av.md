---
date: 2026-12-20T00:00:00
authors:
  - eronlloyd
categories:
  - Milestones
slug: 0-6-ifc-pathways-security-av
card_layout: grid
highlights:
  - Building models in IFC: ../images/milestone-0-6-ifc.svg crop 0.1 0.12 0.8 0.76
  - Cables routed through trays: ../images/0-6-tray-fill.svg crop 0.03 0.1 0.62 0.7
  - Doors and security hardware: ../../howto/images/door-plan.svg
  - A/V rooms and sightlines: ../images/0-6-av-room.svg
description: "Version 0.6 writes the design as IFC, routes cables through trays in 3D, styles every view, and adds physical security, A/V rooms, PON design and the power package."
tags:
  - ifc
  - pathways
  - routing
  - spaces
  - security
  - av
  - network
  - power
  - draw
---

# 0.6: IFC, pathways in 3D, security and A/V

Version 0.6 takes the design into the building model. A telecom room, its trays, racks and
cables are written as IFC that BIM tools open, and read back unchanged. Cables are routed
through the trays, with every stretch's fill, every bend and every support worked out. Every
view can be styled from a file. And the library grows two new disciplines, physical security
and A/V, beside PON design and the power package.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. Install the release with
    `pip install ictdesign==0.6.0`, and `pip install "ictdesign[ifc]"` for IFC.

## Objectives

- Write the design as IFC that BIM tools open and validate, and read it back without loss.
- Route cables through cable tray in three dimensions, with the fill, bends, supports and
  waterfalls a designer checks by hand today.
- Style every 2D and 3D view from a shareable file, the way GIS styles a map.
- Add the disciplines that share the ceiling and the walls with ICT: physical security and
  A/V.
- Design PON networks and power systems with the same cited data and checks as the rest of
  the library.

## What's new

- **IFC.** [`ifc`](../../reference/ifc/index.md) writes a layout as IFC4X3 or IFC4 through
  IfcOpenShell, as the `ifc` extra: the site, building and stories, spaces and zones, racks,
  cable carriers, fittings, supports and J-hooks with their fill, and routed cables, each with
  a stable GlobalId so a re-export changes only what changed. It reads the library's own files
  back to the same layout, byte for byte, and reads spaces, columns and walls from an
  architect's model. Element status goes out as IFC's `Status` property. See
  [*Model a telecom room in IFC*](../../howto/ifc.md).
- **Cables routed through trays.** [`pathways.routing`](../../reference/pathways/routing.md)
  routes each cable through the trays, gives the fill of every stretch where cables join and
  leave, splits a tray into lanes, and flags trays over their fill or their initial-installation
  target. Trays come with their vertical bends, sweeps, cable dams, supports by the span rules,
  and waterfalls at the front of each cabinet, drawn as installed. Pathway assemblies give one
  bill of materials for trays, conduit and racks. See
  [*Route cables through a data hall's trays*](../../howto/tray-routing.md) and
  [*Count what a room's trays are made of*](../../howto/pathway-assemblies.md).
- **A routing engine, first look.** [`ictdesign.routing`](../../reference/routing/search.md)
  turns a layout's trays, fittings and drops into a graph and finds each cable's route by a
  total order, so the same layout always gives the same route and the same stamp. No route
  takes a square corner or a turn tighter than the cable's bend radius, and
  [`bends`](../../reference/routing/bends.md) names every bend with its radius, margin and, for
  fiber, the most loss it can add. Rules keep cables out of other trades' keep-outs and away
  from power ([`rules`](../../reference/routing/rules.md)), and
  [`explain`](../../reference/routing/explain.md) says why a route won.
  [`assign`](../../reference/routing/assign.md) routes many cables at once within each tray's
  fill, [`horizontal`](../../reference/routing/horizontal.md) routes horizontal cabling
  through ceiling zones and J-hook runs to the outlets, and
  [`verify`](../../reference/routing/verify.md) checks a finished route with none of the
  search's code. 0.7 finishes the engine in 3D.
- **Pathway systems.** [`pathways.systems`](../../reference/pathways/systems.md) names a group
  of pathways and picks its sections like a Python list, to move, copy, resize, color or
  delete them as one.
- **A style engine.** Line, fill, marker and symbol layers, labels placed to avoid each other,
  expressions, materials for 3D, phase styles for existing, demolition and new work, and
  colorblind-safe palettes, all from style files you can share. See
  [*Style drawings and models with style files*](../../howto/style-files.md).
- **Construction documents.** Section views, door swings and tags, schedules as tables, key
  plans, match lines, keynotes, reference marks, pen tables, general sheets and transmittals
  in [`draw.sheets`](../../reference/draw/sheets.md). See
  [*Draw a section with lines of sight*](../../howto/section-views.md).
- **Physical security.** A new [`security`](../../reference/security/index.md) package:
  openings and hardware sets with BHMA categories and lock functions, checked against each
  other, against the egress and fire door rules and against the plan; door plans, door
  schedules and hardware set sheets; cameras with their field of view, DORI distances,
  coverage, lighting and recording storage; and a camera schedule. See
  [*Schedule a building's door hardware*](../../howto/door-hardware.md),
  [*Cover a lobby with cameras*](../../howto/camera-coverage.md) and the
  [topic guide](../../topics/security.md).
- **A/V rooms.** A new [`av`](../../reference/av/index.md) package: rooms with their walls and
  openings, seating arranged by layout, displays sized from the farthest viewer, sightlines
  over a seating rake, and devices from schedulers to floor boxes, drawn as the room plan,
  seating chart, display wall elevation and room schedule. See
  [*Draw an A/V room's plan, seating chart, elevation and schedule*](../../howto/av-room-drawings.md),
  [*Size a room's display from its farthest seat*](../../howto/av-display-size.md) and the
  [topic guide](../../topics/av.md).
- **PON design.** [`network.pon`](../../reference/network/pon/planner.md) builds optical
  distribution networks of any shape, as text too, and checks every ONT's budget in both
  directions against its class, with optical return loss, reach and differential distance,
  coexistence wavelength plans and a split-ratio planner.
- **The power package.** [`power`](../../reference/power/index.md) covers PoE as loads, −48 V
  DC plants, fault managed power (NEC Class 4), single-pair power, rack-scale UPS and their
  failure graphs, with power feeds and cables in NetBox and on a TRACE power plane. See
  [*Size a −48 V feed and its battery*](../../howto/dc-power.md).
- **Reference sheets.** [`refsheets`](../../reference/refsheets.md) draws 45 more sheets,
  66 in all, on the [Reference sheets](../../resources/reference-sheets.md) page: plugs from RF to OSFP and
  transceiver names decoded, radio bands and a worked DAS link budget, power side by side,
  PON split plans, fiber testing and OTDR event signatures, rack anatomy, bonding risers, duct banks,
  AI fabrics, display size and more. Every sheet's downloads are drawn by the docs build.
- **Precision.** One policy for how every quantity is rounded and compared, written down in
  the [precision topic](../../topics/precision.md).

## IFC: the model the rest of the team can federate

0.6 adds the [`ifc`](../../reference/ifc/index.md) package (#354), installed with
`pip install "ictdesign[ifc]"`. It writes a layout as an IFC4X3 Reference View model, with IFC4
for tools that need it: cabinets with their devices, cable tray and runway with every bend,
tee, cross and waterfall, trapeze supports and their rods, conduit, and cords connected port to
port. Every element keeps the same GlobalId on every issue, and the reader brings models back,
both the library's own (byte for byte) and an architect's, as a site to plan on.
[*New feature: telecom rooms as IFC models*](2026-12-13-ifc-telecom-rooms.md) walks through a
telecom room; here is a data hall with a ladder ring around two rows and a cross aisle to the
MDA:

```pycon
>>> from collections import Counter
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # A data hall
>>> lay = Layout(Floor("Data hall 2", rect(0, 0, 13000, 8000), ceiling_mm=4000))
>>> cab = rack_type("generic-cabinet-42u-600x1070")
>>> # Two rows of ten cabinets
>>> for i in range(10):
...     _ = lay.place(Rack(cab, name=f"A{i + 1:02d}"), 3000 + i * 600, 2000)
...     _ = lay.place(Rack(cab, name=f"B{i + 1:02d}"), 3000 + i * 600, 6000, facing="north")
>>> # One cabinet that everything goes to
>>> _ = lay.place(Rack(cab, name="MDA"), 11000, 4235, facing="west")
>>> # A ladder tray around the hall
>>> ladder = "generic:ladder-12x4"
>>> north, south, middle = 2817.6, 6252.4, 4535
>>> lay.pathways += [
...     Pathway(
...         "Ring north", ((2500, south), (2500, north), (9500, north)), 304.8, 2700, product=ladder
...     ),
...     Pathway(
...         "Ring south", ((9500, north), (9500, south), (2500, south)), 304.8, 2700, product=ladder
...     ),
...     Pathway("Cross aisle", ((2500, middle), (9500, middle)), 304.8, 2700, product=ladder),
...     Pathway(
...         "MDA feed", ((9500, middle), (10900, middle)), 457.2, 2700, product="generic:ladder-18x4"
...     ),
... ]
>>> # Make the building model
>>> m = ifc_model(lay)
>>> # What is in it, by IFC class
>>> sorted(Counter(e.ifc_class for e in m.elements).items())
[('IfcCableCarrierFitting', 27), ('IfcCableCarrierSegment', 11), ('IfcDiscreteAccessory', 46), ('IfcElementAssembly', 14), ('IfcFurniture', 21), ('IfcMember', 42)]
>>> # Draw it
>>> d = model_view(m, title="Data hall 2: a ladder ring as an IFC model")

```

<!-- output: d as milestone-0-6-ifc.svg -->
![Data hall 2 as an IFC model: two rows of cabinets and an MDA under a ladder tray ring with swept bends, tees and crosses, a cross aisle, waterfalls into the cabinets and trapeze supports on threaded rods](../images/milestone-0-6-ifc.svg)

The bends, tees and crosses are swept round the tray's inside radius, with side walls as high
as the rails; the waterfalls curve down over the tray's edge into each cabinet below it. The
file validates, and each rack and cable carries its phase in the standard `Status` property,
mapped from its NetBox status (a planned rack is `NEW`):

```pycon
>>> import ifcopenshell.util.element
>>> import ifcopenshell.validate
>>> from ictdesign.ifc import to_ifc
>>> # Turn it into an IFC file
>>> f = to_ifc(lay)
>>> # Check it with the IFC rules
>>> log = ifcopenshell.validate.json_logger()
>>> ifcopenshell.validate.validate(f, log, express_rules=True)
>>> # No errors
>>> len(log.statements)
0
>>> # Find a cabinet in the file
>>> rack = next(r for r in f.by_type("IfcFurniture") if r.Name == "A01")
>>> # It is marked as new work
>>> ifcopenshell.util.element.get_psets(rack)["Pset_FurnitureTypeCommon"]["Status"]
['NEW']

```

Beyond IfcOpenShell's own checks, the files pass buildingSMART's validation rules
(ifc-gherkin-rules, run locally), with one warning: a synthetic room has no coordinate
reference system. They open in [IFC Lite](https://github.com/louistrue/ifc-lite) and in
Blender through IfcOpenShell's geometry. Pathway pieces are assemblies of their parts (#519),
so the same model gives the bill of materials, and floor plans carry each element's GlobalId,
so [`draw.diff`](../../reference/draw/diff.md) links a sheet's changes to the model.

Next, in 0.7: clash detection between our model and the architect's (#492), the routing engine
in 3D on these pathways (#534), and phases on every element with IFC work schedules (#553).

## Sample code

Twelve cabinets send their Category 6A bundles through two row trays and a spine to the MDA.
Each cable takes the shortest route, and each tray reports its fullest stretch:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.routing import Cable, fill_plan, route_cables
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # A smaller hall, with two rows
>>> lay = Layout(Floor("Hall 1", rect(0, 0, 12000, 8000), ceiling_mm=3600))
>>> cab = rack_type("generic-cabinet-42u-600x1070")
>>> for row, y in (("A", 1330), ("B", 5330)):
...     for i in range(6):
...         _ = lay.place(Rack(cab, name=f"{row}{i + 1}"), 1800 + i * 600, y)
>>> _ = lay.place(Rack(cab, name="MDA"), 10700, 3330)
>>> # Its trays
>>> lay.pathways += [
...     Pathway("Row A", ((1200, 1865), (10500, 1865)), 304.8, product="generic:ladder-12x4"),
...     Pathway("Row B", ((1200, 5865), (10500, 5865)), 304.8, product="generic:ladder-12x4"),
...     Pathway("Spine", ((10500, 1865), (10500, 5865)), 457.2, product="generic:ladder-18x4"),
... ]
>>> # 48 cables from every cabinet to the MDA
>>> cables = [
...     Cable(f"{p.rack.name}-MDA", p.rack.name, "MDA", CableLine.of("cat6a", 48), slack_m=3)
...     for p in lay.racks
...     if p.rack.name != "MDA"
... ]
>>> # Find a way for each
>>> plan = route_cables(lay, cables)
>>> # How full each tray is
>>> for s in plan.segments:
...     print(s.key, s.count, f"{s.fill_pct:.1f}%", s.status)
pathway:Row A:1 288 42.4% dense
pathway:Row B:1 288 42.4% dense
pathway:Spine:1 288 28.3% dense
>>> # Draw the fill on the plan
>>> d = fill_plan(lay, plan)

```

<!-- output: d as 0-6-tray-fill.svg -->
![The hall with its trays shaded by fill: each row tray turns from green to amber as cabinets join it, the spine amber, each segment tagged with its fullest stretch's fill](../images/0-6-tray-fill.svg)

The routing engine finds the route of one cable from A1 to the MDA through the same trays,
lists its bends and checks it with code of its own. The trays then become one named pathway
system:

```pycon
>>> from ictdesign import routing
>>> from ictdesign.pathways.systems import create
>>> # The trays as a network of ways
>>> g = routing.build(lay)
>>> # One cable
>>> cat6a = CableLine.of("cat6a", 1)
>>> # The shortest way for it
>>> r = routing.shortest(g, "rack:A1", "rack:MDA", cable=cat6a, slack_mm=3000)
>>> # Its length in mm
>>> r.length_mm
17938
>>> # Each bend, and whether it is too tight
>>> [(b.name, b.key, b.risk) for b in routing.bends(r)]
[('B1', 'rack:A1', 'ok'), ('B2', 'rack:A1', 'ok'), ('B3', 'fitting:Row A:v1+Spine:v0', 'ok'), ('B4', 'rack:MDA', 'ok'), ('B5', 'rack:MDA', 'ok')]
>>> # An empty list: the way breaks no rule
>>> routing.verify(r, lay)
[]
>>> # Everything joined to the spine is one system
>>> t1 = create(lay, "T-1", connected_to="Spine")
>>> # Its trays, and their length together
>>> t1.pathway_names, round(t1.length_mm)
(('Spine', 'Row A', 'Row B'), 22600)
>>> # Draw the way in 3D
>>> d = routing.iso(g, [r], layout=lay)

```

<!-- output: d as 0-6-route-iso.svg -->
![An isometric view of the hall: the route from A1 runs 17.94 m along Row A's tray, sweeps round the corner onto the spine and drops into the MDA, with its five bends B1 to B5 marked green and tagged with radius and margin](../images/0-6-route-iso.svg)

A 90-minute stair door with exit devices but no closer, checked against the egress and fire
door rules:

```pycon
>>> from ictdesign.security import egress
>>> from ictdesign.security.doors import Hardware, HardwareSet, Opening
>>> # What is fitted to the stair door
>>> stair = HardwareSet(
...     "02",
...     (
...         Hardware("hinge", quantity=3, grade=1, finish="652"),
...         Hardware("exit-device", function="exit-only", grade=1, finish="626", height_mm=1016),
...     ),
... )
>>> # The door itself
>>> door = Opening(
...     "104B",
...     width_mm=915,
...     height_mm=2134,
...     fire_rating_min=90,
...     handing="LHR",
...     from_space="Stair 2",
...     to_space="Corridor",
...     hardware_set="02",
... )
>>> # What the codes say about it
>>> for p in egress.check(door, stair, egress.Use(occupancy="B", stair=True)):
...     print(p.severity, p.kind, p.source)
error fire-door-latching NFPA 80 2022 chapter 6
warning stair-reentry IBC 2021 1010.2.6
>>> from ictdesign.security.schedule import Schedule
>>> from ictdesign.security.sheets import hardware_schedule
>>> from ictdesign.draw import Drawing
>>> # Make the hardware list
>>> sheet = hardware_schedule(Schedule((door,), (stair,)))
>>> # Put it on a sheet
>>> d = Drawing().add(*sheet.draw(0, 0)).fit(4)

```

<!-- output: d as 0-6-hardware-set.svg -->
![Hardware set 02 for opening 104B as a schedule sheet: three grade 1 hinges in 652 and an exit-only exit device in 626, in DHI order](../images/0-6-hardware-set.svg)

A training room for twelve, with a 98 in display, a scheduling panel outside the door and
the viewing area drawn out to the farthest seat:

```pycon
>>> from ictdesign.av.devices import Device
>>> from ictdesign.av.display import Display, Image
>>> from ictdesign.av.drawings import plan as room_plan
>>> from ictdesign.av.rooms import Opening as Doorway, Room
>>> from ictdesign.av.seating import arrange
>>> # A training room
>>> room = Room(
...     "Training 2.110",
...     rect(0, 0, 9000, 9000),
...     type="training",
...     seats=12,
...     openings=(Doorway(3, 915, 2135, name="Door", tag="2.110", hinge="end", swing="in"),),
...     number="2.110",
... )
>>> # Place the seats
>>> seats = arrange(room, "classroom", seats=12)
>>> # A 98 in screen
>>> screen = Display("D1", Image.from_diagonal(diagonal_in=98))
>>> # The room's panels
>>> devices = [
...     Device("SP-1", "scheduler", wall=3, offset_mm=4000, outside=True),
...     Device("CP-1", "control", wall=1, offset_mm=7000),
... ]
>>> # Draw the plan
>>> d = room_plan(room, seats, [screen], devices=devices)

```

<!-- output: d as 0-6-av-room.svg -->
![A training room in plan: the door swinging in on the south wall with scheduling panel SP-1 outside beside it, three rows of tables and chairs, display D1 on the north wall with its tag, control panel CP-1, and the viewing area fanning out from the display past the last row](../images/0-6-av-room.svg)

An XGS-PON tree split 1:8 then 1:4, checked in both directions. With no fiber loss counted,
the splitters alone lose less than the class allows, so the path needs an attenuator:

```pycon
>>> from ictdesign.network.pon import gpon, ont_budgets
>>> # A fiber network to homes, with two splitters in a row
>>> tree = gpon([8, 4], feeder_m=2000, distribution_m=[400], drop_m=60)
>>> # The light budget of one home
>>> b = ont_budgets(tree, pon_class="xgs-pon-n1")["ont-1"]
>>> # Decibels to spare, down and up
>>> round(b.downstream.sensitivity_margin_db, 2), round(b.upstream.sensitivity_margin_db, 2)
(3.66, 3.24)
>>> # It fails: there is too much light
>>> b.passes, b.problems[0]
(False, 'The path can lose as little as 13.6 dB, under the class minimum of 14 dB: add an attenuator.')
>>> from ictdesign.draw.chart import Axis, BarChart, Series
>>> from ictdesign.network.pon.classes import path_class
>>> # The limits of this class
>>> n1 = path_class("xgs-pon-n1")
>>> least, most = b.downstream.min_loss_db, b.downstream.max_loss.total_db
>>> # Chart the loss against them
>>> chart = BarChart(
...     ["Least loss", "Class minimum", "Most loss, with margin", "Class maximum"],
...     [
...         Series(
...             "Loss",
...             [least, n1.min_loss_db, most, n1.max_loss_db],
...             colors=("#c92a2a", "#adb5bd", "#1971c2", "#adb5bd"),
...         )
...     ],
...     title="ont-1 downstream at 1577 nm against XGS-PON N1",
...     value_axis=Axis("Loss (dB)"),
...     across=True,
...     value_labels=True,
... )
>>> # Draw the chart
>>> d = chart.drawing()

```

<!-- output: d as 0-6-pon-budget.svg -->
![A bar chart of ont-1's downstream loss at 1577 nm: the least loss of 13.6 dB in red, just short of the class minimum of 14 dB, and the most loss with margin, 25.3 dB, in blue under the class maximum of 29 dB](../images/0-6-pon-budget.svg)

A PON doesn't have to be one splitter deep. Four taps along one fiber, each feeding a 1:4
terminal, with a fifth terminal at the end: every ONT is checked against XGS-PON N1 and drawn
in the tree with its least loss, and the far terminals lose too little:

```pycon
>>> from ictdesign.draw.graph import topology
>>> from ictdesign.network.pon import ont_budgets, tapped
>>> # Another kind: one tap after the other
>>> chain = tapped([10, 15, 25, 50], 4, feeder_m=2000, spacing_m=500, excess_loss_db=0.5)
>>> # The budget of every home
>>> budgets = ont_budgets(chain.graph, pon_class="xgs-pon-n1")
>>> # Mark who passes and who needs an attenuator
>>> for n, a in chain.graph.nodes.items():
...     ok = budgets[n].passes if n in budgets else None
...     a["check"] = a["role"] if ok is None else ("passes" if ok else "add an attenuator")
>>> # How many fail, out of how many
>>> sum(not b.passes for b in budgets.values()), len(budgets)
(8, 20)
>>> # Draw the network with those marks
>>> d = topology(
...     chain.graph,
...     layout="tree",
...     root="olt",
...     node_size=(24.0, 12.0),
...     gap=(4.0, 22.0),
...     node_label=lambda n, a: f"{n}\n{budgets[n].min_loss_db:.1f} dB" if n in budgets else n,
...     node_style="check",
...     edge_label="{length_m:g} m",
... )

```

<!-- output: d as 0-6-pon-taps.svg -->
![A tapped XGS-PON tree: the OLT, 2000 m to tap 1, then taps 2 to 4 at 500 m spacing, each tap feeding a 1:4 terminal and a fifth terminal at the end; ONTs 1 to 12 in green with least losses of 15.9, 15.1 and 14.1 dB, and ONTs 13 to 20 in amber at 12.8 dB, under the 14 dB class floor](../images/0-6-pon-taps.svg)

[`network.pon.draw`](../../reference/network/pon/draw.md) charts the same chain from the OLT
to every ONT: each one's loss against the class window, then the power each receiver sees
against its sensitivity and overload, downstream and upstream. The far terminals' ONTs lose
too little at best, so at their highest power they would overload the receivers both ways:

```pycon
>>> from ictdesign.network.pon.draw import budget_drawing
>>> # Draw the budget along the line
>>> d = budget_drawing(chain, pon_class="xgs-pon-n1")
```

<!-- output: d as 0-6-pon-charts.svg -->
![Three charts for the tapped chain's 20 ONTs, from most loss to least: loss per ONT between the XGS-PON N1 minimum of 14 dB and maximum of 29 dB, with the least loss of ONTs 13 to 20 under 14 dB; downstream power at 1577 nm at the ONU between -27 dBm sensitivity and -9 dBm overload, the highest above overload for the far ONTs; and upstream at 1270 nm at the OLT between -25 and -5 dBm](../images/0-6-pon-charts.svg)

## Graphical results

The trays drawn as installed, with their bends, supports and waterfalls, from
[*Route cables through a data hall's trays*](../../howto/tray-routing.md):

![Cable trays drawn as installed over a hall of cabinets, with fittings, supports and waterfalls](../../howto/images/tray-pathways-detail.svg)

A door plan with swings and tags, from
[*Schedule a building's door hardware*](../../howto/door-hardware.md):

![A floor plan with each door drawn swinging and tagged with its opening number](../../howto/images/door-plan.svg)

Racks in their phases and a telecom room in 3D, each styled from a file, from
[*Style drawings and models with style files*](../../howto/style-files.md):

![Three racks: a new one in full ink, an existing one light gray, and one to be removed dashed and crossed out](../../howto/images/style-phases.svg)

![A telecom room in 3D: an orange runway over two see-through cabinets](../../howto/images/style-3d.svg)

A −48 V plant with the voltage at the far end of each feed, from
[*Size a −48 V feed and its battery*](../../howto/dc-power.md):

![A -48 V plant: four rectifiers and the battery on the bus, the BDFB, and three fused feeds with the voltage at each far end](../../howto/images/dc-power-plant.svg)

Camera coverage of a lobby, banded by DORI task and cut short behind the reception desk, from
[*Cover a lobby with cameras*](../../howto/camera-coverage.md):

![The lobby in plan: cameras C1 and C3 in opposite corners and C2 in the north-east corner, each with its field of view banded from identify nearest through recognize and observe to detect, cut short behind the reception desk's screen in the middle of the room, purple squares where no camera serves recognition, mostly along the walls, and a legend giving recognition over 93.5 % of the area](../../howto/images/camera-coverage.svg)

A conference room's display sized from its farthest seat, and a lecture hall's projected
image on its front wall, from
[*Size a room's display from its farthest seat*](../../howto/av-display-size.md):

![Conference 2.104 in plan: a 98 in panel on the north wall tagged TV, a long table with six chairs down each side and one at the end, the door swinging in on the south wall, and a pale green viewing area fanning out from the panel to an arc past the last seat](../../howto/images/av-conference-plan.svg)

![The front wall of Lecture 1.120 from inside the hall: the projected image S1 as a blue rectangle 3733.3 mm wide and 2100 mm high, its bottom 1000 mm above the floor, the 4200 mm ceiling, and dashed lines at the seated and standing eye heights](../../howto/images/av-lecture-elevation.svg)

Sightlines over a lecture hall's seating rake, from
[*Draw a section with lines of sight*](../../howto/section-views.md):

![A section through a raked lecture hall with sightlines from each row to the bottom of the screen](../../howto/images/section-sightlines.svg)

## What's next

A series of 0.6 releases refines wireless design: RF over fiber and active DAS, Wi-Fi,
surveys and multi-floor coverage, RF catalogs and NetBox, CBRS and private 5G. Then 0.7
finishes the routing engine in 3D and brings security and A/V into the 2D and 3D models and documents. See
the [roadmap](../../roadmap.md).

## Press kit

For writers and anyone sharing the release, the 0.6 press kit has a one-page product sheet and
a feature catalog, each feature with the code that draws it and the drawing it makes:

- [Product sheet][press-product-sheet] (PDF): one page
- [Feature catalog][press-feature-catalog] (PDF): each feature with its code and drawing

## Learn more

- [*Model a telecom room in IFC*](../../howto/ifc.md)
- [*Route cables through a data hall's trays*](../../howto/tray-routing.md)
- [*Style drawings and models with style files*](../../howto/style-files.md)
- [*Schedule a building's door hardware*](../../howto/door-hardware.md)
- [*Cover a lobby with cameras*](../../howto/camera-coverage.md)
- [*Draw an A/V room's plan, seating chart, elevation and schedule*](../../howto/av-room-drawings.md)
- [*Size a room's display from its farthest seat*](../../howto/av-display-size.md)
- [*Physical security in ICT designs*](../../topics/security.md) and
  [*A/V rooms in ICT designs*](../../topics/av.md)
- [*Size a −48 V feed and its battery*](../../howto/dc-power.md)

*Text and drawings © 2026 ictdesign.dev · CC BY 4.0*

[press-product-sheet]: ../../press/0.6/ictdesign-0.6-product-sheet.pdf
[press-feature-catalog]: ../../press/0.6/ictdesign-0.6-feature-catalog.pdf
