# Overview

`ictdesign` turns the rules of ICT design into code you can test. Instead of looking up
a conduit fill table or adding up an optical loss budget by hand, you describe the design and
the library works it out, checks it against the standard, and draws it.

## What it covers

| Area | Modules | For example |
| --- | --- | --- |
| Pathways | `pathways` | Conduit and tray fill, pulling tension, duct banks, microtrenches |
| Cabling | `cabling`, `parts` | Channels, patch cords and trunks, polarity, splices, connectors |
| Optical links | `optical` | Fiber categories, loss and power budgets, dispersion, OSNR, WDM grids and filters, acceptance testing |
| Spaces | `spaces`, `identifiers` | Rack elevations and checks, floor and data hall layouts, cable routes, bonding, backbones, capacity plans, TIA-606 identifiers |
| Power | `power` | PoE budgets and bundle heating, conductors and ampacity, branch circuits, DC plants, UPS, fault managed power |
| Planning | `planning` | Data halls from a compute requirement, test fits, failure graphs |
| Networks | `network` | Subnets, PON split plans, leaf-spine and rail-optimized fabrics, ROADM networks, GPU cluster builds for NetBox, wireless |
| Physical security | `security` | Door openings and hardware sets, egress and fire door checks, camera fields of view and DORI distances, coverage on the plan, lighting, recording storage, door and camera schedules ([topic guide](../topics/security.md)) |
| A/V | `av` | Rooms and occupant loads, seating layouts, display sizes by DISCAS, viewing angles, sightlines, panels and floor boxes, room plans, seating charts and elevations ([topic guide](../topics/av.md)) |
| Drawings | `draw`, `geometry`, `schematic`, `refsheets` | SVG, PDF, PNG and DXF output; network topologies; schematics; reference sheets; cable cross-sections |

## Principles

**Metric first.** The library works in millimeters, meters, kilograms and newtons. Imperial
units are a translation layer for input and display. See [units and naming](../topics/units.md).

**Units in names.** Every quantity carries its unit in its name, so `length_km`, `loss_db`
and `power_dbm` can't be mixed up.

**Cited data.** Every row of reference data names the public standard or data sheet it came
from. See [reference data and citations](../topics/data.md).

**No runtime dependencies.** The core library uses only the Python standard library. PDF and
DXF output are optional extras.

**NetBox-aligned.** Racks, ports, cables and their field names follow the NetBox DCIM model,
so a design can move into NetBox.
