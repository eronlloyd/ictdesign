---
hide:
  - navigation
  - toc
---

<div class="hero" markdown>
<div class="hero-brand" markdown>
<p class="hero-logo" role="img" aria-label="ictdesign.dev" markdown>:brand-logo:</p>

# Design ICT Infrastructure as Code

<p class="hero-lede">Calculations, reference data and drawings for the physical layer, from
one model that checks itself.</p>

[Get started](intro/overview.md){ .md-button .md-button--primary }
[Tutorial](intro/tutorial01.md){ .md-button }
</div>
<figure class="hero-figure" markdown>
![A row of eight cabinets in 3D under a ladder tray that sweeps round to a main distribution area. A fiber and a copper bundle drop from each cabinet over a waterfall and run in the tray to the MDA. Panels standing on the tray show its fill stretch by stretch, rising from 4 % to 33 %, green under the 25 % target line and orange past it, with callouts for the dense stretch, the sweep's radius against the fiber's bend radius, the hangers' spacing, a cabinet's drop and the MDA, and a legend of the run's numbers](images/hero-light.svg#only-light)
![The same drawing for the dark theme](images/hero-dark.svg#only-dark)
<figcaption markdown>
One model, drawn and checked: a backbone run of eight cabinets, routed by
[`route_cables`](reference/pathways/routing.md), seen in 3D with
[`model_view`](reference/ifc/view.md), and overlaid with what the model knows: tray fill
stretch by stretch, bend radii, support spacing and drops, placed with
[`place_labels`](reference/draw/labels.md) and colored by a
[style file](reference/draw/styles.md). See the
[script](https://github.com/eronlloyd/ictdesign/blob/main/examples/home/hero.py) and its
[style file](https://github.com/eronlloyd/ictdesign/blob/main/examples/home/hero-light.toml).
</figcaption>
</figure>
</div>

Everything you need to know about `ictdesign`: a Python library of calculations,
reference data and drawings for information and communications technology (ICT) design. It
covers pathways, cabling, optical links, spaces, power and networks, and the disciplines that
share the building with them: [physical security](topics/security.md) and
[A/V rooms](topics/av.md). It works in metric units, and cites a public standard or data sheet
for every value it uses.

The code is free to use, in commercial work too, under the Apache License 2.0; the documentation
and reference sheets are CC BY 4.0. [License](#license) says which covers what.

## What's new

Read the newest posts on the [blog](blog/index.md), and see what each version changed under
[releases](releases/index.md).

<div id="latest"></div>

## Infrastructure as code, for the physical layer

Servers and networks have been described as code for years. The cabling, racks, pathways and
optical links under them are still drawn by hand and counted in spreadsheets, with every
document holding its own copy of the design. `ictdesign` makes the design a model instead,
and everything else a function of it:

- **One model, every output.** Plans, elevations, splice sheets, single lines, schedules,
  loss budgets and NetBox objects all come from the same description, so they can't
  disagree. Change the model and every sheet follows.
- **Deterministic and cited.** The same input gives the same drawing, byte for byte, and
  every limit comes from a data row that names its standard or data sheet. A revision is a
  diff you can review, not two PDFs to compare by eye.
- **Checked, not eyeballed.** Designs are checked by the code that calculates them, and the
  design becomes the test plan: an OTDR trace is accepted against the channel it was built
  from.
- **Open formats to build on.** Versioned JSON records with published schemas,
  [TRACE 0.1](standards/trace.md) for rack connections, one-line assembly descriptions and a
  NetBox mapping, so tools, apps and agents can share a design without retyping it.

Read why it matters, and why design made entirely by generative AI isn't the answer, in
[ICT design as code](blog/posts/2026-12-13-infrastructure-as-code.md).

## Drawn by the library

Every image below was drawn by `ictdesign` from a model, by code you can read and run on the
page it links to. None of them was drafted by hand.

<div class="showcase" markdown>
<div class="grid cards" markdown>

-   [![A data hall floor plan: the entrance room and main distribution area, rows of cabinets in the equipment distribution area, aisles, pathways, clearances, a column grid, dimensions and a legend](howto/images/data-hall.svg)](howto/floor-plan.md)

    **[Data hall plans](howto/floor-plan.md)**: spaces, cabinet rows, aisles and grid lines,
    with checks for clearances and capacity.

-   [![Sheet T-102 of a Division 27 drawing set for one DGX H100 scalable unit: an enlarged plan of the hall with the cabinets in rows, a key plan, general notes and a title block](blog/images/h100-su-t-102.svg)](blog/posts/2026-12-10-h100-su-drawing-set.md)

    **[Drawing sets](blog/posts/2026-12-10-h100-su-drawing-set.md)**: a 23-sheet Division 27
    set for an AI cluster, from one model, in seconds.

-   [![A lobby in plan with three cameras, each field of view banded from identify nearest to detect farthest and cut short behind a reception desk's screen, the points where recognition is not served marked, and a legend giving 93.5 % of the area served](howto/images/camera-coverage.svg)](howto/camera-coverage.md)

    **[Camera coverage](howto/camera-coverage.md)**: each camera's DORI bands on the plan,
    cut at the walls, with the gaps a task leaves.

-   [![Office 104 in plan with a single door from the corridor and a pair to the stair, each door open on its swing and tagged with its number and hardware set](howto/images/door-plan.svg)](howto/door-hardware.md)

    **[Door hardware](howto/door-hardware.md)**: openings and hardware sets checked for
    egress and fire doors, drawn as plans and schedules.

-   [![A training room in plan: a display on the front wall with its viewing area fanning out past the last row, tables with chairs, the door swinging in, and the room's panels and floor box tagged](howto/images/av-room-plan.svg)](howto/av-room-drawings.md)

    **[A/V rooms](howto/av-room-drawings.md)**: seating, displays sized for the farthest
    seat, viewing areas, devices and the room's drawings.

-   [![Splice diagram of closure SC-12: cables F1 and D1 on the left, F2 and the 1×8 splitter SP1 on the right, each fiber by number and color, with 21 splices between them](blog/images/splice-sheet.svg)](blog/posts/2026-12-07-splice-diagrams.md)

    **[Splice diagrams](blog/posts/2026-12-07-splice-diagrams.md)**: fibers, tubes, trays and
    splitters, by the TIA-598 color code.

-   [![Cassette CAS-1: twelve front adapters, each joined by a pigtail of its color to a splice on a fiber of the cable to BD02, with the ports patched to it](blog/images/trace-cassette.svg)](howto/detail-sheets.md)

    **[Cassette and detail sheets](howto/detail-sheets.md)**: what is patched and spliced
    behind each port, from a TRACE record.

-   [![An MPO-8 to eight LC breakout: a green MPO plug, 5 m of yellow single-mode cable, a furcation and eight blue LC plugs, with both end faces enlarged and the lane map](blog/images/line-fanout.svg)](blog/posts/2026-12-12-assembly-lines.md)

    **[Cable assemblies](blog/posts/2026-12-12-assembly-lines.md)**: drawn from one line of
    text, such as `MPO-8/APC/pinned → 8 × LC/UPC, OS2, 5 m`.

-   [![A power single line from the utility and generator through a transfer switch, a UPS and a transformer to a panelboard, with a branch breaker, a rack PDU and a cabinet for each of four cabinets](blog/images/power-single-line.svg)](blog/posts/2026-12-08-schematics.md)

    **[Single line diagrams](blog/posts/2026-12-08-schematics.md)**: power and telecom
    schematics, element by element.

-   [![An OTDR trace at 1310 nm with its designed events marked above, an unplanned event at 600 m shown in red, and the event table with pass and fail](blog/images/iac-otdr.svg)](howto/otdr-acceptance.md)

    **[OTDR traces](howto/otdr-acceptance.md)**: read, drawn and accepted against the
    channel they were designed from.

-   [![A four-port module, animated: a port's light comes on as a module is seated, a flashing amber fault turns green, and a port blinking with traffic has its module pulled; with reduced motion, each port shows its state still](blog/images/port-states-live.svg)](blog/posts/2026-12-12-live-equipment.md)

    **[Live equipment](blog/posts/2026-12-12-live-equipment.md)**: lights, cords and screens
    that change state, animated or still. Animations respect reduced motion.

-   [![A bar chart of lit scale-out fibers per GPU for each modeled generation, from H100 to Rubin and AMD Helios, at four scalable units, the provisional generations paler](howto/images/fiber-per-gpu-chart.svg)](howto/charts.md)

    **[Charts](howto/charts.md)**: fiber per GPU, switches by tier and capacity, computed
    from the modeled AI clusters.

-   [![Twelve Cat 6A and two fiber cables packed in 1-1/2 EMT, over the 40% limit at 54.8%, and in 2 EMT, which passes at 33.3%](blog/images/conduit-fill.svg)](blog/posts/2026-12-05-0-1-metric-native-pathways.md)

    **[Conduit fill](blog/posts/2026-12-05-0-1-metric-native-pathways.md)**: cables packed
    in the bore, checked against the fill limit.

-   [![The passband of one 75 GHz WSS pass, dashed, and of all six passes on a ROADM path, in red, against a 60 GHz signal shaded behind them: the six passes are 55.6 GHz wide at 3 dB, 4.4 GHz too narrow](howto/images/roadm-passband-75.svg)](howto/roadm-path.md)

    **[ROADM channel charts](howto/roadm-path.md)**: channel plans on the flexible grid,
    passbands narrowing through cascaded filters, and OSNR along the path.

-   [![A leaf and spine fabric: two spines over four leaves over eight servers, colored by role, with one east-west route from server to server highlighted in magenta](blog/images/topology-route.svg)](blog/posts/2026-12-07-drawing-engine.md)

    **[Network topologies](reference/draw/graph.md)**: leaf-spine, rail-optimized and PON
    fabrics, with routes traced through them.

</div>
</div>

## First steps

New to the library? Start here.

- **From scratch:** [Overview](intro/overview.md) · [Installation](intro/install.md)
- **Tutorial:** [Design a point-to-point fiber link](intro/tutorial01.md): transceivers, cords
  and a permanent link, then the loss and power budgets.

## How the documentation is organized

The documentation has four kinds of page, each with its own job:

<div class="grid cards" markdown>

- **[Tutorials](intro/index.md)** take you by the hand through a series of steps to build
  something. Start here if you're new to the library.
- **[Topic guides](topics/index.md)** discuss key topics and concepts at a fairly high level,
  and give useful background and explanation.
- **[Reference](reference/index.md)** describes every module, class and function, generated
  from the code itself. It assumes you know the key concepts.
- **[How-to guides](howto/index.md)** are recipes. They walk you through the steps of a
  particular task, such as checking a link or sizing a conduit.
- **[Design guides](resources/design-guides/index.md)** teach a topic in depth over several pages,
  from its concepts to a finished design, such as [an NVIDIA H100
  cluster](resources/design-guides/h100-cluster/index.md), [a liquid-cooled GB300 NVL72
  cluster](resources/design-guides/gb300-cluster/index.md), [an office floor's telecom
  room](resources/design-guides/telecom-room/index.md) or [a fiber network for a
  neighborhood](resources/design-guides/pon-neighborhood/index.md).
- **[Reference sheets](resources/reference-sheets.md)** put one topic on one page, to print and
  pin up.

</div>

## The library by area

<div class="icon-list icon-list--wide" markdown>

- :ict-pathways: **Pathways:** [conduit fill](reference/pathways/conduit.md) ·
  [cable tray](reference/pathways/tray.md) · [pulling tension](reference/pathways/pull.md) ·
  [duct banks](reference/pathways/ductbank.md) ·
  [microtrenches](reference/pathways/microtrench.md) · [cable routing](reference/routing.md)
- :ict-cabling: **Cabling:** [channels](reference/cabling/channels.md) ·
  [assemblies](reference/cabling/assemblies.md) · [polarity](reference/cabling/polarity.md) ·
  [splices](reference/cabling/splices.md) · [connectors](reference/cabling/connectors.md) ·
  [catalogs](reference/cabling/catalog.md) · [hybrid cables](howto/text.md#a-hybrid-cable)
- :ict-optical: **Optical links:** [fiber categories](reference/optical/media.md) ·
  [loss budgets](reference/optical/budget.md) · [dispersion](reference/optical/dispersion.md) ·
  [transceivers](reference/optical/interfaces.md) · [OSNR](reference/optical/osnr.md) ·
  [WDM grids](reference/optical/grid.md) · [filters](reference/optical/filters.md) ·
  [testing](reference/optical/testing.md)
- :ict-copper: **Copper links:** [cable categories](reference/copper/media.md) ·
  [channel budgets](reference/copper/budget.md) · [pinouts](reference/copper/pinouts.md) ·
  [PoE](reference/copper/poe.md) · [testing](reference/copper/testing.md)
- :ict-parts: **Parts:** [connector plugs](reference/parts/plugs.md) ·
  [form factors](reference/parts/formfactors.md) ·
  [transceiver specifications](reference/parts/specifications.md) ·
  [the parts catalog](howto/parts-catalog.md)
- :ict-spaces: **Spaces:** [racks and cabinets](reference/spaces/racks.md) ·
  [floor layouts](reference/spaces/floor.md) · [data halls](reference/spaces/hall.md) ·
  [cable routes](reference/spaces/routes.md) · [bonding](reference/spaces/bonding.md) ·
  [backbones](reference/spaces/backbone.md) · [capacity plans](reference/spaces/capacity.md) ·
  [heat gain](reference/spaces/heatgain.md) · [light levels](reference/spaces/lightlevel.md) ·
  [identifiers](reference/identifiers.md)
- :ict-power: **Power:** [PoE](reference/power/poe.md) · [conductors](reference/power/conductors.md) ·
  [branch circuits](reference/power/circuits.md) · [DC plants](reference/power/dc.md) ·
  [UPS](reference/power/ups.md) · [fault managed power](reference/power/fmp.md) ·
  [generators](reference/power/generator.md)
- :ict-planning: **Planning:** [data hall plans](reference/planning/index.md) ·
  [deployment schedules](reference/planning/deployment.md) · [prices](reference/parts/prices.md)
- :ict-network: **Networks:** [subnets](reference/network/subnet.md) · [PON](reference/network/pon.md) ·
  [leaf-spine](reference/network/clos.md) · [ROADM](reference/network/roadm.md) ·
  [GPU clusters for NetBox](reference/network/netbox.md) ·
  [wireless](reference/network/wireless.md)
- :ict-security: **Physical security:** [topic guide](topics/security.md) ·
  [doors and hardware](reference/security/doors.md) ·
  [egress checks](reference/security/egress.md) · [cameras](reference/security/video.md) ·
  [coverage](reference/security/coverage.md) · [lighting](reference/security/lighting.md) ·
  [recording](reference/security/recording.md) · [sheets](reference/security/sheets.md)
- :ict-av: **A/V:** [topic guide](topics/av.md) · [rooms](reference/av/rooms.md) ·
  [seating](reference/av/seating.md) · [displays](reference/av/display.md) ·
  [sightlines](reference/av/sightlines.md) · [devices](reference/av/devices.md) ·
  [drawings](reference/av/drawings.md)
- :ict-terminal: **Command line:** [`ictutils`](reference/cli.md)
- :ict-refsheets: **Standards:** [TRACE 0.1](standards/trace.md), for documenting rack connections
- :ict-draw: **Drawings:** [the drawing engine](reference/draw/index.md) ·
  [network topologies](reference/draw/graph.md) · [reference sheets](resources/reference-sheets.md)
- :ict-schematic: **Schematics:** [topic guide](topics/schematics.md) ·
  [the `schematic` package](reference/schematic/index.md) ·
  [power symbols](reference/schematic/power.md) · [telecom symbols](reference/schematic/telecom.md)
- :ict-ifc: **IFC models:** [write a layout](reference/ifc/write.md) · [read a model](reference/ifc/read.md) ·
  [3D views](reference/ifc/view.md) · [how-to](howto/ifc.md)

</div>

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

## Getting help

- New here? [About](about.md) says why the project exists and where it is going.
- Something unclear or missing? [Open an issue](https://github.com/eronlloyd/ictdesign/issues).
- See what changed in each version under [releases](releases/index.md), what each
  milestone brought on the [blog](blog/index.md), and what's planned on the
  [roadmap](roadmap.md).
