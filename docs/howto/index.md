# How-to guides

How-to guides are short recipes for a particular task. They assume you know the basics from
the [tutorial](../intro/tutorial01.md).

For physical security and A/V, new in 0.6, start with
[door hardware](door-hardware.md), [camera coverage](camera-coverage.md),
[display sizing](av-display-size.md), [A/V room drawings](av-room-drawings.md) and
[sightlines in section](section-views.md); the topic guides on
[physical security](../topics/security.md) and [A/V rooms](../topics/av.md) say what each
package covers.

- [Check designs in a pipeline with `ictutils`](command-line.md): channel budgets, SKU
  checks and catalog builds from the command line, and in CI.
- [Design with an agent through MCP](mcp-server.md): the `ictdesign-mcp` server connected
  to a client, a design built and checked step by step, the evaluation set and the
  security notes.
- [Generate a cable assembly catalog](catalog.md): part numbers, spec sheets, channel
  kits and a PDF catalog from a list of SKUs.
- [Write cabling and racks as text](text.md): assemblies, channels and racks as lines of
  text that read back into models, with errors that say how to fix them.
- [See and check a cable's bend radius](bend-radius.md): a cable's least radius installed
  and while pulling, drawn to scale beside a credit card, and a gauge printed at full size
  to check a bend in the field.
- [Lay out a data hall](floor-plan.md): the floor and its grids, spaces, a capacity study,
  rows of cabinets with their clearances checked, and a cabinet's plan, side and front views.
- [Model a telecom room in IFC](ifc.md): cabinets, panels, a cable runway with its supports
  and cords connected port to port, written as an IFC4X3 file that validates, and read back.
- [Coordinate a data hall in height](hall-views.md): pathway tiers, lights and sprinklers,
  aisle containment, coordination zones that follow their spaces, height checks, row
  elevations and sections.
- [Style drawings and models with style files](style-files.md): symbols of lines, fills,
  markers, generated geometry and effects, labels placed clear of each other, and style files
  that restyle any drawing by its data and color 3D model views and IFC files.
- [Route cables through a data hall's trays](tray-routing.md): each cable's route through the
  trays, the fill of every stretch, dense and overfilled trays found, the plan shaded by fill
  and a cable schedule.
- [Count what a room's trays are made of](pathway-assemblies.md): every straight section,
  fitting and support as an assembly of its parts, field-made or prefabricated turns, and one
  bill of materials drawn as a schedule.
- [Check a wavelength across a ROADM network](roadm-path.md): DWDM slots, filter narrowing,
  OSNR and latency (advanced).
- [Accept a fiber link from its OTDR traces](otdr-acceptance.md): installed traces checked
  against the design, event by event, with bends told from splices and both directions
  averaged, in Python or with `ictutils otdr`.
- [Size a −48 V feed and its battery](dc-power.md): rectifiers, a conductor and fuse for
  each feed checked against the voltage window, battery strings for a runtime, the plant's
  single line, and what a failure leaves.
- [Design a public safety DAS on one floor](public-safety-das.md): a DAS tree balanced and
  drawn as a block diagram, antennas and walls on the plan, predicted coverage graded against
  the fire code's ERCES profile, and a coverage heat map.
- [Size pathways for horizontal cables](horizontal-pathways.md): conduit drops checked for
  fill, the smallest size a mix of cables needs, the fill across trade sizes, and the J-hooks
  a run takes.
- [Work an indoor RF link budget](rf-link-budget.md): power in dBm, EIRP through coax and
  an antenna, free-space and wall loss from common building elements, the received level
  against the noise floor, charted over distance and predicted over a floor.
- [Turn a marked-up PDF into a punch list](markups.md): the markups reviewers leave in
  Revu or Acrobat, read back with their sheet, place, replies and status, and written out as
  CSV and a PDF report with crops, in Python or with `ictutils markups`, flattened markups
  included.
- [Draw a single line diagram](schematics.md): a feeder from the utility to rack PDUs,
  with branches, a symbol of your own and a routed link.
- [Design a building's telecom bonding](bonding.md): TIA-607 busbars, backbones and bonds
  floor by floor, sized and checked, and drawn as a riser.
- [Plan a building's backbone riser](backbone.md): backbone cables from the main
  cross-connect to each telecommunications room, their lengths, riser fill and diverse paths
  checked, and drawn as a riser.
- [Draw a logical network diagram](network.md): core, distribution and access switches or a
  leaf-spine fabric, with oversubscription, redundancy and VLANs checked.
- [Plan a building's IP addresses](ip-address-plan.md): subnets sized from their hosts, site
  by site or from a logical network's access ports, a plan from a spreadsheet checked, the
  block drawn to scale with its address table, and the plan exported to NetBox.
- [Schedule a building's door hardware](door-hardware.md): openings and hardware sets that
  agree, egress and fire door checks, each door checked against the plan's swing, and the door
  plan, door schedule and hardware sets issued as sheets and CSV.
- [Cover a lobby with cameras](camera-coverage.md): cameras chosen by their DORI distances,
  mounted and placed on the plan, coverage checked past a screen and drawn in bands, the light
  and the recorder's storage checked, and the camera schedule.
- [Map a building's cross-connects](cross-connect-map.md): which port goes to which, room to
  room, with a cable schedule and duplex circuits traced for polarity.
- [Draw a TRACE rack sheet](rack-sheet.md): racks front and rear from a TRACE record, every
  connection routed through gutters and a bus on tracks of its own, net flags, the patching
  schedule, and the rules it checks.
- [Draw TRACE detail sheets](detail-sheets.md): port-patch maps of dense panels, breakouts
  with their lit and dark positions, splice-to-patch cassettes, and the loss so far on a path
  trace.
- [Plan the fiber for a GPU cluster fabric](ai-fabric.md): a rail-optimized fabric after
  NVIDIA's DGX SuperPOD, checked against its published counts, with the fiber it lights
  between tiers and racks.
- [Plan cable tray per MW for a GPU cluster](tray-capacity.md): the tray each route class of
  a fabric takes per MW of IT load, the routed lengths checked against reach, and the tray
  rolled up with a module's power and cooling.
- [Keep a building's capacity plan in one file](capacity-plan.md): IT load, power, cooling,
  floor loading and telecom rooms from one set of parameters, each with its owner and source,
  checked, viewed per discipline and compared between revisions.
- [Check a design against codes and standards](provisions.md): requirements and
  recommendations as provisions, a clause broken out into points, a design assessed with its
  deviations, and the coverage matrix on a sheet.
- [Size a data hall from a compute requirement](planning.md): a GPU count, an availability
  class and the site's limits composed by ICT, electrical, mechanical and architectural
  modules into a capacity plan, with every number traced to its source.
- [Stamp a pod across a data hall](modules.md): a module of racks with its power, cooling and
  fiber taken from the catalog, stamped across a floor, rolled up against the utility, fitted
  until something breaks, shipped by road, written to IFC and sized into halls by the planner.
- [Plan a campus's outside plant](outside-plant.md): structures and poles on a site, duct
  routes with a profile, a pull, strand sag and clearance, pole loading, a cable routed between
  buildings and kept in its duct, locating and bonding, the OSP prints and an IFC model.
- [Pick a hand hole or vault size](hand-holes-and-vaults.md): the typical hand holes, pull
  boxes and maintenance holes (precast vaults), their covers and ratings, each drawn to scale in
  plan and section, dimensioned in inches and millimeters, and set side by side as a gallery.
- [Plan a pull between maintenance holes](osp-pull.md): a long duct route as a pull section,
  pulled both ways, where its tension builds and its sidewall pressure, and the hand hole that
  splits it into two pulls the cable takes.
- [Guy a pole line and check its poles](pole-guys.md): the pull of a pole line's spans on its
  dead ends and angles, the groundline moment against each pole's class, down guys at their
  bearings, the guys' strand and anchors, and the strand map.
- [Bond and locate outside plant](osp-bond-locate.md): how far duct routes keep from gas and
  power, a dip under a crossing and an encased duct bank, tracer wire, test stations and
  warning tape, and the strand, closure and entrance bonds.
- [Build pole attachments](pole-hardware.md): pole line hardware drawn part by part, the
  usual attachments sized to the pole, written as text, checked and counted for a site.
- [Rack a vault wall](vault-hardware.md): cable racks, arms, saddles, anchors and closure
  brackets on a maintenance hole's wall, racked for the cables through it, checked, drawn in
  elevation and section, and counted for a site.
- [Place knockouts in a vault wall](vault-penetrations.md): duct banks on a vault's walls at
  their true size and depth, a knockout proposed for each, checked against the ducts, racks
  and cables turning in, drawn on the butterfly and on a wall for the precaster, and listed.
- [Review a civil sheet's duct bank and overlay the fiber routing](civil-underlay.md): read a
  Civil 3D vector PDF onto the site grid, check its duct bank against an owner's requirements,
  mark up the issues and changes, route the cables and write the plan back as a layer.
- [Recreate a drawing from a PDF](recreate-drawing.md): read a telecom room off a bare vector
  sheet, find its racks from one example, settle the scale, rebuild the room as a native
  layout, check the clearance in front of each rack and mark up the sheet.
- [Chart a design's numbers](charts.md): bar charts (grouped, stacked or across the page)
  and line charts, layered like every other drawing and placed on a sheet beside it.
- [Set equations on a drawing](equations.md): fractions, subscripts, powers, roots and
  units set from the drawing's own text and lines, worked calculations lined up on their
  equals signs, and SymPy expressions, with alt text.
- [Make a reference sheet](reference-sheets.md): one ICT topic on one page, drawn from the
  library's models with its sources, the same every time, sized for the docs, social posts
  and print.
- [Put drawings on sheets as a construction set](drawing-sets.md): paper sizes, standard
  scales, views, a title block with revisions, UDS sheet numbers, a cover sheet and index, and
  checks for what would print wrong.
- [Put links in drawings and drawing sets](links.md): web, email and sheet-to-sheet links
  in SVG and PDF, a sheet index that jumps to its sheets, and bubbles that jump to their views.
- [Draw a section with lines of sight](section-views.md): a vertical cut drawn flat with
  stretched heights, lines of sight stopped at what is in their way, and heights dimensioned
  by their real value.
- [Size a room's display from its farthest seat](av-display-size.md): a conference room's
  flat panel by the DISCAS methods, a lecture hall's projected image lowered for the front
  row, and the projector's throw and contrast against the room's light.
- [Draw an A/V room's plan, seating chart, elevation and schedule](av-room-drawings.md): the
  room plan with seats, tables, displays, devices and the viewing area, the seating chart, the
  display wall's elevation, and the room schedule.
- [Draw equipment for a live page](live-equipment.md): ports and lights that change state,
  ports as connection points with connections checked, cords that hang to their length,
  device screens, and one part redrawn for a page to swap.

More recipes are on the way:

- Draw a rack elevation and export it to DXF
- Plan a GPON split and list each ONT's loss
