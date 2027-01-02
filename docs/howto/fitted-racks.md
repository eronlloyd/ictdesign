---
index: 115
group: "Spaces and data halls"
summary: "a whole rack built from rack-scale parts: its bill of materials, busbar current, checks, front and solid views."
---

# Build a rack from its parts

Equipment now ships as whole racks, already fitted. This guide builds one from cataloged parts, so
its materials, power, weight and outside connections come from one definition and not from a
spreadsheet for each. It follows [Specify a rack as a product](rack-products.md), which covers the
empty frame.

The parts are rows in [`rack_equipment.toml`](../reference/data/rack_equipment.md), most of them
from the Open Compute Project's documents, read by
[`spaces.rack_equipment`](../reference/spaces/rack_equipment.md).
[`spaces.fitted_racks`](../reference/spaces/fitted_racks.md) puts them in a rack.

## Look up a part

```pycon
>>> from ictdesign.spaces.rack_equipment import equipment, equipment_views
>>> # A power shelf: its size, and what it supplies
>>> shelf = equipment("power-shelf-72kw")
>>> shelf.size_mm(), shelf.supply_w
((537, 46.2, 867.5), 60000)
>>> # What is in it
>>> [(module.name, count) for module, count in shelf.holds]
[('Power monitoring module', 1), ('Power supply module, 12 kW', 6)]
>>> # What we don't know about it yet
>>> shelf.missing()
('weight_kg',)
```

`supply_w` counts one module as a spare. `missing` names what no document gives: a value stays
missing until you have it from the maker, and is never taken as zero.

`equipment_views` draws every plan and elevation of the part at its published size, and
`equipment_view(shelf, "rear")` draws one of them:

```pycon
>>> d = equipment_views(shelf)
```

<!-- output: d as rack-equipment-power-shelf.svg -->
![Plan, front, rear, side, bottom and isometric views of a 1 OU power shelf with its six power supply modules](images/rack-equipment-power-shelf.svg)

## Know what power it takes

A part's `power` says what kind of power goes in and out: AC or DC, the phase, the voltage, and the
current or the breaker upstream. A shelf takes three-phase AC, and each supply in it one phase:

```pycon
>>> # What it takes in and gives out
>>> for spec in shelf.power:
...     print(spec.direction, spec.quantity, "x", spec.text())
in 2 x Three-phase AC, 400 to 480 V, 50 to 60 Hz
out 1 x DC, 49 to 50 V
>>> psu = equipment("psu-12kw")
>>> [spec.text() for spec in psu.power]
['Single-phase AC, 200 to 277 V, 47 to 63 Hz', 'DC, 49 to 50 V']
>>> # The same as a NetBox power port
>>> shelf.power[0].to_netbox()
{'supply': 'ac', 'phase': 'three-phase', 'voltage': 480, 'amperage': 60}
```

`module_faces` draws the front and rear of a part and names what is on them. A supply has no power
connection at its front: AC in, DC out and signals share one connector at the rear.

```pycon
>>> from ictdesign.spaces.rack_equipment import module_faces
>>> # The faces of a smaller power supply
>>> d = module_faces(equipment("psu-3kw"))
```

<!-- output: d as rack-module-psu.svg -->
![Front of a 3 kW power supply with its fan, green handle and latch and two status lights, and its rear with the exhaust over one power and signal connector](images/rack-module-psu.svg)

Some jacks look like network ports and are not. `controls` lists them with what is on their wires,
so nobody patches one to a switch:

```pycon
>>> # The monitor's jacks
>>> monitor = equipment("pmm")
>>> [(jack.count, jack.type, jack.carries) for jack in monitor.controls], monitor.ports
([(2, 'rj-45', 'RS-485 Modbus')], ())
```

## Add what stands beside the rack

Parts that stand beside the rack are in the same catalog. This coolant distribution unit removes
2 MW, and ships 700 kg lighter than it stands in service:

```pycon
>>> # A cooling unit, with its weight in use and as shipped
>>> cdu = equipment("cdu-2mw")
>>> cdu.cooling_w, cdu.weight_kg, cdu.shipping_kg
(2000000, 3129.8, 2404)
>>> d = equipment_views(cdu)
```

<!-- output: d as rack-equipment-cdu.svg -->
![Plan, front, rear, side, bottom and isometric views of a 2 MW coolant distribution unit](images/rack-equipment-cdu.svg)

## Check a published rack

`fitted_rack` reads a whole rack from
[`fitted_racks.toml`](../reference/data/fitted_racks.md). The first is the example that the OCP
MGX 1.2 rack specification works its busbar heat out for:

```pycon
>>> from ictdesign.spaces.fitted_racks import fitted_elevation, fitted_isometric, fitted_rack
>>> # A whole rack, and its load in watts
>>> mgx = fitted_rack("mgx-1.2-example")
>>> mgx.load_w()
490720
>>> # What it is made of
>>> for quantity, unit, slug, name, level in mgx.bom():
...     print(f"{quantity:>3} {name}")
  1 MGX rack frame, on the Open Rack V3 frame
 12 Power shelf, 1 RU, for an MGX rack
 18 Compute tray, 1 RU, liquid cooled
  9 Interconnect switch tray, 1 RU, liquid cooled
  2 Management switch, 1 RU
  1 Rear rack extender, to 1200 mm
  1 Busbar, 48 V DC, 5000 A, liquid cooled
  2 Rack manifold, blind mate
>>> d = fitted_elevation(mgx)
```

<!-- output: d as fitted-rack-mgx.svg -->
![Front of the MGX example rack with six power shelves at the bottom, six at the top, and compute and switch trays between](images/fitted-rack-mgx.svg)

`check` finds that the published example is slightly over the busbar's own rating, and lists what
the document leaves out:

```pycon
>>> # What is wrong with it
>>> for problem in mgx.check():
...     print(problem.severity, problem.kind)
error busbar
warning power
warning weight
warning weight
>>> # The most current in its busbar
>>> max(mgx.busbar_current_a())
5007.3
```

`fitted_views` puts the plan, all four elevations and an isometric view on one sheet:

```pycon
>>> from ictdesign.spaces.fitted_racks import fitted_views
>>> d = fitted_views(mgx)
```

<!-- output: d as fitted-rack-views.svg -->
![Plan, left, front, right, rear and isometric views of the MGX example rack](images/fitted-rack-views.svg)

## Add transceivers and cables

The rack `mgx-1.2-cabled` is the same rack with its cabling, as a planning example: the
specification gives the ports of a tray but no cabling scheme. A port is named by its unit and its
own name, so `10/net1` is port `net1` of the tray at unit 10:

```pycon
>>> from ictdesign.spaces.rack_cabling import cabling_elevation, link_rows, uplinks
>>> # The same rack with its cables
>>> cabled = fitted_rack("mgx-1.2-cabled")
>>> len(cabled.modules), len(cabled.links), len(uplinks(cabled))
(74, 131, 74)
>>> # Two of its links: the ends, the cable, the length needed and used
>>> for row in link_rows(cabled)[::58]:
...     print(row)
('3/mgmt', '45/1', '', 'RJ45-RJ45-C6A-3M-A', 2.94, 3.0)
('10/net2', 'leaf switches', '800GBASE-DR8 OSFP', 'MPO16AF-MPO16AF-OS2-15M-B', 2.44, 15.0)
('33/net4', 'leaf switches', '800GBASE-DR8 OSFP', 'MPO16AF-MPO16AF-OS2-15M-B', 1.12, 15.0)
>>> d = cabling_elevation(cabled)
```

<!-- output: d as fitted-rack-cabling.svg -->
![Front of the MGX example rack with copper cables on the left upright and fiber leaving at the top right, 72 to leaf switches and 2 to the management spine, beside its rear with the four interconnect cartridges](images/fitted-rack-cabling.svg)

That view shows the lanes and hides the counts. `cable_flows` draws the counts: each band is as wide
as the number of cables in it, at the left what stays in the rack and at the right what leaves it. It
is a [Sankey chart](flows.md), whose `keep` holds the equipment in the order it has in the rack:

```pycon
>>> from ictdesign.spaces.rack_flows import cable_flows
>>> # How many cables go each way
>>> d = cable_flows(cabled)
```

<!-- output: d as fitted-rack-flows.svg -->
![Bands of cables from the trays of the MGX rack: 57 management cables to its two management switches at the left, and 72 fibers to leaf switches and 2 to the management spine at the right](images/fitted-rack-flows.svg)

Each row of `link_rows` is a cable: where it runs, the transceiver at its near end, its part number, the length it
takes inside the rack and its own length, in meters. `uplinks` are the cables that leave the rack,
which is what the hall's cabling has to connect. The transceivers and cables are lines of
`cabled.bom()` too.

This rack holds no leaf switches. The nine switches among its trays carry the accelerators'
interconnect, and four cartridges at the rear plug into them and the compute trays, so no cable is
drawn to them at the front except management. Each tray's four 800G ports go to leaf switches
elsewhere in the hall, an assumption of this example. `interconnect` counts what the cartridges
join. The connectors come from the MGX drawings; the differential pairs are typical of a rack of 72
accelerators and need validation:

```pycon
>>> # What is in the cartridges at the back
>>> cabled.interconnect()
{'cartridges': 4, 'connectors': 108, 'pairs': 5184}
```

[`link_up`](../reference/spaces/rack_cabling.md) adds cables to a rack of your own. It picks the
shortest stock length that reaches, here from
[`stock_lengths.toml`](../reference/data/stock_lengths.md):

```pycon
>>> from ictdesign.spaces.rack_cabling import link_up
>>> # Name the pairs, and the cables are chosen
>>> pairs = [("10/mgmt", "45/1"), ("36/mgmt", "45/2")]
>>> own = link_up(mgx, pairs, "8P8C → 8P8C, Cat6A, {m} m", stock="cat6a-patch")
>>> [(link.name, link.assembly.length_m) for link in own.links]
[('10/mgmt to 45/1', 3.0), ('36/mgmt to 45/2', 2.0)]
```

`check` then covers the cabling: a port used twice, a transceiver that doesn't fit its cage, a plug
or polish that doesn't match, too long a run for the optic, and a cable too short for its path. A
second cable in a port gives:

```pycon
>>> # Two cables in one port are caught
>>> twice = link_up(own, [("11/mgmt", "45/1")], "8P8C → 8P8C, Cat6A, {m} m", length_m=3)
>>> [str(p) for p in twice.check() if p.kind == "double"]
['error (double): Two cables in 45/1.']
```

A length starts from the port's place on [the device's face](device-faces.md). Some of those places are
assumed, so confirm a length that is close.

## Work out its liquid cooling

[`rack_loop`](../reference/spaces/rack_cooling.md) shares the rack's heat between the coolant and
the room's air, and gives the flow the rack and each tray need. The rise from supply to return is
your choice: a larger one needs less flow. `check` holds the loop to the MGX specification and to
each tray's quick disconnects ([`cooling.toml`](../reference/data/cooling.md)):

```pycon
>>> from ictdesign.spaces.rack_cooling import cdus_needed, coupling_drop_kpa, rack_loop
>>> # The coolant the rack needs, 10 °C warmer when it leaves
>>> loop = rack_loop(mgx, rise_c=10, supply_c=30)
>>> loop.liquid_kw, loop.air_kw, loop.flow_lpm, loop.return_c
(417.1, 73.6, 618.1, 40)
>>> # The share of one tray
>>> loop.branches[0]
Branch(unit=10, name='Compute tray, 1 RU, liquid cooled', liquid_kw=21.26, flow_lpm=31.5)
>>> # Too much for this rack's loop
>>> for problem in loop.check():
...     print(problem)
error (heat): The rack gives 490.7 kW: MGX rack, 48 RU, extended to 1200 mm is specified for 250 kW.
error (flow): The rack needs 618.1 L/min at a rise of 10 °C: its loop is specified for 350 L/min. A rise of 17.7 °C needs no more.
warning (coupling): 18 trays need more than the 17.79 L/min a UQD08 is rated for, up to 31.5 L/min. A rise of 17.8 °C needs no more.
warning (air): 73.6 kW is left for the room's air, over the 15 kW a contained aisle cools in a rack.
>>> # The least rise that works
>>> loop.least_rise_c
17.8
```

This example rack gives almost twice the heat of the specification's own cooling table, and at a
rise of 10 °C it needs too much flow. A rise of 18 °C brings the flow within the loop and the
couplings. The heat, and what is left for the air, stay over:

```pycon
>>> # Let the coolant rise 18 °C instead
>>> loop = rack_loop(mgx, rise_c=18, supply_c=30)
>>> loop.flow_lpm, [p.kind for p in loop.check()]
(343.4, ['heat', 'air'])
>>> # The pressure lost in one coupling
>>> coupling_drop_kpa("uqd-08", loop.branches[0].flow_lpm)
11.7
>>> # Cooling units for eight such racks, and a spare
>>> cdus_needed([loop] * 8, spare=1)
3
```

`rear_door_kw` takes a rear door's rating off the heat left for the air. The specification of the
door in the catalog gives no rating, so use its maker's. The pressure drop inside a tray is its
maker's too.

## Fill a chassis with standard modules

The chassis parts of an Open Rack are envelopes: their inside is the maker's. Much of what fills one
is standard, though. [`spaces.module_bays`](../reference/spaces/module_bays.md) has the sizes of
drives, cards and power supplies from their own standards, and the five types of bay of the MGX
specification, in [`module_bays.toml`](../reference/data/module_bays.md). `fit` says how many go in
by size alone, or why none does:

```pycon
>>> from ictdesign.spaces.module_bays import bay_type, fit, module_standard
>>> # How many drives fit in one bay?
>>> b = bay_type("mgx-b")
>>> fit(module_standard("e1s-15mm"), b.width_mm, 40.4, b.short_mm).count
7
>>> # And why another drive doesn't
>>> fit(module_standard("e1l-18mm"), b.width_mm, 40.4, b.long_mm).why
'E1.L drive, 18 mm is 318.75 mm deep: the bay is 318 mm'
```

An OCP NIC 3.0 network card comes in four sizes. Two of the small ones side by side stand at least
89 mm from center to center, so a type C bay takes one of them or one dual card in each layer:

```pycon
>>> # Network cards, in one layer
>>> c = bay_type("mgx-c")
>>> [fit(module_standard(n), c.width_mm, 20, c.long_mm).count for n in ("ocp-nic-sff", "ocp-nic-dsff")]
[1, 1]
```

`Chassis` puts bays side by side. A bay has a type, the first of the four locations it takes, a row,
a height in units and a depth. `check` finds bays that overlap or stick out, and modules that don't
fit:

```pycon
>>> from ictdesign.spaces.module_bays import Bay, Chassis
>>> # Fill the bays of a server
>>> card = "pcie-full-height-full-length"
>>> server = Chassis(
...     "Storage server, 2 RU",
...     (
...         Bay("mgx-b", 1, module=card),
...         Bay("mgx-b", 1, row=2, module=card),
...         Bay("mgx-c", 2, units=2, deep="short", module="e3s"),
...         Bay("mgx-b", 4, deep="short", module="drive-2-5in-15mm"),
...         Bay("mgx-b", 4, row=2),
...     ),
...     height_mm=88.9,
... )
>>> # An empty list: everything fits
>>> server.check()
[]
>>> server.modules()
{'pcie-full-height-full-length': 2, 'e3s': 18, 'drive-2-5in-15mm': 2}
>>> # A drive too long for its bay is caught
>>> [str(p) for p in Chassis("Too deep", (Bay("mgx-a", module="e1l-9-5mm"),)).check()]
['error (module): Row 1 - Long 1.A: E1.L drive, 9.5 mm is 318.75 mm deep: the bay is 318 mm.']
```

`equipment` makes a part of it, so everything on this page works on it. The front shows each bay,
empty or filled. The bays have the names MGX gives them, and the numbers of modules are the most that
fit by size, before connectors, carriers and air:

```pycon
>>> from ictdesign.spaces.device_faces import face_drawing
>>> # Use the server like any other equipment
>>> part = server.equipment(load_w=900, weight_kg=28)
>>> d = face_drawing(part)
```

<!-- output: d as fitted-rack-chassis.svg -->
![Front of a 2 RU server: two cards in bays at the left, eighteen E3.S drives in a two unit bay in the middle, two 2.5 inch drives at the right and an empty bay over them](images/fitted-rack-chassis.svg)

The plan shows how far each goes in from the front, the lower edge:

```pycon
>>> from ictdesign.spaces.rack_equipment import equipment_view
>>> d = equipment_view(part, "top")
```

<!-- output: d as fitted-rack-chassis-plan.svg -->
![Plan of the server with the outline of each bay and module at its depth](images/fitted-rack-chassis-plan.svg)

The 3D model and NetBox read the same record of each bay. In the model the chassis is open where a bay
is, and each module is a part of its own:

```pycon
>>> from ictdesign.ifc.racks import equipment_model
>>> # Every module has its place in 3D
>>> modules = equipment_model(part).elements[1:]
>>> len(modules), modules[2].name, modules[2].origin
(22, 'E3.S R1.2 2.3.C-1', (141.083, 0.0, 77.64))
```

NetBox gets a module bay for each bay and each module's place, with the kinds of module a bay takes,
and the modules in them:

```pycon
>>> from ictdesign.spaces.fitted_racks import FittedRack, Placed, fitted_to_netbox
>>> from ictdesign.spaces.rack_products import rack_product
>>> # Put it in a rack, and get the records for NetBox
>>> one = FittedRack(rack_product("two-post-45u"), (Placed(10, part),))
>>> data = fitted_to_netbox(one, "R03", "hall-1")
>>> [t["model"] for t in data["module_types"]]
['PCIe card, full height, full length', 'E3.S drive', '2.5 in drive, 15 mm']
>>> data["module_bay_templates"][0]
{'device_type': 'bay-chassis-ru', 'name': 'Row 1 - Long 1.B', 'position': 'Row 1 - Long 1.B', 'description': 'Takes: card, drive'}
>>> len(data["module_bay_templates"]), len(data["modules"])
(27, 22)
```

`chassis_types` gives a few generic ones to plan with, which are in the catalog too.

## Build your own

Pick a frame and place parts by their lowest unit. An Open Rack counts in 48 mm units, and here
each chassis is given a load and a weight:

```pycon
>>> from ictdesign.spaces.fitted_racks import FittedRack, Placed
>>> from ictdesign.spaces.rack_products import rack_product
>>> # Fit a rack of your own: units, busbar and power shelves
>>> chassis = equipment("chassis-2ou")
>>> rack = FittedRack(
...     rack_product("orv3", {"busbar": 1}),
...     (
...         *(Placed(1 + 2 * i, chassis, load_w=4500, weight_kg=60) for i in range(12)),
...         Placed(25, shelf, weight_kg=45),
...         Placed(26, equipment("battery-shelf-15kw"), weight_kg=70),
...     ),
...     name="Compute rack, 54 kW",
... )
>>> # What it draws, what it is supplied, and its weight in kg
>>> rack.load_w(), rack.supply_w(), rack.gear_kg()
(54000, 60000, 835)
>>> rack.connections()
{'busbar': 14, 'ac-power': 2}
>>> # What is wrong with it
>>> for problem in rack.check():
...     print(problem)
error (brace): Open Rack V3 frame, 44 OU carries 835 kg: over 800 kg it needs a cross brace, at OU 18 to 27.
warning (weight): No weight given for busbar: the load leaves them out.
```

The weights here are examples, not published values. `fitted_isometric` draws the rack as solids:

```pycon
>>> d = fitted_isometric(rack)
```

<!-- output: d as fitted-rack-isometric.svg -->
![Isometric view of an Open Rack V3 frame with twelve compute chassis, a power shelf and a battery shelf](images/fitted-rack-isometric.svg)

`rack.bom(racks=40)` counts the parts of forty of them.

## Take it into 3D

[`ifc.racks`](../reference/ifc/racks.md) makes an IFC model of a part or a whole rack. Each piece
has its IFC class, its place in the rack, its power and weight, and ports for its power inlets,
coolant couplings and network connections:

```pycon
>>> from ictdesign.ifc.racks import rack_model
>>> # One tray in the 3D model, with its ports
>>> model = rack_model(mgx)
>>> tray = next(e for e in model.elements if e.name == "COMPUTE TRAY 10")
>>> tray.ifc_class, tray.predefined, [port.name for port in tray.ports]
('IfcCommunicationsAppliance', 'COMPUTER', ['liquid 1', 'liquid 2', 'net1', 'net2', 'net3', 'net4', 'mgmt'])
```

The same model can be written three ways:

```python
from ictdesign.ifc.igz import write_igz
from ictdesign.ifc.mesh import write_obj
from ictdesign.ifc.racks import rack_model, write_rack_ifc
from ictdesign.spaces.fitted_racks import fitted_rack

# Write the rack for other programs
mgx = fitted_rack("mgx-1.2-example")
write_rack_ifc(mgx, "mgx.ifc")  # needs ictdesign[ifc]
write_igz(rack_model(mgx), "mgx.igz")  # IngeTrazo's own format
write_obj(rack_model(mgx), "mgx.obj")  # a mesh, for other 3D programs
```

IngeTrazo can't read IFC, so [`ifc.igz`](../reference/ifc/igz.md) writes its own document:
components, layers, materials, a saved scene for each view, and an IFC tag on every part. It takes
any of the library's IFC models, a whole floor too. [`ifc.mesh`](../reference/ifc/mesh.md) keeps
shapes, names and colors only. The whole catalog can go over at once:
[Build an IngeTrazo component library](ingetrazo-library.md).

A cabled rack's model has its transceivers, and its cables along their paths, each connected to the
ports at its ends.

## Find one part in every file

A rack breaks down into its frame and its devices, a device into its ports and module bays, and a
bay into the module in it, as NetBox does it. Every drawing and model has the same breakdown, and
a part has the same id in each: `data-id` in an SVG, the key its GlobalId is made from in IFC, and
`ictdesign.key` in an IngeTrazo document. [`draw.parts`](../reference/draw/parts.md) lists the
parts of a drawing:

```pycon
>>> from ictdesign.draw.parts import part_tree
>>> from ictdesign.spaces.fitted_racks import fitted_elevation, fitted_rack
>>> # Every part has a name you can find it by
>>> [whole] = part_tree(fitted_elevation(fitted_rack("mgx-1.2-cabled")))
>>> tray = next(p for p in whole.parts if p.id == "rack:mgx-1.2-cabled/compute:10")
>>> for part in tray.parts[-1].walk():
...     print(part.kind, part.id)
bay rack:mgx-1.2-cabled/compute:10/bay:Bay 4.B
bay rack:mgx-1.2-cabled/compute:10/bay:PCIe 2
port port:rack:mgx-1.2-cabled/compute:10:osfp3
module port:rack:mgx-1.2-cabled/compute:10:osfp3/module:1
port port:rack:mgx-1.2-cabled/compute:10:osfp4
module port:rack:mgx-1.2-cabled/compute:10:osfp4/module:1
```

Alike devices are drawn once and placed many times, so in Inkscape a tray is a clone you can
select, and in a DXF file a block.

## Hand it to operations

`fitted_to_netbox` gives the same rack as NetBox objects, in the order they are created: rack,
device and module types, then the rack with every device at its unit:

```pycon
>>> from ictdesign.spaces.fitted_racks import fitted_to_netbox
>>> # The same rack as NetBox records
>>> data = fitted_to_netbox(mgx, "R01", "hall-1")
>>> len(data["device_types"]), len(data["devices"]), data["devices"][6]["name"]
(4, 41, 'R01-compute-10')
>>> [p for p in data["power_port_templates"] if p["name"] == "Busbar"][0]["maximum_draw"]
25000
```

A cabled rack adds its interfaces, with four `interconnect` ports on each tray, its transceivers as modules in their bays, and every cable with
both ends in the rack:

```pycon
>>> # With the cables, there are ports and modules too
>>> data = fitted_to_netbox(cabled, "R01", "hall-1")
>>> len(data["interface_templates"]), len(data["modules"]), len(data["cables"])
(69, 74, 57)
```

Every power port carries its kind of power in its description, and the RS-485 jacks go in as console
ports. Name the power panel to get a power feed for each input from outside the rack. The MGX
specification does not say what its power shelf takes, so this is the rack you built above:

```pycon
>>> # Name the panel that feeds it
>>> data = fitted_to_netbox(rack, "R02", "hall-1", power_panel="PDU-A")
>>> for feed in data["power_feeds"]:
...     print(feed["name"], feed["supply"], feed["phase"], feed["voltage"], feed["amperage"])
R02-power-shelf-25-AC1 ac three-phase 480 60
R02-power-shelf-25-AC2 ac three-phase 480 60
```

NetBox has no pipe connections and counts rack units without their height. So coolant couplings
stay in the design, and the rack type carries the height of its units in the custom field `unit_mm`.
NetBox refuses a field it does not know, so the records start with the definitions of theirs. Create
those first:

```pycon
>>> # The custom fields to create before the rest
>>> [(f["name"], f["type"], f["object_types"]) for f in data["custom_fields"]]
[('unit_mm', 'decimal', ['dcim.racktype'])]
```

The library's own tests load racks like these into a NetBox server and compare every field it kept
with what was sent.

## Print the whole catalog

[`write_catalog`](../reference/cabling/rack_catalog.md) writes one PDF of everything on this page: the
fitted racks, the frames, the rack-scale parts, and the library's cables, transceivers and passive
parts, a sheet for each, after a contents page with links:

```python
from ictdesign.cabling.rack_catalog import write_catalog

# Every product in the library, as a PDF
write_catalog("catalog.pdf")  # needs ictdesign[pdf]
```

`rack_sheets` gives the sheets of one rack:

```pycon
>>> from ictdesign.cabling.rack_catalog import rack_sheets
>>> # Four sheets for one rack
>>> views, flows, cabling, parts = rack_sheets(cabled)
>>> d = views
```

<!-- output: d as fitted-rack-sheet.svg -->
![Catalog sheet of the cabled MGX rack: its views, specification, connections, checks and source](images/fitted-rack-sheet.svg)

## See also

- [Count a hall of fitted racks](hall-of-fitted-racks.md): place racks like these on a floor, and sum
  their power, cooling and connections.
- [Specify a rack as a product](rack-products.md), the empty frame.
- [Lay out a device's face](device-faces.md), which these parts use.
- [`ocp_documents.toml`](../reference/data/ocp_documents.md), the documents behind the parts.
