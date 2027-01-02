# API reference

Technical reference for every public module, class and function, generated from the code's
docstrings each time the documentation is built.

The reference is organized by area, as the package is. Each area's first page introduces its
modules. For background on how the pieces fit together, see the
[topic guides](../topics/index.md).

## Areas

Each thumbnail was drawn by that area's own code, by the example script
[`examples/reference/thumbnails.py`](https://github.com/eronlloyd/ictdesign/blob/main/examples/reference/thumbnails.py),
each time the docs' images are regenerated. Select one to open the area.

<div class="areas" markdown>
<div class="grid cards" markdown>

<!-- area cards: start (written by scripts/docs_reference.py from CARDS) -->

-   [![Twelve Category 6A cables and two outside plant fiber cables packed in a 2 in EMT, its fill shown under it](images/pathways.svg)](pathways/index.md)

    :ict-pathways: **[Pathways](pathways/index.md)**: conduit, tray and duct bank fill, trade sizes,
    pulling tensions and microtrenches.

-   [![A two-tier strut trapeze on a pair of threaded rods, with the load on each anchor](images/supports.svg)](supports/index.md)

    :ict-supports: **[Supports](supports/index.md)**: strut frames that hang trays and conduit, and
    racking that carries them from the floor: parts, load checks and the loads for the engineer.

-   [![An MPO-8 to eight LC breakout: the MPO plug, the cable, a furcation and eight LC plugs, with both end faces and the lane map](images/cabling.svg)](cabling/index.md)

    :ict-cabling: **[Cabling](cabling/index.md)**: cables, connectors, assemblies, channels,
    polarity, splicing and patching: what joins one port to another.

-   [![An OTDR trace at 1310 nm of a 1.2 km link through two panels, its events marked](images/optical.svg)](optical/index.md)

    :ict-optical: **[Optical links](optical/index.md)**: loss budgets, media, interfaces, wavelength
    grids, dispersion, OSNR and OTDR traces.

-   [![The RJ45 plug faces for T568A and T568B with their wires in pin order, and a table of every pin](images/copper.svg)](copper/index.md)

    :ict-copper: **[Copper links](copper/index.md)**: twisted pair and coax channels, pinouts, PoE
    and transmission.

-   [![A -48 V DC plant's single line: rectifiers and battery on the bus, a fuse bay and three fused feeds to their loads, one in red](images/power.svg)](power/index.md)

    :ict-power: **[Power](power/index.md)**: circuits, conductors, ampacity, UPS, batteries, DC
    plants, PoE and fault managed power.

-   [![A data hall floor plan: the entrance room and main distribution area, rows of cabinets, aisles, pathways and grid lines](images/spaces.svg)](spaces/index.md)

    :ict-spaces: **[Spaces](spaces/index.md)**: racks and cabinets, their views and clearances,
    floor plans and data halls.

-   [![Six copies of a pod stamped on a data hall floor, each outlined and labeled, with its power, liquid and network interfaces on its boundary](images/modules.svg)](modules/index.md)

    :ict-modules: **[Modules](modules/index.md)**: repeatable infrastructure (rows, pods, prefab
    blocks) defined once and stamped many times, with roll-ups, checks, interfaces and sheets.

-   [![Grouped bars of each space's IT load and heat against the power and cooling provided](images/planning.svg)](planning/index.md)

    :ict-planning: **[Planning](planning/index.md)**: size a data hall from a compute requirement,
    and review its capacity.

-   [![LC, SC, MDC, MPO and 8P8C plugs from the side and from the face, in their TIA-568 colors](images/parts.svg)](parts/index.md)

    :ict-parts: **[Parts](parts/index.md)**: detailed plugs and other parts for drawings where the
    detail is worth it.

-   [![A leaf-spine fabric of two spines and four leaves with their servers, an east-west route highlighted](images/network.svg)](network/index.md)

    :ict-network: **[Networks](network/index.md)**: topologies, fabrics, PON, ROADM paths, IP
    address plans and wireless.

-   [![A room's walls and a door swing, the door tagged 101](images/security.svg)](security/index.md)

    :ict-security: **[Security](security/index.md)**: doors and their hardware, cameras and
    coverage, recording, lighting, and the schedules and plans they appear in.

-   [![A training room's plan: a display on the front wall, classroom seats and devices](images/av.svg)](av/index.md)

    :ict-av: **[Audiovisual](av/index.md)**: rooms, displays and their viewing areas, seating,
    devices, and room plans and elevations.

-   [![Two revisions of a data hall's plan compared: the unchanged in gray and a moved cabinet clouded](images/draw.svg)](draw/index.md)

    :ict-draw: **[Drawings](draw/index.md)**: the drawing engine: shapes, layers, sheets, charts,
    comparisons, and SVG, PDF, DXF and PNG output.

-   [![A building's backbone single line: telecom rooms on each floor joined to the main room by fiber and copper](images/schematic.svg)](schematic/index.md)

    :ict-schematic: **[Schematics](schematic/index.md)**: single line diagrams, drawn element by
    element or from a model.

-   [![Cables of three sizes packed into a cable tray's cross section](images/geometry.svg)](geometry/index.md)

    :ict-geometry: **[Geometry](geometry/index.md)**: circle packing for conduit and tray fill, and
    boxes in plan for floors and halls.

-   [![A telecom room as an IFC model seen at an angle: two cabinets, a cable runway and a conduit](images/ifc.svg)](ifc/index.md)

    :ict-ifc: **[IFC models](ifc/index.md)**: a layout written to IFC and read back, through
    IfcOpenShell.

<!-- area cards: end -->

</div>
</div>

## Which module to use

Checking a design:

- A fiber channel through its panels and cords: [`cabling.chain`](cabling/chain.md) from text,
  [`cabling.channels`](cabling/channels.md) from objects.
- The loss and power budget of a link: [`optical.budget`](optical/budget.md). Which transceivers
  would work on it: [`optical.interfaces`](optical/interfaces.md).
- A copper channel's limits: [`copper.transmission`](copper/transmission.md). PoE to each device:
  [`power.poe`](power/poe.md).
- MPO polarity: [`cabling.polarity`](cabling/polarity.md).
- Conduit fill: [`pathways.conduit`](pathways/conduit.md). Tray fill, one section:
  [`pathways.tray`](pathways/tray.md). Cables routed through trays, with lengths and the fill of each
  stretch: [`pathways.routing`](pathways/routing.md).
- Circuits, UPS and DC plants: [`power.circuits`](power/circuits.md), [`power.ups`](power/ups.md),
  [`power.dc`](power/dc.md).

Describing a design:

- Rooms, racks, devices and cables in one document, with no floor positions:
  [`design`](design.md). The same as plain functions over JSON: [`api`](api.md).
- What is in a rack, whether it fits, and its elevation: [`spaces.racks`](spaces/racks.md).
- Racks, rooms and pathways at their places on a floor: [`spaces.floor`](spaces/floor.md).
- A data hall from a compute requirement: [`planning`](planning/index.md).
- Cables between ports, from text: [`cabling.patching`](cabling/patching.md). Splices, from text:
  [`cabling.splicing`](cabling/splicing.md). A cable and its two ends:
  [`cabling.assemblies`](cabling/assemblies.md).
- Switches and links: [`network.topology`](network/topology.md). Subnets:
  [`network.ipam`](network/ipam.md). A PON: [`network.pon`](network/pon.md).
- Doors: [`security.doors`](security/doors.md). A/V rooms: [`av.rooms`](av/rooms.md).

Getting a design out, or in:

- SVG, PDF, DXF or PNG: every drawing has `save`, and [`draw.drawing`](draw/drawing.md) is the class.
  A sheet set with title blocks: [`draw.sheets`](draw/sheets.md).
- IFC: [`ifc`](ifc/index.md). NetBox: [`netbox`](netbox.md). JSON:
  [`serialize`](serialize.md).
- Review comments on a PDF: [`markups`](markups.md). A vector PDF back to objects:
  [`takeoff`](takeoff.md). OTDR traces: [`optical.otdr`](optical/otdr.md).

## Also in the reference

- [Command line (`ictutils`)](commands.md): every command and its options.
- [Standards](../standards/index.md): the library's own, for rack connections (TRACE) and model
  records.
- Modules at the top of the package: [`api`](api.md), [`cli`](cli.md),
  [`design`](design.md), [`distill`](distill.md), [`errors`](errors.md), [`identifiers`](identifiers.md),
  [`lines`](lines.md), [`markups`](markups.md), [`mcp`](mcp.md),
  [`new_edition`](new_edition.md), [`problems`](problems.md),
  [`provisions`](provisions.md),
  [`references`](references.md), [`refsheets`](refsheets.md), [`serialize`](serialize.md), [`units`](units.md),
  [`validation`](validation.md) and [`versions`](versions.md).
- [Data files](data/index.md): every reference data file, row by row, with its sources.
