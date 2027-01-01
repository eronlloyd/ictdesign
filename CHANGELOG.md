# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/). Before 1.0, any minor version may change the API.
Minor versions mark milestones (such as the drawing engine); patch versions carry the work in
between, including new data and functions that keep the API compatible.

## Unreleased

Entries for the next version are files in
[`changelog.d/`](https://github.com/eronlloyd/ictdesign/tree/main/changelog.d), collected here at
release. Work for a later milestone that is already in the package, such as the early IFC, PON
and power work in 0.5.2, waits in that version's folder (`changelog.d/0.6/`) and is provisional
until that version.

## 0.6.2 (2027-01-01)

<!-- --8<-- [start:v0-6-2] -->
Version 0.6.2 finishes what 0.6.1 started. A long assembly or hybrid cable spreads over pages and
sheets at a set scale, generic PON parts take your own part numbers and prices and become an order
list, and the markups on one drawing set can be cloned onto others. Two new pages cover calibrating a
Wi-Fi prediction with a survey and when the library raises an error or reports a problem. Nothing in
your code needs to change, but check any design with PVC conduit again: its supports were too far
apart, and a layout now has more of them.

### Added
- **Generic PON parts and an order list.** `network.pon.parts` has OLT line cards, ONTs, splitters,
  coexistence elements, hubs and drop terminals that take your own part number, vendor and price,
  and `order` turns a plan into what to buy, with costs. The new sizes in `data/pon.toml` are
  planning values that need validation. See
  [Draw an FDH and schedule a PON](https://www.ictdesign.dev/howto/pon-schedules/) (#374).
- **Calibrate a Wi-Fi prediction with a survey**: a [how-to guide](https://www.ictdesign.dev/howto/wifi-survey/) that reads
  readings from a CSV, finds the wall the plan got wrong and corrects the coverage map (#423).
- **Long assemblies over pages and sheets.** `cabling.assemblies.assembly_pages` draws an assembly or
  hybrid cable to scale over as many pages as it needs, never cutting a plug, leg or slack coil.
  `sheets=` on it, `channel_pages` and `draw.paginate` names the sheets of a `SheetSet`, so match lines
  link between them, and `draw.paginate.fit_problems` warns when one page would print text too small.
  See [Spread a long cable drawing over pages](https://www.ictdesign.dev/howto/long-drawings/) (#918).
- **When a function raises and when it reports**: a new page,
  [errors and problems](https://www.ictdesign.dev/topics/errors-and-problems/), says when to expect an `ICTDesignError`, a
  list of `Problem`s or a result with `passes` (#919).
- `markups.clone_markups` and `ictutils markups clone` copy the markups on one drawing set onto others, sheet
  by sheet, so that a comment on a repeated building is drawn once:
  [Clone markups to other sets](https://www.ictdesign.dev/howto/markups/#clone-markups-to-other-sets) (#1225).

### Fixed
- **PVC conduit supports were too far apart.** PVC conduit is supported as closely as its size needs,
  3 ft (0.9 m) at 1/2 to 1 in up to 7 ft (2.1 m) at 4 in, where `pathways.components` spaced every
  conduit type at 3 m and `check_supports` passed it. `conduit:rmc-threaded-53` and the other threaded
  rigid sizes take the longer spacing that threaded couplings allow (#1091).
- **Conduit outside diameters.** Rigid and PVC conduit are drawn, checked for clashes and written to
  IFC at their real outside diameters, from the new `data/conduit_dimensions.toml`. A 4 in Schedule 80
  conduit was 3.90 in across and is now 4.50 in (#1091).
- **Clipped groups on sheets.** A `SheetSet` view drew all of a drawing's clipped groups
  (`Group.clip`); it now shows only the clipped part (#918).
- **Match line notes on short strips.** `draw.paginate` printed the notes of two match lines over
  each other where a page held only a short piece of the drawing; they now take a second line and
  stay on the page. The loss table of `cabling.channels.channel_drawing` clears the channel's
  dimension (#1090).
<!-- --8<-- [end:v0-6-2] -->

## 0.6.1 (2026-12-26)

<!-- --8<-- [start:v0-6-1] -->
Version 0.6.1 runs on Python 3.12 and 3.13 as well as 3.14, so it installs beside NetBox and in
current QGIS. It adds the tools to install and check an AI rack (cable validation workbooks,
dressing plans, phase balance, link faults, cooling and a hall survey), three design guides of
several pages, long drawings spread over pages, tray offsets, breakouts and route elevations,
Wi-Fi channel plans and guides for perimeters, security VLANs and installed PONs. Drawings are
set in IBM Plex, and assembly drawings bend every cable at its least bend radius or wider. Before
you upgrade, check three changes: TRACE records are marked `"trace": "0.1"` instead of `"1.0"`;
problem messages and drawing labels write quantities with each unit's own decimals (`1.2 dB`, not
`1.20 dB`); and every drawing changes a little with the new font, so a test that compares text or
images needs new expected values.

### Added
- `schematic.Element.placement`: how a schematic placed an element, or an error that says it is not in
  one yet, for code that reads `placed` and would otherwise meet `None` (#282).
- ST and FC bulkhead adapters now have panel footprints in `data/connectors.toml` (round D-holes of 9.9 mm and 8 mm), so panels can draw ST and FC ports.
- `av.acoustics.summary_sheet` draws a room's acoustic summary sheet: reverberation time by
  octave band against the room type's target range, a results table for reverberation,
  background noise, the speech transmission index and gain before feedback, and the working out.
- Reference sheet [A door, wired](https://www.ictdesign.dev/resources/reference-sheets/#a-door-wired-devices-conductors-and-lock-power):
  one access controlled door with each device's conductors, the points it takes on the panel, and
  the longest lock run on 18 to 12 AWG at 12 and 24 V (#417).
- How-to [Draw a perimeter security plan](https://www.ictdesign.dev/howto/perimeter-plan/): a fence
  in detection zones, gates, crash-rated barriers, clear zones and standoff, checked, fixed and
  drawn (#421).
- How-to [Put security devices on their own VLANs](https://www.ictdesign.dev/howto/security-vlans/):
  the controllers and cameras of a security system given their subnets in the site's address plan,
  IPv4 and IPv6, and written to NetBox (#421).
- Reference sheet
  [Vehicle barrier ratings](https://www.ictdesign.dev/resources/reference-sheets/#vehicle-barrier-ratings-what-m50-p1-means):
  the ASTM F2656 test vehicles with the energy each brings at each speed, how far past the barrier
  each penetration rating allows, and the older K ratings (#421).
- `network.wireless.wifi.channels` lists a Wi-Fi band's channels at 20 to 320 MHz with the ones that
  need radar detection marked, and `assign_channels` gives each access point on a floor one, keeping
  those that share a channel as far apart as it can (#423).
- How-to [Count, channel and power a floor's Wi-Fi access
  points](https://www.ictdesign.dev/howto/wifi-floor/): the count from people and from coverage, a
  channel plan, cables and a PoE class for each access point, and the schedule (#423).
- How-to [Draw an FDH and schedule a PON](https://www.ictdesign.dev/howto/pon-schedules/): a fiber
  distribution hub filled, checked and drawn, then the port and ONT schedules, the bill of materials
  and the NetBox export (#426).
- A how-to guide, *Plan and check an XGS-PON serving area* (#426): the split ratio from homes,
  take rate and distance, a cascaded ODN, the budget both ways with the attenuator check,
  return loss and reach, the split plan and per-ONT budget charts, and a feeder shared with
  G-PON and RF video.
- How-to [Test an installed PON](https://www.ictdesign.dev/howto/pon-testing/): the OTDR events to
  expect through splitters from each end, power meter limits for each ONT, and the acceptance of the
  readings (#426).
- How-to: size an IDF UPS from the closet's PoE budget, from each switch's `power.poe.budget`
  to `power.ups.check`, its runtime and heat, and the one-line from `from_ups`.
- How-to: power a rack the way NetBox records it, with `power.netbox.PowerPlan`: panels, A and
  B feeds, PDU and power supply cables, the two-feed check, each feed's load and the NetBox
  objects.
- Topic guide *How the library maps to IFC*: what each part of a layout becomes, the IFC4 and
  IFC4.3 schemas, types, property sets, keys and GlobalIds, the model's frame, and ports. The
  IFC how-to gains a section on re-issuing after a change.
- RF over fiber drawings and guide (#448, RFoF 2): `network.wireless.rfof.level_chart()` draws a
  link's level diagram (one carrier and the noise floor in its channel from RF input to output,
  and the mean optical power across the fiber), and the how-to guide *Plan an RF over fiber
  link* takes an active DAS remote over campus fiber from the transmitter class to the DAS tree
  and its block diagram.
- New `pathways.breakouts`: `place_breakout` puts a breakout's fan-out on a straight run of tray, as far as its trunk reaches along the way its legs share, and finds legs or trunks too short for the racks they serve; `breakout_plan` draws it over the floor plan with each leg's spare.
- An overhead riser taller than its tray's support span gets supports along its height, from the new `riser` rule in `data/support_rules.toml`.
- New `pathways.elevation`: `route_elevation` draws one cable's route unrolled along its length at true heights, with its trays, bends, changes of level, supports, racks and a table of its legs, and `route_legs` gives the legs as data.
- Trays that run on in line at levels too close for 90 degree vertical bends are joined by an offset: two 60, 45 or 30 degree bends, the steepest that fits, with a sloping riser between them, in `pathways.components`, the pathway plan, the routing graph, the bill of materials and IFC. Cable routes through one change, so `routing.ALGORITHM_VERSION` is 4.
- `precision.round_up` and `round_down`: count whole parts, float noise forgiven (#497).
- `draw.paginate` spreads a long drawing over pages of one paper size and orientation at a set
  scale. It cuts the drawing only where nothing small is cut (plugs, parts, labels, bends,
  dimension text) and makes the pages as even as it can. Portrait pages wrap the drawing into
  rows. Each cut gets a lettered match line on both sides that names the other page (linked in
  SVG and PDF) and, if you want, how far along the run the cut is (for a channel, also the
  cable it cuts). Each page repeats the title, its number, the scale, a key of the whole drawing
  with every page's part numbered, and the credit. `cabling.channels.channel_pages` draws a
  channel, or a lone long assembly, with its cables to scale and spreads it over pages. A run
  over 15 m (`coil_over_m`) shows 15 m and coils the rest, and a cord too short to read at the
  scale is drawn at least 60 mm long (`min_cable_mm`) and never cut. See the how-to "Spread a long cable drawing over pages".
- `cabling.channels.Part` takes a `tray`, the splice tray a splice sits in (`"Hub closure HC-2,
  tray 3"`). Channel drawings outline the tray round the splice and name it under it, and
  `Channel.problems()` reports a tray given to a part that isn't a splice.
  `Part` also takes a `port`, the splitter or cassette port this channel takes: the drawing
  labels it and draws every port at 1:1, the others with short tails grouped as other
  channels, and `Channel.problems()` reports a port the part doesn't have. A short fiber
  `Bulk` with a plug on one end is a pigtail, drawn as its 900 µm buffer in its TIA-598
  `color` (Blue when not given), and `Channel.problems()` reports a color that isn't one.
- The **Busbar and liquid loop** reference sheet: the current a 15 to 140 kW rack takes at each
  supply voltage, the water that carries its heat, and what is left to the air (#925).
- `network.cvt` writes a GPU cluster's cables as the workbook NVIDIA's Cable Validation Tool
  checks an installed fabric against. `workbook(superpod_build("dgx-gb300"))` names every port as
  its switch's operating system does, `check` lists what the tool would refuse, and `to_xlsx` and
  `csv` save it. See
  [Check an installed fabric against its design](https://www.ictdesign.dev/howto/cable-validation/) (#925).
- A how-to guide follows a GPU cluster fabric's cables from the design to the load on each tray
  hanger: [Follow a fabric's cable weight to the hanger](https://www.ictdesign.dev/howto/cable-weight/) (#925).
- `spaces.survey` lists what to measure in a hall before a high-power rack arrives, each limit
  worked out from the rack, and checks the answers; `spaces.cooling` gives the coolant and airflow
  its heat needs. See [Survey a hall for 120 kW racks](https://www.ictdesign.dev/howto/hall-survey/) (#925).
- `cabling.interconnects` picks a 400G or 800G link's cable by distance, with its power and bend
  radius, and gives the cords' weight for a tray. The **AI interconnects** reference sheet shows
  them on one page (#925).
- `network.linkhealth` reads what a switch reports about a link and says what to check first, with
  RS-FEC codeword loss and how long a clean test must run to prove a bit error rate. The **Link
  down or high error rate** reference sheet has it on one page (#925).
- `power.phases` works out each line's current on a wye or delta rack PDU, plugs a rack in evenly
  checks each outlet bank's breaker, and
  checks what each feed carries when the other fails. See [Balance a rack PDU and check its
  failover](https://www.ictdesign.dev/howto/pdu-phases/) (#925).
- `cabling.dressing` plans the cables of a GPU cluster's switch rack: half of each switch to each
  side, a bundle for each far rack, numbered in the order to install them, with ties, straps,
  labels, a spare count and a drawing of the rack's front. See [Dress the cables of an AI switch
  rack](https://www.ictdesign.dev/howto/rack-dressing/) (#925).
- The H100 design guide has
  [a cable assembly catalog](https://www.ictdesign.dev/resources/design-guides/h100-cluster/cable-catalog/):
  every cord of the cluster's four networks routed, rounded to a stocked length and listed under nine
  part numbers, with a specification sheet for each, the order with spares, and the whole catalog as a
  PDF (#976).
- **Design guides:** the docs' [Resources](https://www.ictdesign.dev/resources/) section now has
  detailed guides of several pages beside the one-page sheets. The first is
  [Designing an NVIDIA H100 cluster](https://www.ictdesign.dev/resources/design-guides/h100-cluster/):
  what a cluster, its components and a scalable unit are, then the fabric, racks, power, hall and
  cabling of 248 GPUs and how it grows to 1,016, with every number and drawing made by code on the
  page (#976).
- A second design guide,
  [Designing a GB300 NVL72 cluster](https://www.ictdesign.dev/resources/design-guides/gb300-cluster/):
  its own fundamentals of rack-scale systems, then the fabrics, 132 kW racks, liquid cooling, hall and
  cable catalog of eight racks and 576 GPUs, and how it grows to 9,216 (#976, #978).
- Device types for the NVL72 rack's
  [NVLink 5 switch tray and power shelf](https://www.ictdesign.dev/reference/data/racks/), and
  `400gbase-dr4` as a [port optic](https://www.ictdesign.dev/reference/data/transceivers/) for a
  fabric's links. The 800 Gb/s XDR DR4 optic is now sourced from NVIDIA's data sheet, no longer
  assumed (#976).
- A design guide, [Designing a telecommunications
  room](https://www.ictdesign.dev/resources/design-guides/telecom-room/): the room behind an office floor of
  84 outlets, with its own fundamentals, the floor plan, trays and firestop, bonding, the rack, Power over
  Ethernet, the UPS, addresses in IPv4 and IPv6, certification, a PDF catalog of its cords, and the building
  of four such floors (#978).
- SVG files carry the characters they use from the bundled fonts (#1050), so they look the same where
  the fonts aren't installed. That adds some kilobytes to a file: `svg_file(fonts=False)` leaves them
  out, `to_svg(fonts=True)` puts them in, and `draw.truetype` makes the small fonts.

### Changed
- The [TRACE](https://www.ictdesign.dev/standards/trace/) draft is numbered 0.1 instead of 1.0, on the
  way to a finished 1.0. `cabling.trace` writes and expects `"trace": "0.1"`; in a record marked
  `"1.0"`, change the number, since the rules and keys are the same. The standard is also published
  as a PDF (#49).
- [TRACE 0.1](https://www.ictdesign.dev/standards/trace/): rule ID-3 no longer says that every
  identifier passes through imports intact, and says how to handle the backslash in a cord's label;
  sections 2 and 14 have different titles (#49).
- Every public function and method now has type annotations for its parameters and its return value, so an editor or type checker shows what each one takes, such as a `Layout`, a list of points or a `TwistedPair`. `copper.testing.certify` also takes any mapping, not only a `dict`, for `accuracy_db`.
- Drawing labels, OTDR results and planning reports write quantities with `precision.fmt`, like the problem messages: a unit's own decimals and no trailing zeros, so `2 dB` and `600 m` rather than `2.00 dB` and `600.0 m`. `fmt` takes `places` where a label needs fewer decimals than its unit. Four reference sheets that show library drawings have a new revision.
- Problem messages in `av`, `cabling`, `network`, `optical`, `pathways`, `security` and `spaces`, and the
  `ictutils budget` and `loss` reports, write each quantity to the decimals its unit calls for
  (`precision.fmt`): `1.2 dB` instead of `1.20 dB`, `304.8 mm` instead of `305 mm`, `42.4 %` instead of
  `42.4%` (#497).
- The README and the docs home page say which license covers what, in a short table: the code, the
  documentation and the reference sheets (#921).
- The [how-to guides](https://www.ictdesign.dev/howto/) are grouped by discipline, on their page and
  in the menu, instead of one list of 72. Every guide keeps its address (#920).
- The reference sheets have [a page of their own](https://www.ictdesign.dev/resources/reference-sheets/)
  under Resources. Every download keeps its address, and links to a sheet on the old page still reach
  it (#976).
- Specification sheets credit ictdesign.dev in their footer, and a catalog's new `notice` prints there
  and in the PDF's Subject. A long label is drawn smaller instead of cut, and a cable without
  performance figures has no empty Performance table (#976).
- **Python 3.12 and 3.13** are supported: the minimum is now 3.12 instead of 3.14, so the library
  installs in the Python versions that NetBox and current QGIS installers run.
- `draw.equations` sets equations in IBM Plex Math (#1050): variables in italics, labels, numbers and
  units upright, and the spacing, radicals and tall parentheses of the font's own math table.
  `Sym(upright=True)` keeps a letter upright, and `Text(face="math")` sets any text in the math font.
- Every output sets text in IBM Plex Sans instead of DejaVu Sans (#1050). It is about 9% narrower,
  so labels, wrapped notes and tables take less room and drawings change a little; a character it
  lacks is drawn from IBM Plex Math, then from DejaVu Sans. All three fonts come with the package.
  `draw.text.FONT_FILE` is now Plex Sans, `MATH_FILE` and `SYMBOL_FILE` name the others, and a DXF
  names `IBMPlexSans-Regular.ttf`. Every reference sheet is at a new revision.

### Fixed
- A `draw.sheets.SheetSet` whose `paper` is changed to a size's name (`"ANSI B"`) after it was made
  draws on that size, where it failed with an attribute error before (#282).
- `planning.fit_layout` and the hall modules say which rack profile a plan lacks, where they failed
  with an attribute error before (#282).
- Errors that name what is missing, where a `None` failed with a type error before: `planning` options
  that could not be composed (`Option.built`), a DOCSIS interface without RF levels in `copper.budget`,
  and `optical.testing.inspect` without a table (#282).
- `av.conferencing.camera_plan` and `av.audio.coverage_plot` draw the room's doors swinging,
  as `av.drawings.plan` does, and say so in their legends.
- `security.wiring.wiring_detail` feeds an electrified lock across the leaf from the power transfer
  when the hardware set has one, instead of straight down through the leaf (#412).
- The display size, leaf-spine and transceiver name reference sheets no longer print labels over
  each other (#417).
- Antenna names on a coverage heat map have a white halo, so they read over the darkest band (#423).
- Ladder and runway vertical bends now have their rungs in IFC and 3D views; only their rails were written before.
- `network.ipam.drawing.address_table` writes an IPv6 subnet's capacity as about a power of two
  (≈2^64), which no longer runs into the hosts column (#758).
- `Drawing.bounds()` now counts a group with a `clip` only as far as its clip, so a sheet with
  cropped views or a paginated page no longer reports, or zooms to fit, the parts cut off it.
- A `Curve` (a cord, a bundle's sweep) can be placed on a drawing sheet: it moves with its control
  points and takes its own look, where it raised an error before (#925).
- A graphic scale in feet is as long as it says: it was drawn 25.4 times too short. A drawing made in
  inches is placed on a sheet at the scale the view states, where it also came out 25.4 times too
  small (#954).
- Assembly drawings draw every bend at no less than the cable's least bend radius at rest, to
  scale with the plugs: a long cable's slack coil is drawn in loops of that radius (no longer
  tight loops that read as macrobends), a duplex cord's split and a breakout's legs bend at the
  cords' radius, and a hybrid cable's jacket, unit legs and power conductors likewise. Each
  drawing notes the radii at rest and while pulled and dimensions the least one on the coil.
  New in `cabling.assemblies`: `assembly_bend` and `bend_rule_for` (the `cabling.bends` rule an
  assembly follows, by cable type and fiber count) and `bend_problems` (every drawn bend tighter
  than its cable allows); in `draw.route`: `s_bend`, `s_bend_run_mm` and `least_radius_mm`.
  New bend radius rule `twinax-dac` for direct attach cables.
- The H100 guide's [cord order](https://www.ictdesign.dev/resources/design-guides/h100-cluster/cabling/)
  rounded 34 routes of 10.03 m down to 10 m; they are now ordered as 15 m cords (#976).
- [`cabling.build`](https://www.ictdesign.dev/reference/cabling/build/) and
  [`cabling.catalog`](https://www.ictdesign.dev/reference/cabling/catalog/) take an angled (APC) MPO
  plug on multimode fiber, which 400 Gb/s SR4 optics use: `MPO-12/APC/unpinned → MPO-12/APC/unpinned,
  OM4, 10 m, type B`. An angled LC or SC on multimode is still refused. The sheet gives the end the
  multimode return loss grade, not the single-mode one (#977).
- A label placed on a sheet through a view keeps its vertical anchor, line spacing and halo (#1050).
  They were dropped, so text set by its baseline or top sat about a third of its height off, which
  pushed the numbers of a fraction toward its bar on the reference sheets.

<!-- --8<-- [end:v0-6-1] -->

## 0.6.0 (2026-12-20)

<!-- --8<-- [start:v0-6-0] -->
Version 0.6 takes the design into the building model. A layout is written as IFC4X3 or IFC4
through IfcOpenShell (the `ifc` extra), with stable GlobalIds, and read back unchanged. Cables
are routed through cable tray in three dimensions, with fill, bends, reducers, supports and
waterfalls checked, and every 2D and 3D view can be styled from a shareable style file
(`draw.styles`). Two new disciplines arrive: physical security (`security`: door openings,
hardware sets, cameras and coverage) and A/V rooms (`av`: displays, seating and sightlines),
beside PON design (`network.pon`) and the rest of the power package. Code values in the new
security, A/V and ERCES data are planning values, marked as needing validation. Posts, how-tos
and other work that missed this release move to 0.6.1.

### Added
- `ictdesign.netbox`: every NetBox choice set the library writes (rack and cable statuses, cable
  types and profiles, port types, power feed choices), named after the NetBox field, with a list of
  where each kind of NetBox object is written and read (#130).
- `geometry.plan.rect`, `polygon_area`, `box_inside` and `line_spans`: the plan helpers
  `spaces.floor` used, now public (`spaces.floor.rect` and `polygon_area` are the same functions)
  (#130).
- `cabling.functions`: jacket colors by cable function (A-side and B-side diverse paths,
  management, telephone, non-redundant, crossover, station desk) from OCP's data center cable
  infrastructure color schema, with RGB, Pantone and RAL references, in
  `data/cable_functions.toml`.
- *Reference data and citations* gains a "Design resources" section: NVIDIA, AMD and OCP specifications and reference architectures are taken into the core data as design resources, cited like the standards, with OCP the primary reference for AI hall layout where it applies (#181).
- Hall profiles in `spaces.hall`: the OCP ML profile (aisles, 24 ft pitch, ceiling for two busways, 25 and 350 kW/ft row densities) and its rack envelope in `data/clearances.toml`, `row_density` in kW/m and kW/ft, and `check_profile`, which `Layout.check` runs when `Layout.profile` names one; with the how-to *Lay out an OCP ML hall and check it* (#184).
- Fault managed power (#324, step 6): `power.fmp` and `data/fmp.toml`, for NEC Class 4
  (Article 726, UL 1400-1 and -2) with VoltServer's PCX500E-AC transmitter and RX54-300,
  RX54-2K and RXDC-336-2K4-01 receivers. `link` checks a run from a transmitter to a
  receiver: 450 V peak, the cable type (CL4P, CL4R, CL4) for the space, conductors from 24 to
  6 AWG, the FMP-XXA rating on 18 to 24 AWG cable, other power circuits in the same cable or
  raceway, one maker's equipment, dwelling units (kept out by NEC 2023, let in by the 2026
  drafts), and the current and power a pair delivers with the receiver above its lowest
  voltage. `transmitter_check` adds links up against the transmitter's channels and its power
  with the spare module out. `planning.graphs.fmp_graph` gives the system's paths, and
  `schematic.models.from_fmp` draws its one-line.
- Power docs (#324): a how-to guide, *Size a −48 V feed and its battery*, with the plant's single
  line drawn; a topic guide, *Power in ICT designs*, on where the ICT designer's power work ends
  and the electrical engineer's begins; and a feature post on fault managed power, single-pair
  power, OCP 48 V racks and power in NetBox and TRACE. The power data files now link to the
  issues that check them against their paid standards (#434 to #437, #82).
- Power graphs and a voltage drop schedule (#324, step 5). `planning.graphs.ups_graph` gives
  one UPS's paths (each module's rectifier and inverter, the battery, the static and
  maintenance bypasses, or the line path of a standby or line-interactive UPS), and
  `dc_graph` a −48 V plant's (rectifiers, battery, bus, BDFB, fused feeds and loads), for
  `single_points_of_failure`. `ups_failure` and `dc_failure` check what a set of failed
  nodes leaves, and `ups_n_minus_1` and `dc_n_minus_1` fail each node in turn. A load still
  carried on a bypass or on the battery alone is carried, with a warning that says so.
  `schematic.models.from_circuits` draws a voltage drop schedule from circuit checks, with
  each circuit's ampacity and its problems. The planning and schematics how-to guides show
  both.
- Power in NetBox and on a TRACE power plane (#324, step 8). `spaces.racks` gains NetBox power
  port and power outlet templates (`PowerPortTemplate`, `PowerOutletTemplate`) on a
  `DeviceType`, sent by `to_netbox` and read from `data/racks.toml` (the generic PDU and 1U
  server have them). `power.netbox.PowerPlan` holds power panels, feeds and power cables
  (`feed PP-1A-12`, `PDU-A outlet 3`, `SRV-1 power PSU1`), exports them as NetBox objects,
  works out each feed's allocated draw as NetBox does, and traces each power supply to its
  feed through the PDUs, so a device whose supplies all reach one feed is flagged. TRACE gains
  an optional power plane (Annex C, rules PW-1 to PW-5): a record's `feeds`, power
  connections checked by `Trace.problems`, kept out of data paths, shown in the schedule as
  `power`, and read into a `PowerPlan` by `Trace.power_plan`.
- Single-pair power, OCP 48 V racks and 380 V DC (#324, step 7). `power.podl` and
  `data/podl.toml`: the PoDL classes of IEEE 802.3bu (0 to 9) and 802.3cg (10 to 15, SPoE),
  each class's loop resistance limit, `port` to check a PD over a run of one pair, and
  `smallest_class` to pick one. `power.ocp` and `data/ocp.toml`: Open Rack V3 busbar voltage
  options (51 V and 54 V), the 15 kW N+1 power shelf, and `check` for a rack's IT gear
  against its shelves, each node's 100 A input connector and the busbar's rating.
  `power.dc` takes 380 V plants (ETSI EN 300 132-3, 260 to 400 V) with 168-cell strings, and
  `schematic.models.from_dc_plant` labels the bus with the plant's voltage.
- Floor plans name their parts as IFC does (#354, step 16). `spaces.floor.floor_plan` gives
  each rack, space, keepout and pathway run a `Meta` with its `spaces.keys` key as the id and
  `ifc_guid` data: the GlobalId `ifc.ifc_model` writes for it (a run lists its segments, split
  where it meets a fitting, or its J-hooks). The SVG carries them as `data-id` and
  `data-ifc-guid`, `draw.store` keeps them and `draw.diff` groups changes by them. A rack with
  no facility ID or name is keyed by its grid location, so it gets the GlobalId but no id, and
  a move is still found as one.
- Rack and space heights (#224; #354, step 10). `spaces.racks.rack_height(rack_type)` gives a
  rack's outer height and where it comes from: `published` (its `outer_height_mm`) or
  `derived` (its units of 44.45 mm plus a 100 mm allowance, `FRAME_ALLOWANCE_MM`). The rack
  views, `spaces.hall` checks, `planning.graphs.topologic_cells` and the IFC export all take
  it from there, and `topologic_cells` no longer assumes 2000 mm for a rack with no published
  height (a 45U frame is now 2100.25 mm). `Layout.ceiling(space)` gives a space's clear
  height, its own or the floor's: rack heights are checked against the space they stand in,
  and Topologic cells and IFC spaces take their heights from it. `Layout.check` warns
  (kind `derived-height`) once per rack type whose height a 3D export would derive.
- IFC: aisle containment and coordination zones (#354, step 12). `ifc_model` writes a
  layout's containment as an `IfcBuildingElementProxy` (USERDEFINED `AISLECONTAINMENT`, with
  `ICT_Containment`) over the aisle it closes, and its coordination zones as `IfcSpatialZone`
  (RESERVATION; USERDEFINED in IFC4) referenced by the story, with `ICT_CoordinationZone`; a
  zone over a space keeps its link. `ifc.read` reads both back, and racks keep their group and
  role slugs (`ICT_Rack.GroupSlug`, `RoleSlug`), so a hall with containment and zones writes
  again to the same bytes. The files pass buildingSMART's validation rules in both schemas.
- Stable element keys and one plan-to-3D frame (#354, steps 2 and 3; #222, #223).
  `spaces.keys`: a key for every rack (facility ID, name or TIA-606 identifier), device,
  space, keepout, pathway and each of its straight runs, port and cable, the same on every
  run, from which IFC GlobalIds are derived; `Layout.check` reports names that would give two
  elements one key (kind `key`). `spaces.frame`: `world` and its inverse `plan` turn plan
  points (y south) into the 3D frame (y north, z from the project datum), with the new
  `Floor.elevation_mm` and `Floor.level`, and `heading` gives a facing as an angle.
- Fill and load in IFC, and golden files (#354, step 7). Each carrier segment cables run in
  carries `ICT_PathwayFill`: the cable count, the fill and its limit with their basis
  (`pathways.components.fill`) and whether it passes, and for a tray the cables' load per
  meter against its working load at its support span. `scripts/ifc_goldens.py` writes a small
  pathway layout in both schemas to `tests/data/ifc/`, and the tests compare the writer with
  them, versions in the header left out, and validate them.
- A how-to, *Model a telecom room in IFC*: a room's cabinets, runway, conduit and cords as an
  IFC4X3 file that validates, read back to the same bytes, and a file from another tool read in
  millimeters (#354, step 17). `ifc.view.model_view(model)` draws an IFC model as a viewer
  shows it, with no dependency: shaded faces turned to the viewer, spaces and keepouts as
  outlines, cables along their paths.
- IFC models of telecom rooms (#354, steps 6 to 8 and 13). `ifc.model.ifc_model(layout,
  plant)` builds the whole model as plain data, and `ifc.write.to_ifc` and `write_ifc`
  write it through IfcOpenShell (extra `ictdesign[ifc]`), as IFC4X3_ADD2 or IFC4: the building story
  and its spaces and keepouts; pathway segments (cable ladder, tray, trunking, conduit and
  J-hook brackets), fittings, waterfalls and trapeze supports (an assembly of rods and a
  strut), joined port to port; cabinets (`IfcFurniture` TECHNICALCABINET) with mapped type
  geometry, their devices aggregated in them (patch panels as `IfcCommunicationsAppliance`
  PATCHPANEL) with a port for every front port, rear port and interface; cables from a
  `Plant`, swept along their route and connected to the device ports, each listing the
  segments it runs in (`ICT_Cable.Carriers`); COMMUNICATION and ELECTRICAL systems; standard and `ICT_` property
  sets and base quantities. The same layout and `issued` time give the same bytes; the
  header credits `ictdesign.dev` and takes an optional `notice`. `ifc.mapping` falls back to
  `USERDEFINED` where IFC4 lacks an IFC4X3 type. Geometry is tessellated (`IfcPolygonalFaceSet`,
  cables `IfcSweptDiskSolid`) to stay inside the IFC4.3 Reference View. Files pass
  IfcOpenShell's schema and EXPRESS rule validation in both schemas, and buildingSMART's
  validation rules (ifc-gherkin-rules) and IFC Lite with no errors or warnings.
- Pathway components (#354, step 4). `Pathway` takes a `carrier` (ladder, ventilated,
  solid, basket, channel, runway, wireway, conduit or J-hooks) or a catalog `product`
  (`generic:ladder-12x4`, or `conduit:emt-27` from `pathways.conduit`).
  `pathways.components.components(layout)` works out what is installed, in a fixed order
  with stable keys: straight segments cut at fittings; bends, tees, crosses, connectors and
  reducers where runs meet at one level; trapeze supports from the ceiling (stands under a
  raised floor) at most one support span apart; J-hooks at their spacing and turns; and
  waterfalls over each rack that drops out of an open tray. `fill` sizes a segment's cables
  through `pathways.tray` or `pathways.conduit`. Products in the new
  `data/pathway_components.toml`, one table per catalog, starting with generic standard
  sizes, each row with a source.
- A *New features* post on the blog, *Telecom rooms as IFC models* (#354, step 19): a room
  written, validated, re-issued with the same GlobalIds and read back, with its floor plan's
  ids; the roadmap's 0.6 entry says what is in place.
- Reading IFC files (#354, step 9). `ifc.read.read_ifc(path)` and `from_ifc(file)` read one
  story of any IFC4 or IFC4X3 file into the same plain `IfcModel` the writer uses: spaces,
  types, elements placed in the story's frame in millimeters (whatever the file's units),
  property sets, quantities, ports, parts, systems and port connections, keyed by their
  GlobalIds so the model writes back with the same ones; tessellated solids come back as
  `mesh` geometry and cables as swept disks. `layout_from_ifc(path)` and `to_layout(model)`
  rebuild the `Layout` and `Plant` of a file the library wrote: floor, spaces, keepouts,
  pathways, racks with their devices, and cables between device ports; writing them again
  gives the same bytes. The writer now records what that needs: `ICT_Floor` on the story,
  `ICT_PathwayDesign` on each pathway piece, and a device type's `Slug` and, for rack and
  device types not in the catalog, their record as `Definition`.
- Architects' and MEP models as the site a layout is planned on (#354, step 15).
  `ifc.site.site_layout(model)` (and `site_from_ifc(path)`) makes a `Layout` of a model from
  another tool: the floor from its largest slab, each `IfcSpace` as a `Space` (an L-shaped
  room stays L-shaped; its kind from `kinds=` or guessed from its names), columns, walls,
  doors, beams, ducts, pipes, lights, sprinklers and electrical and cooling equipment as
  keepouts with their height range, shafts as `shaft` keepouts, and each existing
  `IfcCableCarrierSegment` as a `Pathway` with its width, depth, elevation, carrier and
  service. `spaces.floor.pack` then places rows in the real rooms and `planning.fit.drift`
  compares them with a plan. `ifc.read` now reads extrusions (rectangle, circle and polyline
  profiles, at any angle) as meshes and boolean cuts as the solid they cut, and
  `read_ifc(kernel=True)` reads any other shape through IfcOpenShell's geometry kernel. Tests
  build the architect's model with plain IfcOpenShell; the IFC how-to plans on one.
- The start of IFC support for 0.6 (#354, step 1). An `ifc` extra (`ictdesign[ifc]`,
  IfcOpenShell 0.9, LGPL-3.0-or-later, imported only at run time and never shipped), and the
  `ictdesign.ifc` package: `global_id(key)`, a deterministic 22-character IFC GlobalId from an
  element's key (UUID version 5 in the library's namespace), with `from_uuid` and `to_uuid`,
  written with no dependency and checked against `ifcopenshell.guid` (#222), and
  `require_ifcopenshell()`, whose error names the extra.
- A layout as solids (#225; #354, step 11). `spaces.solids.solids(layout)` describes a
  layout's 3D geometry once, as plain data with no dependency: each space, keepout and aisle
  containment as an extrusion, each rack as a box turned to its facing, each straight pathway
  run as a sweep, with the stable key, kind, name and attributes of what it stands for, in the
  3D frame of `spaces.frame`. `planning.graphs.topologic_cells` is built on it, so its boxes
  now sit in that frame: y runs north (it was mirrored, with plan y south) and z starts at the
  floor's elevation.
- `source_id` on `Space`, `PlacedRack`, `Keepout` and `Pathway` (#222; #354, step 2): an
  element's id in the model it came from. An IFC one (`ifc:` and its GlobalId) is the
  element's key (`spaces.keys`), so the IFC export writes the same GlobalId and the floor
  plan's `Meta` id follows it through a rename; `ifc.site` sets it on everything it reads.
  `spaces.netbox.to_netbox` keeps it in custom field `source_id` and `from_netbox` reads it
  back, or keeps an object's NetBox id as `netbox:<id>`. The floor's location now carries its
  `elevation_mm` and `level` (#223), which `from_netbox` gives a floor passed in without them.
  A key built on a GlobalId (`ifc:…:support:1`) is hashed like any other key.
- Panel footprints for CS (three to a quad LC cutout), MDC (three to a duplex LC cutout) and
  E2000 (the SC cutout) in `data/connectors.toml`, with NetBox port types `cs`, `mdc` and `lsh`,
  so patch panels and port drawings take them.
- Reference sheet *Connector variants* (`connector-variants`): the TIA-568.3 housing colors by
  fiber and polish, the end-face polishes in profile, MPO guide pins (pinned and unpinned) and MT
  fiber counts (MPO-8, MPO-12, MPO-24, MMC-12, MMC-16, MMC-24), with its data as JSON and CSV.
- `data/ethernet_pmds.toml` gains 10GBASE-ER, 40GBASE-LR4, 100GBASE-ER4, 100G-CWDM4, 100G-PSM4 and 200GBASE-DR4, and the fiber reach reference sheet shows them (#364).
- Direct-attach copper (passive and active) and active optical cables, straight and breakout,
  are cable assemblies with module ends: `End.of_module`, part numbers such as
  `QSFP28-4SFP28-DAC-3M-L0.5`, catalog names, build lines and drawings. The how-to is
  *Specify DAC, AOC and breakout cables*.
- Catalogs list transceivers (`[[transceiver]]`), DAC and AOC cables (`[[cable]]`) and passive
  parts (`[[passive]]`) beside cable assemblies, each with a spec sheet and an index row. Any
  row may carry your own purchasing fields (`vendor`, `vendor_part`, `price`, `currency`,
  `lead_time_days`), shown on its sheet and in four extra index columns;
  `standards_catalog()` builds a sample catalog from standards data only. The how-to is
  *Build a parts catalog from your own vendor data*.
- A docs blog post, *New feature: a parts catalog generated from standards, filled with your
  SKUs*, on transceiver checks and drawings, DAC and AOC cables, and a standards catalog priced
  with your own rows.
- Transceiver drawings in `optical.transceivers`: `transceiver_drawing` (top, side and optical face to scale, with the receptacles drawn by `plug_face`, an anchor on each optical port and `Meta.kind` set to the form factor), `cage_drawing` (a row of cages as slots that take every module that fits) and `transceiver_assembly_drawing` (the module with its cord plugged in), so `check_fit` refuses a QSFP28 in an SFP28 cage and `check_connection` an APC cord on a UPC port (#364, step 3).
- `optical.transceivers` and `data/transceivers.toml`: 31 generic pluggable optics from 10G to 800G (SR, LR, ER, SR4, DR4, FR4, LR4, CWDM4, PSM4, SR8, DR8, twin-port 2 × DR4 and 2 × FR4, and the InfiniBand NDR and XDR ports), each a form factor carrying a PMD, with reach by fiber category, generic part numbers that parse back, `spec()`, `describe()`, `bom()` and `check()` against the fiber, the link length, the cage and the cord's connector and polish (#364, step 2).
- `network.pon.cabinets` fills an FDH or splitter cabinet with the splitters an ODN, or the
  ODNs of several OLT ports, puts at one site, checks its slots and its feeder, distribution
  and parking ports, and draws its front elevation with every port colored by what is on it.
  `data/pon.toml` gains three typical FDH cabinet sizes, marked as needing validation.
- `network.pon.pol` lays out a passive optical LAN on a floor plan: ONTs at the work areas or in
  zone enclosures, splitters and the smallest fixed attenuators in the telecommunications room,
  PoE from the ONTs, and each fiber and copper length estimated from the plan. `pol.switched`
  lays out the switched LAN for the same outlets, and `pol.compare` sweeps the POL options
  against it; `planning.sweep`'s `pareto`, `rank` and `table` now read any option with
  settings, scores and problems. The product sizes in `data/pol.toml` are typical planning
  values, marked as needing validation.
- A how-to guide plans a passive optical LAN on one office floor, by work area and by zone,
  and compares it with the floor's switched LAN.
- PON power budgets in both directions (#374, step 3): `network.pon.ont_budgets()` gives each ONT
  on a split plan the most and least loss of its path at the class's downstream and upstream
  wavelengths, and from the class's launch powers the lowest and highest mean power the ONU and
  the OLT receive, with the margin over sensitivity and path penalty and the headroom under
  overload. It flags a path over the class maximum, under the class minimum (an attenuator is
  needed) and any receiver that is short or overloaded. The least loss takes each splitter's
  ITU-T G.671 clause 6.6 minimum (or its own `min_insertion_loss_db`) and fiber at
  `min_fiber_db_per_km`, 0 unless given, so the overload check errs safe.
- One review of a whole ODN (#374, step 10): `network.pon.check()` runs the power budget of every
  ONT in both directions, the return loss from the OLT and each ONU, each ONT's reach and the
  port's differential distance against a path loss class, and reports what it finds as the
  library's `Problem` type, with kinds `loss`, `attenuator`, `sensitivity`, `overload`, `orl`,
  `reach`, `differential`, `unused` (a splitter with no ONT below it, a warning) and, given the
  services on the feeder fiber, `wavelengths`. Each problem names the ONT, splitter or OLT it
  concerns and cites the class row behind the limit.
- PON systems and loss classes (#374, step 1): `network.pon` is now a subpackage, with
  `network.pon.classes` and `data/pon.toml` holding GPON classes B+ and C+ (ITU-T G.984.2
  Annex A and Appendix V) and XGS-PON classes N1, N2, E1 and E2 (ITU-T G.9807.1 Annex B), each
  with the attenuation range, the OLT's and the ONU's launch power, sensitivity, overload and
  path penalty in both directions, the upstream band, the longest fiber and the least ODN
  return loss, plus the differential distance categories (DD20, DD40). `path_class()`,
  `path_classes()`, `system()` and `differential_distances()` read them; a test checks every
  class's budget closes over its maximum loss. `gpon()` and `ont_losses()` keep their import
  path. The XGS-PON classes are power presets too (`xgs-pon-n1`, `xgs-pon-n1-up` …), and
  `optical.budget` plans at 1270 nm (the G.652.D value extended to 1260 nm) and 1577 nm.
- PON drawings (#374, steps 11 and 12): `network.pon.split_plan()` draws one OLT port's tree left
  to right with each splitter's ratio, site, leg length and the most loss at its outputs, each
  ONT's length and most loss, and the worst ONT in red; `stage_losses()` gives those losses.
  `budget_charts()` charts every ONT, in order of most loss, against the class's attenuation
  range and, in each direction, the lowest and highest receive power against the receiver's
  sensitivity with the path penalty and its overload; `budget_drawing()` sets the three charts
  on one drawing.
- An ODN model for PON plans (#374, step 6): `network.pon.Odn` builds a split plan leg by leg,
  with the kind of site each part stands in (CO, FDH, cabinet, closure, terminal, telecom room,
  premises), balanced 1:n and 2:n splitters at their ITU-T G.671 clause 6.6 limits, and
  unbalanced splitters and taps by their power ratios. G.671 leaves the losses of those for
  further study, so each output loses its ideal share plus the excess loss from the part's data
  sheet, or the per-output `port_loss_db` given. `spare_legs()` lists the unused outputs.
  `centralized()`, `cascaded()` and `tapped()` build the three usual shapes. `ont_losses()`,
  `ont_budgets()`, `odn_return_loss()` and `port_reach()` read the plans, taking the loss of the
  output each path leaves a splitter by.
- PON plans as text and JSON (#374, step 7): `network.pon.parse_odn()` reads an ODN written one
  line per splitter or ONT (`fdh-1, 1:32, from olt, 3 km, fdh at "FDH 1"`, `tap-1, 10/90, from
  fdh-1, 400 m, excess 0.5 dB`), `diagnose_odn()` lists every problem with the words it is about
  and a hint, and `describe_odn()` writes a plan back as text that reads to the same plan, as
  splice plans do. `Odn` gains `to_dict()`, `from_dict()` and `to_json()`, as the `odn` model of
  `ictdesign.serialize`, with its JSON Schema shipped as `schemas/odn-1.schema.json`; a record
  is rebuilt leg by leg, so every check runs again. `Odn` takes a `name`, and keeps its legs in
  `steps`. `serialize.to_dict` now asks any model with its own data layout for it, not only
  dataclasses.
- ODN optical return loss (#374, step 4): `network.pon.odn_return_loss()` sums every reflection
  in a split plan as the OLT sees it (the whole tree, each branch behind its splitters' loss there
  and back) and as each ONU sees it (its own path), from the connectors' return loss grade, the
  ITU-T G.671 clause 6.6 splitter reflectance, open splitter ports and the fiber's backscatter,
  and checks both against the class's minimum ORL. It uses the least losses, for the worst case;
  the backscatter default (-32 dB for a long fiber) is a typical figure that needs validation.
- A split-ratio planner per serving area (#374, step 8): `network.pon.plan_area()` takes an
  area's premises (or desks, for a passive optical LAN), take rate, growth, spare share and the
  distance to its farthest unit, and weighs each split ratio (1:8 to 1:64 by default) against the
  PON class: whether a balanced split at that distance closes the budget in both directions and
  its reach, whether the nearest units would need an attenuator, and the splitters, OLT ports
  (from filled in order to one per splitter) and fill it gives. It picks the largest ratio that
  fits unless one is given. `plan_areas()` plans several areas and sums their splitters, ports
  and subscribers.
- PON reach (#374, step 5): `network.pon.port_reach()` gives each ONT its fiber distance and the
  room left under three limits (the class's fiber distance, the system's logical reach and the
  power budget, as more fiber at the lossier direction's coefficient), and names the one that
  binds first. It also checks the port's differential distance against the system's categories
  (GPON 20 km, XGS-PON DD20 or DD40), picking the smallest that fits, and charges the far ONTs
  the larger downstream penalty a DD40 port allows. `data/pon.toml` gains GPON's 60 km
  `max_logical_reach_km` (ITU-T G.984.2 Table 2a); `System.max_logical_reach_km` reads it.
- PON schedules and NetBox export (#374, step 15): `network.pon.schedules` gives the splitter
  schedule (ratio, site, what feeds it on which output, leg, outputs used and spare), the ONT
  schedule (splitter output, drop, fiber distance, most loss and the lowest power at each
  receiver against the class), an OLT port schedule over a set of ports, a bill of materials
  (OLT ports, splitters by ratio, taps, ONTs and fiber by run), each as a `draw.sheets.Table`,
  and `to_netbox()`, the OLT, splitters (a rear port and a front port per output) and ONTs as
  NetBox devices cabled as the plan runs.
- Testing an installed PON (#374, steps 17, 19 and 20): `network.pon.testing.otdr_events()` gives
  the OTDR events to expect along one ONT's path from the ONT end or the OLT end at 1310, 1550
  or 1625 nm, each splitter's step (from the OLT end its loss less the backscatter all its lit
  outputs return together, about half for a balanced splitter), the branches the trace sums past
  each splitter, and events read as one inside the dead zone. `power_meter_limits()` gives each
  ONT's most loss at 1270, 1310, 1490, 1550 and 1577 nm, and `acceptance()` checks readings
  against them as the library's `Problem` type, citing IEC 61280-4-3 (clauses need validation).
- Wavelength plans for shared PON fibers (#374, step 9): `network.pon.wavelength_plan()` takes
  the services on a fiber (G-PON, XGS-PON, NG-PON2, RF video, OTDR monitoring), collects their
  bands from `data/pon.toml` (ITU-T G.984.5 Table 1, G.9807.1 and G.9805 Appendix I), flags any
  that overlap or sit inside a guard band (G-PON's regular upstream clashes with XGS-PON's, so
  it must take the reduced or narrow option), and finds the coexistence elements (the WDM1r and
  CEx examples of G.9805 Appendix I) with a port for every service, with the loss each adds to
  its budget. It notes that G-PON ONUs then need a wavelength blocking filter (G.984.5 clause
  8). The coexistence element losses are G.9805's informative examples and need validation
  against the part's data sheet.
- Splice plans take unbalanced splitters and taps: `cabling.splices.Splitter(ratios=(10, 90))`,
  written `tap 10/90` or `splitter 5/15/80` in the text form, with each output labeled by its
  share on the splice diagram and schedule and its loss from `port_loss_db`. Splitters now take
  up to 64 outputs, and `network.pon.Odn.splice_splitter` gives any splitter of an ODN, 2:N
  and taps included, for its closure's splice plan.
- `av.acoustics` works out a room's absorption from its finishes and the people in it, its
  reverberation time by Sabine and Eyring in each octave band from 125 to 4000 Hz, checks
  reverberation and background noise (NC) against the room type's targets, estimates the speech
  transmission index, and sets the working out on an acoustic summary table, from the new
  `data/av_acoustics.toml`, with a how-to, *Estimate reverberation time from finishes* (#411).
- `av.audio` lays out ceiling loudspeakers over a room on a square or hexagonal grid at edge to
  edge, minimum overlap or center to center spacing, works out the direct level at every
  listener (at each seat, or on a grid clear of the walls), checks coverage uniformity, level,
  power and taps against a use's target, and draws a coverage plot, from the new
  `data/av_speakers.toml`, with a how-to, *Lay out ceiling speakers for even coverage* (#411).
- `av.conferencing` checks a conference room's cameras against its seats: `framed` and `check`
  find the seats outside every camera's widest view or too far for a readable face
  (`framing_reach_mm`, `px_per_m`), cameras that look toward a window (`backlit`), cameras that
  look down too steeply at the nearest face (`camera-tilt`) and zoom cameras that cannot close up
  on a talker in their view (`close_up_reach_mm`). `camera_plan` draws each camera's view, the
  windows and the framed seats. Generic camera classes and framing rules are in
  `data/av_cameras.toml` (#411, step 10). All values are pending validation.
- `av.devices` places an A/V room's devices: room scheduling and control panels, wall backboxes and floor boxes, with generic sizes and mounting heights in `data/av_devices.toml`. Its `check` finds devices off their wall or outside the room, and panels above the 2010 ADA Standards high forward reach. `av.drawings.plan` and `elevation` draw the devices, and the new `seating_chart` numbers every seat and counts the wheelchair spaces and companion seats (#411, step 5). All values are pending validation.
- `av.display` sizes and checks displays in A/V rooms: `farthest_viewer_mm` and `image_height_mm`
  by the AVIXA V202.01 DISCAS methods (basic decision making from element height, analytical
  decision making from pixel rows), `Image` by diagonal, height and aspect ratio, `panel` for the
  smallest generic flat panel tall enough, and `Display` on any wall at a mounting height.
  `check` measures a display against a seating plan: an image off its wall or over the ceiling,
  the farthest seat beyond the DISCAS distance (with the image height it needs), seats outside
  the horizontal viewing area and seats looking up too steeply. `throw_distance_mm`,
  `projected_contrast` and `check_contrast` cover projector throw and image contrast against the
  ANSI/AVIXA V201.01 minimums. Aspect ratios, panel sizes, categories and viewing geometry are
  in `data/av_displays.toml`, pending validation (#411, step 3).
- A/V in the documentation: a topic guide, *A/V rooms in ICT designs*, and a how-to, *Size a
  room's display from its farthest seat* (DISCAS sizing, viewing angles, projector throw and
  contrast), with the package on the home page, the overview, the README and the roadmap (#411).
- `av.drawings` draws an A/V room's sheets: `plan` (walls and door swings, seats facing the way they face, wheelchair spaces, tables, each display on its wall with a tag, and the horizontal viewing area out to the farthest viewer), `elevation` (a display wall with its openings, each image dimensioned, and the seated and standing eye heights) and `schedule` (the room schedule as a `draw.sheets.Table`). A new how-to shows all three (#411, step 5).
- `av.loads` works out the load each loudspeaker zone puts on its amplifier channel (the taps on
  a 25, 70.7 or 100 V line, or the impedance of low-impedance loudspeakers in parallel) and the
  power its cable loses, checks overload, headroom, low impedance, the lines an amplifier drives
  and line loss, and gives a zone schedule, from the new `data/av_amplifiers.toml`, with a
  how-to, *Load a constant-voltage amplifier* (#411).
- `av.microphones` works out each microphone's pickup zone at a seated talker (a ceiling
  microphone's cone, or a table, body or hand microphone's reach), finds the seats no microphone
  reaches, checks gain before feedback by the potential and needed acoustic gain equations, and
  draws a microphone plan, from the new `data/av_microphones.toml`, with a how-to, *Place
  microphones and check for feedback* (#411).
- `av.network` puts an A/V system on the network: `poe_ports` and `poe_budget` check the PoE an
  `av.signal` graph's devices draw from a network switch with `power.poe.budget`, each device at
  the class its kind typically asks for (`data/av_equipment.toml`); `ip_needs` counts its hosts
  for `network.ipam.allocate`, one subnet or one per room; and `to_netbox` writes the devices,
  their ports as interfaces and the links as planned cables for a NetBox bulk import (#411,
  step 13). All values are pending validation.
- `av.equipment` racks an A/V system's head-end devices from an `av.signal` graph: `rack` stacks
  them as generic rack devices from `data/av_equipment.toml` in a `spaces.racks` rack, which
  `spaces.racks.elevation` draws, and `rack_devices` picks a room's rackable devices.
  `cable_schedule` and `device_schedule` give the cable and device schedules as tables.
  `schematic.av.av_riser` draws the rooms and the cables between them, bundled by signal (#411,
  step 12). All values are pending validation.
- `ictdesign.av`, a new package for audiovisual design, starts with `av.rooms`: a `Room` from an
  outline or a `spaces.floor.Space`, with its room type, numbered walls and the side each is on,
  a front wall, openings, and surfaces with their finishes for the acoustics to come; its
  occupant load from the IBC 2021 load factors in `data/av_rooms.toml`; and `DivisibleRoom`,
  rooms joined by operable partitions, with every configuration they open into. `check` and
  `check_divisible` report too many seats, openings that don't fit and partitions on no shared
  wall as `av.problems.Problem`s. Every code value is pending validation (#411, step 1).
- `av.scheduling` models bookable A/V rooms: `BookableRoom` (capacity, open hours in its own time
  zone, turnover buffer, booking lengths; `from_room` for an `av.rooms` room) and frozen
  `Booking` values. `check` finds overlaps inside the buffer, over-capacity bookings, bookings too
  short or too long and bookings outside the open hours; `free` and `utilization` give the time
  left and the share booked. `to_ical` and `from_ical` write and read iCalendar (RFC 5545), and
  `panel` places the scheduling panel outside the room on the door's latch side.
  `schedule_table`, `door_card` and `utilization_table` draw the day's schedule, the panel's face
  and the utilization report. Defaults are in `data/av_scheduling.toml` (#411, steps 14 and 15).
  All values are pending validation.
- `av.seating` lays seat layouts out in an A/V room, facing its front wall: theater rows of
  chairs and classroom rows of tables in blocks between aisles, a boardroom table, a U-shape open
  to the front and cabaret rounds, each from design-practice dimensions in
  `data/av_seating.toml` that a plan can override. Fixed seating gets the wheelchair spaces of
  2010 ADA Standards Table 221.2.1.1, each with a companion seat, at the aisle ends of the rear
  rows; `assistive_listening_required` gives Table 219.3's receivers. `check` reports too few
  places for the room's design seats, more than its occupant load, rows closer than IBC 2021
  allows for their length, rows too long, and missing wheelchair spaces or companion seats.
  Every code value is pending validation (#411, step 2).
- `av.sightlines.section` draws a seating plan's rows in section from a display's wall: the floor and its risers, the image, each row's eye and the head in front, each line of sight to the image's bottom edge (dashed and stopped where a head blocks it), and each C-value dimensioned. The section views how-to shows a lecture hall raked and flat.
- `av.sightlines` works sightlines over a seating rake: `Row`s in section (from a seating plan
  and a display with `rows`, or by hand), `c_values` for how far each row's sightline to the
  lowest image line clears the eyes in front, `rake` for the floor of each row that gives a
  C-value (in buildable riser steps, never stepping down), and `check` for rows `blocked` by the
  head in front and rows under the least C-value, for seats in line or staggered. The least
  C-values are design-practice defaults in `data/av_seating.toml`, pending validation; the
  section drawing comes with the drawing engine's section view (#411, step 4; #419).
- `av.signal` models an A/V system's signal flow: `Device`s with `Port`s by signal type and
  direction, `Link`s between ports with a transport and length, and a `SignalGraph`. `check`
  finds links between ports of different signals, links that run the wrong way, transports for
  another signal, runs past their transport's planning length (with a longer-reach transport to
  use), inputs fed twice and unconnected devices. `reaches` follows a source through the system,
  and `labels` writes each cable's number and both ends after the practice ANSI/AVIXA F501.01
  describes. Transports and their lengths are in `data/av_transport.toml` (#411, step 11). All
  values are pending validation.
- `schematic.av` adds A/V symbols, a box for each device type tabbed with its type (`Source`,
  `Display`, `Switcher`, `Transmitter`, `Receiver`, `Encoder`, `Decoder`, `Dsp`, `Amplifier`,
  `Speaker`, `Microphone`, `Camera`, `Codec`, `ControlProcessor`, `TouchPanel`,
  `RoomScheduler`, `NetworkSwitch`), and links drawn by signal. `schematic.models.from_av_signal`
  draws an `av.signal` graph's signal flow: sources at the left, a column per step, each link
  routed and labeled with its cable number and length, problems numbered where they are, and a
  legend (#411, step 12).
- Reference sheet *A/V signal transports and their reach* (`av-transports`): each cable and
  extender for HDMI, DisplayPort, HDBaseT, SDI, USB, audio, Ethernet and RS-232 with its medium
  and the longest run to plan on, as a table and a logarithmic chart, and a cable labeled at both
  ends by `av.signal.labels`. Every reach is pending validation.
- `av.verify` starts an A/V room's verification checklist in the phases of ANSI/AVIXA D402.02
  (pre-integration, systems integration, post-integration, closeout). `room_checklist` adds an
  item for each design check that applies (`av.rooms`, `av.seating`, `av.display`, `av.devices`)
  and the on-site items of `data/av_verify.toml`, in the library's own words; `Checklist.add_check`
  adds any other check, `record` records a site result, and `table` draws it to sign off (#411,
  step 16). All values are pending validation.
- Reference sheet *Room acoustics at a glance* (`room-acoustics`): the reverberation time and
  background noise each A/V room type aims for, the absorption coefficients of common finishes by
  octave band, the speech transmission index a reverberation time and speech-to-noise ratio give,
  and a worked conference room, from `av.acoustics`. Every value is pending validation.
- `spaces.walls`, the plan model of walls and openings that every discipline shares: `walls()`
  numbers an outline's walls from 1, each with its compass side; `WallOpening` is a door, window
  or other opening by wall number, with its position along the wall, its leaves, hinge end and
  swing for drawing a door, and a `tag` that links it to its door schedule entry; and
  `shared_run_mm` measures how far two walls run along each other. `av.rooms` uses it, with
  `Opening` as its name there (#411, #412).
- Reference sheet *70 V and 100 V speaker lines* (`speaker-lines`): the impedance one loudspeaker
  on each transformer tap puts on a 25, 70.7 or 100 V line, the longest run of a zone on each
  cable before it loses 0.5 dB, and how many taps an amplifier channel takes at 80 % of its
  rating, from `av.loads`. Every value is pending validation.
- The camera coverage guide covers an L-shaped corridor with cameras on the corner and at the
  far ends, and the 0.6 post draws a tapped XGS-PON tree with every ONT checked (#412, #374).
- `security.sheets.camera_schedule` lists a coverage layout's cameras (resolution, field of view,
  mount, facing, the floor each serves each DORI task at, and its stream's bit rate and storage),
  and `security.coverage.coverage_plan` gains camera symbols pointing the way each faces, box tags
  naming them placed inside the room, and a legend naming the symbol, the bands, the gap marker and the
  share of the area served (#412).
- A reference sheet, `door-hardware-at-a-glance`, draws the four hands of a door with the swing
  model the door plan uses (each checked against `security.fit.plan_handing`) beside the lock
  functions, what each does outside and inside and its BHMA standard. A how-to, *Schedule a
  building's door hardware*, takes a door hardware package from openings and sets through the
  egress, fire door and plan checks to the door plan, door schedule and hardware sets (#412).
- `security.sheets.door_schedule` shows each door's nominal size in feet and inches, to the
  nearest eighth, beside its size in mm; `inches=False` leaves the column out (#412).
- A reference sheet, *Camera pixel density at a glance*, gives each observation task's pixel
  density at the target and the farthest distance common cameras serve identify, recognize,
  observe and detect at, drawn from `security.video` (#412).
- `security.perimeter.perimeter_plan`: a site plan of a perimeter, with the detection zones along
  the fence in turn and numbered outside it, gates and vehicle barriers labeled with their ratings,
  the clear zones shaded beside the fence and the standoff line round the building, on a new
  `security/perimeter` discipline layer (#412).
- `security.access` and `security.locks`: access controlled doors with their readers and links
  (OSDP, Wiegand), the controller points each door's hardware takes, a controller's ports and
  licensed doors checked against them, and each electrified item's holding and inrush current at
  its lock voltage, from your products or generic planning loads in `data/security_access.toml`
  (#412).
- `security.analysis`: adversary path analysis the way the EASI model does it: the chance a
  response force interrupts an adversary on a path of detection and delay elements, the critical
  detection point, the most vulnerable path through a site's layers, and `path_sheet`, a timely
  detection chart over a table of the analysis (#412).
- `security.coverage` puts cameras on the plan: a `Placement` (camera, mount, point, facing),
  `bands` for where along the floor it serves each DORI task, `gaps` and `check` for the share of
  a room served at a task past walls and columns, and `coverage_plan` drawing each camera's banded
  field of view, shadows behind occluders and the gaps (#412).
- Physical security in the documentation: a topic guide, *Physical security in ICT designs*, and a
  how-to, *Cover a lobby with cameras* (cameras, coverage, lighting, recording and the camera
  schedule), with the package on the home page, the overview, the README and the roadmap (#412).
- `ictdesign.security.doors`, the start of the electronic security package: door openings with
  their size, leaves, materials, fire rating and handing (seen from either side), hardware items by
  BHMA category, grade, lock function and finish, and hardware sets listed in schedule order, from
  the new `data/security_hardware.toml`. Every row is marked `needs_validation` (#412, step 1).
- `security.egress`: egress and fire door rules for locked openings, checked for an opening, its
  hardware set and how it is used (occupancy, occupant load, stair door, sprinklers): free egress,
  panic hardware, sensor-released and door-released magnetic locks, delayed egress, stair re-entry,
  and fire door closing and latching (fail-secure strikes). Each rule cites IBC 2021 or NFPA 80 2022
  by clause from new `[[egress_rule]]` rows, marked `needs_validation`. Hardware items take a `fail`
  mode and sets a `fire_alarm_release` (#412, step 3).
- `security.fit`: whether an opening's hardware fits it and matches the plan: a mortise lock on a
  door too thin for it, a pair with nothing on its inactive leaf, an estimated clear width under the
  accessible minimum, operable hardware and manual releases outside their height bands, and a
  schedule entry whose width, leaves or hand differ from its `spaces.walls.WallOpening`
  (`plan_handing` reads the hand from the plan's hinge and swing). Limits come from new
  `[[fit_rule]]` rows, marked `needs_validation`; hardware items take a `height_mm` (#412, step 4).
- `security.ifc`: doors and their electrified hardware, readers, sensors, controllers, cameras,
  recorders, lock power supplies, fences and vehicle barriers as IFC elements in IFC4X3 and IFC4
  (`IfcDoor` with its size, hand and fire rating, `IfcSensor`, `IfcActuator`, `IfcRailing` and
  others), and `ifc.model.Element.attributes` for a class's own attributes (#412).
- `security.intrusion`: intrusion sensors (contacts, motion, glass break, shock) on numbered
  zones, zones in partitions, a control panel's zones, partitions and auxiliary power checked,
  entry and exit delays against ANSI/SIA CP-01's limits, and how much of a room the motion
  sensors cover, from `data/security_intrusion.toml` (#412).
- `security.lighting` checks the light for video: a camera's data sheet `Sensitivity` (color and
  monochrome minimum lux, infrared range), `mode` for how it sees a scene, and `check` for a
  scene too dark for it, infrared short of the far end of the task's band, and a monochrome or
  infrared image where color is asked for (#412).
- `security.lock_power`: access control power supplies and their fused circuits to the doors,
  checked for held load (80 % of the rating), every lock moving at once, the voltage at the
  farthest lock while it moves and on the battery at the end of standby, and a battery sized for
  a UL 294 standby level; `door_loads` adds a door's readers to its hardware's loads (#412).
- `security.perimeter`: a security fence split into detection zones no longer than a sensor
  kind's, gates and vehicle barriers with ASTM F2656 ratings (and the older K ratings read as
  F2656 ones), clear zones on each side of the fence and the standoff from a building, checked
  by `check()`, from `data/security_perimeter.toml` (#412).
- `security.products`: your own door hardware products (maker and model) as `[[product]]` TOML
  rows or `Product`s, checked against the generic BHMA rows, with the finishes each comes in and
  an electrified item's voltage, current and fail mode; `Product.hardware()` makes a hardware set
  line naming it (#412).
- `security.recording` sizes video recording: a `Stream`'s storage over its retention (bit rate,
  hours a day, motion duty and days kept), a `Recorder`'s usable capacity by RAID level, and
  `check` for storage past the usable capacity less headroom and for streams past a share of the
  recorder's uplink. Camera PoE is worked with `power.poe.budget` (#412).
- `security.riser`: a building's security system floor by floor (access panels with their doors
  and lock power supplies, cameras, servers and recorders at the head end), checked panel by
  panel, drawn as a riser, given access control and video VLANs as `network.ipam` needs, and
  written as NetBox device roles and devices with their floors (#412).
- `security.schedule`: a project's door schedule of openings and hardware sets, with `check()`
  finding duplicate tags and sets, openings with no set or an unknown one, unused sets, one set on
  rated and unrated openings, too few hinges for a leaf's height, electrified hardware with no power
  supply or no power transfer across the hinge edge, and items below an owner's minimum BHMA grade.
  Hinge quantities come from new `[[hinge_rule]]` rows in `data/security_hardware.toml`, marked
  `needs_validation` (#412, step 2).
- `security.sheets` issues a door hardware package: `door_schedule` (one row per opening, with
  size, hand, door type, frame, fire rating and set), `hardware_schedule` (each set's items in
  DHI order under a heading naming its openings, with set notes and fire alarm release), both as
  `draw.sheets.Table`s that draw, split across sheets and write CSV, and `door_plan`, a room's
  walls and door swings with door and hardware set tags (#412).
- `security.video` works out camera geometry for video surveillance: a `Camera`'s field of view
  (given, or from its lens and sensor), the pixel density it puts on a target at a distance, the
  farthest distance for each observation task in `data/security_video.toml` (`dori` for detect,
  observe, recognize and identify, after IEC 62676-4, every value marked needs validation), and
  for a `Mount`, where along the floor it sees a standing person (`view`) and where it sees their
  face well enough for a task (`task_range`) (#412).
- `security.wiring`: the conductor groups an access controlled door's lock, readers, door
  position switch and request to exit take (`data/security_access.toml`), its cables one per
  device or as one composite cable, a cable schedule (SVG, PDF, CSV), and `wiring_detail`, the
  door drawn from its secure side with each device, the junction box and the home runs (#412).
- Reference sheets *Leaf-spine fabrics*, *Rail-optimized fabrics* and *Fiber per GPU*, drawn from `network.clos` and `network.rail`: port splits and oversubscription, a scalable unit rail by rail with each generation's switch counts, and the cables, transceivers and strands a compute fabric takes per GPU.
- Reference sheet *Bonding and grounding riser*: a three-story building's TIA-607 bonding drawn by `schematic.models.from_bonding` and sized by `spaces.bonding.check`, with the parts of the system and their former names, the conductors the building needs, and what each room's busbar bonds.
- Six reference sheets: *Transceiver names*, *Breakouts*, *Plug ID card*, *RF connectors*,
  *Telco and console connectors* and the *25-pair color code*. With them come
  `optical.ethernet.decode()`, `codes()` and `breakouts()`, which read an Ethernet PHY name part
  by part and split a parallel PMD; RF coax plugs (N, SMA, RP-SMA, TNC, BNC, QMA, 4.3-10) in
  `parts.plugs.rf_plugs()`, drawn like the data plugs; and `copper.telco`, with the 25-pair
  color code, RJ21 pins, 6-position jacks and the rollover console cable.
- Two reference sheets on copper: *PoE bundle limits*, the most powered cables a bundle may hold
  by PSE type, gauge and whether it runs in air or conduit, with a worked hot bundle; and *Cable
  categories and shielding*, Cat 5e to Cat 8 with their ISO classes, bandwidths and lengths, how
  far each BASE-T rate runs on each, and the shielding codes U/UTP to SF/UTP drawn in section.
- Reference sheet *Duct banks and conduit colors*: a concrete-encased duct bank in section with its quantities per 100 m, the least burial depths, and the APWA uniform color code. New `pathways.ductbank_views.section` draws a `ductbank.calculate` result in section (conduits tinted by what they carry, bars, grade and depth, with an optional break over deep soil), and new `pathways.marking` reads the APWA colors from new `data/utility_colors.toml`, marked as needing validation.
- A *Common ICT equations, worked* reference sheet: power in dBm, free-space path loss, DC
  voltage drop, the power a PoE port sends over its channel, conduit fill and pulling tension
  on a straight and a bend, each set with `draw.equations`, its values put in and the result
  from the library's own call.
- Six reference sheets for fiber and optical design: connector and splice loss allowances and
  IEC grades (`connector-splice-loss`), wavelength bands and the CWDM grid (`wavelength-bands`),
  DWDM grids and ROADM passband narrowing (`dwdm-grids`), dispersion-limited reach by interface
  (`dispersion-limits`), reading a splice diagram (`reading-a-splice-diagram`) and bend radius
  with G.657 classes (`bend-radius`). `refsheets.blocks` lays a sheet out from measured tables,
  charts, paragraphs and drawings with a gap between them.
  `cabling.bends.bends_side_by_side` draws a cable's least bends to scale without a title block, for a sheet of your own.
- An *IPv6 addressing* reference sheet: a worked address split into its routing prefix, subnet
  ID and interface ID, short forms (RFC 5952), how many /64 LANs each common prefix holds, and
  the blocks and scopes a building or campus network meets. The blocks come from a new
  `data/ipv6_special.toml`, read by `network.subnet.ipv6_ranges()`; `network.subnet.special_range`
  now looks up IPv6 addresses too, where it used to raise `SubnetError`.
- New `optical.endface_views.endface_zones` draws a connector end face with its IEC 61300-3-35 inspection zones to scale, and new `identifier_views` draws a TIA-606 port identifier taken apart (`parts`, `anatomy`) and a printed cable label (`cable_label`). The *End-face inspection zones* and *TIA-606 identifiers* sheets now draw with them, unchanged.
- Two reference sheets: *Cable listings and substitution* (the NEC listing marks for
  communications, coaxial, optical fiber and power-limited cables by space, and which may
  replace which) and *Which standard covers what* (US and international documents by topic,
  citations only). New `cabling.listings` (`listing`, `may_replace`, `substitutes`) reads the
  new `data/cable_listings.toml`; the standards map reads the new `data/standards.toml`. Both
  data files are marked needs validation.
- Log axes in `draw.chart`: `Axis(log=True)` spaces a line chart's x or y axis by powers of
  ten, with ticks from the new `log_ticks()` (each decade, with 2 and 5 between where the range
  spans three decades or fewer). A bar chart's value axis stays linear. A *Copper certification
  parameters* reference sheet charts the Category 5e, 6 and 6A channel limits for insertion
  loss, NEXT and return loss on log axes, with what a certification measures, tester accuracy
  levels and a worked report; the *Power for ICT side by side* chart now uses log axes too.
- `optical.otdr.draw.trace_drawing(callouts=...)` names events on the chart: each callout is keyed by event index, written on the roomier side of the curve and joined to it by a leader, set in lanes so no label overlaps another or another event's line. The *Reading an OTDR trace* sheet now names each event on its whole trace.
- Three reference sheets on pathways and spaces: *Pulling cable through conduit* (the pulling
  equations, and the tension along a duct run pulled from each end, with the bend radius that
  governs it), *Cable tray fill and spans* (how many Cat 6 and Cat 6A cables a ladder tray holds
  at the NEC limit and the TIA target, and how a NEMA VE 1 class's rating falls past its span)
  and *Working clearances* (rack clearances and NEC 110.26 working space, drawn in plan).
- Two reference sheets: *PON split plans and loss* (centralized and cascaded plans to 32 and 64
  ONTs, the worst ONT's loss from `network.pon.tree` and the margin it leaves in GPON B+, C+
  and XGS-PON N1) and *Units for ICT* (AWG sizes in mm² and Ω/km with the nearest metric size,
  conduit trade sizes and metric designators, decibels and dBm as power, and common conversions).
- Four reference sheets on power: *Single-pair Ethernet and PoDL* (the sixteen PoDL classes and
  how far each reaches on 18 and 24 AWG), *-48 V DC plants* (the voltage window and how far a
  feed of each size reaches at end of discharge), *UPS topologies and runtime* (modes and their
  IEC 62040-3 classes, what each redundancy leaves usable, runtime against load) and *Fault
  managed power* (NEC Class 4 rules, cable types and power by length).
- A *Power for ICT side by side* reference sheet: PoE Type 2 and Type 4, Class 2, Class 3,
  fault managed power and a −48 V DC feed compared by the power one circuit brings its load
  over distance, in a table and a chart. New `power.limited` gives the NEC Class 2 and Class 3
  DC source limits from the new `data/power_limited.toml` (marked needs validation) and the
  power a power-limited circuit delivers over a run.
- Reference sheet *Rack anatomy*: three units of rail to scale with the EIA/ECA-310 hole pattern dimensioned, the panel, hole and opening widths across the rails, a cabinet's depth zones in plan, and the generic racks. New `spaces.rails` (`rail`, `rail_dimensions`, `hole_centers_mm`, `unit_of_hole_mm`) reads the rail dimensions from new `data/rack_rails.toml`, marked as needing validation.
- Two reference sheets for wireless and DAS: *Radio bands in buildings* (every band in
  `data/rf_bands.toml` on one log frequency axis by service, downlink and uplink, with
  wavelength and free-space loss across them) and *DAS link budget, worked* (a passive 800 MHz
  public safety tree's block diagram, then the downlink to a radio at the edge of the weakest
  antenna's area against the IFC level, and the uplink against the noise floor, step by step).
- Three reference sheets on testing fiber: OTDR event signatures (`otdr-event-signatures`: a
  reflective connection, a splice, a gainer, a ghost and the end, planted in a synthetic trace,
  and a splice averaged from both ends), Tier 1 loss testing with one-, two- and three-cord
  references (`tier1-testing`), and end-face inspection zones to scale (`end-face-zones`).
- Discipline layers: `draw.discipline_layers` and `standard_layers("av", "security")` give the A/V
  (`av/displays`, `av/audio`, `av/video`, `av/control`, `av/infrastructure`) and security
  (`security/doors`, `security/access`, `security/video`, `security/intrusion`) layers, stacked
  above cabling, with pens in the pen table; A/V room plans and camera coverage plans draw on
  them (#419).
- `spaces.walls` draws door swings: each `Wall` carries its outward `normal`;
  `WallOpening.swings` gives each leaf of a single door or a pair in plan, standing open at 90
  degrees into or out of the room, as a `Swing` (hinge, closed and open points, the arc's angles
  and the `box` of floor it sweeps); `WallOpening.tag_point` is where the door's tag goes; and
  `plan_shapes` draws walls with their openings cut out and each leaf and arc on
  `spaces/walls` and `spaces/doors` (#419).
- Elevations: `draw.elevations` (walls, mounted items, heights above the finished floor, shaded
  bands of height) on the section view's coordinates; `security.elevations.door_elevation` draws
  an opening from its outside with each item of its hardware set at its mounting height (from
  `data/security_mounting.toml`, pending validation), wall devices, dimensioned operable parts and
  the accessible hardware band; `camera_section` draws a camera's blind zone and task stretch in
  section; the A/V wall elevation draws each display's mount and backbox and shades the forward
  reach range when a control panel is on the wall (#419).
- Heat grids: `draw.heat.heat_grid` samples a value over a floor in square cells, draws it in the
  steps of a `StepScale`, merged along each row and clipped to any polygon, with `legend` and
  `legend_entries`; `security.coverage.pixel_density` and `dori_scale` map the face pixel
  density of the best camera over a floor, stepped by the DORI tasks (#419).
- `draw.sheets.Table` is the one table model for every schedule (door, hardware set, camera, room
  and equipment schedules): a `Column` takes a `unit` (printed in its heading), a record `key` and
  a number `format`; `Table.from_records` fills a table from dicts; a `Heading` row groups the rows
  under it and is repeated, continued, when a table is split across sheets, never left alone at
  the foot of one; and `Table.csv` writes the table as CSV (#419).
- `draw.section` draws section views: a vertical cut drawn flat with `Section`, distance across
  the page and elevation up it, heights stretched by a vertical scale; `profile` for floors and
  risers, `ray` for a line of sight stopped at the first obstruction in its way (`clip_ray` gives
  the `Hit` without drawing), `level` for a vertical dimension that reads the real height at any
  scale, and `mark` for a point such as an eye. A new how-to, "Draw a section with lines of
  sight", shows it on a seating rake (#419, for #411 step 4 and #412's camera sections).
- Sectors: `draw.fans.sectors` draws a sector in bands of distance (annular sectors), translucent,
  with its angle labeled, for viewing cones and speaker coverage in plan or section, and
  `sector_points` gives the outline of a sector, an annular sector or a circle (#419).
- Symbol arrays: `draw.arrays` places one component many times as one object: `grid` (a ceiling
  grid of speakers), `rows` (seat blocks, straight or curved about the front, with aisles, theater
  row letters and seat numbers) and `along` (symbols at a spacing along a path, turned to it or
  not), each item a `Use` with its own tag, written once in SVG and as block inserts in DXF
  (#419).
- Plan symbol families: `draw.families` with an `av` family (displays, projectors, screens,
  speakers, microphones, cameras, touch panels, schedulers, floor boxes, wall plates, backboxes)
  and a `security` family (fixed, PTZ and multi-sensor cameras, readers, keypads, locks, door
  position switches, request-to-exit devices, panels, power supplies, intrusion sensors), each
  symbol a component on its discipline layer; `legend_entries` builds the legend of the symbols a
  drawing places, and `SheetSet.symbols` adds them to the general sheet (#419).
- `draw.tags` places tags and callouts on plans (door numbers, hardware sets, device tags): a
  `Tag` names a point, with a circle, hexagon, box, diamond or no frame; `place` sets each tag on
  its point or steps around it, clear of earlier tags and of obstacle boxes, with a leader when it
  moved; tags draw on the `labels` sublayer of the layer they annotate (#419).
- `schematic.wiring` draws wiring diagrams: `TerminalStrip` (numbered terminals with what each is
  for, a landing on each side), `Conductor` (a point-to-point run in its IEC 60757 insulation
  color round a dark core, striped for codes such as `WH/BU`, labeled with color and AWG gauge at
  both ends) and `board` (a panel or power supply outline round its strips). The color codes are
  in `data/conductor_colors.toml`.
- Line types with text in their gaps: `FENCE` (an X), `DETECTION_ZONE` (DZ) and `CLEAR_ZONE`
  (CZ). SVG and PDF set the letters along lines, polylines and polygons, turned to the line and
  kept upright; DXF writes them as complex line types. `draw.linetype_text` gives a line type's
  letters and their height.
- `geometry.plan.visibility` casts a fan of rays from a point, stopped by walls and other
  occluders, with a ray either side of every wall end so shadows are exact, and
  `geometry.plan.fan_polygon` turns it into the region it covers, whole or as a band between two
  distances. `draw.fans.fan_bands` draws a fan in translucent bands of distance, such as a
  camera's identify, recognize and observe zones (#419).
- Two A/V reference sheets: *Display size from viewing distance* gives the farthest viewer of
  each generic flat panel by the DISCAS methods and the contrast each viewing category needs,
  from `av.display`; *Seating layouts and accessible seating* gives each layout's planning
  dimensions, the clear width between rows and the wheelchair spaces and assistive listening
  receivers by capacity, from `av.seating` (#420).
- How-to *Lock an egress door within the code*: a magnetic lock released by a sensor, delayed
  egress, panic hardware and stair re-entry, each written as a hardware set and checked with
  `security.egress` (#421).
- Analog RF over fiber links (#448, RFoF 1): `network.wireless.rfof.link()` works out the
  optical leg of an active DAS or a remoted donor antenna from a transmitter and receiver class
  of the new `data/rfof.toml` (Fabry-Perot, DFB at 1310 and 1550 nm, CWDM DFB, Mach-Zehnder at
  1550 nm, InGaAs PIN; typical planning values marked needs validation) and the fiber between
  them: the optical loss and photocurrent, the RF gain (optical loss counts twice), the noise
  figure from thermal, shot and RIN noise, the input intercept and SFDR, each carrier's OMI and
  the composite against a clipping limit, accumulated dispersion against a chirped laser's
  tolerance, RF fading of a double sideband external link, and the return loss the laser sees.
  Input and output amplifiers cascade with it; `max_length_km()` gives the longest fiber and
  the requirement that sets it, `as_stage()` and `as_amp()` make it one `rf.Stage` or one
  `das.Amp`, `noise_rise_db()` gives the uplink noise rise at the head-end, and `check()`
  returns the library's `Problem` type.
- `pathways.routing.cables_from_trace` turns a TRACE record's connections between two racks into
  `Cable`s to route, named by their TRACE identifiers, with the cable for each media given in
  `lines` (Category 6A for copper by default) (#464, phase 2).
- `pathways.routing.fill_plan` marks each problem found at one place (bend radius, cable dam, a
  drop with no waterfall) with a numbered circle and lists them under the legend
  (`markers=False` leaves them off); these problems carry their plan point as `Problem.at_mm`
  (#464, phase 2).
- `pathways.components.support_loads` gives the routed cables' load on each tray support
  (`SupportLoad`: its share of the tray, the cables' weight over it, the tray's rated load at its
  span) and warns of a support over its rating (`support-load`) (#464, phase 2).
- Support placement rules in the new `data/support_rules.toml`, each with its source (NEC
  392.30(A), NEC 358.30(A) and NEMA VE 2, pending validation): `pathways.components` puts a
  support near both ends of every straight run (within 2 ft of a fitting or a free end of tray,
  3 ft of a conduit's end), the rest at most a span apart, and one within a quarter span of
  each splice; `check_supports` also reports `support-span`, `support-end` and
  `support-splice`. `components.support_rules()` reads the rules.
- `pathways.components.check_supports` warns of a floor stand under a raised floor that lands
  under a rack or on a perforated tile (`support-stand`) (#464, phase 2).
- `draw.Text` takes a `halo` color (and `halo_width`) that rings the letters so a label reads
  over a busy drawing, in SVG, PDF and PNG, like a text buffer in QGIS. The IFC model view
  labels cabinets with one, and cuts long faces (hanger rods, tray sides) into short pieces so
  they sort by depth correctly.
- Cable routing through tray pathways, phase 2c (#464): bend radius. `route_cables` checks every
  turn a cable takes at a fitting against the cable's least installed bend radius
  (`routing.bend_radius`, from the new `data/bend_radius.toml` citing ANSI/TIA-568.2-D and
  568.3-D, pending validation) and the fitting's inside radius (`components.fitting_radius`: the
  product's optional `radius_in`, else 12 in for tray and a square junction for runway), with bend
  radius kits given by fitting or pathway (`radius_kits`); a drop-out from an open overhead tray
  with no waterfall is a `drop` warning. `RoutedCable.bends` and `drops` list where each cable
  turns and drops. `pathways.detail` sweeps each bend's inside rail round at its radius and draws
  radius kits.
- Cable routing through tray pathways, phase 2d (#464): cable dams. At each drop-out,
  `route_cables` finds the cables running on past it that the dropping cables leave across (in a
  tray with lanes, those in the lanes between theirs and the drop's side) and warns with a
  `cable-dam` problem where their bundle is deeper than `dam_pct` of the tray's depth (50% by
  default, a design heuristic).
- Cable routing through tray pathways, phase 2b (#464): `pathways.detail` draws a layout's
  pathways as installed: ladder and runway as rails and rungs, wire basket as its mesh, solid,
  ventilated, channel, wireway and conduit, fittings with their rails, trapeze supports with
  hanger rods (stands under a raised floor) and waterfalls at drop-outs, each in its material's
  color with a legend (`pathway_plan`, `add_pathways`). Pathway products gain an optional
  `material` (`components.MATERIALS`, `material_of`), defaulting to the carrier's usual finish.
- Cable routing through tray pathways, phase 1 (#464): `pathways.routing` routes named cables
  (`Cable`, one cable or a bundle) between racks through a layout's pathways, lists the segments,
  fittings and waterfalls each passes by their `pathways.components` keys, and works out the fill
  of every stretch of tray between drop-outs. Stretches over their limit are `fill` errors and
  those over the initial-installation target (or a designer's `dense_pct`) are `dense-fill`
  warnings; `CablePlan.schedule()` gives a cable schedule and `fill_plan` draws the floor plan
  shaded by fill. A how-to guide, *Route cables through a data hall's trays*, walks through it.
- Cable routing through tray pathways, phase 2a (#464): lanes. `route_cables(lanes=...)` divides a
  pathway's trays into `Lane`s (a name, a width or the width left, and the cable types that go in
  it); each cable takes the lane it names, else its type's lane, else the one general lane, and
  every lane's fill is worked out and checked on its own (`Stretch.lanes`, `LaneFill`).
  `fill_plan` shades trays lane by lane, with dividers and lane names.
- `pathways.components.check_supports` finds tray supports to check: a hanger rod through an
  overhead keepout (a light, sprinkler, duct or beam) or another tray, and a fitting with no
  support within 2 ft of each run (NEMA VE 2, needs validation). `rods()` places a trapeze's hanger
  rods, `geometry.plan.inside` tests a point in a polygon, and `pathways.detail` rings the supports
  to check in red (`problems=False` turns it off). The tray routing how-to gains a Supports section.
- Tray bends, tees and crosses sweep round an inside radius by default, as Revit draws them, and
  straight runs come in stock-length sections (`data/tray_sections.toml`, needs validation) with
  supports within 2 ft of each fitting. `Pathway` gains `bend_radius_mm` and `section_mm`;
  `pathways.components` adds `sweep_radius`, `section_length`, `fitting_outline`, `runs` and
  `check_fittings` (runs too short for their sweeps); `pathways.routing.fit_bends` raises a
  pathway's radius to its cables' bend rules. `pathways.detail` draws the sweeps with radial
  rungs and splices, and `look="revit"` draws Revit's default ladder, solid bottom and wire
  basket tray types; IFC fittings take the swept outline.
- Pathways that change level: where a pathway ends over or under another of the same kind,
  `pathways.components` adds a vertical outside bend, a riser and a vertical inside bend (or a
  vertical tee where the riser lands part way along a run), swept round the pathway's radius.
  Routes count them as turns for the bend radius check, plans draw their footprints and the
  riser crossed, and IFC writes them as cable carrier fittings and a segment joined port to
  port. Every fitting kind is a row of the new `data/tray_fittings.toml`, with its source
  (`components.fitting_kinds`); `components.vertical_outline` gives a vertical bend's side view.

  Plans from `pathways.detail` tag each swept fitting with its inside radius (`radii=False`
  turns it off) and draw its centerlines along every arm (`centerlines=False`); ladder tees
  and crosses show rungs, fitting rails line up with the straight runs' rails, and a short
  run between two fittings gets one hanger instead of two side by side.
- Waterfalls sit on the tray edge toward each rack's front, where its cables are patched, with
  a curved lip `WATERFALL_LIP_MM` (100 mm) past the edge in plan and IFC, and
  `pathways.components.check_waterfalls` warns (`waterfall-front`) of a row's tray whose
  waterfall lips miss the cabinet faces, with how far to move it.

  Supports step along their run, the least distance, so their hanger rods miss the waterfalls
  on the tray's edges, and `check_supports` reports a rod through a waterfall
  (`support-clash`) where a run has no room.

  A tray that stops short of a cabinet (up to `spaces.routes.END_REACH_MM`, 150 mm) drops its
  cables off its end, with the waterfall across the end; `check_waterfalls` reports a lip
  short of or past the face and a cabinet off the tray's centerline.
- `draw.sheets.SheetSet` draws a general notes, symbols and abbreviations sheet after the sheet
  index when given a `general_number`: its `general_notes`, every symbol the set's views draw
  (reference marks, the north arrow, keynote tags) with each legend entry once, and only the
  `abbreviations` some page uses (`symbols`, `abbreviations_used`).
- Shaded key plans: `Sheet.key_areas` names the areas of the set's `keyplan` (by `Meta` id, or as
  boxes such as a view's `crop`) that the title block shades on that sheet; `key_outlines` finds
  them and `SheetSet.check` reports areas the key plan lacks.
- A sheet set's `keynote_shape` frames its keynote tags, keynote lists and general-sheet symbol
  in a circle, box, diamond or no frame instead of a hexagon (#490).
- `KeynoteRef(..., text=True)` writes the keynote's text beside its tag on a sheet as well as
  its key, as Revit's keynote tags can show the number and the text (#490).
- Keynotes (`draw.keynotes`): one `KeynoteRegister` per drawing set, kept as TOML with the design,
  that refuses repeated keys and repeated notes and can edit, rename, remove and merge; keynote
  tags on views, placed by hand or taken from parts whose `Meta` names a keynote; a keynote list
  on each sheet of only the keynotes it tags; and `SheetSet.keynote_usage()`,
  `unused_keynotes()`, `rename_keynote()` and checks for unknown and unused keynotes (#490).
- Match lines (`draw.marks.MatchLine`, `View.match_lines`): a heavy phantom line where a plan cut
  into views continues, labeled `MATCH LINE · SEE 2/T-102` from the view it names, linked to that
  sheet and checked by `SheetSet.check`.
- Pen tables (`draw.pens`): `PenTable` names pens by print width and the pen each layer takes,
  and `PenTable.standard()` reads the ISO 128-2 widths and this library's layer pens from
  `data/pens.toml`. A `SheetSet` given `pens` prints each view's lines in its layer's pen and moves
  every other line to the nearest pen; `check` reports lines on no pen, and `pen_table` prints the
  table on a sheet.
- Reference marks on sheet views (`draw.marks`): section cuts, detail callouts and elevation
  markers whose bubbles read the target view's number and sheet from the set and link to it, a
  north arrow on plan views (`View.north_deg`), and `SheetSet.check()` reports marks that point to
  no view (#490).
- Schedule revisions: `draw.sheets.compare_tables` matches two issues of a schedule by key
  columns and marks every added or changed row with the revision, drawn in a revision cloud with
  a delta, names removed rows in a note and lists the changes; `Table.marks` carries the marks
  through `split` (#490).
- Specification section references: `draw.specs` reads and writes CSI MasterFormat section
  numbers (`spec_number`, `find_specs`, `spec_column` for schedules); `SheetSet.specs` holds the
  project's sections, `specs_used` lists every section the set cites (notes, page text, keynotes),
  the general sheet prints them, and `check` reports malformed and unlisted sections (#490).
- Transmittals (`draw.transmittal`): `transmittal(sheet_set, Transmittal(...))` draws the
  transmittal for an issue of a set (letter or A4, portrait): who it goes to and from, the purpose
  checked, every sheet issued at the revision with its copies and format, remarks, and lines to
  sign; more pages when the list is long.
- An engine precision policy (`ictdesign.precision`, topic guide *Precision*): named tolerances
  for limit checks, coincident points and drawing comparison, the digits SVG, stored drawings and
  IFC keep, and a reporting precision per unit (`fmt`, `within`, `at_least`, `close`) (#497,
  step 1).
- `data.by_slug(file, table)`: the rows of a data table keyed by slug, refusing a missing or repeated slug; the modules that built their own lookup use it (#504).
- `otdr.span()` measures the loss and attenuation of the fiber between two points or events of a
  trace, as an instrument's markers do. `compare(span=...)` checks a span against what its design
  allows (new problem kind `span-loss`), and `trace_drawing(span=...)` brackets it on the chart.
- `otdr.analyze(splitters=True)` (and `ictutils otdr --splitters`) finds events past a PON
  splitter: a fall of the end-of-fiber threshold or more ends the fiber only when the curve past it
  no longer falls as fiber does. Without it, any such fall still ends the fiber.
- `parts.assembly`: part types, assembly types made of parts and occurrences placed in a layout,
  with `explode` (every part keyed under its parent, `part_key`, and placed) and one bill of
  materials (`bom`) for elements, accessories and hardware; assembly types round-trip as JSON
  (`ictdesign.assembly-type`). Cable assemblies list their plugs, cable, furcation kit and power
  pairs with `Assembly.parts()`, and `spaces.keys` gains `part_key` and `parent_key` (#519,
  phase 1).
- `pathways.assemblies`: every straight section, fitting, riser, support, J-hook and waterfall of
  `pathways.components` as an assembly of its parts, sized by the pathway's product, with the
  splice kits, hanger rods, anchors, nuts and hold-down clips that the new
  `data/tray_assemblies.toml` puts on each (typical counts, needs validation); wire basket turns
  made in the field from a straight section or bought as radius kits (`field_turns`); one bill of
  materials for a layout (`bom`), drawn as a schedule (`bom_table`, `bom_drawing`); how-to "Count
  what a room's trays are made of" (#519, phase 2).
- IFC export: every pathway piece names its assembly type in `ICT_Assembly`, its accessories
  (splice kits, hold-down clips, junction kits) are written as `IfcDiscreteAccessory` parts
  aggregated under it at its placement, and its hardware (bolts, nuts, anchors) is counted in
  `ICT_Hardware` rather than written as elements; `ifc.mapping` knows `IfcDiscreteAccessory`
  (#519, phase 3).
- `routing.bends(route)` lists the bends along a route as vertices, `B1`, `B2`, … from its
  start (#534): where each sits on the cable, how far it turns in which plane, its inside radius,
  its distance along the route, the margin it leaves the cable's bend radius and the damage risk
  that gives (`ok`, `near`, `tight`, `square`, or `free` in free air), and for a fiber category
  the most loss its macrobending can add, bounded from the category's limits in
  `data/fibers.toml` (`loss_db` sums them). `routing.plan` and `routing.iso` mark each bend at its
  vertex, colored by risk and tagged with its name, radius, margin and loss; a tag with no room
  beside its mark moves to the first clear place round it, with a callout line back.
- `ictdesign.routing.assign` routes many cables at once in one greedy pass: largest cables
  first, each routed once on the fill the cables before it left (no rip-up), each run's fill
  checked with `pathways.tray` or `pathways.conduit` as cables land, a congestion cost that
  spreads cables over parallel pathways, and for each cable that finds no route an
  irreducible set of rules (`fill`, `stacking-depth`, `bend-radius` or a hard rule) that blocks
  it. `routing.views.fills` draws runs by fill. Catalog fixtures F1 to F5 and a
  `stacking-depth` row in `data/routing_rules.toml` (pending validation).
- `ictdesign.routing`, the first phase of the routing engine for pathways and cables (#534,
  phase 1): `build(layout)` turns a layout's pathway components into a graph in whole millimeters
  with stable ids (ports at fitting mouths, runs, the ways through each fitting with their turn
  and inside radius, risers, and drops into racks); `shortest(graph, a, b)` finds the cheapest
  route between two racks by a total order (violations, cost, length, mated pairs, penetrations,
  hops, then node ids), never turning back inside a fitting, doubling back at a node or passing
  through a rack, never
  taking a turn tighter than the cable's bend radius (`cable=` or `bend_radius_mm=`, from
  `data/bend_radius.toml`) nor a square one, with each drop swept off the run and across the tray (one way for each
  direction a cable can come from) and bent over its waterfall, and stamps
  it with a SHA-256 of the layout, the graph and the algorithm version; `plan` and `iso` draw the
  graph and its routes. `routing.catalog` holds the approved geometric test fixtures built so far
  (G1 to G7, G9, B1, X0 to X3).
- `ictdesign.routing.horizontal` routes horizontal cabling from telecommunications rooms to the
  outlets of `cabling.horizontal`, phase 3h of the routing engine: ceiling zones with their
  assumptions (`data/ceiling_assumptions.toml`: heights, clearance above the ceiling, access,
  plenum, grid pitch and costs, each given by the zone or assumed and always reported), J-hook
  runs given only by their ends and laid out on an orthogonal grid round keep-outs and light
  fixtures, hooks hung at ends, turns and within the support spacing, cables sweeping round their least
  bend radius at every turn (no square corners, drawn as sweeps), generated branch runs to
  each outlet sized to their cables, the room with the shorter link where an outlet names
  none, link lengths held to the permanent link limit, and hook capacity checks.
  `routing.views.horizontal_plan` draws the result. Catalog fixtures H1 to H5, H7, H8, H11 and
  H13.
- `routing.rules` and `routing.explain`, the routing engine's second phase (#534): rules from
  `data/routing_rules.toml` (each with its kind and source, pending validation) as filters, costs
  and checks. Hard rules take pathways through another trade's keep-out (ducts, beams, columns),
  a power-shared pathway with no divider, and a plenum for a cable not listed for one out of the
  search; a soft rule makes runs closer to power than the separation cost more; checks report
  sprinkler and lighting clearances, rated barriers crossed with no sleeve (each crossing counted
  as a penetration in the tie order), and unlisted outside plant cable run too far inside.
  `shortest(..., rules=)` keeps them and records what they found on the route; `explain` gives
  the narrative of a request as data and prose: the rules applied, what they pruned, and the best
  alternatives with the part of the order each lost on. `Pathway.divider` marks a divided
  `shared` pathway. The catalog gains fixtures S1 to S8.
- Built-in style files `tray-fill`, `colorblind`, `monochrome`, `revit` and `ifc` join `phases`
  (`draw.styles.builtin_styles`). Style files gain name patterns (`[styles."rail-*"]`, first
  match wins), `merge = "replace"`, the `colors = "grayscale"` filter (`draw.styles.gray`) and
  material colors as red, green and blue from 0 to 1. `pathway_plan(look="revit")` and
  `ifc.model.STYLES` now come from the `revit` and `ifc` style files, with output unchanged.
- Effects and draw order for symbols (`draw.symbols`): `DropShadow` (an area or line drawn again in a shadow color, moved) and `OuterGlow` (bands round a shape fading to white) layers, drawn as plain geometry in every output; `symbol_levels(drawing)` draws symbolized shapes layer by layer, as QGIS's symbol levels do, so crossing trays join instead of lying over each other; and `Style.scales` shows shapes on sheet views only between two scales (detail that would clutter a 1:200 plan). Style files and `draw.store` carry them (`drop-shadow`, `outer-glow`, `scales`).
- Fill layers for symbols (`draw.symbols`): `LinePatternFill` (parallel lines at a spacing and angle, cut at the outline; two make a crosshatch), `PointPatternFill` (markers on a grid, staggered or not, whole markers only), `GradientFill` (one color to another across a shape, in bands) and `ShapeburstFill` (one color at the outline to another inside, in bands that follow it). Patterns are laid from the drawing's origin so neighboring areas line up. Every output draws them (DXF too), sheet views scale them, and style files and `draw.store` carry them (`line-pattern-fill`, `point-pattern-fill`, `gradient-fill`, `shapeburst-fill`).
- Geometry generator layers (`draw.symbols.Generator`): a symbol layer that makes new geometry from the shape and draws it with a symbol of its own, as a QGIS geometry generator does: an `offset` (a clearance zone round a rack, a parallel run), the `centroid`, the `vertices`, the `start` or `end`, `points` every so far along, the convex `hull`, the `envelope` (bounding box, grown), or a `substring` of a line. New `SimpleMarker` draws a marker on each point a generator makes (or on a shape's vertices). Every output draws them, and style files (`generator`, `marker`) and `draw.store` carry them. Built on the `geometry.plan` helpers; buffers come with the geometry work in 0.7.
- Label placement (`draw.labels.place_labels`): places `Label`s for points, lines and areas where they cross no text, no line and no shape's edge, and keep off shapes of the kinds you `avoid` (cabinets, racks) entirely. Each tries its candidate places in turn (round a point in the cartographers' order, along a line turned to it and upright, inside an area), highest `priority` first; one that finds no room nearby moves further off with a callout leader back to its target, and what finds no room at all is listed in `unplaced` rather than drawn over something.
- Line symbol layers in `draw.symbols`: `MarkerLine` (circles, squares, diamonds, triangles,
  chevrons, crosses or bars at an interval, on vertices, at either end or the middle, turned to
  the line), `HashLine` (strokes across a line at any angle, one side or both: ladder rungs,
  fences) and `ArrowLine` (a filled arrow of the line's own shape, one head or two), in every
  output and in style files; `geometry.plan.point_along`, `line_substring` and `line_length`
  (#540, step 2).
- Style files now color 3D views and IFC files: `draw.Material` (color, transparency, edges) on a
  `Style`, chosen per element by `draw.styles.material_of`, drives `ifc.view.model_view(style=)`
  and the IFC writer's surface styles (`ifc.write.to_ifc(style=)`, `model_to_ifc(style=)`). The
  built-in phases style grays existing work and shows work to be removed see-through in 3D.
  Without a style sheet the output is unchanged.
- Built-in style files, starting with `builtin_style("phases")`: parts whose data gives a `phase` are drawn as construction drawings tell the phases apart, new work at full weight, existing work light gray and thin, and work to be removed dashed with crosses along lines and an X across areas (`draw.symbols.CrossOut`). Style files can give their lengths as multiples of the drawing's line width (`units = "stroke"`), so one file suits a detail and a full-size floor plan; fill layers now draw nothing on an open line instead of raising, so one symbol serves lines and areas.
- A how-to, "Style drawings and models with style files", covers symbol layers, generators,
  effects, label placement, style files and renderers, the built-in styles and materials in 3D,
  each with its drawing; a feature post introduces style files.
- `draw.expressions`: a small, safe expression language over a drawn item's data, for the
  conditions and data-defined values of styles (`fill_pct > 40 and kind = 'tray'`,
  `0.4 + cables / 14`), parsed and never `eval`ed, with null handling, numbers read from text and
  sixteen functions (#540, step 1).
- `draw.styles`: style files (TOML, `schema = 1`) that keep a drawing's look apart from the
  drawing, as QGIS styles do: named styles laid over the drawing's, and single, categorized,
  graduated and rule-based renderers that pick each part's style from its `Meta` data, with
  data-defined values (`width = "0.3 + count / 24"`); `apply_style`, `legend`, `load_style`,
  `dumps_style` and `Graduated.from_breaks` with color ramps (#540, step 1).
- `Style.pattern` gives a line's dashes as lengths in drawing units (`(6, 2, 1, 2)`), written to
  DXF as a line type of its own; `geometry.plan.offset_curve` moves a line or outline sideways
  with mitered corners, and `geometry.plan.signed_area` tells which way an outline winds (#540).
- `draw.symbols`: a `Style` with a `symbol` draws each shape as a stack of layers, bottom to top,
  as QGIS does: `SimpleLine` (color, width, dash pattern or line type, sideways offset) and
  `SimpleFill` (color, opacity, offset), in SVG, PDF, PNG and DXF; views on sheets scale them
  (#540, step 1).
- Label styling (`draw`): a `Style` now gives every label in it a halo (`halo`, `halo_width`; a label's own halo still wins), a shape behind it (`background=TextBackground("rect" | "round" | "ellipse", ...)`, padded and turned with the text) and a drop shadow (`shadow=TextShadow(...)`). New `draw.labels.text_along` sets a label letter by letter along a line, each letter turned to the line round its bends and kept upright. Every output draws them (DXF draws the background and its shadow as hatches), sheet views scale them, and style files and `draw.store` carry them.
- IFC phase status (#553, #354). Racks and cables write their status as the IFC phase in
  `Status` of `Pset_FurnitureTypeCommon` and `Pset_CableSegmentTypeCommon`, an enumerated value
  of `PEnum_ElementStatus`: planned and reserved racks and planned cables are `NEW`, available
  and active racks and connected cables `EXISTING`, deprecated racks and decommissioning cables
  `DEMOLISH` (`ifc.model.PHASES`). The library's own status stays in `ICT_Rack` and `ICT_Cable`.
- `pathways.systems`: named pathway systems on `Layout.systems`. Pick a system's sections like a
  Python list (index, slice, key, `where`, `|`, `&`, `-`), move, rotate, mirror, offset, elevate,
  copy, resize or delete them as a whole or in part, with neighbors and tees following, and color
  or highlight them on floor plans with `style_sheet`. `create`, `discover`, `check`, `rename` and
  `delete` manage the systems; floor plans carry `system` and `service` on each pathway run.
- How-to *Work with a pathway system*: make, check and pick systems, color the plan by system,
  route inside one, write them to IFC and edit them in place (#601).
- Named pathway systems are written to IFC: `ifc.to_ifc` groups each system's segments and
  fittings in an `IfcDistributionSystem`, its `PredefinedType` from the system's service (#601).
- `routing.build(layout, system=...)` builds the routing graph of one pathway system only, so
  every route stays inside it (#601).
- Assembly drawings show a long cable's slack as a coil: `assembly_drawing(asm, slack_over_m=3.0)`
  coils the cable of an assembly longer than `slack_over_m`, one loop for each further
  `slack_over_m` or part of it, up to `SLACK_MAX_LOOPS` (8), drawn denser the more loops there are
  and never closer than the cord's width allows; `None` draws it straight. Hybrid cables coil
  their jacket the same way. `slack_loops` and `slack_coil` give the count and the points (#698).
- A reference sheet, *Cable tray sizes: widths, depths, cross-section and volume*
  (`cable-tray-sizes`), gives the common inside widths and loading depths of ladder, ventilated,
  solid-bottom and wire basket tray in inches and millimeters, each size's cross-section and
  volume per foot or meter, and the cable area its fill limit allows, with a dimensioned section
  of the tray profile. The sizes live in the new `data/tray_sizes.toml`, which `pathways.tray`
  now reads its standard widths and depths from (#707).
- `cabling.bends` gives a cable's least bend radius installed (no load) and while pulled, from
  cited rules for common cable families (`bend_rules()`, `data/bend_radius.toml` `[[rule]]`) or
  multiples you give, and draws it: `bend_drawing` puts both bends side by side to scale beside a
  credit card, with the radius, the loop's inside and outside diameters and the cable's diameter
  dimensioned in mm and inches and the straightedge check drawn on each, and `bend_gauge` /
  `gauge_pdf` print a cut-out gauge of the radius at full size (#731).
- The docs home page opens with the library's name beside a hero drawing, for the light and the dark
  theme: a backbone tray run over eight cabinets in 3D, with its tray fill, sweeps, hangers and drops
  called out from the routed model and styled by a style file (`examples/home/hero.py`).
  `ifc.view.projection` gives the projection `model_view` draws with, so analysis and cables can be
  drawn over a 3D view, and `draw.styles.legend` takes a text `color` for legends on dark pages.
- `geometry.plan.fillet` sweeps each corner of a line round a circular arc, at one radius or one
  for each corner, shrunk to fit a short segment, as a cable or tray sweeps round a turn.
- `refsheets.cards.ReleaseCard`: the link preview card of a release announcement, which says at a
  glance what the release brings: the version large, a headline, and two to four `Highlight`
  tiles, each a drawing with a label, in a `grid`, `hero` or `strip` layout on a deep blue ground
  that stands apart in light and dark feeds. A highlight can be cropped to part of its drawing.
  Every release post's card, from 0.1 on, is drawn with it, from `highlights` in its front matter.

### Changed
- `spaces.floor` is split by concern: the model stays in `spaces.floor`, its checks move to
  `spaces.floor_checks`, the analysis before placing racks (`capacity`, `pack`, `Candidate`) to
  `spaces.floor_capacity`, and the drawing (`floor_plan`, `PLAN_STYLES`, `ROUTE_COLORS`) to
  `spaces.floor_plan`. Every name still imports from `spaces.floor`. `Layout`'s fields from other
  packages (`containment`, `zones`, `heights`, `outlets`, `devices` and the rest) now carry their
  types (#130).
- Side views of APC plugs (`parts.plugs.plug_side` with the `smf-apc` tone) cut the ferrule's
  end face at the APC angle, to scale, for round and MT ferrules alike.
- `data/optics.toml` is folded into `data/transceivers.toml`: `network.topology.optic` reads each port from there, with the same values (#364, step 2).
- Splitter losses come from one cited source (#374, step 2; part of #127): `data/components.toml`
  now holds the ITU-T G.671 (11/2025) clause 6.6 limits for PON splitters, 1 or 2 inputs to 2 to
  64 outputs, with the minimum and maximum insertion loss per path for normal and extended reach
  in wavelength ranges WR1 (to 1625 nm) and WR2 (to 1660 nm), uniformity, PDL, reflectance
  (-55 dB) and directivity (55 dB). `optical.components.pon_splitter()` reads them.
  `optical.budget.SPLITTERS`, which had uncited planning values, is now the clause 6.6 WR1
  normal-reach maximum and gains the 2xN splits (a 1:8 is 10.6 dB, was 10.7; a 1:32 17.5 dB, was
  17.4). `network.pon.ont_losses()` takes each splitter's limit at the wavelength it budgets, for
  the node's `reach`, and a `2:n` split; a tap or an unbalanced splitter, whose losses G.671
  leaves for further study, takes its data sheet's `insertion_loss_db`. The new calls take their options by keyword: `pon_splitter(outputs, *, inputs=1)`,
  `PonSplitter.il_db(wavelength_nm, *, reach="normal")` and `uniformity_db()` likewise.
- `security.doors.Opening` and `Hardware` take their quantities as keyword arguments only, after
  the opening's tag or the item's category (#412, step 1).
- The PON at a glance sheet (revision 2) works its 1:32 split with the splitter losses
  `network.pon` now takes from ITU-T G.671 clause 6.6: 25.34 dB at the first ONT, inside
  class B+.
- The reference sheets' PDF, PNG and SVG downloads on the Resources page are drawn when the
  docs are built (`scripts/refsheet_data.py --downloads`) instead of being kept in the
  repository, and each GitHub release carries a zip of every sheet's PDFs (`--zip`).
- DXF output writes a translucent fill (a `Style.opacity` under 1) as a solid hatch in its color
  with that transparency, so overlapping camera fans and coverage read in CAD as they do in SVG and
  PDF (#419).
- A tag placed away from its point (`draw.tags.place`, keynotes, door and device tags) now draws
  its leader all the way to the point and ends it in a dot, as a drafter's leader does, where it
  stopped just short of it (#490).
- The limit checks in `pathways`, `optical`, `power`, `spaces` and `av` use `precision.within` and
  `at_least` instead of their own literal slack, so each forgives float noise the same way: relative
  to the limit, 1e-9 of it (1e-6 for the A/V and UPS checks in mm, degrees and watts). A value right
  at a limit passes as before (#497, step 2).
- Power problem messages and the UPS one-line label report computed values through
  `precision.fmt`, which now writes no trailing zeros: a voltage drop reads `5.6 %` (to 0.1 %),
  a far-end voltage `37.5 V` (to 0.1 V), a load `5200 W`.
- Geometry in `spaces`, `pathways.routing` and `draw` compares points with one tolerance,
  `precision.COINCIDENT_MM`, and snaps to a micron with the new `precision.snap` and
  `GEOMETRY_DIGITS`. No result changes.
- `network.pon` raises its own `PonError` for everything it refuses (an unknown class, a split
  plan it cannot build, a value out of range), as other packages do (#504). `PonError` is an
  `OpticalError` subclass, so code that caught that still catches it. Its checks against a limit
  use `ictdesign.precision` (`within`, `at_least`, `close`) instead of three `TOLERANCE_*`
  constants and literal `1e-9`s.
- `av.seating.Table` is now `av.seating.SeatingTable`, so the furniture table no longer shares its name with the schedule table `draw.sheets.Table` (#504). `SeatingPlan.tables` keeps its name.
- `security.schedule`, `security.egress` and `security.fit` name their problem type `Problem`, as every
  other module does, in place of `ScheduleProblem`, `EgressProblem` and `FitProblem`. Those names were
  never released, so no aliases are kept (#504).
  `security.schedule.hinges_for` compares heights with `precision.within` and `EPS` instead of
  literal tolerances.
- `otdr.analyze()` finds small steps on noisy traces that its sliding windows miss, such as a
  0.3 dB splice on a multimode trace with 0.1 dB of noise: after the search, it fits lines over
  the whole sections either side of each candidate and keeps a step they disagree at clearly.
  **Changes results** on such traces; none of the committed sample files changes.
- `ictdesign.routing`: `verify` and `verify_assignment` check a finished route without the
  search's code (connected, right ends, length, no square turn, bend radius, no pruned edge,
  fill). The docs now say what `assign` is: one greedy pass, largest cables first, never
  re-routed, and a blocked cable names an irreducible (not always the smallest) rule set.
  Building the graph is about three times faster on a 640-cabinet hall and assigning 100 cables
  about 40 % faster.

### Fixed
- IFC files follow the newer buildingSMART validation rules (#354). A typed occurrence leaves
  `PredefinedType` to its type (OJT001; the reader takes it from the type); IFC 4.3 files write
  `JUNCTION` for tees and crosses, `TRANSITION` for reducers and `SPACE` for spaces instead of
  the deprecated `TEE`, `CROSS`, `REDUCER` and `INTERNAL`, and leave the story's deprecated
  `Elevation` empty, its placement carrying it (IFC102, `ifc.mapping.DEPRECATED`); standard
  `Qto_` sets say `MethodOfMeasurement` 'BaseQuantities' (QTY001). Keepouts in IFC 4.3 are
  `USERDEFINED` proxies with object type `KEEPOUT` (`PROVISIONFORSPACE` is deprecated), and
  `ConduitShapeType` is an enumerated value of `PEnum_ConduitShapeType` (PSE001,
  `ifc.mapping.PROPERTY_ENUMERATIONS`); the reader reads enumerated values back.
- `network.pon.odn_return_loss()` counts the connector on every output of a splitter that is in
  use, each behind its own loss, where it counted one per splitter, so its return loss from the
  OLT is now slightly lower on a larger split (#374).
- `network.pon.split_plan` marks the ONT on the longest leg as the worst when several lose the
  same to 0.01 dB, instead of the first by name.
- `draw.graph.topology()` no longer fails on a graph whose nodes or edges carry an attribute
  named `kind`, `id` or `node` (or `source`, `target` or `count` on an edge), such as an
  `network.pon.Odn`'s sites: the attribute is kept in the drawing's metadata as `node_kind`
  (or `edge_kind`).
- `av.display.check` words the vertical angle warning as "seat A3 looks up" and "8 seats ... look
  up", where it said "is look up" and "are look up" (#411).
- The door plan (`security.sheets.door_plan`) places each hardware set hexagon beside its door's tag, on the far side from the door, so the door tag's leader no longer runs through it (#412).
- In the SVG and PDF of a reference sheet, the labels and notes now stack over every shape of
  the body. A shape on a layer the page didn't declare (such as "data" or "cabling") was drawn
  over them, hiding labels on eleven sheets; those sheets are now at revision 2.
- `security.fit.plan_handing` takes the wall's own outward normal, so a door in a wall that is not
  square to the compass gets its hand right (#419).
- A table's column headings are wrapped as they print, in capitals, so a long heading no longer
  runs into the next column (#419).
- `av.drawings.plan` and `seating_chart` put the room's counts below a door that swings out of
  the room, rather than across its swing (#420).
- IFC fittings and waterfalls (#464, #354). Bends, tees and crosses on ladder tray and runway
  have side walls as high as the straight rails (they were capped at 25 mm); a waterfall is a
  sheet curving down over the tray's edge to its lip, not a box. Face sets say `Closed` only
  when they are watertight, and outlines drop points repeated in a row, so swept fittings pass
  buildingSMART rule GEM001 (closed shell edge usage).
- A turn between trays of different widths is a bend at the narrower width plus a reducer on the
  wider run, so the fitting's rails meet the runs on both sides on plans, details and in IFC,
  where it was one bend whose outline matched neither run. The routing engine's
  `ALGORITHM_VERSION` is 3. Supports moved off a waterfall no longer leave a gap over the span,
  and support problems at a whole run are ringed on the pathway plan. Floor plans draw the reducer as a taper between the two widths
  (#464).
- Routing no longer fails with a TypeError when two ways to a rack cost the same at the last drop (`spaces.routes`).
- Floor plans draw overhead trays as installed: each straight run stops at the fittings at its
  ends, and each bend, tee and cross is outlined swept round its inside radius
  (`pathways.components.fitting_outline`), where the plan drew square overlapping boxes at every
  corner. `routing.plan`, `pathways.routing.fill_plan` and every other plan built on
  `spaces.floor.floor_plan` show it, and `fill_plan` draws each cable's route swept round the
  tightest tray's centerline radius instead of turning square (#464).
- The 3D view (`ifc.view.model_view`) draws vertical bends and vertical tees solid: their curved side walls were dropped as facing away, because a concave face's normal was taken from its first three corners. It now uses Newell's method.
- PNG output joins the first corner of a thick, solid closed outline as it does the others,
  instead of leaving a notch there (#540).
- `routing.iso` puts its key of routes and their lengths in an open corner of the view, clear of
  the drawing (`draw.layout.open_corner`), where it was written over the top left of the model
  (#604).
- `ictdesign.routing` (`ALGORITHM_VERSION` 2): three defects the new route checker found. A
  cable no longer turns a square corner between two edges that meet with no fitting (the search
  goes straight on between edges; every turn is a sweep inside one), and a `shared` tray now
  joins the telecom trays it meets with fittings (`pathways.components.joins`). A vertical bend
  counts the half depth its cable climbs from the run to the riser's centerline, and is never
  shorter than the way between its mouths. A drop off an end waterfall short of a cabinet
  drapes back onto the cabinet's top instead of landing in front of it.
- `cabling.splices.strand` keeps the buffer tube's tracer stripe: `Strand` gains `tube_stripe` and
  `tube_label` (`Blue/Black` for tube 13), the splice schedule prints it, and the fiber color code
  sheet names it (#700).
- DGX SuperPOD with DGX B300 stands four systems to a rack, as NVIDIA's B300 architecture and data
  center guide give it (it stood two), and the XDR row uses single-mode DR4 optics on MPO-12/APC,
  500 m, as NVIDIA's B300 data center guide specifies (it used multimode SR4) (#703).
- `CableLine` takes up to 100,000 cables of one kind (it stopped at 1,000), so a tray or conduit
  fill can hold a whole AI fabric tier, such as the 2,304 MPO-12 cords of four GB300 NVL72 units
  (#703).
<!-- --8<-- [end:v0-6-0] -->

## 0.5.3 (2026-12-16)

<!-- --8<-- [start:v0-5-3] -->
Version 0.5.3 serves the library to AI agents over MCP (`ictdesign.api`, `ictdesign.mcp`), with
one `Problem` shape for every check and one error base class for everything the library
rejects. It designs passive DAS trees and grades their coverage for in-building public safety
and cellular service (`network.wireless`), plans IP addresses (`network.ipam`), and models the
physical channel from the outlet back through the telecom room to the entrance. OTDR traces
from a fiber's two ends are paired, averaged and put on one acceptance sheet, and new
reference sheets cover copper channels, fiber reach, optical loss budgets, PON, RF and IPv4
subnetting. Quantities are keyword-only and carry their units in their names; the old names
still work, with a deprecation warning.

### Added
- `ictdesign.api`: the library as plain functions over JSON, for agents, web APIs and the MCP
  server to come (#58). `lookup` reads the data tables (rack and device types, assemblies,
  connectors, joins, cable types, conductor sizes and materials, power presets); `assembly`,
  `channel`, `rack`, `cross_connect`, `ip_plan` and `ip_check` read and check a design written as
  text or plain data; `power_budget` checks an optical link; `render` returns a drawing as SVG
  text. Every result carries `ok` and `problems` in the shared Problem shape, a line that does
  not read pointing at its words with a hint. Inputs are capped (`MAX_TEXT_CHARS`,
  `MAX_ITEMS`), and nothing touches files or the network.
- `ictdesign.design`: a whole design as one versioned JSON document (format `ictdesign.design`,
  with a JSON Schema), its spaces, racks, devices and cables, for the MCP server to come
  (#58). Edits (`add_space`, `add_rack`, `place`, `move`, `connect`, `disconnect` and the
  removals) return a new design one `revision` on; `check` reads it as the cross-connect text
  `to_text` writes and returns each problem at its `path` in the document, with a hint;
  `from_text` reads a cross-connect's text into a design. `api.design_edit` applies a list of
  edits all or none, `api.design_check` checks one, and `api.design_from_text` starts one from
  text.
- A how-to guide, *Design with an agent through MCP*, with the server's security notes, and a
  feature post on the MCP server (#58). An evaluation set of design tasks
  (`evals/mcp-tasks.json`) with known-good solutions, and `scripts/mcp_eval.py`, which replays
  them through the server and grades an agent's calls against the library's checks.
- `ictdesign.mcp` and the `ictdesign-mcp` command: an MCP server over stdio, with the `mcp`
  extra (`pip install "ictdesign[mcp]"`, MCP Python SDK 2.3 or later) (#58). Its twelve tools are
  the functions of `ictdesign.api` (lookups, assembly, channel, rack and cross-connect checks,
  power budgets, IP plans, drawings as SVG, and design documents), all read-only: nothing writes
  a file, opens a connection or keeps state. Resources serve each data table, each model's JSON
  Schema and a guide to the text forms; prompts plan a channel and review a rack.
- `api.rules` gives the identifier rules (the ANSI/TIA-606 forms with an example of each) and the
  polarity rules (the TIA-568.3 methods, how each part moves a lane, the problems a channel can
  have) as data, and the MCP server serves them as `ictdesign://rules/identifiers` and
  `ictdesign://rules/polarity` (#58).
- The MCP server answers a tool call that runs longer than `api.MAX_SECONDS` (30 s) with a tool error, so a slow drawing or check never leaves the agent waiting (#58).
- One problem shape for every check: `ictdesign.problems.Problem` (`kind`, `message`, `refs`,
  `severity`, `source`), with `errors()`, `warnings()` and `as_dict()` for one JSON shape. Every
  module's `Problem` (cabling channels, connections, polarity, TRACE and catalog; draw anchors,
  cords and sheets; spaces racks, floor, capacity, backbone and bonding; network topology and
  wireless; OTDR acceptance; reference sheets) is now that type or a subclass of it, so one
  renderer or severity filter serves them all. Floor grid, pathway and airflow problems and rack
  airflow problems carry `severity="warning"` (#128).
- `optical.otdr.average()` makes one trace of a fiber's two directions (#152). At each point it
  takes half the difference between the A-to-B level and the mirrored B-to-A level, which cancels
  the backscatter, so the curve falls by exactly the loss up to there: a splice between fibers
  that backscatter differently steps down by its mean loss with no gain, and each section's slope
  is its true attenuation. Its events are `bidirectional()`'s pairs, then A's end of fiber; where
  either trace is blind from its launch, A's samples stand alone, so `analyze()` finds the start
  and the end as on A.
- `optical.otdr.bidirectional()` pairs a fiber's traces from its two ends without a design: it
  mirrors the B-to-A events about that trace's end of fiber, lines the two directions up by the
  events they share, and gives each event (`Pair`) both readings and their mean loss, with gainers
  flagged and events seen from one end only kept. `Bidirectional` has `lines()`, `to_dict()` and
  the total loss; two traces whose ends disagree on the length are refused.
- `optical.otdr.draw.bidirectional_sheet()` puts a fiber's acceptance from both ends on one sheet
  (#152): the A-to-B and B-to-A traces on one chart, the B-to-A trace mirrored to the A end and
  each marker carrying its own direction's reading, over `bidirectional_table()`'s table of the
  pairs with the pass or fail on their mean. It takes a `window_m` for the chart and a `result`
  from `bidirectional()`, and `draw.pdf.pdf_file()` makes it a page.
- `optical.otdr.draw.bidirectional_table()` draws a fiber's events as `bidirectional()` paired
  them (#152): where each is from the A end, what each direction reads, their mean, the higher
  reflectance and a note for a gainer or an event seen from one end only. With `Limits`, it checks
  the mean, never either direction alone, as `check_pairs()` does (`PairCheck`), and draws rows
  over the limits in red under a pass or fail line. Each row carries a `Meta` for interactive SVG.
- A hybrid cable's breakouts: `Assembly.breakouts` holds `cabling.assemblies.Breakout(fiber_m,
  power_m)` for end A and end B, how far the fiber unit and the power pairs run past the jacket.
  A line gives them with `breakout fiber 1 m power 3 m` (or `breakout A ...` and
  `breakout B ...`), the part number with an `F1P3` code at the end, and the drawing, spec
  rows and schemas show them. The length stays end to end, legs included.
- More pluggable form factors (#369): SFP224, SFP-DD and SFP-DD112, and QSFP-DD, QSFP-DD800
  and QSFP-DD1600 in `data/form_factors.toml` and on the pluggable form factors sheet, from
  SFF-TA-1031, the SFP-DD Hardware Rev 5.2 and the QSFP-DD Hardware Rev 7.1. SFP112 now cites
  SFF-TA-1031 (SFP2) and carries its power levels.
- Transceiver specifications (#369): `data/specifications.toml` tracks 35 MSA and SFF documents
  in three layers (form factor, management interface, optical PMD), each with its latest
  revision and date, its download link or portal and its status (active, maintenance, dormant
  or superseded, with what replaced it). `parts.specifications` loads them; a test checks that
  every form factor in `data/form_factors.toml` has a defining document and its management
  interface. QSFP112 now carries its power classes (1.5 to 5.0 W, and declared above) from the
  QSFP112 MSA Rev 2.1.2, which confirms it takes the SFF-8661 module.
- How-to guide *Work an indoor RF link budget*: dBm and EIRP, free-space and wall loss, the received
  level against the noise floor, charted over distance and predicted over a floor (#373).
- Wireless and DAS, step 1 (#373): a new `network.wireless` package (wireless, like wireline, is
  a network). `network.wireless.rf` has the RF arithmetic every later step uses: dBm and
  milliwatts, power sums, per-channel and composite power, dBmV at 50 or 75 Ω, dBi and dBd, EIRP
  and ERP, kTB thermal noise and noise floors, noise temperature, a `cascade()` of `Stage`s (an
  amplifier, a passive loss, or an RF over fiber link as one stage) giving gain, noise figure by
  Friis's formula, input and output third-order intercepts and SFDR, SINR, and field strength in
  dBµV/m. `network.wireless.bands` reads `data/rf_bands.toml`: VHF, UHF, T-band, 700 and 800 MHz
  public safety, FirstNet band 14, common LTE and NR bands, CBRS and Wi-Fi, each with its edges
  and the FCC part or 3GPP table that defines it; rows from public summaries are marked
  `needs_validation`. A band's `segments` mark its gaps and the parts under their own rules: the
  U-NII sub-bands (with DFS and 6 GHz standard power flagged), the NPSPAC and ESMR parts of 800
  MHz, and the US C-band and 3.45 GHz parts of n77.
- Wireless and DAS, step 2 (#373): `network.wireless.passives`. `coax()` gives generic 50 Ω foam
  coax by nominal size (3/8 to 1-5/8 in) and 1/4 and 3/8 in superflexible jumpers
  (`data/rf_cables.toml`), with attenuation at any frequency from the coaxial line formulas
  (conductor and dielectric loss), the dielectric diameter for 50 Ω, delay and the TE11 cutoff,
  used up to 90 % of it; a maker's `[[coax]]` row of `copper_cables.toml` is found too.
  `splitter()`, `coupler()` (tap and through loss) and `hybrid()` read generic low-PIM parts
  from `data/rf_passives.toml` in four families (land mobile, public safety from VHF to 960 MHz
  on one coax, DAS to 2700 MHz, wideband to 4000 MHz), couplers from 6 to 30 dB with their
  tolerance, with `Attenuator` and `Load` for parts you rate yourself. `pim_dbm()` scales a PIM
  rating to the design's tone power. `check()` reports a part used outside its band, fed more
  composite power than its rating, or with PIM worse than required or unrated, and the load on a
  hybrid used as a combiner, as `network.wireless.problems.Problem`s (the #128 shape). Every
  generic row is marked `needs_validation`.
- Wireless and DAS, step 3 (#373): `network.wireless.antennas`. Generic antenna types in
  `data/antennas.toml` (ceiling omnis for DAS and for public safety from 136 MHz, wall panel,
  65° sector, donor Yagi, half-wave dipole), each with its peak gain in dBi, band and a
  pattern built from its beamwidths, downtilt and floor (the parabolic main lobe of 3GPP TR
  38.901 and ITU-R F.1336). `gain_toward_dbi()` adds the two cuts toward any direction;
  `gain_at_dbi()` takes a point's offset and the way the antenna faces, with mechanical tilt;
  a wideband type gives its gain per band (`peak_gain_dbi(mhz)`), so the public safety omni
  has less gain at VHF. `read_msi()` reads a maker's MSI (Planet) pattern file, gain in dBd by
  default and kept in dBi, with the horizontal cut's direction a parameter, and `write_msi()`
  writes one. Generic rows are marked `needs_validation`.
- Wireless and DAS, step 4 (#373): `network.wireless.das`. A passive DAS tree (a source, then coax,
  fixed losses, pads, splitters, couplers and in-line two-ports out to named antennas) built from
  elements or read from a one-line text form that reads like a riser diagram, and written back to it.
  `downlink()` gives each antenna's composite, per-channel and EIRP levels and the input level at
  every node; `uplink()` cascades each antenna's path ahead of the BDA's noise figure (Friis), with
  IP3, adds the noise of amplified branches where they meet (noise funneling) and gives the noise
  floor at each antenna port; `balance()` picks coupler values for the least EIRP spread; `check()`
  reports parts outside their band or over their power rating, PIM, amplifier overdrive, coax past its
  cutoff, antennas outside their band, low EIRP and spread. An `Amp` node is any two-port both ways
  (gain, noise figure, IP3, maximum output), so a line amplifier or an RF over fiber link sits in the
  tree.
- Wireless and DAS, step 5 (#373): `network.wireless.propagation` and `network.wireless.materials`.
  Free-space loss (ITU-R P.525), the ITU-R P.1238-13 site-general indoor model with its table 2
  coefficients in `data/rf_propagation.toml` (results outside the fitted frequency and distance ranges
  are flagged, not dropped), its table 5 floor losses, the 3GPP TR 38.901 indoor office model,
  log-distance and multi-wall, each with its log-normal spread (`sigma_db`). A `PathModel` is one of
  them, and only multi-wall takes walls, so P.1238 and explicit walls never stack. `default_model()`
  starts a floor on multi-wall where walls are drawn, otherwise log-distance (n = 3) below 1 GHz and
  TR 38.901 above, never P.1238. Building materials from ITU-R P.2040-4 table 3 in
  `data/rf_materials.toml`, with the complex permittivity and the single-slab loss of a wall at any
  angle; below a material's range (concrete, brick and plasterboard start at 1 GHz) the library
  refuses and a wall takes a measured `loss_db`. `Wall` segments on a plan and `crossed()`, the walls
  a path crosses and at what angle.
- Wireless and DAS, step 6 (#373): `network.wireless.placement` and `network.wireless.coverage`. A
  `Placement` puts a DAS tree's antennas on the floor plan (plan millimeters, as `spaces.floor` has
  them) with height, facing, tilt and tag, and checks them against the tree and the floor.
  `coverage()` lays a grid over the floor's outline and gives each cell the best server's downlink
  (the tree's level at the antenna, its pattern toward the cell and the path model through the walls
  crossed), the uplink a portable there puts into the BDA, the model's spread and whether the path is
  in the model's fitted range. `Coverage.share()` gives the share of the floor's area, or of its
  critical areas', at or above a threshold (each clipped cell by its area; a critical area under four
  cells is refused), with a fade margin for a location reliability; `margin_db()` gives each cell's
  margin, and `uplink_cn_db()` the uplink C/N at the BDA with the noise the tree funnels into it.
  `calibrate()` fits the prediction to measured points, and `Coverage.calibrated()` uses their
  residual as the fade margin's σ (from ten points, never under 3 dB).
- Wireless and DAS, step 7 (#373): `network.wireless.erces`. Emergency responder communication
  enhancement system (ERCES, formerly emergency responder radio coverage system, ERRCS) profiles in
  `data/erces.toml` for IFC 2021 section 510 and NFPA 1225 (2022) chapter 18 (coverage shares, signal
  strength, DAQ, standby hours, isolation margin, enclosures, pathway survivability, supervised
  conditions, the acceptance test grid), cited by section, marked `needs_validation` and overridable
  per AHJ. `acceptance_grid()` lays the code's test grid (20 areas, 40 on retest, NFPA's size limits
  and sectors) on a floor; `grade()` grades each area from a predicted coverage (signal strength, with
  a fade margin, and uplink C/N at the BDA) or from measured dBm and DAQ, and applies the pass rule
  (one failure, or two that don't touch on a retest); `shares()` checks the floor and critical-area
  shares; `check()` reviews the installation, including uplink overload from a portable at full power
  near an antenna; grading the uplink needs the radio system's C/N for DAQ 3.0 (TSB-88), which the
  library never assumes. `geometry.plan` gains `clip_to_box()` and `area_and_centroid()`.
- Wireless and DAS, step 7b (#373): DAS checks from the design review. `das.intermod()` finds the
  third-order PIM products of the downlink carriers, given as centers or (center, bandwidth), whose
  span (2·B1 + B2) lands in a carried uplink band, and power-sums them per frequency at the BDA
  against its noise floor less a 6 dB margin (`IM3_MARGIN_DB`). Sources are rated splitters, couplers
  and pads, antennas with a `pim_dbc` (`ant:type:name:offset:pim` in the text form) and, given
  `connector_pim_dbc`, both connectors of every cable, each from its own tones at f1 and f2.
  `das.tolerance_spread_db()` gives the most the antenna spread can reach within the couplers'
  tolerance, or with `rss=True` the root-sum-square figure; `Balance` carries both (`worst_spread_db`,
  `rss_spread_db`), and `check()` warns when the worst case passes the target. An antenna takes an
  `offset_db` (`ant:type:name:offset`) to sit above or below the others on purpose, as a stairwell or
  elevator antenna may.
- Wireless and DAS, step 8 (#373): drawings and docs. `schematic.rf.block_diagram()` draws a DAS tree
  left to right from its levels: the composite power at every block's input, each coax run with its
  loss, each antenna with its EIRP per channel, problems from `das.check()` numbered in red, and an
  amplifier named in `optical` drawn as an RF over fiber link. `network.wireless.heatmap` draws a
  coverage grid on its floor in bands from the threshold up (under it in the status color for a
  problem, over it in steps of one blue), cells merged into strips, with walls, antennas, critical
  areas and the legend in an open corner: `heat_map()` on its own, or `heat_layer()` passed to
  `spaces.floor.floor_plan(coverage=...)`. A how-to guide, *Design a public safety DAS on one floor*,
  and a post on coverage and the drawings.
- `network.wireless.materials.element()` and `elements()`: common building elements (5/8 in gypsum
  board, 8 in concrete wall, 1/4 in glass and others) as an ITU-R P.2040 material at a typical
  thickness, from new `[[element]]` rows in `data/rf_materials.toml`, with `loss_db(mhz)` and
  `wall(start, end)` (#373).
- IP address planner, phase 3 (#391): `network.ipam.drawing` draws a plan. `block_bar()` is the
  parent block to scale, a box per subnet shaded as far as its hosts and routers fill it, the
  free blocks blank and, for a `SitePlan`, each site's block bracketed in its hue;
  `address_table()` is the plan as a `draw.sheets.Table` (subnet, VLAN, site, network, gateway,
  hosts, capacity, share used); `address_plan()` puts both on one drawing with a key in the open
  corner. Every subnet box has its network and fill as hover text in SVG and PDF.
- IP address planner, phase 5 (#391): a how-to guide, *Plan a building's IP addresses*: subnets
  sized from their hosts, site by site and from a logical network's access ports, a plan from a
  spreadsheet checked, the block drawn to scale with its address table, and the plan exported to
  NetBox. `network.ipam.check()` messages now write a name ending in *s* as *Printers'*, not
  *Printers's*.
- IP address planner, phase 4 (#391): `network.ipam.netbox.to_netbox()` gives a plan as NetBox
  IPAM objects in bulk import order: its sites, a VLAN group per site scoped to it (so a VLAN ID
  can repeat from site to site), the VLANs, the parent and site blocks as container prefixes, a
  prefix per subnet with its VLAN and site scope, and each gateway as an IP address, with a status
  of `active`, `reserved` or `deprecated`. `counts()` gives what a round trip should find again,
  and `scripts/netbox_roundtrip.py ipam-campus` loads a two-site plan into a live NetBox (4.2 or
  later) and compares; the NetBox workflow runs it on pull requests.
- IP address planner, phase 1 (#391): a new `network.ipam` package. `allocate()` carves a parent
  block into subnets from `Need`s (the hosts each serves, its VLAN and site, the addresses its
  routers take, growth headroom, or a subnet kept as it is), largest first on aligned
  boundaries, and gives a `Plan` in address order with each gateway and the blocks left free;
  IPv4 and IPv6 (a /64 per LAN, /31 and /127 links). `check()` reports host bits set, subnets
  outside their block or overlapping, gateways outside their subnet or on its network or
  broadcast address, subnets too small or nearly full, a VLAN with two subnets of one family at
  a site, and IPv6 host subnets that are not /64, as `Problem`s in the #128 shape.
  `network.subnet` is unchanged.
- IP address planner, phase 2 (#391): `network.ipam.sites.allocate_sites()` plans sites as nested
  blocks, a block per site (sized to its subnets by `site_size()`, or all one `site_prefixlen`)
  and each site's subnets carved from it, so a site's routes summarize to one prefix.
  `network.ipam.topology` reads a `network.topology.Topology`: `needs()` and `site_needs()` count
  the access ports of the switches that carry each VLAN as its hosts (overridable per VLAN),
  `assign()` writes a plan onto the topology's `Vlan.subnet`s, and `check_topology()` checks those
  subnets against the ports they serve, reporting a VLAN that serves ports but has no subnet.
  `check()` now tells apart subnets of one name at different sites.
- Reference sheet *Anatomy of a copper channel: from the switch to the device* (`copper-channel`): the parts of a twisted-pair channel with its connections numbered, the permanent link and channel spans, channel insertion loss across frequency for Categories 5e, 6 and 6A, and the length, cord and skew rules.
- `optical.ethernet` and `data/ethernet_pmds.toml`: IEEE 802.3 fiber applications (PMDs) with their speed, wavelength, fiber count, connector and reach per fiber category (`pmd("100GBASE-SR4").reach_m("OM4")`); values cite their clause and still need validation.
- Reference sheet *Fiber reach: how far each Ethernet application goes* (`fiber-reach`), charting the reach of multimode applications on OM3, OM4 and OM5 and of single-mode applications on OS2.
- Three horizontal reference sheets (#417, #572): *Horizontal cabling at a glance: outlets, CPs and
  MUTOAs* (`horizontal-cabling`, from `cabling.horizontal`'s link rules and the MUTOA cord formula),
  *Horizontal pathways: how many cables fit in a conduit* (`horizontal-pathways`, cables per EMT
  trade size from `pathways.conduit`) and *TIA-606 identifiers* (`tia-606-identifiers`, built and
  read back by `ictdesign.identifiers`).
- `network.subnet.special_ranges()` and `special_range(address)`, from the new `data/ipv4_special.toml`: the IPv4 special-purpose blocks (private use, shared address space, link-local, documentation and others), each with the RFC that sets it aside.
- Reference sheet *IPv4 subnetting: prefixes, masks and hosts* (`ipv4-subnetting`), on Letter and A4 portrait: a worked address in binary, every prefix length from /8 to /32 and the special-purpose blocks.
- Reference sheet *Optical loss budget, worked: will the link close?* (`optical-loss-budget`): a 10GBASE-LR campus link worked in four steps set with `draw.equations`, a stacked bar of where the budget goes and a table of the components.
- `optical.otdr.draw.trace_drawing()` takes `height_mm` and `summary=False` for small panels, and
  `Trace.pulse_length_m` gives the fiber a pulse spans (#417).
- A reference sheet, *Reading an OTDR trace* (`reading-an-otdr-trace`, #417): a synthetic trace of a
  designed campus link with its event table and the designed events above it, beside panels that
  zoom in on a connection, a splice, a bend shot at 1310 and 1550 nm and the end of the fiber,
  each captioned with the values read from the traces.
- `draw.pdf.pdf_pages()` takes a `producer` (#417); reference sheet PDFs name ictdesign.dev as
  their Producer as well as their Author, instead of ReportLab's default.
- Reference sheet *PON at a glance: wavelengths, loss classes and a split worked* (`pon-at-a-glance`): GPON and XGS-PON bands on one wavelength scale, the attenuation range of every optical path loss class, the systems' rates, and a 1:32 split worked to the loss at one ONT.
- Reference sheets carry a `revision` (#417), shown in the footer (`r1`) and in their data, and a
  test fails when a sheet's drawing changes without a new revision. A sheet can have more than one
  page (`more`, `pages`): each is drawn under the same title, the footer numbers them and the PDF
  holds them all. New `letter-portrait` and `a4-portrait` formats, and `Format.paper` for the
  formats printed from a PDF. The Resources page shows each sheet's revision and page count.
- Four wireless reference sheets (#417): *RF basics: decibels, EIRP, path loss and the noise floor*
  (`rf-basics`), *Wi-Fi bands and wall loss: 2.4, 5 and 6 GHz* (`wifi-bands-and-walls`), *DAS
  passives: coax, splitters and couplers* (`das-passives`) and *ERCES at a glance: public safety
  bands and what the codes ask* (`erces-at-a-glance`), each drawn from `network.wireless`.
- `draw.equations` sets equations on drawings (#430): `Sym`, `Op`, `Row`, `Frac`, `Sub`, `Sup`,
  `Sqrt`, `Paren` and `Unit` set from the drawing's own text and lines in the bundled font, so an
  equation is vector in SVG and PDF and byte-reproducible. `Equation` measures and draws one,
  `Aligned` and `worked()` line several up on their equals signs (formula, values, result), every
  equation reads aloud for alt text, and `from_sympy()` sets a SymPy expression (SymPy optional).
  A how-to, *Set equations on a drawing*, shows each construct.
- `ictdesign.markups` reads the markups reviewers leave on a PDF (Bluebeam Revu, Acrobat or any
  viewer): each `Markup` with its sheet number, its place on the sheet in millimeters (after
  rotation, crop box and user unit), kind, subject, author, dates, color, layer, Revu's custom
  column values, replies and latest review status. `crop_png` renders the region a markup
  covers, and `add_markup`, `label_pages` and `sample_pdf` write marked-up files for examples
  and tests. New `markups` extra: pypdf, pypdfium2 and pillow (#444, phase 1).
- Flattened markups: `markups.find_flattened` finds markups burned into the page (Revu's
  *Flatten*, or a scan) against a clean copy of the set or by their color, as `Markup`s of kind
  `flattened` with the text inside them; `flatten` burns markups in. `ictutils markups` takes
  `--clean` and `--flattened` (#444).
- Markup punch lists: `rows`, `to_csv`, `to_json`, `summary` and `punch_list`, and `report_pdf`,
  a PDF report with a key plan of each sheet and a crop of each markup. `ictutils markups` runs
  them from the command line, with `--open`, `--sheet` and `--author` filters, and
  `--fail-on-open` to exit 1 while a markup is open. A how-to guide shows both (#444, phase 1).
- `optical.otdr.compare(fiber_length_factor=)` and `ictutils otdr --fiber-length-factor`: meters
  of fiber per meter of cable. The fiber in a stranded cable is a percent or two longer than the
  cable, so an outside-plant link failed on its length and on every distant event; the factor
  scales the designed positions and length before comparing. (#510)
- Topic guide *The `.sor` trace file format*: how a trace file is laid out and what each part
  means, with the source of every fact, how sure it is, makers' differences and what is still
  unknown. (#510)
- `spaces.backbone` puts the backbone on the floor plans: a `Riser` marks where a riser pathway
  passes through a floor (the new `Layout.risers`, drawn by `floor_plan` with `risers=True`),
  `building` makes a `BuildingBackbone` from the floors' plans (their telecommunications spaces
  and each riser pathway from its lowest floor to its highest), and `plan_check` finds risers
  that don't stack from floor to floor, a riser pathway on one floor only and a riser outside a
  telecommunications space. A `BackboneCable` can name the patch panels it lands on (`a_panel`,
  `b_panel`, ANSI/TIA-606 panel identifiers, checked), and the backbone cable schedule comes as a
  table and CSV (#571, step 13).
- `spaces.bonding` puts telecommunications bonding on the floor plan: a `Busbar` (PBB or SBB) in
  each room and the `Bond` conductors from it (TBB, TBC, BBC, rack bonding conductors, pathway,
  panelboard, steel, grid and equipment bonds), kept in the new `Layout.bonding`. `plan_check`
  flags a rack with no RBC, a tray or metallic conduit in a bonded room with no bond (J-hooks and
  PVC conduit need none), an unbonded panelboard or steel, a busbar in no telecommunications space,
  a room with racks and no busbar, and a bond to a rack or pathway the plan doesn't have. `rooms`
  turns the plan into the `BondedRoom` rows `check` sizes, `bond_path` and `bond_length_m` give
  each bond's route and length, the bonding schedule comes as a table and CSV, and `floor_plan`
  draws busbars and bonds with their sizes (`bonding=True`) (#571, step 8).
- `cabling.devices` places the devices that outlets serve: a `Device` (phone, camera, card reader,
  display, computer, printer, building controller) on jacks of an outlet, with its type from the
  new `data/devices.toml`, and an `AccessSwitch` in a rack of the floor. `services` patches each
  device to a switch port in the rack its cable reaches, `poe_budget` works out each switch's PoE
  budget with each cable as long as its estimated link, and `check` flags missing outlets and
  jacks, jacks used twice, devices on the wrong kind of outlet, full switches, classes a switch
  can't give and switches over budget. `network.wireless.wifi` adds `AccessPointType` and `Radio`
  (generic Wi-Fi 6, 6E and 7 rows in the new `data/access_points.toml`, needs validation) and
  `AccessPoint`, a device on the plan. Device, access point and PoE budget schedules come as
  tables and CSV, and `floor_plan` draws devices (`devices=True`): an access point as a ring marked
  AP, any other device as a square with its kind's letter, tethered to its outlet (#571, step 4).
- New `cabling.enclosures` places fiber splice closures, wall-mount telecommunications enclosures
  (TEs) and zone distribution area (ZDA) enclosures on the floor plan, in the new
  `Layout.enclosures`, from generic types in the new `data/enclosures.toml`. `check` counts a
  splice closure's splices (from a `SplicePlan` or a number) against its trays and its cables
  against its entries, and a TE's or ZDA's served jacks against its ports and a ZDA's against the
  288 connections TIA-942 allows (needs validation); it also flags one outside a space of its kind
  and one served from a space that may not serve it. The enclosure schedule comes as a table and
  CSV, and `floor_plan` draws each enclosure with its use against its capacity (`enclosures=True`)
  (#571, step 10).
- New `spaces.entrance` models a building's entrance facilities on the floor plan, in the new
  `Layout.entrance`: `EntranceConduit` (from the point of entrance to the entrance room),
  `EntranceCable` (copper, coax or fiber, in a conduit, ending at a protector or demarc),
  `Protector` (primary protector blocks) and `Demarc` (each provider's demarcation point). `check`
  holds them to the new `data/entrance.toml` (needs validation): enough entrance conduits of the
  least size with one spare, conduit fill, a metallic cable ending at a protector within its pair
  count, an unlisted outside plant cable ending within 15 m of the point of entrance, a demarc for
  every provider in an entrance, equipment or telecom room, and each protector bonded to a busbar
  of `spaces.bonding` by a short bond. The entrance schedule comes as a table and CSV, and
  `floor_plan` draws conduits, protectors and demarcs (`entrance=True`) (#571, step 9).
- `pathways.firestop` finds where the horizontal pathway passes through fire-rated barriers: a
  `RatedBarrier` (a wall along a line of the plan or a floor over an area, in `layout.barriers`,
  with its hourly rating and construction) and `penetrations`, each pathway crossing a rated wall
  and each sleeve, slot, core or poke-through on a rated barrier, with the UL through-penetration
  firestop system category it needs (such as `W-L-3xxx`) from the new `data/firestop.toml` (UL's
  numbering, needs validation) and the least F rating. `check` flags a pathway crossing a rated wall
  with no opening, a sleeve in a rated barrier that isn't marked rated, and a rated sleeve on no
  rated barrier. The firestop schedule comes as a table and CSV, and `floor_plan` draws rated
  barriers with their ratings and each penetration (`barriers=True`) (#571, step 7).
- How-to: *Place outlets and link them to the telecom room*, with the plan and schedules drawn by
  its code (#571).
- `cabling.horizontal` models horizontal links: `links()` gives each cabled jack's link from its
  panel port, through a `ConsolidationPoint` if any, with an estimated path and length (square
  across the ceiling to the top of the panel's rack, with slack); `check` flags links over the
  permanent link limit, consolidation points too near their room or serving too many work areas,
  and MUTOAs serving too many (ANSI/TIA-568.1 as specifications reproduce it, needs validation);
  `data/outlets.toml` adds a MUTOA and an equipment outlet panel for an EDA; `cable_schedule`,
  `cable_schedule_csv` and `cable_schedule_table` give the horizontal cable schedule, and
  `floor_plan` draws consolidation points (#571, step 3).
- `pathways.drops` models the horizontal pathway between the ceiling and the outlets, held in
  `layout.pathway_items`: a `Drop` (in a wall, a conduit stub, surface raceway, a pole or from the
  ceiling) with its length to the lowest outlet, a `Sleeve` through a wall or the floor (sleeve,
  slot, core or poke-through, marked fire-rated where firestop goes), `SurfaceRaceway` and a
  `PullBox` on a conduit pathway. Each carries the cables of the outlets it names, so `check`
  works its fill from the model and flags sleeves, raceway and conduit drops past their fill, J-hook
  pathways spaced past the most an open pathway's supports may be, and conduit longer or with more
  bends than allowed between pull points (`pull_sections`), with limits in the new
  `data/drops.toml` (ANSI/TIA-569 as specifications reproduce it, needs validation). The
  horizontal pathway schedule comes as a table and CSV, and `floor_plan` draws the elements
  (`pathway_items=True`) (#571, step 6).
- How-to guide *Size pathways for horizontal cables*: conduit drops checked for fill, the smallest
  size a mix of cables needs, the fill across trade sizes, and the J-hooks a run takes (#571).
- New `cabling.labels` labels every element of a floor's physical channel with its ANSI/TIA-606
  identifier: outlets, jacks and their cables (by the panel port), consolidation points,
  pathways, sleeves and drops, firestop penetrations (with their system category), busbars and
  bonding conductors, entrance conduits, protectors and demarcs, enclosures and devices, after an
  optional floor `prefix`, with the copies each takes (both ends of a cable, conductor or pathway).
  `check` finds duplicate labels, jacks with no cable and text a printer may not take, and
  `label_csv` and `label_table` export them for a label printer (#571, step 12).
- `spaces.floor.floor_plan` draws a layout's telecommunications outlets as the TIA triangle with
  their tags (boxed for a floor box, ringed at a ceiling, ringed red when `check` flags them), and
  `cabling.horizontal.schedule`, `schedule_csv` and `schedule_table` give the outlet schedule
  (#571, step 2).
- `cabling.horizontal`: telecommunications outlets placed on a floor (`Outlet`, `Jack`), their
  faceplate types and mountings (`data/outlets.toml`), each jack labeled by the TIA-606 panel port
  its cable lands on, held in `Layout.outlets`, and `check()` for outlets off the floor or outside
  their space, tags and panel ports used twice, outlets served from a space that isn't a
  telecommunications space, and work areas below the ANSI/TIA-568.1 minimum (needs validation)
  (#571, step 1).
- New `spaces.sizing` sizes telecommunications spaces for the floor area they serve (the work
  areas that name them as `served_by` or hold an outlet served from them, or the whole floor for
  a lone room): `check` holds a TR to the least inside dimensions for its served area and the most
  one TR may serve, an equipment or entrance room to its least area, a TE to the most it may serve,
  and a TR or equipment room to the least clear height, from the new `data/room_sizing.toml`
  (ANSI/TIA-569 as specifications reproduce it, needs validation). The sizing schedule comes as a
  table and CSV, and `floor_plan(sizing=True)` outlines each room that fails with what it needs
  (#571, step 11).
- `network.wireless.wifi.coverage` predicts Wi-Fi coverage from the access points placed on a
  floor layout: each radio in the band radiates its planned power through its integrated antenna
  (`Radio.antenna`, a generic ceiling or upright omni) from where the access point stands, and the
  result is the same `coverage.Coverage` a DAS gives, with shares, margins, calibration and heat
  maps. The cell prediction behind both is now `coverage.predict`, over any `coverage.Source`s
  (#571, step 5).
- Link preview cards for the docs site: every page has Open Graph and Twitter tags, so a blog
  post shared on LinkedIn, X or Slack shows a 1200 × 630 px card with its title and lead drawing,
  drawn by the new `refsheets.LinkCard` with © the post's year ictdesign.dev · CC BY 4.0 in its
  footer and metadata (`scripts/docs_cards.py`). Every post now has a `description`, and
  `draw.png.png_file` writes PNG text fields (`text=`).
- The API reference's front page opens with a grid of its areas, each with a thumbnail drawn by
  that area's own code (`examples/reference/thumbnails.py`, regenerated by
  `scripts/docs_images.py`): the same 16:10 frame on white, with ictdesign.dev's credit and
  notice in each SVG's metadata. Each thumbnail opens its area's page.
- A Resources section on the docs site lists every reference sheet by category, printable first,
  with its PDF for Letter and A4, its PNG and SVG, its data and the version that drew it, all
  written by `scripts/refsheet_data.py`. Reference sheets take a `category`, the topic they are
  listed under. The posts and the guide that show the sheets link to it.
- Blog posts start as drafts (`draft: true`) and are published by the pull request that sets
  `draft: false`, or scheduled with a future date: the docs build runs daily at 09:15 UTC to
  publish them. Drafts of feature posts on passive DAS trees and IP address plans, and of the 0.5.3
  milestone post.

### Changed
- Ruff's pydocstyle rules (`D`, NumPy convention) now check the library's docstrings in CI, with
  the house style's differences listed in `pyproject.toml`; the few docstrings they caught are
  fixed, and `spaces.racks.roles`, `rack_types` and `device_types` gain docstrings.
- `cabling.catalog.check`, `cabling.splices.check` and `network.netbox.Build.problems` return
  `ictdesign.problems.Problem`s instead of sentences: each has a `kind`, its `refs` (the end,
  the cable and fiber, the tray and slot, or the device and interface) and the sentence as its
  `message`. `optical.budget.check` is now `require_range`; the old name warns and goes in the
  next minor version.
- `optical.budget.DEFAULT_MARGIN` is now `DEFAULT_MARGIN_DB`, and the old name, with
  `CONNECTOR_LOSS` and `SPLICE_LOSS`, warns and goes in the next minor version. A new test checks
  that every public float quantity names its unit, with the older names listed in a baseline
  that may only shrink (see the units topic).
- The contributing guide states when a hand-aligned line may keep `# fmt: skip`: tables, calls
  that read as rows, messages split at the sentence and `__all__` grouped by topic.
- No library function raises a bare `ValueError` any more: the 215 that did now raise their
  module's own error or `ICTDesignError`, so `except ICTDesignError` catches everything the library
  rejects. New module errors: `AssemblyError`, `CatalogError`, `ConnectorError`, `HybridError`,
  `PlantError`, `PolarityError`, `RackSheetError` and `SpliceError` in `cabling`; `RackError`,
  `LayoutError`, `HallError`, `CapacityError` and `ClearanceError` in `spaces`; `DrawingError`,
  `PlacementError` and `PngError` in `draw`; `RailError` and `FrontendError` in `network`; and
  `IdentifierError`. Each is a `ValueError`, so `except ValueError` keeps working (#284).
- Quantities and options are keyword-only on 129 public calculations and drawings in `cabling`,
  `copper`, `network`, `optical`, `parts`, `pathways`, `planning`, `power`, `schematic`, `spaces`
  and `identifiers`: after the first one or two subject arguments, a call names them
  (`loop_ohm(c, 50, temperature_c=75)`, `check(spans, link="channel", connections=4)`), so units
  can't be swapped by position. Calls that still pass them by position work and warn with
  `DeprecationWarning` until 0.6. The coding standard says so for new code. `draw`, `geometry`,
  `ifc` and `refsheets` follow (#285).
- The rest of the library follows the keyword-only rule: 44 functions in `draw`, `geometry`,
  `ifc` and `refsheets` take their options by keyword (`to_svg(d, standalone=False)`,
  `nice_ticks(lo, hi, count=5)`, `save(d, path, revision=...)`). Passing them by position still
  works, with a `DeprecationWarning`, until the next minor version. `transform.rotate` keeps its
  center point positional.
- `network.ipam.site_size` takes `version` and `growth_pct`, and `network.wireless.parabolic_cut_db`
  `beamwidth_deg` and `floor_db`, by keyword only, as the rest of the library does; both are new in
  this release (#285).
- A hybrid cable is an `Assembly` with `power` now, not a type of its own (#356):
  `Conductors` moved to `cabling.assemblies`, and `cabling.build.parse`, `describe` and
  `diagnose`, `build.resolve` and `catalog.from_part_number` read and write the fiber with its
  power pairs (`OS2 + 2 × 12 AWG Cu stranded`, `…-OS2+2X12AWGCUSTR-…`). `Assembly.fiber` is the
  assembly without them, `Assembly.voltage_drop_v` what they drop, `Assembly.to_netbox` a fiber
  cable and a power cable, `assembly_drawing` the one jacket breaking out into the fiber and the
  power legs, and `spec` lists the conductors' resistance. A catalog puts hybrid cables in
  `assemblies` with the rest (its sheets follow the rows' order), a channel, kit or cross-connect
  takes the hybrid cable itself by its line or part number, and the `catalog` command's JSON gives
  each assembly's `power` in place of a `hybrids` list. The assembly schema gains an optional
  `power` field; records without it read as before.
- Changelog entries are now fragments (#380): a pull request adds one file to `changelog.d/`
  instead of editing `CHANGELOG.md`, so pull requests stop conflicting over it.
  `scripts/changelog.py` previews the next version, checks the fragments (CI fails a pull
  request that changes `src/` without one, unless it is labeled `no changelog`), and at release
  writes the version's section and deletes them.
- Development workflow (#380): `docs/contributing.md` describes the branches (`main` as the
  trunk, `release/x.y` integration branches such as `release/0.6`), stacked and cross-repository
  pull requests, squash merging and the checks; `RELEASING.md` has the whole release checklist;
  the pull request template carries the attribution lines and the docs, outputs and private-link
  checks. CI and the docs build run on pushes to `release/**`, and a *Hygiene* workflow and
  `tests/test_private_links.py` find private claude.ai links in files, commits and pull request
  descriptions.
- The GPU cluster NetBox export (`network.netbox`) fills in what NetBox's own pages showed empty:
  device type models no longer repeat the maker ("NVIDIA DGX B200" goes as "DGX B200",
  `DeviceType.netbox_model`, also for `spaces.netbox`), racked devices get a U `position` and
  `face` (`Build.stack`, on by default in `superpod_build`: servers from U1 up, switches from the
  top down; a logical rack too full to stack keeps none), and cables get a `length` in meters
  when `Build.measure(layout)` routes them through a floor layout's pathways. `counts()` and the
  NetBox round trip check positions and lengths too (#392).
- **Changes results.** `optical.otdr.compare()` fails a trace that shows no end of fiber: the
  `no-end` problem is now an error, not a warning. A trace that sinks into the noise before the
  end has not measured the far part of the link, and could pass. (#510)
- `optical.otdr` is faster. `analyze()` reuses each window's line, keeps compensated running
  sums (exact far down a long trace, where the plain ones lost digits and windows were summed
  again one by one), and takes a window of one clipped value as it is: 1.5 to 7 times faster on
  real traces, with the same events. Trace drawings are about half the size and take about 30 % less
  time, as does reading a file with wrapped samples. `scripts/bench_otdr.py --analyze`
  times analysis and drawing. (#510)
- The emergency responder radio coverage module is `network.wireless.erces`, after the newer name
  for these systems, emergency responder communication enhancement systems (ERCES, formerly ERRCS),
  with its profiles in `data/erces.toml`; `network.wireless.errcs` stays as a deprecated alias for
  one minor version (#373).
- The docs home page opens with the `ictdesign` name, the page's title and two buttons beside a
  hero drawing for each theme, a preview of a tray backbone run drawn by the 0.6 library.

### Deprecated
- Problems name what they concern in `refs`: the old field names `items` (channels), `cables`
  (connections), `parts` (polarity), `devices` (racks), `racks` (floor), `concerns` (topology,
  backbone, bonding), `rule` (TRACE, now `kind`), `sheet` (sheet sets and reference sheets),
  `format` (reference sheets) and `table`, `row` and `sku` (catalog, now `kind` and `refs`) still
  read but warn with `DeprecationWarning`, and go in 0.6. Constructing a sheet, reference sheet,
  catalog, topology, backbone or bonding problem takes the new field order (#128).
- Plan quantities in `spaces` carry `_mm` in their names: `PlacedRack.x_mm`, `.y_mm`, `.size_mm`
  and `.box_mm`; `Grid.origin_mm`, `.pitch_mm` and `.pitch_y_mm`; `Candidate.y_mm`, `.x0_mm`,
  `.x1_mm`, `.width_mm` and `.depth_mm`; the `Frame` from `rack_views.frame` (`width_mm`,
  `depth_mm`, `height_mm`, `front_rail_mm`, `rear_rail_mm`, `base_mm`); `Layout.row(gap_mm=)`,
  `capacity(step_mm=)` and `pack(step_mm=)`; and `hall.top_mm()` and `Containment.top_mm()`. The
  old names still work, as keyword arguments and attributes, with a `DeprecationWarning`, and go
  in 0.6. The units guide documents plan coordinates and NetBox-style `length_unit` as the two
  exceptions (#129).
- `ictdesign.cabling.hybrids`, its `Hybrid` type, `Catalog.hybrids` and the `unit fiber, …` item
  in channels, kits and cross-connects still work and warn; they go in the next minor version.
  `hybrids.as_assembly` and `hybrids.from_assembly` convert between the two (#356).

### Fixed
- `cabling.patching.diagnose` keeps the `kind` of a rack's problem (`overlap`, `range`…) when it
  numbers the line in the cross-connect.
- Every public class and function now has a docstring: the last 93 (in `pathways`, `optical`,
  `cabling`, `draw`, `parts`, `network` and `geometry`) are documented, functions with NumPy
  Parameters, Returns and Raises sections, and `tests/docstring_baseline.txt` is empty (#117).
  The JSON Schemas of splice plans, assemblies and cables carry the new descriptions.
- Every public function in `ictdesign.cabling` now documents its parameters, return value and errors in NumPy sections (#117).
- Every public function in `ictdesign.copper`, `ictdesign.refsheets` and `ictdesign.pathways` now documents its parameters, return value and errors in NumPy sections (#117).
- Every public function in `ictdesign.draw` now documents its parameters, return value and errors in NumPy sections (#117).
- Every public function in `ictdesign.network` now documents its parameters, return value and errors in NumPy sections (#117).
- Every public function in `ictdesign.optical` now documents its parameters, return value and errors in NumPy sections (#117).
- Every public function in `ictdesign.planning` now documents its parameters, return value and errors in NumPy sections (#117).
- Every public function in `ictdesign.power` now documents its parameters, return value and errors in NumPy sections (#117).
- Every public function in `ictdesign.schematic`, `ictdesign.ifc`, `ictdesign.parts`, `ictdesign.geometry`, `ictdesign.markups` and the top-level modules (`api`, `data`, `design`, `identifiers`, `lines`, `problems`, `serialize`, `units`, `cli.main`) now documents its parameters, return value and errors in NumPy sections (#117).
- Every public function in `ictdesign.spaces` now documents its parameters, return value and errors in NumPy sections (#117).
- The last public functions without NumPy sections, `draw.transform.translate`, `rotate` and `scale` and the `network.wireless.heatmap` functions, now document their parameters (#117).
- `network.ipam.checks.Problem` is the library's shared `ictdesign.problems.Problem` too, with
  `refs` naming subnets, so `errors` and `warnings` work on its checks as on any other (#128).
- The package overviews catch up with the code: the top-level docstring names `planning`, `parts`,
  `refsheets`, the top-level modules and the command line, and what `power`, `network` and
  `spaces` hold now; `spaces` lists `hall`, `routes`, `frame`, `keys` and `netbox`; `cabling` lists
  `catalog`, `constructions`, `racksheet` and `details`, and says a hybrid cable is fiber and DC
  power. The docs home and the overview's table cover spaces, power, planning, networks and the
  command line as they are (#131).
- `optical.otdr.analyze()` takes a reflection the curve stays far above, as it does while a strong
  end reflection blinds the receiver, as the end of the fiber when the curve falls by the end
  threshold just after it; it was read as a gain of 10 dB or more, with the end placed where the
  tail fell. On a real multimode pair this puts the end within 10 m of the instrument's from both
  directions.
- `optical.otdr.draw` mirrors a B-to-A overlay about its end of fiber, not its last event, so an
  event marked after the end no longer shifts the whole overlay.
- A zoomed `trace_drawing()` (`window_m`) no longer labels a distance past the end of its chart
  (#417).
- `optical.otdr.read()` checks the checksum by both rules makers use: a CRC-16/CCITT-FALSE over
  the bytes before the value, or over the whole file with the value's own bytes as zero. Files of
  the second kind read `checksum_ok` None; they now read True. A file that fits neither stays
  None. `sor.toml` records both rules (`zeroed = true`) and what was learned about the makers'
  own blocks, the averages count and the markers. (#510)
- `optical.otdr.draw`: `check()` no longer raises on an event coded reflective with no
  reflectance stated; the noise band of a trace drawing is a filled band, not a zigzag of
  thousands of points; and event tables leave an unstated reflectance blank where they printed
  0.0 dB. The *Reading an OTDR trace* sheet is revision 2 for the last. (#510)
- **Changes results.** `optical.otdr.analyze()` places a step under a long pulse where it starts.
  A pulse smears a splice into a ramp one pulse length long, and the event was reported where the
  curve crossed a threshold partway down it: up to several hundred meters late on a 20 µs pulse.
  It now fits the ramp between the lines either side and reports its start, as an instrument's
  marker does. Steps that fall within a few samples are placed as before. Synthetic 20 µs traces:
  mean error from +116 m to +23 m. (#510)
- A coverage heat map's legend, set beside a floor plan, no longer covers the plan's north arrow.
- PDFs credit ictdesign.dev as their Creator and Producer: `draw.pdf.pdf_file` and `pdf_pages` by
  default, the markup punch list and the capacity review set. `pdf_file` used to leave ReportLab's
  own, and `pdf_pages` and the review set said "ictdesign" (`draw.pdf.CREDIT`).
<!-- --8<-- [end:v0-5-3] -->

## 0.5.2 (2026-12-13)

<!-- --8<-- [start:v0-5-2] -->
### Added
- Docs: a launch announcement on the blog, *Introducing `ictdesign`: ICT design as code you
  can test*, with runnable examples, a rack drawn from code and links to the press kit
  (overview, product sheet and feature catalog PDFs in `docs/press/`). A new `Announcements`
  blog category for it, described in the contributing guide.
- Drawing engine: `draw.layout.open_corner` finds where a legend, key or block of notes goes:
  the corner of an open area of the page nearest the corner asked for (bottom right by
  default), at least a gap (6 mm by default) from everything already drawn and inside the
  view, with each placed part counted whole.
- Pluggable transceiver form factors (#364): `parts.formfactors` and `data/form_factors.toml`
  with SFP, SFP+, SFP28, SFP56, SFP112, QSFP+, QSFP28, QSFP56, QSFP112, OSFP, OSFP-RHS and
  OSFP-XD, each with its module size read from its MSA or SFF specification (SFF-8432,
  SFF-8661, the OSFP and OSFP-XD specifications), its electrical lanes and lane rates, its
  management interface and power classes (SFF-8472, SFF-8636, the OSFP tables) and its NetBox
  interface types (`by_netbox`). `module_top`, `module_side` and `module_end` draw a module to
  its size, front to the left, with a blue pull tab or bail, an `Anchor` at the optical port
  and the form factor as its `Meta.kind`, so `check_fit` refuses it in a cage that doesn't take
  it. QSFP-DD, SFP-DD and CFP2 follow once their specifications are in hand (#369).
- A *pluggable form factors* reference sheet (`refsheets.form_factors`,
  `pluggable-form-factors`): every module size from the top, the side and the front at one
  scale, its width, height and length dimensioned, and beside it each form factor that uses
  it, with its lanes, speeds, management and power. Its data is in the docs as JSON and CSV.
- A *connector types* reference sheet (`refsheets.connector_types`, `connector-types`): every
  plug the library draws, grouped by family (one round ferrule, two ferrules in one plug, MT
  multi-fiber, copper), each fiber face in UPC blue and APC green with its side view, the
  standard or maker that defines it and its cited facts, and a panel of the PC, UPC and APC
  end faces in profile with the least mated return loss `data/joins.toml` gives for each. Its
  data (connector types and polishes) is in the docs as JSON and CSV.
- `parts.plugs`: MU, FC, ST, E2000, CS and MDC plugs in `data/plugs.toml`, with face and side
  views: FC's threaded nut, ST's bayonet, E2000's shutter, and CS's and MDC's pull tabs. CS's
  two ferrules sit side by side (`ferrule_layout`); every plug names its `standard` or maker,
  and its `variants`: MTP, US Conec's MPO-compatible connector, is drawn and named with MPO.
  `polishes()` and `polish_profile()` draw a ferrule's PC, UPC or APC (8°) end face in profile.

### Changed
- `otdr.draw.trace_drawing()` without its event table (`table=False`) labels each event's
  marker with its loss, a gain as a negative one, so a zoomed two-direction chart shows what
  each direction reads at a splice. The OTDR post explains how the mirrored B-to-A trace reads:
  a loss steps up from left to right, and a gain steps down.
- The README is rewritten as a tour of the library: eight short examples (conduit fill, a
  fiber channel with its loss and power budgets, OTDR acceptance, cable assemblies and hybrids
  from one line, a rack from text, a branch circuit, a NetBox export and two reference sheets),
  each followed by the drawing it makes, a gallery of drawings from the docs, and the module
  table folded away. Its images are in `docs/images/readme`, on white so they read in dark
  mode, and linked by absolute URL so they show on PyPI. `tests/test_docs.py` runs the
  README's examples, and `scripts/docs_outputs.py` draws and checks its images.
- The connector field guide shows the new plugs too, five to a row, and both connector sheets
  place each face, side view, label and line of facts from the real extent of the ones beside
  it, a clear gap apart (`refsheets.connectors.GAP`), so no plug crowds its neighbor; a test
  checks every cell.
- `optical.otdr.analyze()` stops where the curve sinks into the receiver's noise floor: steps
  and rises found in the noise are no longer reported, a reflection that stands clear of the
  noise's peaks ends the fiber (its loss None), and a fiber whose end is lost in the noise has
  no end. `Analysis.noise_m` says where the trace was lost and `Analysis.lost_in_noise` whether
  it ended there. Found events carry `low confidence` among their kinds when the noise around
  them could make their loss, and `gain` when they gain, as one direction can't measure it.
  Run privately over an archive of 77 real traces from two instruments, it reported 34 events
  past the end of the fiber where it had reported 69, and found the end of 6 of the 7 traces
  in an averaging series from 16 averages up, where it had found 5.
- `optical.otdr.draw` draws the noise after the trace sinks into the floor as a pale band, cut
  off at the frame, and sets the dB scale by the curve, so the noise no longer squeezes a long
  trace into the top of the chart. The heading gives the fiber's length (to its end event) and
  the instrument's range, and leaves out a total loss or ORL of 0, which instruments store when
  they don't work them out. The event table names an event's doubts: *(gain, low confidence)*.
- The package also carries early 0.6 and 0.5.3 work, listed under *Unreleased* and announced
  with those versions: `ictdesign.ifc`, `network.pon` loss classes, `network.wireless`,
  `power.fmp`, `power.podl` and `power.ocp`, and the power failure graphs. It is provisional.
  Of what 0.5.1 already had, it changes this much: `Layout.check` also reports names that
  would give two elements one key (kind `key`); `Pathway` takes an optional `carrier` or
  `product`, and `Floor` an `elevation_mm` and a `level`; `network.pon` is a subpackage, with
  `gpon()` and `ont_losses()` imported as before; `optical.budget` plans at 1270 nm and
  1577 nm; and `power.dc` takes 380 V plants.

### Fixed
- `power.dc.plant_check` no longer names a feed twice in front of an ampacity problem.
- The GPON power presets now take the ONU's own sensitivity downstream (G.984.2: -27 dBm for
  class B+, -30 dBm for C+, with FEC) and overload (-8 dBm for both), where they had the OLT's
  receiver figures, and every PON preset carries its class's maximum optical path penalty.
  The B+ downstream budget closes over 28 dB, as the class sets, where it had shown 29.5.
<!-- --8<-- [end:v0-5-2] -->

## 0.5.1 (2026-12-13)

<!-- --8<-- [start:v0-5-1] -->
OTDR trace files, a `power` package, reference sheets, hybrid cables, and channels, racks,
assemblies, cross-connects and splice plans as text, and links in drawings and PDF sets. Every
change keeps the 0.5.0 API: names that moved, such as the PoE calculations, still import from
where they were. The power data (`data/conductors.toml`, `data/ampacity.toml`,
`data/circuits.toml`, `data/ups.toml`) is cited from published summaries and makers' papers and
marked *needs validation* against the codes and standards themselves (#324), as are the PoE and
bonding tables (#82, #178); the OTDR quirks for the long-haul traces are provisional. The MCP
server, the `Problem` type and keyword-only quantities planned for 0.5.1 are not in it: they
move to 0.5.2 ([post](https://www.ictdesign.dev/blog/2026/12/13/0-5-1-traces-power-sheets/)).

### Added
- Docs: a new article on the blog, *ICT design as code*, on why the physical layer needs
  infrastructure as code: how drawings and spreadsheets drift apart, what one model does to
  the speed and scale of design, the risks of design made entirely by generative AI, and why
  open formats (records and their JSON Schemas, TRACE, assembly lines, NetBox) matter for the
  tools built on the library. Its examples run as tests and show their drawings: a channel,
  a revision comparison and an OTDR trace checked against the design. *Articles* is a new
  blog category for posts like it, described in the contributing guide.
- Docs: the home page shows the approach and a gallery of twelve drawings made by the library,
  each linking to the page with the code that draws it, on white so they read in dark mode.
- Hyperlinks in drawings (#358). `Meta.href` links any shape, group or placed component to
  a web page, an email address or another page of the document (`#T-101`, named by the new
  `Drawing.anchor`); `draw.links` allows only `http`, `https`, `mailto` and `#anchor` links
  and raises `LinkError` for anything else. SVG wraps a linked part in `<a href>`; PDF puts a
  link annotation over it, with its title as the annotation's text, makes each page's anchor a
  named destination, leaves out links to anchors it doesn't have, and adds an outline of the
  pages with `pdf_pages(outline=True)`. Construction sets name each page by its sheet number,
  link every sheet index row to its sheet and open with an outline; `Project.url` links the
  designer in the title block; floor-plan section and elevation bubbles link to their sheets
  and keep the link through `fold`; reference sheet footers link to ictdesign.dev. Drawings
  with no links write the same bytes as before. New guide: *Put links in drawings and drawing
  sets*.
- Power drawings (#324, step 4). New `schematic.power` symbols: `Rectifier`, `PowerBus`,
  `BDFB` (battery distribution fuse bay), `StaticSwitch`, and `FMPTransmitter` and
  `FMPReceiver` for fault managed power (NEC Class 4), in the power symbol gallery.
  `schematic.models.from_dc_plant` draws a −48 V plant's single line from `power.dc`
  (rectifiers, bus and battery, BDFB, each fused feed with its conductor, load and far-end
  voltage), and `from_ups` a UPS one-line from `power.ups` (input, UPS and battery, static and
  maintenance bypasses, output panel and loads, with capacity, efficiency, heat and runtime).
  Problems the models find are drawn in red. The how-to guide on schematics shows both.
- Conductor ampacity and the NEC 2026 edition (#324, steps 1b and 2b). `power.ampacity`:
  NEC Table 310.16 for copper (and tinned copper) and aluminum (and copper-clad aluminum),
  18 AWG to 1000 kcmil, corrected for the room by Equation 310.15(B) and for conductors
  together by Table 310.15(C)(1), held to the terminations' column (110.14(C)), with 240.4(D)'s
  limits on small conductors' protection by edition, and `size_for` a load. `Circuit.check()`
  now names a conductor whose ampacity is under its protection or its load (NEC 240.4 and
  210.19(A)), and takes the NEC 2026 edition: 240.6(A)'s ratings as in 2023, and 14 AWG
  copper-clad aluminum added to 240.4(D). Data in `data/ampacity.toml`, each row with a
  source.
- Battery runtime and rack-scale UPS (#324, step 3). `power.batteries`: a maker's
  constant-power `DischargeTable` read on log-log axes, a `Battery` of strings and cells,
  `runtime_min` through the inverter's efficiency with temperature and end-of-life aging,
  `strings_for` a runtime with the 1.25 aging factor and a 10 % design margin, and a rough
  `energy_runtime_min`. `power.ups`: operating modes (standby, line-interactive, double
  conversion, eco) with their IEC 62040-3 classes, a modular `Ups` with N, N+1 or 2N
  redundancy and an efficiency curve, and `check()` of its load from watts, racks, PoE
  budgets or circuits: capacity in kW and kVA, utilization, input and heat, and battery
  runtime against a target. Data in `data/ups.toml`, each row with a source.
- Branch circuits and −48 V DC (#324, step 2). `power.circuits`: a `Feed` shaped as a NetBox
  power feed (voltage, amperage, phase, AC or DC, primary or redundant, max utilization, and
  NetBox's available power, with `to_netbox()`), `Load`s, and a `Circuit` whose `check()`
  gives the current, utilization, voltage drop and far-end voltage, and names a rating that
  isn't standard in NEC 240.6(A) (2023 or 2020), a load over the available power, more drop
  than NEC 210.19's 3 % advice, or a DC load below its lowest voltage. `protection_for` gives
  the standard rating for a continuous load (125 %), and `rack_feeds` puts a rack's planned
  draw on its A and B feeds. `power.dc`: a `Plant` of rectifiers (N, N+1, N+2) and a battery
  string, `feed()` worst case from end of discharge against ETSI EN 300 132-2's −40.5 to
  −57 V window, and `plant_check()`. Data in `data/circuits.toml`, each row with a source.
- Hybrid cables in catalogs (#315). A SKU row whose `text` or `part_number` joins its cable
  types with `+` becomes a hybrid (`Catalog.hybrids`), each unit checked; it gets a spec sheet
  with each unit drawn, a row per unit and the power conductors' resistance
  (`catalog.hybrid_rows`) and the fiber unit's performance, an index row with its units joined
  by `+`, and its own count in `ictdesign catalog`. A kit's items take
  `unit fiber, PART NUMBER`, and its parts list counts the hybrid by its part number.
  `Catalog.sku` finds an assembly, hybrid or kit by part number.
- Fiber color code reference sheet (#328): `fiber-color-code` shows TIA-598's twelve colors,
  the tracer stripes for positions 13 to 48, fiber 37 of a 144-fiber cable found by its
  tube's color and its own, and the premises jacket colors, from `cabling.splices` and
  `data/fiber_colors.toml`, with its data (positions 1 to 48, and jackets) as JSON, CSV and
  item data sheets.
- A blog post, *OTDR traces, read and checked against the design*, introducing
  `optical.otdr`: reading a `.sor` file, drawing it with the design, comparing it at two
  wavelengths and from both ends, finding the events again and reading a batch, with three
  drawings made by the library. The roadmap and the OTDR guide link to it, and `optical` comes
  off the list of packages without a post.
- Reference sheets (#328): `refsheets` draws ICT topics on one page from the library's models
  and data, for the docs, social posts and print. `refsheets.layout.ReferenceSheet` lays a
  drawing out with a title, lede, notes, a sources line, a mark for values still to be
  verified and a versioned footer, on `FORMATS` (square, portrait, wide, link card, Letter and
  A4, with social sizes exact in pixels); `check()` finds text too small to read on a format,
  and `svg`, `png`, `pdf` and `digest` write it the same way every time. Every sheet credits
  the library as ictdesign.dev with its version and carries a notice, by default `© <year>
  ictdesign.dev · CC BY 4.0` with the release's year (a sheet's `notice` and `license_url`
  override it), in the footer, the SVG's Dublin Core metadata and the PDF's document
  information. `LICENSE-sheets.md` licenses the generated sheets under CC BY 4.0, separately
  from the code. The first sheets: `rj45-pinouts` shows T568A and T568B with the pins
  10/100BASE-T, 1000BASE-T and each PoE alternative use; `connector-field-guide` draws LC,
  SC, SN, MPO, MMC, RJ45 and F at one scale with the facts their data rows cite and the
  housing colors (`parts.plugs.TONE_LABELS`); `poe-at-a-glance` charts each class's power at
  the PSE and at the device beside a table of the PSE types; `mpo-polarity` traces every fiber
  of methods A, B and C through its parts; `fiber-cables` compares the sizes of loose tube,
  flat ribbon and rollable ribbon cables by fiber count, with four drawn end on at one scale.
  Each sheet is pinned in `tests/test_refsheets.py` by its SVG digest on every format, a
  golden image and its values against the model. A new guide, *Make a reference sheet*,
  covers them.
- Data sheets for reference sheets (#328): every sheet carries the data it draws as
  `refsheets.data.DataTable`s, one per kind of item (pins, plugs, power classes and PSE types,
  polarity methods, cables), each item with a stable id and path (`poe-at-a-glance/class-4`),
  its values with units and its source. `ReferenceSheet.data_json` and `data_csv` write it,
  with the sheet's credit, notice, license and what is still to be verified, and
  `item_sheet` draws a one-page data sheet for one item, for print and PDF.
  `scripts/refsheet_data.py` publishes every sheet's JSON and CSV in the docs.
- Optical cables by construction (#328): `cabling.constructions` reads
  `data/fiber_constructions.toml`, twenty loose tube, flat ribbon and rollable ribbon cables
  from 72 to 6912 fibers from Corning, AFL and Prysmian data sheets, each with its outside
  diameter and, where given, its tubes or subunits. `fibers_per_mm2` gives each cable's
  density, and `cross_section` draws its end to scale with its tubes, ribbons or subunits in
  TIA-598 colors; `fits` finds where the worked-out layout doesn't fit the jacket.
- `cabling.polarity.polarity_drawing` draws a channel's lanes through its parts in their fiber
  colors, with ports, Tx and Rx at each end and a mark where each transmit lands;
  `stages` and `part_label` give what it draws, and `cabling.splices.color_sources` the
  sources of the fiber colors.
- `power.poe.allocated_w` gives what a PSE type allocates at a port for a class. A Type 1 PSE
  now allocates 15.4 W for Class 3, as 802.3af does, from Type 1 power (12.95 W at the
  device); `power.poe.port` had worked it out from 802.3bt's 13 W, giving 15.47 W.
- `copper.pinouts.pinout_drawing` takes several signals and PoE alternatives, a column each,
  and `copper.pinouts.sources` gives the sources of the rows a pinout draws.
- `ictdesign.__release_date__`, the release's date as the changelog gives it.
- `draw.pdf.pdf_pages(..., invariant=True)` writes a PDF without a creation date or random file
  id, so the same drawings give the same bytes, and `creator=` sets its Creator;
  `author`, `subject` and `keywords` fill its document information; `draw.svg_file(...,
  metadata=)` writes the file's `<metadata>`, as text or Dublin Core terms with a Creative
  Commons license.
- Hybrid cables, fiber and DC power pairs under one jacket (#315, #352), as feeds to remote
  radios, DAS remotes and small cells are built. `cabling.hybrids.Hybrid` holds the fiber as
  an ordinary `Assembly` and the power as conductors from `power.conductors`, an even count of
  each, bare at both ends; its line joins them with `+` (`2 × LC/UPC → 2 × LC/UPC, OS2 + 2 ×
  12 AWG Cu stranded, 30 m`), and so does its part number (`2LCU-2LCU-OS2+2X12AWGCUSTR-30M-B`).
  A twisted-pair or coax cable is its own assembly, and the error says so. `parse`,
  `describe`, `diagnose`, `from_part_number`, `spec`, `Hybrid.voltage_drop_v`, a fiber and a
  `power` cable for NetBox, and a `hybrid` record schema. `hybrid_drawing` draws one jacket
  breaking out at each end into the fiber's leg and its plugs and a leg for each power
  conductor, red and black for each pair. A channel follows the fiber (`unit fiber, <line>`);
  assembly lines and TRACE send a hybrid line here with a hint.
- Cross-connects and splice plans as text (#315). `cabling.patching` reads racks (as
  `spaces.rackbuild` writes them) then a line for each cable, `FP-A1 1-2 to FP-A2 1-2,
  lc-lc-duplex-om4-2m`, into a `connections.Plant` whose checks point at the line and end;
  `CrossConnect.drawing` routes it with `crossconnect.cross_connect`. `cabling.splicing` reads
  a closure's cables and splitters then a line for each run of splices, `F1 1-12 to F2 1-12`,
  `F1 13 to SP1 in`, into a `splices.SplicePlan`. Both have `parse`, `describe` and
  `diagnose`; a guide section each and a post.
- Conductors (#324, step 1). `power.conductors` keeps the library's one table of conductor
  data, `data/conductors.toml`: AWG 40 to 4/0, 250 to 1000 kcmil and IEC 60228 metric sizes,
  in copper, tinned copper, aluminum, copper-clad aluminum and copper-clad steel, each row
  with its source. `size()` reads sizes as drawings write them (`"#4/0"`, `"250 MCM"`,
  `"1,5 mm2"`); `conductor()` takes a stable slug (`"16awg-cu-stranded"`) or text
  (`"16 AWG Cu"`) and gives the area, material code and DC resistance at 20 °C (2 % more for
  concentric stranding; the metric maxima by class). `resistance_ohm`, `loop_ohm`,
  `voltage_drop_v` and `size_for_drop` work out a run. `copper.poe`, `power.poe` and
  `spaces.bonding` now read their sizes and resistances from it: the `[[gauge]]` rows leave
  `poe.toml` and the `[[conductor]]` rows leave `bonding.toml`.
- Community and policy files: a Code of Conduct (Contributor Covenant 2.1), a security policy
  that takes reports through GitHub private vulnerability reporting, a support page, issue
  forms for bugs, reference data and features, and a pull request checklist. The NOTICE now
  points to the MIT License text for the ezdxf hatch patterns, bundled as
  `data/LICENSE-ezdxf.txt`, and the package metadata lists it and the DejaVu font license as
  license files, with a changelog link and the *Developers* audience.
- Channels and racks as text (#315). `cabling.chain` reads a channel from a line per item
  (`equipment Switch, 2 × LC/UPC`, an assembly's line, part number or slug, `part
  lc-adapter, panel AD02-35`, `bulk Horizontal, Cat6A, 85 m`), writes it back with
  `describe`, and builds it item by item with `Chain`, `Port`, `Join` and `Run`.
  `spaces.rackbuild` does the same for a rack (`rack A01, generic-cabinet-42u-600x1070`, then
  `U40 SW-A01-1, switch-48-1u`), with `RackBuild` and `Mount`. Both refuse what
  `Channel.problems` and `racks.check` find, and `diagnose` lists every problem with the line
  it is about, a span and a hint, as for assembly lines. Catalog kits take a `text` field. A
  new guide, *Write cabling and racks as text*, covers all three forms. The three forms share
  one tokenizer and error, `ictdesign.lines` (`LineError`, of which `cabling.build.BuildError`
  is now another name).
- Channel charts for DWDM planning. `optical.grid.plan_drawing` charts a channel plan across
  the spectrum, over the flexible grid's 6.25 GHz steps, with frequency and wavelength
  scales, hatching the spectrum two slots share and drawing a slot past the band in red.
  `optical.filters.passband_drawing` charts a chain of filter passes against one pass and
  the signal, with the chain's 3 dB width marked, in red when it is too narrow.
  `network.roadm.path_drawing` adds a distance scale and, for an amplified path, a chart of
  the OSNR after each amplifier, with `osnr_required_db` to draw a transceiver's
  requirement and the margin. The *Check a wavelength across a ROADM network* guide shows
  all three, five drawings where it had none.
- Every code block in a blog post or how-to guide that draws something now shows its
  drawing, right after the block, made by running the block. `scripts/docs_outputs.py` runs
  each page's examples as a reader would and writes the images that `<!-- output: d as
  name.svg -->` markers name. A test fails when an image is stale or a block draws without
  showing it. 43 blocks across 11 posts and 11 guides now show their drawing, 39 of them
  with a new image, including the four in *Cable assemblies in one line of text*.
- `optical.otdr`: a reader for OTDR trace files, built as a library for scripts and pipelines
  (#153). `read()` takes a path, bytes or a binary file and gives a frozen `Trace` with its
  events, instrument and samples (an `array('H')`, in dB and meters on demand);
  `read_many()` reads a batch in one process or several and can return failures as values;
  `to_dict()` and `to_json()` give versioned, deterministic JSON. Damaged input only ever
  raises `OtdrError`, naming the block and byte. The reader knows no byte layout itself: it
  walks the clean-room field table `data/sor.toml` (or a table of your own, through
  `Layout.from_toml()`), and reads all 11 public samples the table lists, with each event's
  comment and every kind its code matches. `scripts/fetch_otdr_samples.py` downloads those
  samples for the tests, and `scripts/bench_otdr.py` measures the reader against the issue's
  performance targets.
- `optical.otdr.write()` writes a trace back to a `.sor` file (#154): byte for byte when
  nothing changed (all 11 public samples), and re-encoded from the field table, with the
  directory and checksum worked out again, when something did. `synthesize()` makes a
  license-clean trace from a list of `SyntheticEvent`s (backscatter, steps, Fresnel peaks,
  the fiber end, noise), and `synthetic()` from a designed channel through
  `testing.otdr_events()`, with `extra`, `omit` and `length_m` to plant faults; the same seed
  gives the same bytes. 50 synthetic fixtures, clean and with planted faults, are in
  `tests/data/otdr/synthetic/` (`scripts/make_otdr_fixtures.py`). `Trace.fields` and the new
  `Trace.records` now hold the values as written; vendor quirks correct only the trace's
  attributes and events.
- `optical.otdr.compare()` accepts an installed link from its traces (#155): each event
  `testing.otdr_events()` designs is paired with the nearest measured one and checked against
  its loss and reflectance limits, and extra events, missing events, sections that attenuate
  too much and a fiber that ends short or long are reported as `Problem`s (kind, message,
  position, refs, severity, after #128). The trace from the other end (`b_to_a`) averages
  each event's loss over both directions; a trace at a second wavelength (`other`) tells a
  bend from a splice. `ictutils otdr` runs it from the command line, and the new
  [OTDR acceptance guide](https://www.ictdesign.dev/howto/otdr-acceptance/) walks through it.
- `optical.otdr.analyze()` finds a trace's events in its samples, the same way whoever made
  the file: steps and reflections from least-squares windows either side of a gap as wide as
  the instrument smears a step, each event's loss fitted by least squares (LSA) over the
  whole sections either side, each section's attenuation, reflectance from the peak's
  height over the backscatter, and the end of the fiber. Thresholds come from the file, or
  are given. `Analysis.apply()` puts the events in a trace for `compare()` and `draw`, and
  `ictutils otdr --analyze` uses them. On the public samples it reads the lowDR splice as
  0.558 dB (the instrument: 0.557) and its end as 22.79 dB (22.82).
- `optical.otdr.draw`: OTDR traces as drawings (#158). `trace_drawing()` draws the curve
  (thinned to keep reflections), event markers, the event table, a second trace over it (the
  other direction, mirrored to the A end, or before and after), the designed events from
  `testing.otdr_events()`, a distance window to zoom to, and pass or fail against `Limits`,
  as one `Drawing` for SVG, PDF and DXF. `check()` gives the same pass or fail as values.
  `plot()` draws on a matplotlib `Axes` for notebooks and PNG, with the new `plot` extra
  (`pip install ictdesign[plot]`).
- Data: `sor.toml`, the byte layout of OTDR trace files (SR-4731 versions 1 and 2) read by the
  `optical.otdr` reader (#153). Each row gives its source, the sample files that back
  it and a status (confirmed, provisional or disputed); vendor quirks, the checksum and the
  sample-to-distance formulas are rows too. Written clean room; the contributing guide now
  states the rules.
- TRACE detail sheets (#53). `cabling.details` draws, on the splice diagram's two-column
  layout and not to scale, a dense device's port-patch map (`port_patch`, rule V-2), a
  breakout's lit and dark positions (`breakout_detail`) and a splice-to-patch cassette, a
  panel whose rear port is a `splice`, with its splices apart from its mated front pairs
  (`cassette_detail`, rule V-3). `rack_set` puts the details a rack sheet calls for on T-501
  and after, ahead of the path traces. A new guide, *Draw TRACE detail sheets*, uses a second
  sample record, `row-b.trace.json`, and offers its drawing set to download.
- Loss so far on the TRACE path trace (#53). Each `Hop` of `Trace.path` carries the splices
  so far and `loss_db`, from the ANSI/TIA-568.3 maxima (cabled fiber at 850 or 1310 nm, or
  `wavelength_nm`; 0.75 dB a mated pair; 0.3 dB a splice). A cassette counts a mated pair and
  a splice. `path_drawing` gives both where they grow, and its description the total.
- The TRACE drawing set as one PDF. `cabling.racksheet.rack_set` puts a rack sheet into a
  whole `SheetSet`: a cover sheet and sheet index, the rack sheet on T-201 at the largest
  standard scale that fits the paper (from 1:5 to 1:100), with what it breaks and the devices
  that need a detail sheet in its notes, a path trace of every channel that starts on
  equipment on T-501 and after (NTS, six to a sheet), and the patching schedule on T-601 and
  after. `.pdf()` writes it all as one file. The *Draw a TRACE rack sheet* guide now writes
  the whole set, and offers the row A set to download (`row-a-rack-sheet.pdf`).
- Breakouts with different plugs on their legs (#315). `Assembly.b_mixed` lists end B's
  groups (`Plugs(count, end)`), and `Assembly.ends(side)` gives each connector's plug. Lines
  write them with `+` (`MPO-8/APC/pinned → 4 × LC/UPC + 4 × SC/UPC, ...`), and so do part
  numbers (`MPO8AM-4LCU+4SCU-OS2-5M-A-L0.5`). Drawings draw each leg with its plug, catalog
  checks and performance rows cover every plug, and a `Plant` checks each port against its
  own leg's plug. A `Channel` refuses one, since it follows a single leg. The builder takes
  several `Plug`s after a `Fanout`, each with its count.
- An assembly's line goes wherever the assembly does (#315). A TRACE connection's
  `assembly` takes a line or a part number as well as a generic slug, and `build.resolve`
  reads any of the three. `Cable.to_netbox` keeps the line in the custom field
  `ictdesign_assembly` (`build.NETBOX_FIELD`), since NetBox has no field for a plug's polish
  or pins; create it as a text field on `dcim.cable` before loading. `assembly_drawing`
  starts its description with the line and gives the cable a `Meta` with the line and part
  number. A post, *Cable assemblies in one line of text*, introduces lines.
- Cable assemblies from one line of text (#315). The new `cabling.build` reads
  `MPO-8/APC/pinned → 8 × LC/UPC, OS2, 5 m, type A, legs 0.5 m` into an `Assembly` with its
  part number (`parse`) and writes the canonical line back (`describe`), for duplex cords,
  trunks, breakouts, conversion cords and copper. ASCII works on input (`->`, `x`); colors take
  TIA-598 names and are stored as hex. A line that is wrong raises `BuildError`, which points
  at the words and gives the fix; `diagnose` lists every problem. `Build`, `Plug`, `Cable` and
  `Fanout` make the same assembly element by element, as a `Schematic` is drawn. Catalog rows
  take a `text` line beside a part number or fields, and the catalog guide has a section on
  lines.
- Parts that change state (#307): link lights, power LEDs, buttons, transceivers seated or
  empty. `Meta` has a `state` and a `state_label`, and a style named `"<style>:<state>"`
  gives its shapes their look in that state, in every output. `Style` has `visible` (False
  leaves its shapes out, or writes them hidden in SVG) and `animation` (`"blink"`,
  `"blink-fast"`, `"pulse"`). SVG writes the state as `data-state` and `data-state-label`
  and adds its words to the part's title, so it is never told by color alone; a component
  placed in a state is drawn in place. The new `draw.states` has `state_css`, a stylesheet
  with every state's look and animation for a page to show another state by changing
  `data-state` alone (served as a file, under a strict CSP, and still for reduced motion),
  `with_states` to set parts' states by id for a still drawing, `state_styles` and
  `animations`. A how-to guide, *Draw equipment for a live page*, and
  `examples/live/equipment.py` show them.
- Ports as connection points (#308). An `Anchor` marks where a plug or cord connects to a
  part (position, the direction a plug leaves it, connector by NetBox port type, gender,
  `accepts` and duplex polarity) and a `Slot` where a part goes (a cage or rack unit, with
  the kinds it takes). They go in a part's items like shapes and draw nothing; SVG writes
  them as data (`data-anchor`, `data-slot`, ...) for a page. The new `draw.anchors` lists
  them in drawing coordinates by `"<part id>:<name>"` (`anchors`, `slots`, `find`) and
  checks a proposed connection or placement (`check_connection`: connector, APC against UPC,
  two of one gender, polarity A meeting A; `check_fit`), with a reason for each problem.
  Dragging, snapping and tracking what is connected stay in the apps.
- Curved cords (#309). A `Curve` shape, a smooth path of cubic Bézier pieces, in every
  output: SVG and PDF draw it as it is, PNG through short lines within a tolerance, DXF as a
  spline with the same control points, and a cropped view cuts it as a line. The new
  `draw.cords` routes a cord for a front-of-rack view: `cord(a, b, via, length_mm=,
  bend_radius_mm=)` leaves each end the way its plug does (an anchor, or a point and
  direction), runs through the points it is dressed through with each turn rounded, hangs
  its slack until it is the cord's length, and reports a route longer than the cord or a
  bend tighter than its minimum. `examples/live/equipment.py` patches a rack with catalog
  cords.
- Screens and partial redraws (#310). The new `draw.screens` shows a drawing of its own in a
  box on a part (`screen`: fitted or stretched, clipped, its styles and components renamed
  under the screen's id), and sets lines of readings to fit a display (`screen_text`).
  `draw.to_svg_fragment` writes one part, by its `Meta` id, exactly as `to_svg` writes it in
  the whole drawing (same transforms, classes and clip ids), for a page to swap with HTMX;
  `wrap=True` puts it in an `<svg>` so it parses as SVG. `interactive.js` sets up a part
  swapped into a drawing it already set up. Checked with HTMX 2.0.11 in Chromium.
- Animated SVG files. `svg_file(animate=True)` writes the parts' state looks and animations
  (`state_css`) into the file, so a link light blinks where the SVG is shown as an image.
  The new `draw.svg_frames` puts several drawings in one SVG and shows them in turn with CSS
  alone (a module seated, then its link up), each frame for its own time (`frame_s`), and
  shows one still frame (`still=`, the last by default) to a viewer that prefers reduced
  motion. Its options are keyword-only, and it raises `draw.svg.FrameError` (an
  `ICTDesignError`) for frames it can't animate. `examples/live/equipment.py` draws its
  equipment as animations too, and a post, *Live equipment drawings*, shows them with screen
  recordings of the HTMX swaps.
- Blog post titles stay in sentence case: the rule is in the contributing guide, and
  `tests/test_blog_titles.py` checks it.

### Changed
- Fiber cable cross-sections are closer to the cables (#328): rollable ribbon subunits fill
  the core with their fibers spread over them, `cabling.constructions.unit_fill_mm` gives
  their size, flat ribbons are drawn fiber by fiber in their colors, and every tube and
  subunit is outlined so a white one shows.
- The optical package page and the README module table list `optical.otdr`, which they
  had left out since the module came back to main.
- `AGENTS.md` now tells agents never to put private claude.ai links in commits, pull
  requests, issues or repo files.
- Clearer drawings in the posts and guides. `spaces.rack_views` writes its clearance note at
  the size of the view titles, in the space beside the plan, rather than small in a corner.
  The planning guide's test fit outlines racks only when the fit fails, as `fit.passes`
  says, not for the row-alignment warnings it passes with. The 0.5 post draws rack AD02
  from its own code block, with each device's ports, and says why the unplaced server isn't
  drawn. The data hall design post and the floor plan guide no longer show a second,
  near-identical copy of the cabinet views under the one their code draws.
- A `power` package, the start of #324 (PoE, DC, UPS and fault managed power). The PoE
  calculations move into `power.poe`: `port()`, `budget()`, `bundle()`, `max_bundle()`,
  `nec_ampacity_a()`, `derated_horizontal_m()`, `conductor_resistance_ohm()`,
  `pse_power_w()` and their results. The endpoints they work on stay in `copper.poe`: PSE
  types, power classes, `Port` and `Switch`. Every moved name still imports from
  `copper.poe`, so existing code keeps working; `schematic.models.from_poe` takes a
  `power.poe.BudgetResult`, as before.
- The documentation's address is https://www.ictdesign.dev: the site's `site_url`, the README,
  the package's Documentation link, the examples index and docstring links. The JSON Schemas'
  `$id`s stay at `https://ictdesign.dev/...`: they're identifiers, the bare domain redirects
  to `www`, and schema 1 stays schema 1.
- The roadmap is renumbered after the work that landed (#299): 0.5.1 carries the OTDR
  package, power, reference sheets and text formats, and the `Problem` type, keyword-only
  quantities, units in names and the MCP server (#128, #285, #129, #58) move to 0.5.2.

- The posts and roadmap say what came in 0.5.1: the OTDR, live equipment and 0.4 posts no
  longer point to a later release, and the 0.5 post's plan is updated.

### Fixed
- Face views in assembly and plug catalog drawings are labeled "End A face view, 3× zoom"
  instead of "End A face ×3", which read like a count (#352). `assemblies.draw_faces`,
  `draw_lane_map` and `zoom_label` draw them for assemblies and hybrids alike.
- Reference sheets show their drawing again in SVG and PDF (#350). Five of six (all but
  PoE at a glance) put their body on layer "0", which stacked under the page's background;
  the page now declares layer "0" over it. The PDF writer also takes `fill="none"` as the SVG
  and PNG writers do, which stopped the two fiber sheets' PDFs. The how-to's sheet images and
  the pinned digests are redrawn.
- `optical.otdr` on long-haul traces (#153, #155), found with two real 100 and 150 km traces:
  - `analyze()` weighs each sample by its local noise, so the quiet near end of a long fiber
    sets the lines and the noisy far end doesn't bend them; takes the surest step first, so a
    window that takes in a neighbor's step isn't reported as an event of its own; measures
    how far the pulse smears a step with lines that stop short of the neighboring events; and
    takes a rise as a reflection only when it lasts half a pulse, so noise spikes near the
    noise floor aren't reported as reflective events. On a 150 km trace with a 20 us pulse it
    now finds every splice, where it found one 4 dB event.
  - `data/sor.toml` has two provisional quirks for the instrument that wrote those traces
    (mainframe `OR-*`, no supplier): `or-samples-wrap` unwraps samples stored modulo 65536,
    which drew as dips to -65 dB near the start, and `or-end-not-coded` makes the last event
    the end of the fiber when no event is coded so and its loss passes the file's
    end-of-fiber threshold, as VeEX Fiberizer reads it. A `[[quirk]]` can now `unwrap` a
    sample array or give the `last_event` a kind; `quirks=False` reads the file as stored.
  - `synthesize(noise_floor_db=...)` draws a long fiber: the receiver's noise is added to the
    power, so it widens as the curve falls towards it, and each step falls over one pulse.
- PNG output draws nothing for a `"none"` fill or stroke, as SVG does, where it raised.
- `otdr.synthetic()` names the instrument maker `ictdesign.dev`, not the old name `ictdesigntools`,
  so the heading of an OTDR drawing of a synthetic trace shows the current name. The 50
  committed synthetic fixtures are rewritten to match.
- `optical.otdr.Event.is_reflective` follows the event's code (non-reflective, reflective)
  when the field table names it, and no longer counts the 0 dB a file writes for a
  non-reflective event as a reflection.
- `optical.otdr.draw`: every annotation resolves when the code runs, so
  `inspect.signature()` and documentation tools can read `trace_drawing()`, `plot()` and
  `check()` (they raised `NameError` on `testing`).
- The 0.4 progress post links the 3D topology milestone as 0.7, its number since the 0.5
  renumbering (#299).
- Two lines of the roadmap that began with an issue number (`#132),`, `#289.`) rendered as
  headings; they're rewrapped, and `tests/test_markdown_lines.py` catches the next one.
- `interactive.js` also sets up drawings and parts swapped in by htmx 4, which fires
  `htmx:after:process` where htmx 2 fired `htmx:load`; before, a part swapped in by htmx 4
  lost its tooltip title and keyboard setup.
<!-- --8<-- [end:v0-5-1] -->

## 0.5.0 (2026-12-12)

<!-- --8<-- [start:v0-5-0] -->
The library is renamed `ictdesign`. Nothing else in the API changes, and every file saved by
0.4 still reads ([post](https://www.ictdesign.dev/blog/2026/12/12/0-5-ictdesign/)).

### Changed
- The library is renamed from `ictdesigntools` to `ictdesign`: `pip install ictdesign` and
  `from ictdesign... import ...`. The repository moves to `eronlloyd/ictdesign`, and the
  command is still `ictutils` (or `python -m ictdesign`). Nothing is published under the old
  name any more: change `ictdesigntools` to `ictdesign` in requirements and imports.
- The documentation moves from docs.ictdesign.tools to https://ictdesign.dev, and so do the
  JSON Schemas' `$id`s (`https://ictdesign.dev/schemas/rack-1.schema.json`, ...).
- Records, stored drawings and capacity plans are written with the new prefix
  (`ictdesign.rack`, `ictdesign.drawing`, `ictdesign.capacity/1`, an SVG's
  `ictdesign-model` metadata), and files written by 0.4 and earlier, with `ictdesigntools.`,
  still read. The shipped JSON Schemas accept either `format`. Files written now can't be read
  by 0.4. `tests/data/ictdesigntools-0.4.1` holds one file of each kind written by the
  real 0.4.1 from PyPI, and `tests/test_rename.py` reads them all (#302).
- The NetBox round trip runs one generation on pull requests instead of ten (#303).
  `tests/test_netbox_roundtrip.py` has a case per generation, marked `netbox` and deselected
  unless `pytest --netbox=one` (Vera Rubin NVL72, the largest build with all three fabrics) or
  `--netbox=all` asks for them. Pull requests that touch the data model, serialization or
  public API run the one. Nightly runs, `release-*` pull requests and the Release workflow
  run all ten, and a release won't publish until they pass.
- The milestones after 0.5 are renumbered: 0.4.2, 0.4.3 and 0.4.4 become 0.5.1 (the MCP
  server), 0.5.2 (OTDR files) and 0.5.3, IFC moves to 0.6 and 3D topologies to 0.7 (#299).
<!-- --8<-- [end:v0-5-0] -->

## 0.4.1 (2026-12-12)

<!-- --8<-- [start:v0-4-1] -->
The first API maintenance release after *Connections*, toward an API that agents can use
as well as people (#289).

### Added
- Closed sets of values as `Literal` types (#283), so type checkers, editors, agents and the
  JSON Schemas see the values a field takes: `spaces.racks` `Face`, `Airflow`, `FormFactor`,
  `RailWidthIn`; `cabling.assemblies` `Polish`, `Pins`, `Polarity`; `cabling.connections`
  `Side`, `CableStatus`; `cabling.splices` `SpliceKind`; `draw.shapes` `ArrowEnds`;
  `pathways.conduit` `SubductKind`; `optical.testing` `EventKind`; and each `Problem`'s
  `kind`. The tuples of values (`FACES`, `POLISHES`, …) are made from the types and stay.
  `serialize` reads a `Literal` field's values as its schema enum and checks them when
  reading, naming the field: `devices[0].face: expected one of 'front', 'rear', got 'top'.`
  The shipped schemas are unchanged. A splice's `kind` read from a record is now checked too.
- Type checking in CI (#282). mypy runs on every pull request through
  `scripts/typecheck.py`, against `scripts/mypy_baseline.txt`: the 706 errors in code written
  before the check, counted file by file. A new error fails CI, and so does a fixed one until
  the baseline is lowered, so the count only shrinks. The coding standard says how.
- `geometry.plan` (#288): `Box`, `Point`, `bounding_box`, `boxes_overlap` and `grow_box`, the
  plan geometry that `spaces.floor`, `spaces.hall` and `spaces.routes` lay out with, public
  instead of private to `spaces.floor`. `draw.route.crosses` (was `_crosses`) tells whether a
  run passes through a box, for `cabling.racksheet`. A test now fails when a module imports a
  private name from another package.
- One base class for the library's errors (#284): `ictdesigntools.errors.ICTDesignError`, a
  `ValueError`, also importable as `ictdesigntools.ICTDesignError`. All 31 error classes
  (`FillError`, `FiberError`, `OtdrError`, `SerializationError` and the rest) now derive from
  it, so `except ICTDesignError` catches everything the library rejects, and `except
  ValueError` and each module's own error work as before.

### Fixed
- Type errors in `pathways`, `copper` and `network` (#282): a data row without the
  quantity a calculation needs now raises `DataError` naming the row (new `data.required`)
  instead of failing later on `None`, and the mypy baseline drops from 628 to 605.
- `serialize` refuses `NaN`, `Infinity` and `-Infinity` when reading (#287), as it already did
  when writing: `loads` names the token, and `from_dict` names the field that holds one
  (`power_budget_w: expected a finite number, got nan.`).
- `to_svg` quotes the `class` and `data-hatch` attributes with `quoteattr`, so a value with a
  double quote can no longer end the attribute early (#286).
<!-- --8<-- [end:v0-4-1] -->

## 0.4.0 (2026-12-11)

<!-- --8<-- [start:v0-4-0] -->
The *Connections* milestone: see the [release post](https://www.ictdesign.dev/blog/2026/12/11/0-4-connections/).

### Added
- GPU clusters built in NetBox, down to every port (#194). `network.netbox.superpod_build`
  puts every link of a generation's compute, converged Ethernet and out-of-band fabrics on a
  named interface, as NVIDIA assigns them, with a transceiver of the link's optic in each
  cabled cage; `to_netbox` exports it in bulk-import order and `counts` gives what a round
  trip should find. Device types now carry interface templates (`InterfaceTemplate`, with
  transceiver cages as module bays), and `data/racks.toml` gains the DGX and HGX systems,
  the GB200, GB300 and Vera Rubin compute trays, Quantum-2 and Quantum-X800 switches, the
  Spectrum SN5600 and SN2201, the UFM appliance, and Helios's tray and switch (provisional).
  `scripts/netbox_roundtrip.py` loads each generation into a live NetBox and compares; a
  nightly workflow runs it for every generation.
- TRACE rack sheets (#52): `cabling.racksheet.rack_sheet` draws racks front and rear from a
  TRACE record, to scale, with a gutter beside each rack and a bus over (or under) the row,
  stubs on lanes of their own, left-edge track packing in gutters and buses, exits ordered by
  the far end's height, at most 2 turns within a rack and 4 between racks, white casing where
  lines cross (or broken under-lines for DXF), color by plane, dash by media and weight by
  strand class, badges with each connection's specification and jacket color in words, net
  flags with TIA-606 identifiers for front-to-rear and out-of-view ends, unit numbers on both
  rails, port banks, IC and XC panel roles, a graphic scale and notes. `RackSheet.problems`
  checks for lines over equipment, the turn budget and track overflow; `details` names the
  devices that need a port-patch detail sheet; `table()` and `schedule_csv()` give the
  sheet's patching schedule. A new how-to guide, *Draw a TRACE rack sheet*, shows it.
  A short rack identifier that matches two racks is refused; options after `racks` are
  keyword-only. `cabling.crossconnect.cross_connect` stays for drawings from a `Plant`
  without a record.
- Model records (#41). Racks, rack types, device types, port templates, splice plans,
  assemblies, cables, network topologies and planning graphs have `to_dict()` and
  `from_dict()`, and `ictdesigntools.serialize` saves and loads any of them as JSON. Each
  record starts with `format` and `schema`, so a reader knows the model and migrates an older
  layout; fields keep their NetBox names and defaults are left out. Bad data raises
  `SerializationError`, naming the field by its path (`devices[1].device_type.u_height`).
  Each model's JSON Schema (`json_schema`, `schema_file`) ships in the package and on the docs
  site. See [model records](https://www.ictdesign.dev/standards/records/).
- NetBox payloads (#41). `DeviceType.to_netbox()` gives the manufacturer, device type and its
  rear and front port templates with NetBox 4.5 port mappings; `PortTemplate.to_netbox()` and
  `Cable.to_netbox()` give port templates and a cable with its terminations and profile.
- `NETBOX_CABLE_PROFILES` and `Profile.netbox` (#123): the slug when NetBox has the profile,
  else `None`, so exports never send one NetBox refuses.
- Storage, in-band and out-of-band fabrics for the DGX SuperPOD (#190). The new
  `network.frontend` builds the converged Ethernet fabric (compute, storage and management
  leaves under spines, uplinks shared by weighted ECMP) and the out-of-band network (a 1 GbE
  switch per rack under OOB spines). `superpod_ethernet` and `superpod_oob` build them for
  GB300 NVL72, Vera Rubin NVL72 and Rubin NVL8 from new keys in `data/superpods.toml`, which
  the tests check against each reference architecture's Table 4. DGX Rubin NVL8's compute
  fabric is now one plane, as its Table 4 gives it, and no longer provisional.
- IEC names for fiber categories (#65). Every row of `data/fibers.toml` but G.651.1 gives its
  name in IEC 60793-2-50 or IEC 60793-2-10 (`B-652.D`, `A1-OM4`) and the name the IEC used
  before (`B1.3`, `A1a.3`), and `optical.media.fiber()` finds a category by either.
- `Channel.loss(fiber=...)` (#65) budgets a channel's fiber with a category's own maximum
  attenuation at the wavelength (`fiber="G.652.D"`, `"OM4"`) instead of the ANSI/TIA-568.3
  cabled maximum, and refuses a category whose mode doesn't match the cable.
- Return loss along a channel (#66). Each fiber part in `data/joins.toml` gives the least
  return loss of its mated pairs (ANSI/TIA-568.3 Annex A: 20 dB multimode, 40 dB single-mode
  UPC, 60 dB APC) and of itself (a splitter body, a fusion splice), with a source.
  `Channel.reflections()` lists them along one fiber path, by the polish of the plugs that
  meet each part, and `Channel.return_loss_db()` combines them.
- API consistency (#240). `Arc`, `Line` and `Text` take a `title`; `Dim` takes `style`, `title`,
  `meta` and `size` (its text height, the drawing's `font` when not set); `Earth` takes `style`
  (its stroke and width), `title` and `meta`. A named style gives a `Dim` its lines' stroke,
  width and dash and its text's color.
- Native arcs and clip paths (#240). `Group` has a `clip` box. SVG writes a `<clipPath>`, PDF a
  clip path and PNG a mask, so each clips the shapes as drawn; DXF cuts the geometry. SVG writes
  arcs and circles as `A` commands, and PNG picks the number of steps for an arc from its size
  on the page, so large circles stay round and small ones take fewer points.
- `draw.lower` (#240), the first step of the lowering pass: `lower()` turns a drawing into
  four primitives (`PathOp`, `TextOp`, `ClipOp` and `GroupOp`) with styles, dash patterns,
  hatch strokes and text baselines worked out once, and paths that keep arcs as arcs. No
  output uses it yet; the next steps move PNG, PDF and SVG onto it.
- One drawing font (#239). Every output sets text in DejaVu Sans 2.37, which now comes with
  the package (`draw.text.FONT_FILE`, about 740 kB): the SVG names it first, PDFs embed it (so
  `⌀` and other symbols print instead of a box) and PNGs draw with it. `draw.text` reads its
  widths from the font itself, so labels fitted there fit in every output; `has_glyph` says
  whether the font draws a character.
- Multi-line `Text` (#239): a newline starts a new line, `line_spacing` (1.2 by default) times
  the size below, and `valign` places the lines by the top of the capitals, the middle, the
  last baseline or the first. Every output sets text on the same baselines
  (`draw.text.baselines`); DXF writes several lines as MTEXT.
- Hatches in every output (#237). A `Style(hatch=Hatch("ANSI31"))` on a `Rect`, `Circle` or
  `Polygon` is drawn in SVG, PDF and PNG as strokes over the fill, lined up with the native
  HATCH that DXF writes: ANSI31 to ANSI38, AR-CONC, AR-SAND, DOTS, EARTH, GRAVEL and NET, from
  the new `data/hatches.toml` (AutoCAD's metric definitions, as ezdxf publishes them), at the
  hatch's scale and angle and in its AutoCAD color. `draw.hatches()` lists them.
- Line types (#238). `Style(linetype="CENTER")` draws a line in a named line type in every
  output: CONTINUOUS, DASHED, HIDDEN, DASHEDSPACED, CENTER, PHANTOM, DOT, DASHDOT, BORDER and
  DIVIDE, by their AutoCAD names and to ISO 128-2 proportions (dashes 12 and long dashes 24 times
  the line's width, gaps 3 times), from the new `data/linetypes.toml`. SVG and PDF get dash
  arrays, PNG cuts the line, and DXF defines the line types to ISO proportions and scales each
  line by its width (`ltscale`). `draw.linetypes()` lists them and `linetype_pattern()` gives
  one. `dash=True` keeps the library's own short dash in SVG, PDF and PNG; in DXF it is now the
  ISO DASHED scaled to the drawing's line width.
- Visual regression tests for the drawing engine (#236): ten reference drawings drawn as PNG and
  compared with golden images under a pixel tolerance, with an overlay of what changed when one
  fails. `ICTDESIGNTOOLS_UPDATE_GOLDEN=1` regenerates them ([contributing](https://www.ictdesign.dev/contributing/#visual-tests)).
- TRACE 1.0 (draft), the library's standard for documenting rack connections (#49), in a new
  *Standards* section of the docs: the record, TIA-606 identifiers, five views (row bedsheet,
  rack sheet, detail sheets, path trace, patching schedule), equipment, corridors, routing,
  encoding, bundles and net flags, polarity, sheets, and which rules the library checks.
- TRACE records (#49, #41). `cabling.trace` reads and writes the record a TRACE set is drawn
  from, as TOML for people or JSON for programs (`load`, `loads`, `dumps`, `save`), with a JSON
  Schema (`schema()`, published as `docs/standards/trace-1.0.schema.json`). A record holds
  planes, its own device types, racks by TIA-606 identifier and every connection by port.
  `Trace.problems` checks it against the TRACE rules, each problem naming its rule, including
  duplex channels where transmit doesn't meet receive; `identifier` and `label` give TIA-606
  labels; `schedule` and `schedule_csv` the patching schedule; `path` a channel's hops with
  the connection count, and `path_drawing` its path trace sheet; `plane_colors` assigns plane
  colors from Okabe and Ito's palette; `rack_list` and `plant` the library's own models.
  A blog post introduces TRACE, drawn by `examples/blog/trace.py`.
- A stress-test harness for the planning tool, `scripts/planning_stress.py`: eleven synthetic
  cases from one B200 SU to a GB200 build past the reference fabric, each composed, test fit,
  drawn and run through N−1, with tool checks (invariants that must hold for any case), a
  design grade from A to F, and `results.json` and `report.md`.
- Construction-document sheets (#55). `draw.sheets` puts drawings on sheets as a set:
  ISO A, ANSI and ARCH paper with a bordered frame and zone references; standard metric and
  imperial scales only (`scale`, `fit_scale`) and a graphic scale; `View`s that fold a drawing
  onto the sheet at its scale, keeping its look in sheet millimeters, cropped (lines and
  outlines cut at the edge) and with annotative text; a title block in the NCS Uniform
  Drawing System's order with RCDD and PE stamp zones and a revision block from
  `draw.store.Revision`; UDS sheet numbers (`sheet_number`, `parse_number`) and set order; a
  cover sheet with the sheet index, "sheet n of N", notes, legends and `Table`s that split
  across columns; `SheetSet.check` for malformed, repeated or out-of-order numbers, views that
  don't fit their scale, and text and lines too small to print; and `SheetSet.pdf` for the
  whole set. `examples/sheets/h100_su.py` draws a 23-sheet Division 27 set for one NVIDIA
  DGX H100 scalable unit in a fictional colocation hall, its fiber cabling after Corning's H100
  Cabling Guide (AEN185) with Corning and NVIDIA part numbers, with a how-to guide and a blog post,
  the first in the blog's new *Research* category (see the contributing guide).
- Storing drawings. `draw.store` saves a drawing's model (shapes, groups, components, styles,
  layers and `Meta`) as canonical JSON (`save`, `dumps`) and loads it back exactly (`load`,
  `loads`): keys sorted, numbers rounded to a millionth, defaults left out, components written
  once, so the same drawing always gives the same bytes and SHA-256 (`content_hash`). A file
  carries a format name, a schema version (older schemas are migrated, newer refused), the
  library version, the hash and a `Revision` (name, issued, by, note, parent hash). A `.svg`
  keeps the model inside it (`svg_with_model`), so an issued SVG can be compared shape by
  shape later. `draw.diff.compare` reads stored files, and `DrawingDiff.log()` gives the
  change log as plain data for a register or JSON. Label ownership and tolerance rounding in
  `draw.diff` are now deterministic, so a stored and reloaded drawing compares as unchanged.
  A feature post offers two stored revisions of the data hall and their change log to
  download, written by `examples/blog/storing_drawings.py`.
- Visual diff of drawings. `draw.diff.compare(old, new)` compares two versions of any
  drawing (or anything with a `drawing()` method: a schematic, a chart) shape by shape, within
  a tolerance, and groups the changes by the part they belong to (its `Meta` id or title, with
  the labels on it): added, removed, changed, or a part replaced by another in its place.
  `moves=True` tells a part a diagram's layout only moved (same `Meta` data, same look) from
  one that changed, and draws a moved part's old shapes where it is now so only the
  difference shows. A part that kept its shapes is fitted with one move, turn and scale and
  marked *moved*, *rotated* or *scaled*, with a `Motion` that says how (`"9 m right, 2.27 m
  down; rotated 180°"`) and an arrow from where it was to where it is; a part renamed for its
  new place (a cabinet moved to another row) is one part relocated. `DrawingDiff.drawing()`
  draws the comparison for every output: the
  unchanged in gray, the old in blue, the new in red, a revision cloud and numbered delta
  around each change and a key, each change on a layer of its own with its old and new sides
  as sublayers, so a PDF viewer or Inkscape switches them; moves wait on a hidden layer.
  `raster_overlay` compares two images pixel by pixel for drawings made elsewhere (needs
  `ictdesigntools[png]`). A feature post and `examples/blog/visual_diff.py` compare
  revisions of the data hall (one with a cabinet moved to another row) and of the campus
  network.
- Planning a data hall from a compute requirement (#197, #198, #199). The new `planning`
  package has a `Requirement` (a system of `data/superpods.toml` and its GPUs, nodes or SUs,
  a BICSI 002 availability class, phases and site limits) and modules that `compose` it into
  a `spaces.capacity.CapacityPlan`: `Compute` and `Network` (racks, fabric switches and
  fibers), `Hall` (computer rooms of rows and their area), `Power` (UPS modules, redundancy
  and power blocks, electrical rooms per path), `Cooling` (CDUs, air and liquid blocks,
  mechanical rooms) and `Support` (entrance and telecommunications rooms, staging, the floor).
  Every number they set is an assumed parameter citing the module and data it came from. The
  new `data/planning.toml` holds the availability classes F0 to F4 (unverified, from a
  restatement of the standard), rack data for DGX H100, H200, B200 and GB200 NVL72, and
  planning defaults. A how-to and `examples/planning/size_hall.py` show it.
- Planning test fits (#201). `planning.fit.fit_layout` lays a capacity plan out on a floor
  as a `spaces.floor.Layout`. Rooms with rows get hot and cold aisle pairs with fronts on
  tile edges, the entrance, telecommunications and support rooms a column beside them, and
  path A's and path B's electrical and mechanical rooms opposite sides. Every rack is placed
  in a rack group per row, tagged with its phase, under an overhead tray. The layout is
  checked by `Layout.check`, and `drift` compares it with the plan: racks per row, each
  room's area and the floor's. Sweeps and searches take `fit=True` and score the fitted floor
  (`fit_floor_m2`). `spaces.floor.SPACE_KINDS` gains computer, electrical, mechanical and
  support rooms.
- Planning review sets (#202). `planning.review` draws a plan and its test fit for review:
  the floor plan with section and elevation marks, a section through the hall, a row
  elevation, the power single line (utility, switchgear, each path's transfer switch,
  generator, UPS modules and distribution), the cooling and network schematics, the capacity
  stack and an option comparison. `review_set` gives them by file name and `review_pdf` as one
  PDF, each drawing fitted to a tabloid sheet.
- Planning graphs (#203). `planning.graphs` turns a plan into space, power, cooling and
  network graphs of plain data, with `single_points_of_failure`, `disjoint_paths` and
  `failure` and `n_minus_1` (the UPS capacity left against the IT load when power nodes
  fail). Graphs export as JSON, to NetworkX, and as cells for Topologic (`topologic_cells`,
  `to_topologic`).
- Planning case files (#204). `planning.case` reads a study from one TOML file (the
  requirement, module settings, sweep ranges, objectives and weights), runs it (`run`: the
  sweep, the Pareto front, the chosen option and its N−1 failures) and writes the option
  table, the chosen plan file, a Markdown summary, the review set and the power graph
  (`write`). `ictutils plan CASE.toml` does it in one step, and exits 1 when nothing is
  feasible. `examples/planning/dc2.case.toml` is the worked case, `notebooks/planning.ipynb`
  walks it, and a feature post introduces the planning tool. `CapacityPlan.to_dict` and
  `dumps` write a plan as TOML that `loads` reads back to an equal plan.
- Planning sweeps (#200). `planning.sweep` composes a requirement over every combination of
  requirement fields and module settings (`Hall.racks_per_row`), checks and scores each
  option (floor area, area per MW, facility load, UPS modules and CDUs, stranded power and
  cooling, halls), and gives the Pareto front, a weighted ranking, a table and CSV, and a
  bisection `search` for the smallest or largest setting that fits. `spaces.capacity.report`
  now checks the spaces on a floor against the floor's area.
- Charts in the drawing engine (#206). `draw.chart` draws `BarChart`s, grouped, stacked or
  across the page, and `LineChart`s over numbers or labels, with round ticks (`nice_ticks`),
  gridlines, a legend, value labels, a title and notes, in a fixed, color-blind-safe
  palette. Each series goes on its own sublayer of `data`, beside the standard `grid`,
  `labels` and `notes` layers, so PDF and SVG viewers can toggle it; bars and points carry
  hover text and a `Meta` for interactive pages, and `group()` places a chart on any sheet.
  No new dependencies. A how-to guide and `examples/charts/charts.py` chart the DGX SuperPOD
  fabrics' fiber per GPU, switches by tier and lit fiber against scalable units.
  The fabric example's fiber-per-GPU chart is now two `BarChart`s.
- AMD Helios, provisional (#191). `data/superpods.toml` gains an `amd-helios` row (72 MI455X
  a rack, three 800G scale-out ports per GPU, an assumed three-tier fabric of 128-port
  switches), and `data/optics.toml` 800GBASE-DR8 and SR8 on MPO-16. The fabric example adds a
  chart of lit fibers and scale-out bandwidth per GPU by generation, and the guide a section
  on Helios and its assumptions.
- Every NVIDIA DGX SuperPOD compute fabric, DGX H100 to Vera Rubin NVL72 (#190).
  `network.rail.rail_optimized` takes leaves per rail, planes, three tiers (spine-leaf groups
  under core groups, as GB200 has) and a spine count; `superpod` builds a generation from the
  new `data/superpods.toml` at a number of SUs. The tests check each against every size its
  reference architecture tabulates: H100, H200 and B200 (Table 4), B300 XDR, GB200 (leaves,
  spines and core switches), GB300 and Vera Rubin NVL72 (two planes). B300 NDR and Rubin NVL8
  are provisional. A `super-spine` tier is added above the spines. The fabric example draws
  GB200 and Vera Rubin and compares every generation's switches, cables and fiber.
- Building capacity plans (#193). `spaces.capacity` reads one TOML file of a building's
  numbers (design basis, rack profiles, floors, and spaces with rows built in phases), each a
  parameter with its owning discipline, status (assumed, proposed, confirmed) and source.
  `report` works out IT and facility load, heat to air and liquid, airflow and liquid flow,
  UPS modules and CDUs for N to 2N+1, row density in kW/m and kW/ft, and each rack's load on
  its footprint, by row, space and building up to a phase, and checks power, cooling, the
  utility, density, floor rating, area, telecommunications rooms per floor, references and
  confirmed values without a source. `view` gives each discipline its figures with the
  parameters behind them, `register` the open assumptions by owner, and `diff` what changed
  between revisions. `data/capacity.toml` holds the fluids and the room rule, cited. A how-to
  guide and `examples/capacity/plan.py`, with two revisions of an example plan, show it.
- Fiber for GPU cluster fabrics (#189). `network.rail.rail_optimized` builds a
  rail-optimized, non-blocking fabric after NVIDIA's DGX SuperPOD reference architectures,
  each device in a rack; its switch, cable and transceiver counts match NVIDIA's published
  tables for DGX B200 (NDR) and DGX B300 (XDR), which the tests check. Links take an `optic`
  from the new `data/optics.toml` (connector, fibers held and lit; the XDR rows are
  assumptions, flagged), and `topology.fiber_runs` adds up links, connectors, fibers lit,
  strands and trunks between tiers or racks. `topology.group` gathers like devices for
  drawing, `from_topology` labels links with the fibers they light and tabulates them by
  tier, and `schematic.models.from_fiber_runs` draws the schedule rack to rack. A how-to
  guide and `examples/schematic/ai_fabric.py` show it.
- Cross-connect maps (#186). `schematic.models.from_plant` draws a `cabling.connections`
  plant room by room: each rack's devices, every cable by its media, numbered and labeled at
  each end with the ports it lands on, a cable schedule (ends, assembly or type, length,
  status), and duplex circuits traced end to end with `Plant.duplex`. What `Plant.problems`
  finds and every circuit that does not cross are numbered in red. A how-to guide and
  `examples/schematic/crossconnect.py` show it.
- Logical network diagrams (#185). `network.topology` holds a network's switches tier by
  tier (core, distribution and access, or spines and leaves), the links between them and the
  VLANs they carry; `from_graph` turns a `network.clos.leaf_spine` fabric into one. `check`
  works out each switch's oversubscription against its tier's limit in `data/network.toml`
  (Cisco's 20:1 access and 4:1 distribution guidance; 3:1 for a leaf) or the topology's own,
  and reports a switch with no uplink or, with `redundant=True`, uplinks to one switch only,
  a VLAN an uplink drops and a VLAN never named. `schematic.models.from_topology` draws it
  with the problems numbered in red. A how-to guide and `examples/schematic/network.py` show
  it.
- A blog post on telecommunications bonding (#178, #179), with `building-risers.pdf`: the
  bonding and backbone risers of one building, with switchable layers.
- Backbone risers, modeled and drawn (#179). `spaces.backbone` holds a building's spaces,
  riser pathways and backbone cables. `check` reports a cable longer than TIA-568 lets its
  media run (`data/backbone.toml`), a riser filled past NEC Chapter 9 (by
  `pathways.conduit`), a space with no backbone, and, with `diverse=True`, a room reached on
  one path or on paths that share a riser. `schematic.models.from_backbone` draws it as a
  riser: rooms by floor, a shaft for each pathway with a lane per cable, a cable schedule and
  each riser's fill. A how-to guide and `examples/schematic/backbone.py` show it.
- TIA-607 bonding, modeled and drawn (#178). `spaces.bonding` holds a building's rooms, their
  busbars (PBB, SBB) and what each bonds (panelboard ACEG, building steel, racks by RBC,
  pathways, a mesh bonding network or SBG), and its TBBs, TBC and BBCs. `check` sizes each
  TBB from its length and the TBC and BBCs from the largest TBB, and reports a missing PBB,
  a room without a busbar or off the backbone, undersized conductors, missing BBCs and
  unbonded equipment. `schematic.models.from_bonding` draws it as a riser with the problems
  numbered in red. New symbols `BuildingSteel` and `BondingGrid`, an `RBC` conductor and
  `Bond(rated=False)`. Sizes are in `data/bonding.toml`, flagged to be checked against
  TIA-607. A how-to guide and `examples/schematic/bonding.py` show it.
- An IEC 60617 look for schematics (#161, M6): `Schematic(symbols="iec")` draws a circuit
  breaker as a switch with a cross and a disconnect as a disconnector, a switch with a bar,
  in the diagram and its legend; `SYMBOL_LOOKS` lists the looks. The forms come from public
  descriptions of IEC 60617, not the standard, and need validation. The topic guide's
  gallery shows them.
- Downloads for the schematics post that show its layers: `class3-single-lines.pdf`, both
  Class 3 diagrams with switchable layers, and a cabling view of the telecom diagram with
  *Bonding* and *Notes* hidden. `examples/schematic/class3.py` gains `pdf()` and `hide()`.
- Line weights and CAD layer names for schematics (#161, M6). `Element.main()` draws an
  element's lines at the schematic's `main_mm` (0.7 mm) against `stroke_mm` (0.35 mm), and
  `Schematic.route(main=True)` a route; both widths must be in the ISO 128 series
  (`LINE_WIDTHS_MM`). `Schematic.save(path, ncs=True)` and `to_dxf(ncs=True)` name the DXF's
  layers by the US National CAD Standard (`NCS_LAYERS`, `ncs_layer`); `draw.dxf.to_dxf`
  takes `layer_names` for any mapping. Bonding busbars and conductors move to the
  *power/bonding* layer.
- TIA-606 identifiers and TIA-607 bonding on telecom single lines (#161, M6). Rooms,
  cabinets, patch panels, links and routes take `ident`, a `Space`, `Rack`, `Panel` or
  `Cable` from `identifiers` or its text, parsed and kept in `Meta`;
  `Schematic.check_identifiers()` reports missing and repeated identifiers and what an
  administration class asks for, and can flag them on the checks layer. New symbols:
  `Demarc`, the demarcation point; `Busbar` (PBB, SBB, RBB) and `Bond` (TBB, TBC, BBC). The
  Class 3 telecom example uses them.
- Ratings and device numbers on power single lines (#161, M6). Power symbols take their
  ratings as keywords (`Breaker(trip_a=600, frame_a=800, poles=3, aic_ka=65)`,
  `Transformer(kva=300, primary=480, secondary="208Y/120", z_pct=5.75)` …) and draw them in
  the usual form; panelboards and rack PDUs draw them inside, under their name. Any element
  takes `device`, its IEEE C37.2 device function number, drawn opposite its label and listed
  in the legend; `power.device_functions` names them from the new
  `data/device_numbers.toml`. `power.Feeder` is a line labeled with its conductors, raceway
  and length.
- `schematic.legend` (#161, M6, standards conformance): `Schematic.legend()` adds a framed
  legend of every symbol the schematic uses, once each, drawn small beside what it means;
  `Schematic.notes()` adds numbered general notes, wrapped and framed under it. Elements
  describe themselves through `Element.legend()` and `legend_text`; `telecom.media_name`
  names a cable type in words; `Schematic.bounds()` gives the extent of what is placed. The
  Class 3 example draws both.
- `examples/schematic/class3.py`: a data hall's power and telecom single lines in a BICSI 002
  Class 3 configuration (N+1 generators and UPSs, A and B paths to dual-corded cabinets;
  diverse entrances, redundant cores and dual-homed cabinets), shown in the schematics post,
  which now covers the complete package.
- Documentation for `schematic` (#161, fifth milestone): a how-to guide, [Draw a single line
  diagram](https://www.ictdesign.dev/howto/schematics/); a topic guide, [Schematics](https://www.ictdesign.dev/topics/schematics/),
  with a gallery of every element and its anchors; and [Coming from
  schemdraw](https://www.ictdesign.dev/topics/schemdraw/). `examples/schematic/feeder.py` and
  `examples/schematic/gallery.py` draw their images.
- `schematic.models`: single line diagrams drawn straight from the models (#161, fourth
  milestone). `from_rack_power` (a rack's feeds, PDUs, buses and loads, and its draw against
  its budget, from `spaces.racks`), `from_poe` (a switch's budget and supply and each powered
  device on its own home run, from `copper.poe.budget`) and `from_channel` (a channel's
  equipment, panels, splices and cables left to right with its loss, from
  `cabling.channels`). The models' problems are drawn in red on the checks layer.
  `Schematic.route()` joins two anchors with orthogonal runs that keep clear of the blocks
  placed, as a `telecom.Route`; `telecom.media_shapes()` draws a cable by its media; `Label`
  takes a `style`. `examples/schematic/from_models.py` draws a diagram from each model.
- `schematic.power`: power symbols for single line diagrams, after IEEE 315 (#161, third
  milestone). Two-terminal `Breaker` (with a draw-out form), `Fuse`, `Disconnect`,
  `Transformer` (with `primary` and `secondary` anchors) and `Battery`; the sources
  `Utility` and `Generator`; the blocks `TransferSwitch` (`normal`, `alternate` and `load`
  anchors), `UPS` (rectifier and inverter, optionally with its battery), `Panelboard` (a bus
  with `tap1` … `tapN` anchors) and `RackPDU`; and `Ground`. Labels now keep clear of a
  symbol drawn inside an element, such as a transformer's windings on a vertical line. The
  power single line example and the schematics post use the new symbols.
- `schematic.telecom`: telecom symbols for single line diagrams (#161, second milestone).
  `Room` (a dashed frame on the spaces layer, tinted and captioned by its kind from
  `spaces.floor.SPACE_KINDS`), `Cabinet`, `PatchPanel` (fiber, copper or MPO ports),
  `Switch`, `Carrier` (a cloud), `SpliceClosure`, `Outlet`, and `Link`, a cable drawn by its
  NetBox cable type: fiber in its TIA-598 jacket color around a dark core, copper plain, coax
  dashed, with a slash and count for several cables. A placed label now defaults to the right
  of any element placed going up or down, blocks included, so it keeps clear of the chain.
  The backbone and entrance-to-rack examples and the schematics post use the new symbols.
- `schematic`, a new package for single line diagrams and schematics drawn in code, with an
  API that follows schemdraw (#161, first milestone). A `Schematic` places each element where
  the last one ended, in the direction it is given; elements chain `right()`, `left()`,
  `up()`, `down()`, `theta()`, `at()`, `to()`, `tox()`, `toy()`, `length()`, `anchor()`,
  `drop()`, `hold()` and `label()`, and `push()`/`pop()` branch and come back. Placed
  elements expose their anchors (`box.south`, `line.end`). The generic elements are `Line`,
  `Arrow`, `Gap`, `Box` (sized to its text, kept upright), `Dot` and `Label`, and `Element`
  and `Element2Term` are the bases for symbols of your own. A schematic is a `draw.Drawing`
  on the standard layers (boxes on equipment, lines on cabling, labels on each element's
  labels sublayer), written as SVG, PDF or DXF, with `save()` choosing by extension; element
  ids and data go into `Meta` for interactive pages. A blog post, *Single line diagrams in
  code*, shows a power single line, a backbone and one circuit's path, drawn by
  `examples/schematic/single_line.py`.
- Layers in every output, from one model in `draw`. A shape is on its own `layer`, else its
  named style's (the new `Style.layer`), else its group's; a slash makes a sublayer
  (`"cabling/fiber"`). `Layer` gains `label`, `visible`, `printable` and `locked`, and
  `Drawing.layer_of()` and `Drawing.layer_tree()` give every output the same answer. PDF writes
  optional content groups that viewers can switch, nested, shared across pages and kept by a
  `to_reportlab` drawing on a canvas of your own; SVG writes Inkscape layers
  (`inkscape:groupmode="layer"`, labels, `data-layer`, hidden and locked layers); DXF carries
  each layer's label, visibility, printing and lock, with sublayers as `cabling-fiber`.
  `to_svg`, `to_reportlab`, `pdf_file` and `pdf_pages` take `layers=False` to leave them out.
  `standard_layers()` names the layers the library's drawings share, bottom to top (frame,
  spaces, grid, underfloor, equipment, pathways, power, cabling, labels, dimensions, checks,
  notes), and floor plans, hall elevations and sections, rack elevations and views,
  cross-connects, splice diagrams, bedsheets and channel drawings now use them. Annotations
  go on a sublayer of what they annotate (`annotation("cabling")` is `"cabling/labels"`,
  stacked over its parent's other sublayers), so rack names, aisle widths and tray tags show
  and hide with their racks, spaces and trays; the top-level labels, dimensions and notes
  layers keep what annotates the sheet as a whole. A blog post,
  *Layers in every drawing*, shows them with a layered PDF of the data hall.
- `draw.png`: drawings as PNG images through Pillow, the new `png` extra
  (`pip install ictdesigntools[png]`). `png_file()` and `to_image()` draw every shape the
  engine has at a resolution in dpi, or scaled to `width_px` for a floor plan drawn at full
  size, supersampled so lines and text are smooth, with see-through fills, dashes, rotated
  text and themes.

### Changed
- `Dim` and `Earth` default to the standard layers `dimensions` and `spaces` instead of `DIM`
  and `EARTH` (#240), so a drawing's layers list only standard names. Name `layer="DIM"` to
  keep the old one. Stored drawings are schema 2: the store reads schema 1 files, keeping their
  old layers, and their hashes still match the files as they were written.
- A cropped sheet view is now a `Group` with a `clip` (#240). Shapes are clipped whole, text
  that crosses the edge is cut instead of dropped or kept, and the outline that used to run
  along the cut edge is gone. `View.place` returns the view's items unclipped, with its box.
- SVG output draws the primitives of `draw.lower` (#240) instead of each kind of shape, so
  `draw/svg.py` no longer knows about rectangles, rings or dimensions. The SVG is the same
  byte for byte on every drawing in the docs. With it, all three of SVG, PDF and PNG draw
  from one pass over the shapes.
- Drawings resolve a shape's look faster (#240): `Drawing.style` finds a shape's resolved
  style by its own values instead of building a `Style` to look it up, 5 times faster on
  30,000 shapes. SVG output of the H100 set is about 10% faster.
- PDF output draws the primitives of `draw.lower` (#240) instead of each kind of shape. An
  `Arc` is now a true curve (Bézier curves, a quarter turn each) instead of a 72-step
  polyline, and rectangles, circles and lines stay reportlab's own, so files draw as before
  and take as long to write.
- PNG output draws the primitives of `draw.lower` (#240) instead of each kind of shape, so
  `draw/png.py` no longer knows about rectangles, rings or dimensions, and a component placed
  many times is worked out once. Rounded corners are drawn smoother (18 steps a corner, from 8);
  everything else draws as before, and a drawing of 30,000 shapes draws about 5% faster.
- One port per interface on equipment (#256). A duplex interface is one port with two
  positions (1 transmit, 2 receive), as TRACE's new rule E-7 asks, so a label names it once and
  a path trace names the lane: `LEAF-1 Eth1.1` reaches `SRV-1 P1.2`, the server's receive,
  instead of looking like a mispatch onto a second port. `cabling.connections.Plant` lets a
  port with several positions take as many single-position plugs, in order (a duplex cord's
  two LC plugs on one interface), and `Trace.problems` checks such an interface's two lanes
  for P-2. The sample record's switch and server use duplex ports.
- TRACE records are JSON only (#257). `.trace.json` is the one canonical form, so there is no
  second copy to drift: `cabling.trace` drops its TOML reader and writer, `dumps` and `save`
  take no format, and the sample record is now `row-a.trace.json`. The standard's rule R-7 asks
  for one canonical format.
- PDF drawings build about 20% faster (#240): the writer makes reportlab's shapes through
  subclasses that skip its check of every attribute as it is set, so 30,000 shapes take 1.55 s
  instead of 1.95 s. reportlab's own classes still check for any other code.
- The TRACE post and the standard's Annex A now describe Splice.me's color rule (4.7) correctly:
  cable faces in black and white, and splices that may be colored, but never by the fiber
  color code.
- PNG pages draw about twice as fast (#233): the supersampled canvas is a whole number of
  pixels to each one and is averaged down (`Image.reduce`) instead of resampled with Lanczos,
  the same picture at full size (under 0.01% of pixels differ on the H100 set) in about a third
  of the time. The H100 set's 23 pages take 5.4 s instead of 12.6 s, or 2.6 s with `png_files`.
  Turned labels are drawn once each into their own box and turned, a quarter turn exactly,
  instead of on a square tile: 6,000 of them take 0.8 s instead of 1.7 s.
- Text is fitted to DejaVu Sans instead of Helvetica (#239). DejaVu is about 7% wider, so
  `fit_size`, `truncate` and `wrap` give smaller or shorter labels and boxes sized to their text
  are a little wider. Text is centered on the height of its capitals in every output; the SVG
  sets it on its baseline rather than with `dominant-baseline`. The splice diagram's fiber
  column is 25 mm wide (from 24 mm), so every spare label still fits.
- `draw.png` draws text in the bundled font by default and no longer looks for a system font:
  `draw.png.FONTS` is gone, and `font=` still takes another file. PNG text no longer kerns, so it
  is as wide as the PDF's and as `draw.text` says. DXF text heights are the font's capitals and
  its `Standard` style names `DejaVuSans.ttf`.
- PNG output draws a drawing too big to supersample at once in bands instead of refusing it, so
  the 258-rack GB200 test fit writes 3,000 px wide (3,000 × 8,616) in 3.5 s; only the finished
  image is limited to 40 million pixels (#233).
- PNG files write about 2.5 times faster: `png_file` compresses at zlib level 6 instead of
  searching for the smallest file (`optimize=True`, still there), for files 1% larger.
  `compress_level` sets the level, and `palette=True` reduces a page to 256 colors, about a third
  of the bytes for a line drawing. `png_files` draws many drawings, such as a sheet set's pages,
  in worker processes. The H100 example set now builds in 6 s instead of 25 s on four cores
  (#232, #235).
- Drawings write faster: each distinct look (a shape's own values over its named style and the
  theme) is worked out once and shared, so SVG output of a 30,000-shape plan takes about a third
  less time and `draw.diff.compare` about a fifth less (#234).
- The contributing guide and `AGENTS.md` ask that every pull request tick the boxes it
  completes in the issues it touches, and say what is still open
  ([issues and pull requests](https://www.ictdesign.dev/contributing/#issues-and-pull-requests)).
- The draft rack and interconnect drawing standard is renamed from REIR to TRACE (#49):
  every connection in a TRACE drawing can be traced end to end.
- PNG output leaves out hidden layers (`Layer(visible=False)`), as SVG and PDF show them.
- American spelling throughout, so key terms stay consistent (*fiber*, *meter*, *color*,
  *center*, *catalog*). This renames public API; the next release is a minor version:
  - `cabling.catalogue` is now `cabling.catalog`, with `Catalog` (was `Catalogue`),
    `HOUSING_COLORS`, and `catalog=` arguments to `read()`, `channel()`, `spec_sheet()` and
    `kit_sheet()`. The command-line `catalogue` command is now `catalog`, and the example is
    `examples/catalog/make_catalog.py`.
  - `parts.plugs.catalogue()` is now `catalog()`.
  - `optical.grid`: `Slot.centre_thz` and `centre_nm` are `center_thz` and `center_nm`,
    `slot_at(center_thz=...)`, and `FLEX_CENTRE_STEP_GHZ` is `FLEX_CENTER_STEP_GHZ`.
  - `network.roadm`: `PathResult.fibre_loss_db` is `fiber_loss_db`, and `neighbours()` is
    `neighbors()` there and in `draw.graph`.
  - `optical.budget`: the fiber item's key is `"fiber"` (was `"fibre"`).
  - `pathways.pull`: `utilisation` is `utilization`.
  - `draw.layout.centred()` is `centered()`.
- A spelling test (`tests/test_spelling.py`) fails on British spellings in code, data and
  docs; the coding standard explains the policy.
- Loss constants come from one place (#127). `data/components.toml` has a cited
  `[[loss_allowance]]` table, and `optical.components` reads it under distinct names:
  `TIA_568_3_MAX_CONNECTION_DB` and `TIA_568_3_MAX_SPLICE_DB` (0.75 and 0.3 dB, the
  ANSI/TIA-568.3 maxima channels budget with) and `PLANNING_CONNECTION_DB` and
  `PLANNING_SPLICE_DB` (0.5 and 0.1 dB, the library's own planning values link budgets use),
  with `loss_allowance()`. The old names, `cabling.channels.CONNECTION_LOSS_DB` and
  `SPLICE_LOSS_DB`, `optical.interfaces.CONNECTION_LOSS_DB` and `SPLICE_LOSS_DB`, and
  `optical.budget.CONNECTOR_LOSS` and `SPLICE_LOSS`, are deprecated aliases, removed in the
  next release.

### Deprecated
- `Line(color=…)` and `Ring(color=…)` (#240) are now `stroke`, as on every other shape. The old
  keyword and the `color` attribute still work and warn with `DeprecationWarning`; they go in
  the next minor version. Positional calls are unchanged, and `draw.store` reads files written
  with the old names.

### Fixed
- `spaces.floor`: rows facing east and west get aisles (#124). `Layout.aisles()` finds the
  hot and cold aisles between them (the west row first), so `perforate()` places tiles in
  their cold aisles, a perforated tile there is no longer reported as outside one,
  `spaces.hall.Containment` finds its aisle, and the check that rows across an aisle start
  and end together runs along y.
- `ictutils channel --preset` checks the power budget at the preset's own wavelength (the
  new `PowerPreset.wavelength_nm`), not the worst loss of the listed wavelengths, and says
  which (`Path attenuation 2.71 dB at 1310 nm`, and `wavelength_nm` in the JSON); a preset
  without one (`custom`) still takes the worst listed (#125).
- `ictutils catalog -o` removes sheets an earlier run left for SKUs no longer in the list,
  and its docs no longer claim the files move into place all at once (#125).
- `cabling.catalog.from_part_number` names the part number in an assembly's errors, which
  began with an empty name (#125).
- `cabling.catalog.Problem` has a `table` (`sku` or `kit`), so a kit's row 1 is no longer
  mistaken for the first SKU; `ictutils catalog` reports `sku row 2` or `kit row 1` and puts
  `table` in the JSON (#125).
- Every code example in the docs runs as a reader would run it. The visual diff post shows a
  relocation with a self-contained example, not by importing an example script from
  `examples/blog`; the storing drawings post reads its downloads by their bare names; the
  python blocks around `--8<--` snippets carry their imports; and the schematics how-to's save
  calls are a session that runs. The docs tests now run every `pycon` page and `python` block
  in an empty folder holding the downloadable files, and the contributing guide and
  `AGENTS.md` make runnable, correct examples a rule.
- PNG output drew rounded rectangles with a spike at each corner: `rect_points` started each
  corner's arc a quarter turn late.
- `cabling.channels`: `loss()` at a wavelength no longer counts RJ45 couplers and jacks as
  fiber mated pairs.
- `spaces.hall.row_elevation` drew rows mirrored: it now reads left to right as seen from the
  face drawn.
- `spaces.routes.route` counts the drop at the far end when it picks the shortest route,
  no longer joins overhead and underfloor pathways at a shared point, and works with
  pathways that share a name (`Drop.index`).
- `spaces.netbox`: a round trip keeps each space's kind (an entrance room no longer comes back
  as an equipment room), heights and minimum area, each rack's clearance, and rack types the
  library does not publish; rack names are made unique, so racks no longer share devices.
- `spaces.floor.capacity` keeps a row's clearances off racks already placed, and a power
  pathway no longer counts as the cable pathway over a rack.
- `spaces.hall`: an underfloor zone no longer catches the racks over it, and a telecom
  pathway may run through several ICT pathway zones that meet.

### Added
- Docs: a blog with a post for each milestone (0.1, 0.2, 0.3 and 0.4 so far), each with its
  objectives, what it added, sample code run as tests, and drawings made with the library
  (`examples/blog/milestones.py`); a *New features* post on splice diagrams, with a PDF
  (`examples/blog/splice_diagrams.py`); a living *New features* post on `ictutils`, whose
  console examples are run as tests; a *New features* post on cable assemblies
  (`examples/blog/assemblies.py`); *New features* posts on the drawing engine, with a
  leaf-spine fabric, a GPON split plan and a cross-connect (`examples/blog/drawing_engine.py`),
  and on data hall design; posts tagged by package, with a *Posts by package* page listing the
  packages still without one; cross links between the posts, guides and reference pages, and
  tests that every relative link in the docs resolves and every post has a package tag; and a
  roadmap page, tracked in #149. The contributing guide and `AGENTS.md` ask for a post and a
  roadmap update at the end of every milestone, a post for every package, package tags and
  cross links, and describe feature posts. `scripts/docs_images.py` also writes the PDFs the
  docs link to.
- `copper.pinouts` (#74): T568A and T568B wiring on an RJ45's pins, the 10/100BASE-T and
  1000BASE-T signals and PoE Alternative A, B and 4-pair polarity on each, `crossover()`,
  and `pinout_drawing()`: each scheme's plug with its wires in order, and a pin table.
- `copper.testing` (#74): certify a twisted-pair link from a field tester's readings.
  `certify()` grades each worst-case reading against the channel or permanent link limit,
  marking results within the tester's accuracy as `PASS*` or `FAIL*`, applies the 3 dB rule to
  return loss, finds opens, shorts, reversed and crossed pairs in a wire map (`wire_map()`),
  and checks the tester's TIA-1152-A accuracy level (`accuracy_level()`, `can_certify()`).
- `copper.budget` (#74): RF level budgets for coaxial distribution. A chain of `Run`s,
  `Split`s, `Loss`es and `Gain`s gives the level at the outlet across the band and its tilt,
  checked against a DOCSIS modem's receive window (`downstream()`), and the transmit level a
  modem needs to reach the network (`upstream()`).
- `copper.interfaces` (#74): BASE-T Ethernet from 100BASE-TX to 40GBASE-T with the
  categories each runs over and how far, DOCSIS 3.0 levels, and SDI from SD to 12G with the
  loss at half the clock that receivers equalize. `assess()` checks a twisted-pair link (its
  category, length and channel limits) or a coax run, and `sdi_reach_m()` gives a cable's
  reach. Data in `data/copper_interfaces.toml`.
- `cabling.channels` takes twisted pair (#74): copper cords, horizontal `Bulk` cable punched
  down on the new Category 5e, 6 and 6A jacks (`parts.joins`, kind `jack`), and couplers.
  `problems()` checks categories (a channel performs at its weakest part), lengths and
  connections; `copper_check()` checks the channel or permanent link limits;
  `loss(mhz=...)` and `channel_drawing(mhz=...)` give its insertion loss at a frequency.
- `copper.components` (#74): twisted-pair connecting hardware by category (the IEC 60603-7
  or IEC 61076-3 part unscreened and screened, frequency, insertion loss per connection,
  untwist limit), `mated_category()` for the weakest of mated parts, and six coaxial
  splitters with insertion loss by port and band, return loss and isolation. Data in
  `data/copper_components.toml`; the connection losses move there from `copper_links.toml`.
- `copper.poe` bundles (#135): `bundle()` works out the temperature rise at the center of a
  powered bundle in open air, tray or conduit, from each cable's I²R loss and a thermal
  resistance calibrated to TSB-184-A, and checks it against the 15 °C rise, the cable's
  rating and NEC Table 725.144 (with the 0.3 A exemption, the two-pair factor and the LP cable
  to use instead). `max_bundle()` finds the most cables that pass, and
  `derated_horizontal_m()` how far the heat shortens a link.
- `copper.media`, the first part of copper cabling (#74): twisted-pair Categories 5e, 6 and
  6A with their ANSI/TIA-568.2-D limits across frequency (insertion loss, NEXT, PSNEXT, ACRF,
  PSACRF, return loss, delay, skew and DC resistance), derated for length, temperature and
  finer-gauge cords; Categories 7, 7A, 8 and 8.2 with their ISO/IEC classes, frequency and
  lengths; shielding codes; and five coaxial cables (RG-6, RG-59, RG-11, LMR-400) with their
  published attenuation by frequency. Data in `data/copper_cables.toml`.
- `copper.transmission` (#74): channel and permanent link limits for Categories 5e, 6 and 6A
  across frequency (insertion loss, NEXT, PSNEXT, ACRF, PSACRF, return loss, delay, and
  Category 6A alien crosstalk), and `check()`, which estimates a planned link of `Span`s from
  its parts and checks insertion loss, delay, skew, length, cords, connections and that every
  part meets the target category. `combined_cord_length_m()` gives the MUTOA cord length.
  Data in `data/copper_links.toml`.
- `copper.poe`, the first part of PoE power planning (#135): PSE Types 1 to 4 and PD
  Classes 0 to 8, the PSE power that delivers a device's power over its real cable (gauge,
  length, temperature, cords, two or four pairs), with current per pair set, voltage at the
  device and cable loss; and a switch's budget by class allocation or by draw, with the ports
  it would deny by priority, the supply's AC input, UPS VA and heat. Data in `data/poe.toml`.
- A coding standard for people and agents in the contributing guide, with `AGENTS.md` pointing
  to it. CI now runs `ruff check` and `ruff format --check`, with more rules: comprehensions,
  simplifications, naming, pytest style, no `print()` in the library, and no module-level import
  of an optional dependency.
- Docs: a generated reference page for every data file, with each table, its rows and their
  sources, and a "provisional" note where values are still being checked against the
  standard (#89). A test fails when a public module, class or function has no docstring;
  `tests/docstring_baseline.txt` lists the older ones still to document.
- `examples/` has an index (`examples/README.md`) and a script for every drawing in the docs:
  `channel/draw_channel.py` (the tutorial's channel), `racks/cabinet_views.py` (a cabinet's
  views with clearances, and its elevations with ports), and `floor/data_hall.py`, which now
  also exposes its drawings. `scripts/docs_images.py` redraws every docs image from them, and
  the tests fail while an image is out of date. They also run every example script.
- `draw.Style.opacity`: a fill's opacity, in SVG and PDF.

- `spaces.floor`: floor plans laid out from code (#109). A `Floor` has an outline, keepouts
  (columns, electrical gear and its working space, cooling units), a `Structure` load rating,
  and `Grid`s. A tile grid gives TIA-606 locations (`AJ06`) and a column grid gives bay names
  (`B-2`). A `Space` marks a TIA-942 or TIA-569 area (MDA, IDA, HDA, ZDA, EDA, entrance room,
  TR, TE, WA). A `Layout` places racks in rows as NetBox rack groups, with role, status,
  tenant, tags and facility ID, and holds overhead and underfloor `Pathway`s. `Layout.check`
  finds racks off the floor, on a keepout or overlapping, blocked clearances, fronts off the
  tile grid or out of line, racks outside their space, floor overloads, and racks with no
  pathway. `aisles()` measures hot and cold aisles. `capacity()` and `pack()` find how many
  racks fit, in hot and cold aisle pairs, before any is placed. `floor_plan()` draws it all
  with grid labels, a legend, a north arrow and a scale bar. New how-to: "Lay out a data hall",
  with the example script `examples/floor/data_hall.py`.
- `spaces.floor`, more of #109: `Structure` takes the access floor's concentrated and rolling
  loads, checked per caster. A floor's `code` gives TIA-606 rack identifiers
  (`Layout.identifier`, `1DC.AJ06`). `Space.served_by` and `SERVED_BY` follow the TIA-942
  cabling hierarchy, `Space.parent` nests one space in another and `min_area_m2` sets a size.
  `Layout.perforate()` places perforated tiles in cold aisles. A `Pathway`'s `service` is
  telecom or power, kept `Layout.power_separation_mm` apart. `check` also finds tile seams,
  overlapping or small spaces, the wrong source space, perforated tiles outside cold aisles,
  telecom too close to power, and rows across an aisle that do not line up. `capacity` takes
  rows facing east and west, and `pack(axis="y")` packs them. `floor_plan` adds `routes`,
  `drops`, `dimensions`, `hierarchy`, `labels="identifier"` and `title`.
- `spaces.hall`: the data hall in height (#113). `CoordinationZone` keeps a volume for one
  trade, its kind (`ZONE_KINDS`: ICT pathway, power, sprinkler, lighting, ductwork,
  structure, clearance) setting what may be inside; `CoordinationZone.over(space, ...)`
  takes its outline from a space and follows it when the space moves. `Containment` closes a
  hot or cold aisle. `tiers` stacks pathways over one route. `Keepout` gains `z_min_mm` and
  `z_max_mm` for lights, sprinklers, ducts and beams; overhead keepouts no longer keep racks
  off the floor. `check_heights`, part of `Layout.check`, finds racks over the clear height
  or their containment, pathways clashing with racks, crowding the ceiling, a light or a
  sprinkler, tiers too close, and zones holding what they keep out, with defaults and their
  sources in `data/clearances.toml` (`[[overhead]]`) and the rest set on `Heights`.
  `row_elevation` and `section` draw a row front or rear and a cut across the hall with the
  raised floor, pathways in section, zones, containment and levels; `floor_plan(sections=...)`
  marks the cuts and draws zones and containment. New how-to: "Coordinate a data hall in
  height", with `examples/floor/hall_views.py`.
- `spaces.hall`, more of #113: `row_elevation` draws each rack's cable drops and their
  waterfalls from the tiers over it (`drops=True`) and the containment's doors;
  `ElevationMark` and `floor_plan(elevations=...)` mark row elevations on the plan, and
  `SectionLine.sheet` and `ElevationMark.sheet` put sheet references in the bubbles; the plan
  draws containment doors. `check_heights` also finds containment with no aisle between its
  rows or on an aisle of the other kind.
- `spaces.routes`: where racks drop out of their pathways (`drops`), the shortest cable route
  between two racks through the pathway network with its horizontal and vertical length
  (`route`), and the route from every rack to one (`lengths`).
- `spaces.netbox`: a layout as NetBox locations, rack roles, rack groups, rack types, racks and
  devices (`to_netbox`), with each rack's place on the plan in custom fields, and back again
  (`from_netbox`).
- `spaces.rack_views`: a rack or cabinet in plan, left and right side, front and rear views,
  and all five on one third-angle sheet (`rack_views`), with door swings and tinted,
  dimensioned clearance zones (#56). `frame()` gives the outer size and rail positions, with
  typical values for what a rack type leaves out. `DeviceType.depth_mm`, also in
  `data/racks.toml`, sets how far a device reaches back from its rail.
- `spaces.clearances` and `data/clearances.toml`: the TIA-569 front and rear clearances, a
  generic cold-aisle layout, and NEC 110.26 working space by voltage and condition
  (`working_space()`), each with its source. `zones()` turns a clearance into rectangles
  around a footprint.
- `ictutils`, the command-line utilities (#105), also run as `python -m ictdesigntools`:
  `catalog` (check a SKU list or build a catalog), `budget` (an optical power budget for a
  path attenuation), `channel` (a channel's loss budget and checks from TOML, optionally against
  equipment) and `grid` (DWDM and CWDM channels). Every command takes `--json` and `-` for
  standard input, and exits 0 on a pass, 1 on a failed check and 2 on bad input, for pipelines
  and CI. `cabling.catalog.channel()` builds a channel from part numbers and join slugs. New
  pages: a generated command-line reference and the how-to "Check designs in a pipeline with
  `ictutils`"; an example channel in `examples/channel/link.toml`.
- `cabling.catalog`: catalogs of cable assemblies and channel kits from code (#103).
  `part_number()` and `from_part_number()` encode every field of an assembly in a part number
  (`2LCU-2LCU-OS2-3M-B`, `MPO8AM-8LCU-OS2-5M-A-L0.5`) and parse it back; `read()` builds a
  catalog from TOML or CSV SKU rows and `[[kit]]` channel kits, reporting rows it can't build
  (`check()`: APC on multimode, a polish on copper, an MPO without pins, twisted pair over
  100 m); `spec_sheet()` and `kit_sheet()` draw a landscape page per SKU with the drawing, the
  specification, performance from IEC 61753-1 grades and TIA-568.3 attenuation, and a title
  block; `write()` puts an index (CSV, HTML), an SVG per sheet and a multi-page PDF in a folder.
  New how-to: "Generate a cable assembly catalog", and an example script with a SKU list,
  `examples/catalog/make_catalog.py`.
- `draw.pdf.pdf_pages()`: a multi-page PDF of page-sized drawings, each at 1:1.
- A `GitHub release` workflow publishes a GitHub release for every version tag, with that
  version's changelog section as its notes (`scripts/release_notes.py`). It can be run by hand
  for an older tag.
- `cabling.splices.jacket()` gives the TIA-598 premises jacket color for a fiber cable type
  (yellow singlemode, orange OM1 and OM2, aqua OM3 and OM4, lime green OM5), from new `jacket`
  rows in `data/fiber_colors.toml`.

### Fixed
- `spaces.hall`: a telecom pathway counted as "wholly inside" an ICT pathway zone when it only
  touched one in plan. It must now lie within the ICT zones, one or several side by side, end
  to end.
- `spaces.netbox`: an entrance room came back from NetBox as an equipment room (both are ER).
  Each space's kind now travels in the custom field `space_kind`.
- `spaces.floor.Grid`: column grids past Z lettered their lines A again; they go on AA, AB.
- `cabling.catalog`: channel kits of multimode fiber were budgeted at 1310 and 1550 nm. Kits
  and `ictutils channel` now default to 850 and 1300 nm for multimode (`wavelengths_for`).
- `channel_drawing()`: when a cord's split was shorter than its bend (a short drawn length,
  as kits draw them), the cord curved past its plug's boot and doubled back, leaving a stub
  beyond the joint. The bend now ends inside the split.
- `parts.plugs.plug_side()`: boots now taper from the plug to the cord, wide end at the plug,
  whatever the cable's size (an RJ45's boot widened towards its thick cable). The RJ45 plug is
  drawn clear, with its gold contact blades and the four pairs behind them showing through, and
  its latch as a molded lever with the shoulders that catch in the jack, like the LC's.
  The SC plug shows its key on top, as its mating face does.
- Catalog sheets: table headings and rows are centered in their boxes (text is placed by its
  middle), and the title block's values sit clear of its rules.
- `cabling.channels.Channel.loss()` counted every adapter of a duplex (or wider) port as a
  mated pair in series, so a duplex LC channel through two panels was budgeted 4 × 0.75 dB
  instead of 2 × 0.75 dB. A fiber path crosses one adapter of each pair; `testing.loss_limit()`
  and `acceptance()` change with it.

### Removed
- `optical.fiber`, the first prototype of the fiber module: nothing used it, and
  `optical.media` (fiber categories) and `optical.grid` (WDM grids, including the CWDM
  wavelengths it listed) replace it.
- The empty `cabling/twistedpair.py`; twisted pair will be part of the `copper` package.

### Changed
- `cabling.splices.splice_diagram` and `bedsheet` draw cable faces, headers and page borders in
  neutral grays only (pure black text, a gray header fill), so the faces are black and white as
  the Splice.me proposal's rule 4.7 asks; the headers had a warm tint and some labels a warm
  gray. Tests now check rules 4.5 and 4.7 on every sheet.
- Clearance zones in the rack views and floor plans are semi-transparent red, the usual
  convention. Electrical working space is semi-transparent orange.
- The ANSI/TIA-568.3 cabled-fiber attenuation maxima that `cabling.channels` budgets with now
  live in `data/fibers.toml` with their source, and `optical.media.cabling_attenuation_db_per_km()`
  gives them. `cabling.channels.ATTENUATION_DB_PER_KM` stays, built from the data.
- `cabling.assemblies.assembly_drawing()` draws the cable in its TIA-598 jacket color too
  (copper: the assembly's `color`, else gray), inside a thin dark outline as channel drawings
  draw it.
- `cabling.channels.channel_drawing()` draws each cable and cord in its jacket color (copper
  stays gray), and replaces the "(not to scale)" on a coiled run's dimension with one "Not to
  scale" note for the whole drawing.
- The splitter limits in `data/components.toml` now cite ITU-T G.671 (11/2025), which
  superseded the 05/2025 edition; every value was checked and is unchanged.
- `optical.fibers` is now `optical.media`, so the copper categories can match it as
  `copper.media`; nothing has been released under the old name.

### Added
- A documentation site, built with Zensical for https://docs.ictdesign.tools and organized as
  Django's is: getting started (overview, installation and a tutorial that plans a DWDM path),
  topic guides, how-to guides, an API reference generated from the docstrings for every public
  module, release notes from this changelog, and contributing notes. A *Docs* workflow builds
  it strictly on every pull request and deploys it to GitHub Pages from `main`.
  `scripts/docs_reference.py` generates the reference pages and navigation, and the tests fail
  when they are out of date or when an example in the docs stops working.
- `network.roadm`: ROADM networks. `Roadm` nodes (add, drop and express filter chains, with a
  pre-amplifier and booster), `route_and_select()` for the common architecture, fiber `Link`s
  by category, and a `Network` with line degrees, shortest routes by length and `path()`:
  filter loss and narrowed passband, fiber loss, OSNR, received power, latency, and the
  channel's power after every event. `path_drawing()` draws a path as a span diagram over a
  power-level chart, and `to_graph()` hands the network to `draw.graph`.
- The README lists the optical modules added since 0.3.
- `optical.grid`: WDM wavelength grids. ITU-T G.694.1 fixed DWDM grids (12.5, 25, 50 and
  100 GHz from 193.1 THz) and flexible-grid `Slot`s (center n × 6.25 GHz, width m × 12.5 GHz),
  the 18 G.694.2 CWDM wavelengths, the O to U spectral bands, frequency and wavelength
  conversion, and `check_plan()` for overlapping slots or slots outside a band.
- `optical.filters`: a WDM `Filter` (mux, demux, OADM, WSS) from data-sheet values, with
  cascaded insertion loss, the narrowed 3 dB passband of a chain (super-Gaussian shapes),
  `check_passband()` against a signal's width, crosstalk into a dropped channel, and the
  ITU-T G.671 limits for a 1 × X WWDM mux/demux.
- `optical.testing` and `data/inspection.toml`: acceptance criteria worked out from a
  `cabling.channels.Channel`: Tier 1 loss limits per wavelength for one-, two- and
  three-cord references (with an optional connector grade), the OTDR events to expect (position,
  loss, and reflectance by return loss grade), bidirectional splice averaging, IEC 61300-3-35
  end-face inspection against Tables A.1 to A.3, and `acceptance()` with lines for a test
  plan.
- `optical.osnr`: OSNR along a chain of amplified `Stage`s (span loss, then an `Amplifier`
  with its noise figure and gain), from the ASE each amplifier adds in the 0.1 nm reference
  band, summed in linear terms with an optional transmitter OSNR; per-channel power from a
  total, amplifier output limits, and `check()` against an amplified interface's required
  OSNR with a margin.
- `optical.interfaces` and `data/interfaces.toml`: transceiver interfaces with cited limits
  (ITU-T G.959.1 10G application codes P1S1-2D1, -2D2a, -2D2b, P1L1-2D1, -2D2, and OIF
  400ZR), and `assess()`, which checks a planned link against one: attenuation range (or a
  note that an amplified interface is limited by OSNR), chromatic dispersion at each end of
  its wavelength range, and the chance that DGD exceeds its tolerance.
- `optical.dispersion`: chromatic dispersion and PMD along a link of `Span`s, each a length
  of an `optical.media` category with optional compensation. CD adds linearly as a range
  from the category's bounds, PMD in quadrature, and `check()` compares both with a
  receiver's tolerances and gives the CD margin.
- `optical.components` and `data/components.toml`: connector attenuation grades (B, C, D;
  Bm, Cm) and return loss grades (1 to 4; 2m) from IEC 61753-1, the ITU-T G.671 limits for
  1×X and 2×X splitters (insertion loss range, reflectance, directivity, uniformity), and
  `combined_return_loss_db()` for several reflections together.
- `cabling.channels.Channel.loss(grade=...)` budgets mated pairs at an attenuation grade's
  97 % maximum instead of the ANSI/TIA-568.3 0.75 dB.
- `optical.media` and `data/fibers.toml`: optical fiber categories with their published
  limits: ITU-T G.652.B/D, G.653.A/B, G.654.A to E, G.655.C to E, G.656, G.657.A1/A2/B3 and
  G.651.1, and the OM1 to OM5 multimode categories. Each gives the maximum cable attenuation
  by wavelength (the narrowest range that holds it), dispersion bounds (from the bounding
  curves, or from the zero-dispersion wavelength and slope), the PMD link design value and how
  it grows with length, mode field diameter, cable cut-off, macrobending limits and multimode
  bandwidth. `fiber()` reads names written any common way (`G.652.D`, `g652d`, `OM4`), and
  `for_bend_radius()` lists the categories rated for a bend.
- `optical.budget.LossInput(fiber=...)` takes the attenuation coefficient from a fiber
  category at the link's wavelength.
- `cabling.channels.Channel.polarity()`: a channel of array trunks, cassettes, adapters and
  duplex cords as `cabling.polarity` parts, with its TIA-568.3-E method named. `problems()`
  adds what that finds (transmit meeting transmit, pins, APC in key-up to key-up adapters),
  and `channel_drawing()` labels array trunks with the descriptor, such as
  `U1 / Type-B / KU-KD / M-M`. Cassettes in `data/joins.toml` carry their rear adapter's
  keying: Type-A cassettes key-up to key-up (method B), U1 key-up to key-down.
- `cabling.channels`: whole cable channels, equipment port to equipment port. A `Channel` is
  `Equipment` ports, cable `Assembly`s, `Bulk` cable (bare fiber or pigtail ends, for
  splicing) and `Part`s from the join library, each optionally in a patch panel named by its
  TIA-606 identifier; cassettes turn round to suit the plugs that enter them. `problems()`
  finds plugs meeting plugs, sockets meeting sockets, connectors that do not fit, more plugs
  than ports, APC meeting UPC in an adapter, and splices not between bare fiber. `loss()`
  budgets fiber, mated pairs, splices and splitters with the ANSI/TIA-568.3 maxima.
  `channel_drawing()` draws parts and plugs at 1:1 and cable lengths to scale, winds runs over
  `coil_over_m` into a coil marked with the length, gives each part an optional dimension
  line (`dims`) and the channel's total length, and can add the loss table.
- `parts.joins` and `data/joins.toml`: adapters (LC, SC, SN, MPO and MMC in key-up to key-down
  or key-up to key-up, RJ45 coupler), MPO-to-LC cassettes (Type-A and U1 transitions), PLC
  splitters 1:2 to 1:32, and fusion (40 and 60 mm sleeves) and mechanical splices, each with a
  side view, the mated pairs and splices it adds, and its sources.
- `cabling.polarity`: array polarity as TIA-568.3-E builds it. `method()` makes a duplex
  channel by method A, B, C, U1 or U2 from its trunk, adapters (key-up to key-down or key-up
  to key-up), fiber transitions (Type-A, U1, U2) and duplex cords. A `Channel` of any parts
  traces each lane end to end and reports transmit landing on transmit (duplex or parallel),
  pinned meeting pinned or unpinned meeting unpinned, APC meeting flat plugs, and APC plugs in
  key-up to key-up adapters. `descriptor()` gives a line for badges, such as
  `U1 / Type-B / KU-KD / M-M / APC`.
- `identifiers`: names for spaces, racks, panels, ports, cables and patch cords in the
  ANSI/TIA-606 forms (`1DC.AD02-35:01`, near `/` far for cables, near `\` far for cords),
  with campus and building prefixes, port ranges and sub-panels. Each parses back from its
  string unchanged. `panel_unit()` and `panel_of()` name a panel by its top-most unit counted
  from the bottom of the rack (or by the rails' own numbers in a rack numbered top-down), and
  `check_class()` says what an administration class 3 or 4 identifier lacks.
- `parts.plugs`: detailed connector plugs for drawings where detail earns its place. Each plug
  in `data/plugs.toml` (LC, SC, SN, MPO, MMC, RJ45 and F) has a side view (`plug_side`) and
  a mating-face view (`plug_face`) as engine components. Faces look as a person sees them:
  the colored housing with its opening shaded and the latch or key end on, white ferrules
  with cladding and core, an MT ferrule's dark face with fibers as light points numbered from 1
  (unused places faint; an MPO-8 uses the outer four of each side), steel guide pins or dark
  holes, an RJ45's gold contacts in their slots with pin 1, and an F connector's hex nut. Side
  views have ribbed boots. Housings take the TIA-568
  connector colors (`tone_for` a NetBox cable type and polish). Ferrule, pitch and contact
  sizes cite their sources; plug bodies are proportions for drawing and each row lists them
  under `schematic`. `catalog()` draws every plug for review.
- `draw.route.s_curve`: a smooth S between two points, leaving and arriving level, for cable
  legs and bundles.
- `draw.route`: orthogonal connector routing in pure Python. `orthogonal()` finds the
  shortest route of horizontal and vertical runs around boxes, with a cost per bend, by A* over
  a sparse grid of the boxes' sides and any channel lines given; `nudge()` spreads parallel runs
  that share a line `spacing` apart, keeping each route's ends in place.
- `cabling.crossconnect`: `cross_connect(plant, racks, face)` draws rack elevations in a row
  with every cable between ports on that face routed through the channels between racks and
  over their tops, dropping from each port to the unit line below it, with parallel runs spread
  apart. Cables are colored by their NetBox color (else by cable type), titled with what they
  are, and carry a `Meta` of kind `cable` for interactive drawings; cables with an end not on
  the face are listed in the description.
- `cabling.connections`: cables between ports, as NetBox models them. `Cable` has NetBox's
  `a_terminations` and `b_terminations` (front or rear ports, by device and port name),
  `type`, `status`, `label`, `color`, `length` and `length_unit`, and optionally the
  `Assembly` it is built from. A `Plant` holds devices by name (or `Plant.from_racks`) and their
  cables. `problems()` finds unknown devices and ports, ports cabled twice, plugs that do not
  fit a port (including NetBox's polished types such as `lc-apc`), and connector counts or
  positions that differ from the ports'. `trace()` follows one lane across cables and through
  each device's front-to-rear port mappings, as NetBox's cable trace does, and `duplex()` says
  whether a duplex channel crosses so transmit meets receive.
- `cabling.assemblies`: cable assemblies (patch cords, trunks and breakouts) modeled as NetBox
  models cables. `Assembly` carries NetBox's cable fields (`type`, `length`, `length_unit`,
  `label`, `color`) and a NetBox 4.5 cable `Profile` (`single-1c12p`, `trunk-2c1p`,
  `breakout-1c8p-8c1p`; shuffle profiles are refused for now), its two ends (connector,
  polish and pins), breakout legs and TIA-568 polarity (type A, B or C). `lanes()` maps each
  lane from end A to end B, connector and position, so paths can be traced lane by lane.
  `spec` gives spec sheet rows, `bom` bill of materials lines, and `assembly_drawing` a side
  view with the lane map. Generic assemblies come from `data/assemblies.toml`, each citing its
  source.
- `cabling.connectors`: connector footprints from `data/connectors.toml` (RJ45 keystone, LC,
  SC, SN, MPO, MMC and F, each with its panel cutout, a cited source and its NetBox port type)
  as engine components, one SVG `<use>` target and one DXF block per connector. A port is a
  NetBox port, one connector: each LC is its own port, two to a duplex adapter drawn once;
  MMC, which NetBox has no type for, is `other` with the footprint named.
  `panel_layout` places ports on a panel face in rows and groups of six, centered in the rack
  opening, and says when they do not fit; `patch_panel` builds a panel face from its parameters
  (the same parameters give the same component, so a 24-port and a 48-port panel come from one
  function); `panel_drawing` draws one on its own.
- `spaces.racks`: device types take NetBox front and rear port templates (`PortTemplate`: a
  NetBox port type, a count, positions and a name pattern), loaded from `racks.toml` for the
  generic patch panels and fiber enclosures (48 LC to four MPO-12 in 1U). `port_map` and
  `DeviceType.port_mappings` pass front port positions through to rear port positions in
  order, as NetBox assigns them, and a device type whose positions differ is refused. `elevation(ports=True)` draws each device's ports on its face,
  each with a `Meta` of kind `port` (id `device-<i>-<front|rear>-port-<name>`, with the device,
  port name, type and side), and moves the label left of the ports.
- `draw` interactive script: a small tooltip with the part's title and data on hover and focus,
  in place of the browser's title text (`data-draw-tooltip="off"` keeps the browser's), styled
  by `.draw-tooltip` in `interactive_css()`.
- `draw.graph`: network topologies. `topology()` draws a graph from networkx (read by duck
  typing; networkx is never imported), node-link JSON (`edges` or the older `links`) or the new
  `Graph`, with nodes and edges styled by an attribute (`role`, `media`) in colors that follow
  in turn, labels from templates (`"{speed} · {length_m} m"`), a generated legend and a `Meta`
  carrying each node's and edge's attributes for the interactive script.
- Layouts: `layered()` puts nodes in rows by an attribute (`tier`, or a dict of layer → nodes
  as `networkx.multipartite_layout` takes) and orders each row to reduce crossings; `tree()`
  spreads a point-to-multipoint network such as GPON from its root; or any networkx `pos`.
- Edge routing: orthogonal, with each parent's drops sharing a bus and overlapping buses in
  separate lanes, for trees and sparse layered graphs; straight for meshes such as a Clos
  fabric (`routing="auto"` picks). Parallel edges merge with a count; directed edges get
  arrowheads.
- `Route`: node paths (as `nx.shortest_path` returns) or edge lists drawn over the graph, each
  in its own color, with `Meta` kind `route`, e.g. ECMP paths or working and protection;
  routes that share an edge are drawn side by side.
- `network.pon`: `gpon()` builds a split plan (OLT, splitter stages, ONTs, fiber lengths) as a
  graph; `ont_losses()` works out every ONT's link attenuation with `optical.budget` (fiber,
  splices, connectors, splitters on the path, cable margin) against a PON class's attenuation
  range, and writes `loss_db`, `margin_db` and `passes` on the ONT nodes for drawing.
- `network.clos`: `leaf_spine()` builds a two-tier fabric (with parallel uplinks and servers);
  `fabric_report()` gives each leaf's capacity, oversubscription, ECMP path count and the
  leaf-to-spine bisection capacity.
- `cabling.splices`: fiber splice plans and diagrams. `FiberCable` and `strand` give each
  fiber's buffer tube, color and stripe by the TIA-598 color code (fibers and tubes past 12
  take black, orange and green stripes; black takes yellow). `SplicePlan.join` splices runs of
  fibers from A-side to B-side cables into tray slots, filling each tray in turn; `check` finds
  fibers spliced twice or out of range, unknown cables and trays over capacity; `schedule` and
  `schedule_csv` give the splice schedule; and `splice_diagram` draws the plan as a sheet
  following the Splice.me proposal for a splice diagram standard: a centered title block, A and
  B cable faces in two upright columns with tubes, fibers and tray·slot in black and white,
  nothing but the splices between them (level at each face, two bends at most), one pitch
  throughout, and splices colored by destination cable rather than by the fiber color code.
  Spare fibers are listed on request, and each splice has `Meta` for the interactive script.
- `data/fiber_colors.toml`: the TIA-598 fiber and tube colors and stripes.
- `cabling.splices.Splitter`: splitters as equipment on a splice sheet, drawn in a column like
  a cable (Splice.me rule 4.4) with their inputs and outputs in place of tubes. Ports take the
  color code; `input(k)` and `output(k)` give port numbers for `join`, and `loss_db` gives a
  1×N PLC splitter's typical loss from `optical.budget`. `check` also finds splices that run
  from the wrong side. Splices are now colored by the pair of items they join.
- `cabling.splices.bedsheet`: every sheet of a network on one drawing (rules 5.1–5.4), each on
  a portrait A4 or Letter page (larger, the same for every cell, where a sheet doesn't fit),
  on a grid read left to right and top to bottom from the top-left. Splice ids are prefixed
  with the sheet number (`splice_diagram(id_prefix=...)`) so they stay unique.

### Changed
- `cabling.assemblies.assembly_drawing` draws detailed plugs at 1:1 by default, with each end's
  mating face enlarged, and breakout legs curving out of a furcation sleeve;
  `detail="simple"` keeps the plain bodies and panel footprints.

### Removed
- The empty `locations` and `projects` packages: `projects.management.Site` declared no field
  (`name = str`). Project planning returns as a designed module.
<!-- --8<-- [end:v0-4-0] -->

## 0.3.2 (2026-12-06)

<!-- --8<-- [start:v0-3-2] -->
### Added
- `spaces.racks`: racks and cabinets and the equipment in them, modeled on NetBox DCIM
  (`RackType`, `DeviceType`, `Role`, and `Device` at a `position` and `face`, with NetBox's
  field names) so a design maps onto NetBox without translation. Whole and half units, top-down
  numbering and unracked (0U) devices.
- `spaces.racks.check`: positions off the rails, overlaps on a face (a full-depth device takes
  both), units used and the longest free run on each face, equipment weight against the rack's
  rating, planned and maximum power against a budget, and airflow running against the rest of
  the rack (a warning).
- `spaces.racks.elevation`: front and rear elevations as an engine drawing, with unit numbers,
  devices colored by role and labeled to fit, full-depth devices shown from behind, problems
  outlined, and `Meta` on each device for the interactive script.
- `data/racks.toml`: generic racks, cabinets and equipment (patch panels, fiber enclosures,
  cable managers, shelves, switches, servers, a UPS, a PDU) and roles with colors.

### Changed
- The library is licensed under the Apache License 2.0 (with a NOTICE file) instead of MIT, in
  line with NetBox. Versions 0.3.1 and earlier remain available under MIT.
<!-- --8<-- [end:v0-3-2] -->

## 0.3.1 (2026-12-06)

<!-- --8<-- [start:v0-3-1] -->
### Added
- `draw.to_svg(classes=True)`: every shape with a named style also gets the class
  `<class_prefix><name>` (default `d-`), so a page's stylesheet can theme a drawing, e.g. for
  dark mode, over the colors written as attributes; `Ring` takes a `style` for this.
- `draw.to_svg(interactive=True)` and `draw.interactive_script()` / `interactive_css()`: a small
  dependency-free script, shipped in the package, that makes parts with a `Meta` id hoverable,
  focusable and selectable (a bubbling `draw:select` event with the part's id, kind and data),
  links them to page elements marked `data-draw-ref="<id>"` both ways, and with
  `data-draw-zoom` adds wheel zoom, drag to pan and double-click to reset. No inline code, so
  it runs under a strict Content-Security-Policy.
- `Hatch(outline=True)` keeps a hatched shape's boundary in the DXF, e.g. so CAD can snap to a
  bar's center.
<!-- --8<-- [end:v0-3-1] -->

## 0.3.0 (2026-12-05)

<!-- --8<-- [start:v0-3-0] -->
### Added
- `ictdesigntools.draw`, a drawing engine shared by the tools (#25): shapes (`Rect`, `Circle`,
  `Ring`, `Polygon`, `Polyline`, `Arc`, `Line` with arrowheads, `Text`, `Dim`, `Earth`) in
  millimeters by default with y down; `Group` with affine `Transform`s; `Component` drawn once
  and placed with `Use`; named `Style`s with `theme` overrides and CAD `Hatch`es; `Meta` (id,
  kind, data) for interactive pages; `Drawing.bounds()` and `.fit()`. Outputs: `to_svg` and
  `svg_file` with the standard library (components as `<defs>`/`<use>`, meta as `data-`
  attributes, no inline styles); `draw.pdf` (reportlab) and `draw.dxf` (ezdxf, components as
  blocks, native dimensions and hatches) as the optional extras `[pdf]` and `[dxf]`.
  `draw.text` estimates Helvetica widths to fit, truncate and wrap labels; `draw.layout` has
  grids, stacks, rack units (EIA/ECA-310) and convex outlines around circles.
- `microtrench.MICRO_CABLES`: typical micro cables (fiber count, OD, weight, installation
  tension) from AFL MicroCore (PP-1-00136 rev. 15) and OFS MiDia Micro GX (osp-166) data
  sheets, in `data/micro_cables.toml`; `MicroCable.of(product, way, cable_type)`, and
  `MicroCable.cable_type`, `.name`, `.weight_kg_per_m` and `.max_tension_n`.
- `TrenchResult.microduct_fills`: every MicroDuct with its cable or as a spare, and
  `JettingCheck.area_ratio` (fill by area); `TrenchResult.cable_lines` itemises the cables by
  kind, with `fibers_total` and `spares`.
<!-- --8<-- [end:v0-3-0] -->

## 0.2.0 (2026-12-05)

<!-- --8<-- [start:v0-2-0] -->
### Added
- FuturePath Flex in 2-, 4- and 6-way (12.7/10 and 18/14 mm) and 8-way (12.7/10 mm), from
  the Dura-Line Flex brochure (#15).
- `ictdesigntools.data`: product and reference data as TOML files in the package, one per
  family (`cables`, `nema_ve1`, `depth`, `duraline`), written as published with the unit in
  each key and a `source` on every row; `data.load`, `data.rows` and `data.value`. The cable
  types, NEMA load classes, burial depths and Dura-Line products now load from them (values
  unchanged). No new dependency: `tomllib` is in the standard library.
- `pathways.pull`: bends take an optional radius (`Section.bend(90, radius_m=0.6)`) and are
  checked for sidewall bearing pressure (one cable, two, three cradled, or a group) and the
  cables' least bend radius while pulled; `PullResult.bend_checks()`, `.utilization`,
  `.governing` (pulling tension, sidewall pressure or bend radius) and `.passes_all`.
  `PullSummary.passes` now covers all three limits.
- `CableLine` and `CableType`: optional `min_bend_radius_mm` and `max_swbp_n_per_m`.
- Cable tray pulls: `Section.rollers` (a straight on support rollers with its own friction,
  0.15 to start) and `Section.sheave` (a bend through free-turning sheaves that adds a fixed
  tension instead of multiplying it, with its radius checked for sidewall pressure), per
  Polywater's Pull-Planner guidance. `tray.calculate` and `calculate_lanes` take `run=` and
  pull each lane; `pull(..., inner_mm=None)` is an open tray (no weight correction or jam
  ratio).
- Tray load at the support span: `tray.LoadInput` (support span, default 12 ft; a NEMA VE 1
  load/span class from `LOAD_CLASSES`, 8A–20C, or a manufacturer's working load at its
  published span; optional tray weight) passed as `load=`. A rating applies at its span or
  shorter; at a longer span it is reduced by the square of the spans and
  `result.load_extrapolated` is set. `result.support_load_kg` adds the tray's weight.
  `rating_at_span()`.
- Duct bank: `DEPTH_REQUIREMENTS` (NEC Table 300.5 rigid metal 6 in, nonmetallic 18 in,
  under roadways 24 in, and a typical owner's standard) chosen with
  `DuctBankInput.depth_requirement`; `inp.required_depth_mm` and `inp.depth_source` name the
  basis. `result.spares` lists conduits with no cables.
- Microtrench cover: `COVER_REQUIREMENTS` (examples from published standards: 12 in under
  asphalt roadway per LA County 1050-0 and San Diego SDG-165, 55 mm per City of Toronto)
  chosen with `TrenchInput.cover_requirement`; `inp.required_cover_mm`, `inp.cover_source`,
  `result.bottom_of_trench_mm`.
- Microtrench cables: `MicroCable(product, way, od_mm, label, fibers)` in
  `TrenchInput.cables`, one per MicroDuct; `result.jetting` checks cable OD / MicroDuct ID
  against Dura-Line's 50–75% jetting fill ratio, and the issues say which way to resize.
  `Product.microducts`.
- Cable type `fiber-osp`: loose tube outside plant fiber, 6–72 fibers (Corning ALTOS data).
<!-- --8<-- [end:v0-2-0] -->

## 0.1.0 (2026-12-05)

<!-- --8<-- [start:v0-1-0] -->
The pathway modules are metric-native and take typed values only; URL formats and form
handling moved to the website. This changes their API throughout.

### Added
- `units`: exact conversion factors and helpers between metric and imperial.
- `pathways.sizes`: conduit trade sizes keyed by metric designator (27 is trade size 1).
- `CableLine.of` and `CableLine.custom`; `SubductSpec.preset` and `SubductSpec.custom`;
  `Section.straight`, `.bend`, `.up` and `.down`; `microtrench.Product.make`.
- Validation in the dataclasses' constructors, so invalid values raise `FillError` wherever
  they come from.
- `network.subnet.calculate` also takes an `ipaddress` interface.

### Changed
- Cables, conduit, tray, pulling, duct bank and microtrench values are in mm, mm², m, kg/m
  and N, with the unit in each name. Published imperial tables are converted on load.
- Conduit and duct bank sizes are metric designators; rebar sizes are A615M soft-metric
  designations ("13" is #4).
- Tray sizes are given as a width and depth in mm, not as a `12x4` string.
- Duct bank and microtrench quantities are methods that take a length in meters.
- Results no longer carry display text in inches (titles, size labels); notes that are
  unit-free remain.

### Removed
- Path and form parsing: `parse_cables`, `parse_groups`, `groups_from_query`, `build_spec`,
  `parse_run`, `parse_input`, `form_values` and the like, `spec` properties and URL keywords.
<!-- --8<-- [end:v0-1-0] -->

## 0.0.1 (2026-12-05)

<!-- --8<-- [start:v0-0-1] -->
First release, mainly to reserve the name on PyPI.

### Added
- `pathways`: conduit fill, cable tray fill and load, pulling tension, duct bank and
  microtrench layouts (from the ICT Design Tools website).
- `cabling.cables`: cable lists with presets, weights and pulling tension limits.
- `optical.budget`: optical loss and power budgets in metric units following ITU-T.
- `optical.fiber`: fiber performance classes, ITU-T fiber Recommendations and WDM bands.
- `network.subnet`, `geometry.packing`.
<!-- --8<-- [end:v0-0-1] -->
