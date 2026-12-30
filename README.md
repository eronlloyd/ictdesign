# ictdesign

**Design ICT infrastructure as code.** `ictdesign` is a Python library of calculations,
reference data and drawings for the physical layer: pathways, cabling, optical links, racks,
data halls, power and networks, and the physical security and A/V systems that share the
building with them. Describe the design once, as a model, and get the loss
budget, the checks, the drawings, the cable schedule and the NetBox objects from it, so they
can never disagree.

[![PyPI](https://img.shields.io/pypi/v/ictdesign)](https://pypi.org/project/ictdesign/)
[![Python](https://img.shields.io/pypi/pyversions/ictdesign)](https://pypi.org/project/ictdesign/)
[![License](https://img.shields.io/pypi/l/ictdesign)](https://github.com/eronlloyd/ictdesign/blob/main/LICENSE)
[![Docs](https://img.shields.io/badge/docs-ictdesign.dev-2f6fb0)](https://www.ictdesign.dev)

[![A data hall floor plan drawn by ictdesign: the entrance room and main distribution area, rows of cabinets, aisles, pathways, clearances, a column grid, dimensions and a legend](https://raw.githubusercontent.com/eronlloyd/ictdesign/main/docs/images/readme/data-hall.svg)](https://www.ictdesign.dev/howto/floor-plan/)

- **One model, every output.** Plans, elevations, splice sheets, single lines, schedules,
  loss budgets and NetBox objects all come from the same description.
- **Deterministic and cited.** The same input gives the same drawing, byte for byte, and
  every limit comes from a data row that names its standard or data sheet.
- **Checked, not eyeballed.** Checks say what is wrong and where, and the design becomes the
  test plan: an OTDR trace is accepted against the channel it was built from.
- **Metric-native, no runtime dependencies.** Every name carries its unit (`length_m`,
  `loss_db`); imperial values are a translation layer.

Documentation, with a tutorial, how-to guides and the full API reference, is at
[www.ictdesign.dev](https://www.ictdesign.dev). Read why it matters in
[ICT design as code](https://www.ictdesign.dev/blog/2026/12/13/infrastructure-as-code/).

The code is free to use, in commercial work too, under the Apache License 2.0; the documentation
and reference sheets are CC BY 4.0. [License](#license) says which covers what.

## Install

```sh
pip install ictdesign
```

Python 3.12 or later. Drawings are written as SVG with the standard library alone; the
`pdf`, `dxf` and `png` extras add PDF, DXF and PNG (`pip install "ictdesign[pdf,dxf,png]"`),
and `plot` plots OTDR traces in a notebook. Until 0.5 the library was called `ictdesigntools`;
see [upgrading](https://www.ictdesign.dev/intro/install/#upgrading-from-ictdesigntools).
The `ifc` extra (`pip install "ictdesign[ifc]"`) adds IfcOpenShell, which is LGPL-3.0-or-later:
the library imports it only when you call for IFC, and does not include or ship it.

## A tour in eight examples

Every example below runs as a test on each change to the library, and every image is the
output of the code above it.

### Size a conduit

Twelve Cat 6A and two outside plant fiber cables, in two sizes of EMT, against the NEC
Chapter 9 fill limit:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways import conduit
>>> cables = [CableLine.of("cat6a", 12), CableLine.of("fiber-osp", 2)]
>>> # How full is each size of conduit with these cables?
>>> for size in (41, 53):  # metric designators: trade sizes 1-1/2 and 2
...     r = conduit.calculate("emt", size, cables)
...     print(f"{r.trade_size} {r.conduit_label}: {r.fill_pct:.1f}% of {r.limit_pct:.0f}%")
1-1/2 EMT: 54.8% of 40%
2 EMT: 33.3% of 40%
```

### Build a fiber channel, budget it and draw it

A channel from catalog part numbers: two 3 m LC duplex cords and a 1.2 km single-mode
backbone, joined by two adapters. The loss comes from cited limits, and the drawing comes from
the same object:

```pycon
>>> from ictdesign.cabling.catalog import channel
>>> from ictdesign.cabling.channels import channel_drawing
>>> # A link from switch to switch: cords, panels and the cable between
>>> link = channel(
...     [
...         "2LCU-2LCU-OS2-3M-B",
...         "lc-adapter",
...         "2LCU-2LCU-OS2-1.2KM-B",
...         "lc-adapter",
...         "2LCU-2LCU-OS2-3M-B",
...     ],
...     "Building 1 to building 2",
... )
>>> for row in link.loss(1310):
...     print(f"{row.what}: {row.db:.2f} dB")
Fiber, 1206 m: 1.21 dB
Mated pairs, 2 × 0.75 dB: 1.50 dB
>>> d = channel_drawing(link)
```

<!-- output: d as docs/images/readme/channel.svg -->
![The channel drawn from its model: a 3 m LC duplex cord, an LC adapter, 1.2 km of yellow OS2 cable shown coiled, a second adapter and a 3 m cord, with a dimension for each part and the channel's overall length](https://raw.githubusercontent.com/eronlloyd/ictdesign/main/docs/images/readme/channel.svg)

Then the power budget for a pair of 10GBASE-LR transceivers over it:

```pycon
>>> from ictdesign.optical.budget import PowerInput, calculate_power
>>> # Compare the loss with what the optics allow
>>> loss = round(link.total_loss(1310), 2)
>>> budget = calculate_power(PowerInput.from_preset("10gbase-lr", attenuation_max_db=loss))
>>> budget.passes, round(budget.sensitivity_margin_db, 2)
(True, 3.49)
```

### Accept the link with an OTDR trace

The design says what an OTDR should see, so it becomes the acceptance test. A trace is read
from an SR-4731 `.sor` file, or synthesized, as here, with a 0.4 dB splice the design doesn't
have, 600 m in:

```pycon
>>> from ictdesign.optical import otdr
>>> from ictdesign.optical.otdr.draw import Limits, trace_drawing
>>> from ictdesign.optical.testing import otdr_events
>>> # A made-up OTDR trace with one extra event, compared with the design
>>> shot = otdr.synthetic(link, 1310, 10, seed=4, extra=[otdr.SyntheticEvent(600.0, 0.4)])
>>> print(otdr.compare(shot, link).lines()[-1])
  error: a non-reflective event at 600 m the design does not have (0.4 dB): a splice, or a bend if it loses more at 1550 nm
>>> trace = trace_drawing(
...     shot,
...     expected=otdr_events(link, 1310),
...     limits=Limits(event_loss_db=0.3, reflective_loss_db=0.75),
... )
```

<!-- output: trace as docs/images/readme/otdr.svg -->
![An OTDR trace at 1310 nm: the backscatter falls slowly along 1.2 km, with reflective events at 3 m and 1203 m marked as designed, a red dashed marker at 600 m for the unplanned 0.40 dB event, and an event table below in which it fails against its 0.30 dB limit](https://raw.githubusercontent.com/eronlloyd/ictdesign/main/docs/images/readme/otdr.svg)

### Draw a cable assembly from one line of text

Assemblies are written the way people say them, and get a part number, a NetBox cable
profile, a TIA-568 lane map and a drawing:

```pycon
>>> from ictdesign.cabling.assemblies import assembly_drawing
>>> from ictdesign.cabling.build import parse
>>> # Describe a cable in words, and get its part number
>>> fanout = parse("MPO-8/APC/pinned → 8 × LC/UPC, OS2, 5 m, type A, legs 0.5 m")
>>> fanout.part_number, fanout.profile.slug
('MPO8AM-8LCU-OS2-5M-A-L0.5', 'breakout-1c8p-8c1p')
>>> d = assembly_drawing(fanout)
```

<!-- output: d as docs/images/readme/breakout.svg -->
![An MPO-8 to eight LC breakout drawn from one line of text: a green MPO plug, 5 m of yellow single-mode cable to a furcation, eight blue LC plugs, both end faces enlarged and the lane map below](https://raw.githubusercontent.com/eronlloyd/ictdesign/main/docs/images/readme/breakout.svg)

A typo gets an error that says how to fix it, which an agent can act on in one step:

```pycon
>>> from ictdesign.cabling.build import BuildError
>>> # A cable that can't be made says why
>>> try:
...     parse("2 x LC/UPC -> 2 x LC/UPC, OM6, 3 m")
... except BuildError as e:
...     print(e)
“OM6” is not a cable type. Did you mean OM5?
  2 x LC/UPC -> 2 x LC/UPC, OM6, 3 m
                            ^^^
```

A hybrid cable is an assembly with fiber and DC power pairs under one jacket, with their
voltage drop:

```pycon
>>> from ictdesign.cabling import assemblies, build
>>> # A hybrid cable: two fibers, and two 12 AWG conductors for power
>>> radio = build.parse("2 × LC/APC → 2 × LC/APC, OS2 + 2 × 12 AWG Cu stranded, 60 m")
>>> radio.voltage_drop_v(10)
6.38
>>> d = assemblies.assembly_drawing(radio)
```

<!-- output: d as docs/images/readme/hybrid.svg -->
![A fiber and power hybrid cable as one jacket: duplex LC/APC legs and one pair of bare 12 AWG conductors, red and black, at each end](https://raw.githubusercontent.com/eronlloyd/ictdesign/main/docs/images/readme/hybrid.svg)

### Lay out a rack

A rack as text, one line a device, checked for space, weight and power, and drawn front and
rear:

```pycon
>>> from ictdesign.spaces.rackbuild import parse
>>> from ictdesign.spaces.racks import elevation, rack_report
>>> # A rack as text: unit, name and part
>>> rack = parse(
...     """
... rack A01, generic-cabinet-42u-600x1070, power 5 kW
... U42 PP-A01-1, patch-panel-24-1u
... U41 cable-manager-1u
... U40 SW-A01-1, switch-48-1u
... U20 Web-1, server-2u
... U18 Web-2, server-2u
... U10 rear UPS-A01, ups-2u
... 0U PDU-A01-L, pdu-1u
... """
... )
>>> # True means nothing is wrong with the rack
>>> rack_report(rack).passes
True
>>> d = elevation(rack)
```

<!-- output: d as docs/images/readme/rack.svg -->
<img src="https://raw.githubusercontent.com/eronlloyd/ictdesign/main/docs/images/readme/rack.svg" width="300" alt="The front and rear elevations of cabinet A01: a patch panel, a cable manager and a switch at the top, two 2U servers in the middle and a UPS mounted from the rear, with the rack units numbered">

### Check a branch circuit

Power feeds are shaped as NetBox keeps them, and checked against the NEC (2020, 2023 or
2026), down to why a circuit fails:

```pycon
>>> from ictdesign.power.circuits import Circuit, Feed, Load
>>> from ictdesign.power.conductors import conductor
>>> # 5.2 kW on a 30 A circuit at 208 V, 45 m away
>>> feed = Feed("PP-1A-12", voltage_v=208, amperage_a=30, power_panel="PP-1A")
>>> big = Circuit(feed, conductor("12 AWG Cu"), 45, loads=[Load("A02", 5200)]).calculate()
>>> print(big.failures[1])
PP-1A-12 drops 5.6 % over 45 m of 12 AWG Cu; NEC 210.19 advises at most 3 %.
```

### Export to NetBox, at scale

A whole NVIDIA DGX H100 cluster at one, two and four scalable units, as the NetBox devices,
interfaces and cables a contractor would pull:

```pycon
>>> from ictdesign.network import netbox
>>> # Count what a cluster of one, two and four units adds to NetBox
>>> for sus in (1, 2, 4):
...     n = netbox.counts(netbox.to_netbox(netbox.superpod_build("dgx-h100", sus)))
...     print(sus, sum(n["devices"].values()), n["interfaces"], sum(n["cables"].values()))
1 56 1976 572
2 109 3649 1146
4 215 6995 2294
```

### Print a reference sheet

Seven one-page sheets (RJ45 pinouts, a connector field guide, connector types, PoE, MPO
polarity, fiber cables and the fiber color code), each with its data as JSON and CSV, licensed
CC BY 4.0:

```pycon
>>> from ictdesign.refsheets import sheet
>>> # Two reference sheets from the library
>>> d = sheet("fiber-color-code").page("wide")
>>> types = sheet("connector-types").page("wide")
```

<!-- output: d as docs/images/readme/fiber-color-code.svg -->
<!-- output: types as docs/images/readme/connector-types.svg -->
![The fiber color code sheet: the twelve TIA-598 fiber and tube colors in order, positions 13 to 48 repeating them with a stripe, a worked example finding fiber 37 of a 144-fiber cable, and the premises jacket colors](https://raw.githubusercontent.com/eronlloyd/ictdesign/main/docs/images/readme/fiber-color-code.svg)

![The connector types sheet: thirteen plugs the library draws, from LC, SC and MPO to RJ45 and F, each with its end face in UPC blue and APC green, its side view, the standard or maker that defines it and its cited facts, and the three end-face polishes](https://raw.githubusercontent.com/eronlloyd/ictdesign/main/docs/images/readme/connector-types.svg)

## More from the library

Each of these was drawn by `ictdesign` from a model, by code on the page it links to.

| | | |
| :---: | :---: | :---: |
| [![Cassette CAS-1: twelve front adapters, each joined by a pigtail to a splice on the cable behind it](https://raw.githubusercontent.com/eronlloyd/ictdesign/main/docs/images/readme/trace-cassette.svg)](https://www.ictdesign.dev/howto/detail-sheets/) | [![Sheet T-102 of a Division 27 drawing set for an AI cluster](https://raw.githubusercontent.com/eronlloyd/ictdesign/main/docs/images/readme/h100-su-t-102.svg)](https://www.ictdesign.dev/blog/2026/12/10/h100-su-drawing-set/) | [![A splice diagram with each fiber by number and color, and a splitter](https://raw.githubusercontent.com/eronlloyd/ictdesign/main/docs/images/readme/splice-sheet.svg)](https://www.ictdesign.dev/blog/2026/12/07/splice-diagrams/) |
| **Cassette detail sheets** | **Drawing sets** | **Splice diagrams** |
| [![A power single line from the utility to the rack PDUs](https://raw.githubusercontent.com/eronlloyd/ictdesign/main/docs/images/readme/power-single-line.svg)](https://www.ictdesign.dev/blog/2026/12/08/schematics/) | [![ROADM passbands narrowing through six WSS passes](https://raw.githubusercontent.com/eronlloyd/ictdesign/main/docs/images/readme/roadm-passband-75.svg)](https://www.ictdesign.dev/howto/roadm-path/) | [![A leaf and spine fabric with one route highlighted](https://raw.githubusercontent.com/eronlloyd/ictdesign/main/docs/images/readme/topology-route.svg)](https://www.ictdesign.dev/reference/draw/graph/) |
| **Single line diagrams** | **ROADM channel charts** | **Network topologies** |
| [![A lobby with three cameras, their fields of view banded by DORI task and cut short behind a screen, and the gaps in recognition marked](https://raw.githubusercontent.com/eronlloyd/ictdesign/main/docs/images/readme/camera-coverage.svg)](https://www.ictdesign.dev/howto/camera-coverage/) | [![An office with its doors open on their swings, tagged with their numbers and hardware sets](https://raw.githubusercontent.com/eronlloyd/ictdesign/main/docs/images/readme/door-plan.svg)](https://www.ictdesign.dev/howto/door-hardware/) | [![A training room with its display, viewing area, seats, tables and devices](https://raw.githubusercontent.com/eronlloyd/ictdesign/main/docs/images/readme/av-room-plan.svg)](https://www.ictdesign.dev/howto/av-room-drawings/) |
| **Camera coverage** | **Door hardware** | **A/V rooms** |

## Drawings, in any format

`draw` describes a drawing once, in millimeters, and writes it as SVG, PDF or DXF. A
component is drawn once and placed many times (SVG `<use>`, DXF blocks), and `Meta` gives a
part an id, a kind, data and a link, which the SVG carries as `data-` attributes and
`<a href>` for interactive pages, and the PDF as link annotations:

```python
from ictdesign.draw import Circle, Component, Drawing, Meta, Rect, Use, to_svg, translate

# Draw a jack once, then use it six times
jack = Component("jack", (Rect(0, 0, 10, 8, stroke="#000", rx=1.5), Circle(5, 4, 2, fill="#333")))
ports = [
    Use(jack, translate(4 + 12.5 * i, 5), meta=Meta.of(id=f"P{i + 1}", kind="port"))
    for i in range(6)
]
panel = Drawing(title="6-port panel").add(Rect(0, 0, 80, 18, stroke="#000"), *ports).fit(2)
# Any part can carry a link
panel.add(Rect(0, 0, 80, 18, meta=Meta.of(href="https://www.ictdesign.dev")))
svg = to_svg(panel)  # <use href="#c-jack" … data-id="P1" data-kind="port"/>, and an <a href>
```

<!-- output: panel as docs/images/readme/panel.svg -->
<img src="https://raw.githubusercontent.com/eronlloyd/ictdesign/main/docs/images/readme/panel.svg" width="360" alt="A six-port patch panel: one jack component placed six times in a rectangle">

## What it covers

<details>
<summary>Every module, what it does and the sources it cites</summary>

| Module | What it does | Sources |
| --- | --- | --- |
| `pathways.conduit` | Conduit fill | NEC Chapter 9, Tables 1 and 4 |
| `pathways.pull` | Cable pulling tension along a run | Capstan equation, IEEE 1185 practice |
| `pathways.tray` | Cable tray fill and load | NEC 392.22(A), TIA-569 / BICSI practice |
| `pathways.ductbank` | Concrete-encased duct bank layout | ASTM F512, NEMA TC 2, TC 6/8 |
| `pathways.microtrench` | Microduct and FuturePath layout in a microtrench | Dura-Line data sheets |
| `cabling.cables` | Cable types, cable lines, weights and tension limits | Manufacturer typicals |
| `cabling.assemblies` | Patch cords, trunks, breakouts and hybrid cables (fiber with DC power pairs, and their voltage drop) with NetBox cable profiles, polarity lane maps, spec sheets, BOMs and drawings | NetBox cable profiles, TIA-568.3-D |
| `cabling.build` | Cable assemblies from one line of text, with errors that say how to fix them | |
| `cabling.connections` | Cables between ports with NetBox terminations, cabling checks, lane-by-lane traces | NetBox cable model, TIA-568.3-D |
| `cabling.channels` | Whole channels through assemblies, adapters, cassettes, splitters and splices: checks, loss budgets and drawings | ANSI/TIA-568.3 |
| `cabling.catalog` | Part numbers that encode an assembly, SKU lists, spec sheets, channel kits and catalogs as SVG, HTML and PDF | IEC 61753-1, TIA-568.3, TIA-598 |
| `cabling.polarity` | Array polarity methods A, B, C, U1 and U2; keying, pin gender and APC mating checks | ANSI/TIA-568.3-E |
| `cabling.crossconnect` | Cross-connect drawings: rack rows with cables routed between ports | |
| `cabling.connectors` | Connector footprints, port layouts and patch panel faces; NetBox port types | Manufacturer cutouts |
| `cabling.splices` | Fiber color code, splice plans with splitters, schedules, splice diagrams and bedsheets | TIA-598 |
| `optical.budget` | Optical loss and power budgets | ITU-T G.957, G.959.1, G.984.2, G.Sup39 |
| `optical.media` | Fiber categories and their limits: attenuation, dispersion, PMD, macrobending | ITU-T G.651.1 to G.657, ISO/IEC 11801 |
| `optical.components` | Connector attenuation and return loss grades, splitter limits | IEC 61753-1, ITU-T G.671 |
| `optical.dispersion` | Chromatic dispersion and PMD along a link | ITU-T G.65x |
| `optical.interfaces` | Transceiver interfaces and whether one works over a planned link | ITU-T G.959.1, OIF 400ZR |
| `optical.osnr` | OSNR along a chain of amplified spans | ITU-T G.Sup39 |
| `optical.grid` | DWDM fixed and flexible grids, CWDM grid, channel plan checks | ITU-T G.694.1, G.694.2 |
| `optical.filters` | WDM filters: cascaded loss, passband narrowing, crosstalk | ITU-T G.671 |
| `optical.testing` | Acceptance testing from the design: Tier 1 limits, OTDR events, end-face inspection | IEC 61300-3-35, TIA-568.3 |
| `optical.otdr` | OTDR trace files: read and write `.sor`, synthesize, find events, draw, compare against the design | Telcordia SR-4731 |
| `spaces.racks` | Racks and cabinets: placement, space, weight, power and airflow checks, elevations with ports | EIA/ECA-310 |
| `spaces.rack_views` | A rack in plan, side, front and rear views on one sheet, with door swings and clearances | |
| `spaces.clearances` | Clearances around racks and electrical working space | ANSI/TIA-569-E, NFPA 70 110.26 |
| `spaces.floor` | Floor plans: spaces, rows, tiles, layout checks, capacity studies and plan drawings | ANSI/TIA-942, ANSI/TIA-606 |
| `spaces.hall` | The data hall in height: zones, containment, pathway tiers, sections | NFPA 13 |
| `spaces.routes` | Cable routes through a layout's pathways, and their lengths | |
| `spaces.netbox` | A layout as NetBox locations, rack groups, racks and devices, and back | |
| `power` | Conductors and ampacity, branch circuits, −48 V plants, UPS and battery runtime, PoE | NEC 310.16, 210.19, 240.4 (needs validation) |
| `refsheets` | Seven one-page reference sheets, connector types among them, with their data as JSON and CSV | |
| `identifiers` | Names for spaces, racks, panels, ports, cables and cords | ANSI/TIA-606-B |
| `network.subnet` | IPv4 and IPv6 subnets | Python `ipaddress` |
| `network.pon` | GPON split plans and the loss to every ONT | ITU-T G.984.2, G.Sup39 |
| `network.clos` | Leaf-spine fabrics: oversubscription and ECMP paths | |
| `network.roadm` | ROADM networks: routes, filter chains, OSNR, latency, span diagrams | ITU-T G.672 |
| `network.netbox` | AI clusters and fabrics as NetBox devices, interfaces and cables | |
| `security.doors` | Door openings, hardware items by BHMA category and grade, lock functions, finishes and hardware sets | ANSI/BHMA A156 series |
| `security.schedule` | A project's door schedule, with checks that openings and sets agree and each set is complete | DHI practice, by reference |
| `security.egress` | Egress and fire door rules for locked openings: panic hardware, sensor release, delayed egress, magnetic locks, stair re-entry, latching | IBC 2021, NFPA 80 2022 (needs validation) |
| `security.fit` | Hardware that fits its door, accessible heights, and each door checked against the plan's swing and hand | 2010 ADA Standards 404 (needs validation) |
| `security.video` | Camera field of view, pixel density and the farthest distance for each DORI task, and what a mounted camera sees | IEC 62676-4, by reference (needs validation) |
| `security.coverage` | Each camera's DORI bands on the plan, cut at the walls, the share of a room served at a task, its gaps and a coverage plan | |
| `security.lighting` | Whether the light lets a camera serve its task, in color, monochrome or by its own infrared | Camera data sheets |
| `security.recording` | Recording storage over the retention, a recorder's capacity after RAID, and the streams' uplink load | |
| `security.sheets` | Door plans, door schedules, hardware sets and camera schedules as SVG, PDF and CSV | |
| `av.rooms` | A/V rooms with their walls, openings, finishes, occupant load and partition states | IBC 2021 Table 1004.5 (needs validation) |
| `av.seating` | Theater, classroom, boardroom, U-shape and cabaret layouts, clear widths, wheelchair spaces and assistive listening | IBC 2021, 2010 ADA Standards 221 and 219 (needs validation) |
| `av.display` | Image size for the farthest viewer, viewing angles, mounting height, projector throw and contrast | ANSI/AVIXA V202.01 (DISCAS), V201.01 (needs validation) |
| `av.sightlines` | Eye heights row by row, C-values, the risers a rake needs, blocked rows, and rows in section | Design practice |
| `av.devices` | Scheduling and control panels, backboxes and floor boxes, and their reach heights | 2010 ADA Standards 308 (needs validation) |
| `av.drawings` | Room plans with viewing areas, seating charts, display wall elevations and room schedules | |
| `parts.plugs` | Detailed connector plugs with fiber positions, pins and colors | IEC 61754, FCC 68.500, SCTE 02 |
| `schematic` | Power and telecom single line diagrams, element by element | |
| `draw` | Drawings described once and written as SVG, PDF or DXF, with layers, links and diffs | EIA/ECA-310 rack units |
| `draw.graph` | Network topologies from networkx or node-link JSON | |
| `geometry.packing` | Circle packing for cable cross-sections | |
| `units` | Exact metric and imperial conversions | |

</details>

## Command line

`ictutils` runs the library from a shell, a pipeline or CI, with `--json` output and exit
codes that fail a job when a check fails:

```console
$ ictutils channel link.toml --preset 10gbase-lr
$ ictutils catalog skus.toml -o catalog/ --page A4
$ ictutils budget --preset 10gbase-lr --loss 2.71 --json
$ ictutils grid dwdm --spacing 50
```

See the [command-line reference](https://www.ictdesign.dev/reference/commands/).

## What's next

See the [roadmap](https://www.ictdesign.dev/roadmap/).

## Develop

```sh
uv sync
uv run pytest
uv run ruff check src tests
uv build && uv run twine check dist/*   # builds only; nothing is uploaded
```

## License

| What | License |
| --- | --- |
| The library's code, and the code examples in the documentation | Apache License 2.0 ([LICENSE](https://github.com/eronlloyd/ictdesign/blob/main/LICENSE), [NOTICE](https://github.com/eronlloyd/ictdesign/blob/main/NOTICE)) |
| The documentation's text and drawings | CC BY 4.0 ([LICENSE-docs.md](https://github.com/eronlloyd/ictdesign/blob/main/LICENSE-docs.md)) |
| The project's reference sheets and their data | CC BY 4.0 ([LICENSE-sheets.md](https://github.com/eronlloyd/ictdesign/blob/main/LICENSE-sheets.md)) |

Drawings and sheets you make from your own designs are yours, under your own terms. To reuse
the documentation or a reference sheet, credit "ictdesign.dev" as its license file says. The
optional `ifc` extra installs IfcOpenShell, which is LGPL-3.0-or-later and not part of the
library. Versions 0.3.1 and earlier were released under the MIT License.
