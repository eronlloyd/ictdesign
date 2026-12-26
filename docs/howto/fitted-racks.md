---
index: 112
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
>>> shelf = equipment("power-shelf-72kw")
>>> shelf.size_mm(), shelf.supply_w
((537, 46.2, 867.5), 60000)
>>> [(module.name, count) for module, count in shelf.holds]
[('Power supply module, 12 kW', 6), ('Power monitoring module', 1)]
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

Parts that stand beside the rack are in the same catalog. This coolant distribution unit removes
2 MW, and ships 700 kg lighter than it stands in service:

```pycon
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
>>> mgx = fitted_rack("mgx-1.2-example")
>>> mgx.load_w()
490720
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
>>> for problem in mgx.check():
...     print(problem.severity, problem.kind)
error busbar
warning power
warning weight
warning weight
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

## Build your own

Pick a frame and place parts by their lowest unit. An Open Rack counts in 48 mm units, and here
each chassis is given a load and a weight:

```pycon
>>> from ictdesign.spaces.fitted_racks import FittedRack, Placed
>>> from ictdesign.spaces.rack_products import rack_product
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
>>> rack.load_w(), rack.supply_w(), rack.gear_kg()
(54000, 60000, 835)
>>> rack.connections()
{'busbar': 14, 'ac-power': 2}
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
has its IFC class, its place in the rack, its power and weight, and ports for its power inlets and
coolant couplings:

```pycon
>>> from ictdesign.ifc.racks import rack_model
>>> model = rack_model(mgx)
>>> tray = next(e for e in model.elements if e.name == "COMPUTE TRAY 10")
>>> tray.ifc_class, tray.predefined, [port.name for port in tray.ports]
('IfcCommunicationsAppliance', 'COMPUTER', ['liquid 1', 'liquid 2'])
```

The same model can be written three ways:

```python
from ictdesign.ifc.igz import write_igz
from ictdesign.ifc.mesh import write_obj
from ictdesign.ifc.racks import rack_model, write_rack_ifc
from ictdesign.spaces.fitted_racks import fitted_rack

mgx = fitted_rack("mgx-1.2-example")
write_rack_ifc(mgx, "mgx.ifc")  # needs ictdesign[ifc]
write_igz(rack_model(mgx), "mgx.igz")  # IngeTrazo's own format
write_obj(rack_model(mgx), "mgx.obj")  # a mesh, for other 3D programs
```

IngeTrazo can't read IFC, so [`ifc.igz`](../reference/ifc/igz.md) writes its own document:
components, layers, materials, a saved scene for each view, and an IFC tag on every part. It takes
any of the library's IFC models, a whole floor too. [`ifc.mesh`](../reference/ifc/mesh.md) keeps
shapes, names and colors only.

## Hand it to operations

`fitted_to_netbox` gives the same rack as NetBox objects, in the order they are created: rack,
device and module types, then the rack with every device at its unit:

```pycon
>>> from ictdesign.spaces.fitted_racks import fitted_to_netbox
>>> data = fitted_to_netbox(mgx, "R01", "hall-1")
>>> len(data["device_types"]), len(data["devices"]), data["devices"][6]["name"]
(4, 41, 'R01-compute-10')
>>> [p for p in data["power_port_templates"] if p["name"] == "Busbar"][0]["maximum_draw"]
25000
```

NetBox has no pipe connections and counts rack units without their height. So coolant couplings
stay in the design, and a rack in 48 mm units carries `unit_mm` as a custom field, which you create
in NetBox first.

## What comes next

- Cables and transceivers join the rack, so it can be counted fully connected.
- The rest of the library places a fitted rack on a floor once it knows
  [48 mm units](https://github.com/eronlloyd/ictdesign/issues/935).

See also [Specify a rack as a product](rack-products.md), and
[`ocp_documents.toml`](../reference/data/ocp_documents.md) for the documents behind the parts.
