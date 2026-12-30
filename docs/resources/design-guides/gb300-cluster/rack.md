# The rack and its power

The NVL72 arrives as one rack, built and tested as a unit. Nobody chooses how many servers go in it.
What is left to design is the place it stands in: the floor under it, the power above it and the way
it gets there.

## What is in it

```pycon
>>> from ictdesign.spaces.racks import Device, Rack, RackType, device_type, elevation, rack_report
>>> # The rack itself, then what fills it from unit 3 up
>>> mgx = RackType(
...     "NVL72 rack, 48U, 600 × 1068 mm",
...     48,
...     outer_width_mm=600,
...     outer_height_mm=2495,
...     outer_depth_mm=1068,
...     mounting_depth_mm=900,
... )
>>> parts = (
...     ("nvidia-nvl72-power-shelf", range(3, 7)),
...     ("nvidia-gb300-compute-tray", range(7, 15)),
...     ("nvidia-nvlink5-switch-tray", range(15, 24)),
...     ("nvidia-gb300-compute-tray", range(24, 34)),
...     ("nvidia-nvl72-power-shelf", range(34, 38)),
...     ("nvidia-sn2201", range(38, 40)),
... )
>>> # One device in every unit listed
>>> devices = [Device(device_type(slug), unit) for slug, units in parts for unit in units]
>>> rack = Rack(mgx, devices, name="CR-01")
>>> rack_report(rack).u_used, len(devices)
(37.0, 37)
>>> d = elevation(rack, faces=("front",))
```

<!-- output: d as nvl72-rack.svg -->
![Front elevation of the NVL72 rack from the bottom: four power shelves, eight compute trays, nine NVLink switch trays, ten compute trays, four power shelves and two management switches](images/nvl72-rack.svg){ width=300 }

The NVLink switches sit in the middle so that the copper to the trays above and below is short. The
exact units here are this guide's drawing, not a dimension to build from.

## What it weighs

HPE gives its version as 3,300 lb with the coolant in it. Over the rack's own footprint:

```pycon
>>> # Pounds to kilograms, then the load over the rack's footprint in kN/m²
>>> weight_kg = 3300 * 0.45359237
>>> footprint_m2 = 0.600 * 1.068
>>> round(weight_kg), round(weight_kg * 9.80665 / 1000 / footprint_m2, 1)
(1497, 22.9)
```

That is about 23 kN/m², or nearly 480 lb/ft², under the rack itself. Equipment floors are often
rated at 7 to 12 kN/m². The rating is spread over the aisles too, so a floor may still carry the
rack, but a structural engineer has to say so. Check the whole route from the truck: dock, lift,
ramps and any raised floor.

## What it draws

Published figures for the GB300 rack don't agree, because they measure different things:

| Figure | Value | Use it for |
| --- | --- | --- |
| HPE, thermal design power | 132 kW | Cooling, and the steady load |
| Lenovo, thermal design power | 135 kW | The same, for that maker's rack |
| HPE and Lenovo, peak | 155 kW | Short peaks, which the supplies must ride through |
| HPE, suggested busway | 192 kW | Sizing the busway to the rack |
| NVIDIA, one scalable unit | 1.2 MW | The room: eight racks and everything beside them |

This guide uses 132 kW a rack. Eight of them are 1,056 kW, which leaves 144 kW of NVIDIA's 1.2 MW
for the network, storage and management racks. Get the final number from the maker of the rack you
buy.

## Power that survives a failure

Each of the eight shelves holds six 5.5 kW supplies, 33 kW in all, and turns AC into 50 V DC on a
busbar that runs down the rack. Every tray draws from the busbar. The shelves are in two halves, so
that either half alone can carry the rack:

```pycon
>>> # Six power supplies of 5.5 kW in a shelf, and four shelves on a side
>>> shelf_kw = 6 * 5.5
>>> shelf_kw, 4 * shelf_kw
(33.0, 132.0)
```

Four shelves give 132 kW, exactly the steady load. So the two halves must come from two separate
sources, A and B, all the way back to the switchboards. Then each shelf has a feed of its own:

```pycon
>>> from ictdesign.power.circuits import Feed
>>> # What a 60 A feed may carry at each voltage
>>> for volts in (400, 415, 480):
...     feed = Feed("A1", volts, 60, "three-phase")
...     print(f"{volts} V: {shelf_kw} kW of the {feed.available_w / 1000:.1f} kW a 60 A feed may carry")
400 V: 33.0 kW of the 33.3 kW a 60 A feed may carry
415 V: 33.0 kW of the 34.5 kW a 60 A feed may carry
480 V: 33.0 kW of the 39.9 kW a 60 A feed may carry
```

A 60 A three-phase circuit for each shelf holds at all three voltages, with the NEC's 80 % rule for
continuous loads. At 400 V there is almost nothing to spare. That is **eight circuits to a rack**
and 64 to a scalable unit, so most designs hang a busway over the row rather than run 64 cables from
panels.

```pycon
>>> per_side_kw = 8 * 4 * shelf_kw
>>> per_side_kw  # what side A alone must carry when side B fails
1056.0
```

## What goes wrong

- **A feed of half the size.** Each side is idle at half load for years, so an undersized one goes
  unnoticed until the other side fails.
- **Load that moves together.** Training steps make thousands of GPUs draw power and stop in the
  same instant. The GB300's supplies store some energy to smooth this, but tell the electrical
  engineer: generators and UPS systems feel it.
- **Air for the shelves.** The supplies are cooled by air, and so are the network adapters and
  drives. A rack cooled by liquid still needs cold air at its front, as [the next page](cooling.md)
  works out.

## Sources

NVIDIA's [DGX GB rack scale systems user
guide](https://docs.nvidia.com/dgx/dgxgb200-user-guide/hardware.html) for the trays and shelves, and
its [reference architecture for DGX GB300](https://docs.nvidia.com/pdf/dgx-spod-gb300-ra.pdf) for
the 1.2 MW. The rack's size, weight and power are from HPE's
[QuickSpecs](https://www.hpe.com/us/en/collaterals/collateral.a50009244enw.html) and Lenovo's
[product guide](https://lenovopress.lenovo.com/lp2357-lenovo-nvidia-gb300-nvl72-rack-scale-ai). The
80 % rule is that of the NEC for continuous loads (NFPA 70, 210.20(A) and 215.3).

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
