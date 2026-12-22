# Roadmap

Where `ictdesign` is going, and in what order. The plan is tracked in
[issue #149](https://github.com/eronlloyd/ictdesign/issues/149), where the order is open
for discussion. Each finished milestone gets a post on the [blog](blog/index.md), and every
change is in the [release notes](releases/index.md).

## Vision

A Python library that turns the rules of ICT design into code you can test. Describe a design
once, in metric units, and the library calculates it, checks it against the published
standards with a citation for every value, draws it for the web, a submittal or CAD, and
hands it to NetBox. The core has no runtime dependencies, so it runs anywhere: in a notebook,
in a CI pipeline, or behind the [ICT Design Tools](https://ictdesign.tools) website.

Minor versions mark milestones; patch versions carry the work in between. Before 1.0, any
minor version may change the API.

## Released

| Version | Date | Milestone |
| --- | --- | --- |
| 0.0.1 | 2026-12-05 | The website's pathway calculators, released to reserve the name on PyPI |
| 0.1 | 2026-12-05 | [Metric-native pathway calculations](blog/posts/2026-12-05-0-1-metric-native-pathways.md): conduit, tray, pulling, duct banks, microtrenches and subnets, typed and in metric units |
| 0.2 | 2026-12-05 | [Cited reference data](blog/posts/2026-12-05-0-2-cited-reference-data.md) in TOML; sidewall pressure and bend radius in pulls; tray load at span; burial depth and cover requirements |
| 0.3 | 2026-12-05 | [The drawing engine](blog/posts/2026-12-05-0-3-drawing-engine.md): SVG, PDF and DXF from one description; themeable, interactive SVG in 0.3.1 |
| 0.4 | 2026-12-11 | [Connections](blog/posts/2026-12-11-0-4-connections.md): assemblies and channels port to port, polarity, TIA-606 identifiers, TRACE records and rack sheets, serialization and NetBox payloads, fiber and passive component data, racks, data halls and copper |
| 0.5 | 2026-12-12 | [`ictdesign`](blog/posts/2026-12-12-0-5-ictdesign.md): the library renamed from `ictdesigntools`, with every file saved by 0.4 still readable; 0.4.1 before it made the API ready for agents |

**OTDR traces** ([`optical.otdr`](reference/optical/otdr.md), #153), written clean-room
from a cited field table, and introduced in
[*OTDR traces, read and checked against the design*](blog/posts/2026-12-12-otdr-traces.md).
Five milestones are done:

- Reading `.sor` files, versions 1 and 2, into plain values (#157)
- Writing them back byte for byte, and synthetic traces with planted faults (#154, PR 246)
- Drawing traces with their events and the design (#158)
- Accepting a link against its design, with bends told from splices and both directions
  averaged, from Python or `ictutils otdr` (#155, PR 248)
- Finding the events in the samples by least squares, whoever made the file (PR 249)

What's left waits on real traces: the VeEX baselines with Fiberizer readings, to confirm
the table's fields and check the analysis against a second instrument's.

## Proposed next steps

These are the areas after 0.5. Their order isn't set yet: comment on
[the roadmap issue](https://github.com/eronlloyd/ictdesign/issues/149) to weigh in.

**0.5 patch releases: a few key features each.** 0.4.1 made the API ready for agents as
well as people: one error base class, `Literal` types for fixed choices, type checking in CI
and public plan geometry. 0.5.1 shipped the OTDR package (SR-4731 files read and written,
traces drawn, compared with the design and links accepted from their traces, #152 to #155),
the start of the `power` package (#324), reference sheets (#328) and channels, racks and
assemblies as text (#315). 0.5.2 shipped six more connectors and a connector types sheet,
the pluggable form factors from SFP to OSFP-XD with their own sheet, and OTDR analysis that
stops at the noise floor ([post](blog/posts/2026-12-13-0-5-2-connectors-and-form-factors.md)).
The agent work planned for it is still open: one `Problem` type, errors that name the field
and the values allowed, keyword-only quantities and units in names, then the MCP server for
agent-driven design (#58), after the rest of the rename audit (#302). 0.5.3 follows, with
that agent work and the MCP server, wireless and DAS (#373: passive DAS trees, coverage, ERCES grading, block diagrams and heat
maps; [guide](howto/public-safety-das.md)), an IP address planner in
`network.ipam` (#391), changelog fragments (#380), and the physical channel from the
outlet to the entrance (#571): outlets, horizontal links, consolidation points and MUTOAs,
served devices and access points with PoE budgets and Wi-Fi coverage, drops, firestop,
bonding, entrance facilities, enclosures, room sizing, labels and backbone risers, each with
its schedule ([guide](howto/horizontal-cabling.md), [milestone](https://github.com/eronlloyd/ictdesign/milestone/7)). It is the last 0.5
release, on 2026-12-16: the next milestone is 0.6. Progress is tracked in #289.

Some 0.6 and 0.5.3 work merged to `main` before 0.6 had its own branch, so it is in the 0.5.2
package: `ictdesign.ifc`, the PON loss classes in `network.pon`, `network.wireless`, and the
power package's failure graphs, fault managed power, PoDL, OCP racks and 380 V DC. It is
provisional, and is announced with the milestone it belongs to: its changelog entries wait in
[`changelog.d/0.6/`](https://github.com/eronlloyd/ictdesign/tree/main/changelog.d/0.6) (the
wireless ones at the top of `changelog.d/`, for 0.5.3) until that version's
[release notes](releases/index.md).

**Validation against the published standards.** Check every provisional value against the
standard it cites: ANSI/TIA-568.3, multimode fiber categories, IEC connector grades, TIA-606,
TIA-598, IEEE 802.3, the NEC, TIA-569 and its peers, OIF 400ZR, the floor and hall checks and
the copper limits (#77 to #85, #126, #136).

**Consistency across the library.** One way to do each thing before 1.0: one set of loss
constants (#127), one `Problem` type and `check()` shape (#128), units in every name (#129),
locality of concern in `spaces` (#130), NumPy docstrings throughout (#117), and docs in step
with the code (#131).

**Network items in text.** Cable assemblies can be written as one line and built piece by
piece like a schematic ([post](blog/posts/2026-12-12-assembly-lines.md)), with the line kept in
TRACE records and a NetBox custom field, and breakouts can mix plugs on their legs. Channels,
racks and hybrid fiber and power cables are text too, with one shared reader
([post](blog/posts/2026-12-12-network-items-in-text.md), #315), and a catalog sells hybrid
cables with their own spec sheets ([guide](howto/catalog.md#sell-a-hybrid-cable)).
Cross-connects and splice plans are text as well
([post](blog/posts/2026-12-12-cross-connects-and-splices-in-text.md)).

**Building capacity plans.** One file of building numbers that every discipline works from,
each with its owner, status and source: loads, flows, modules and checks by phase, views per
discipline, a register of open assumptions and revision diffs (#193, started in
[`spaces.capacity`](reference/spaces/capacity.md)). Next: drift checks against the floor
layouts, racks and fiber rollup built from it, a capacity stack drawing and a plan-driven
power single line.

**Data hall planning tool.** State a compute requirement and the design rules once, as
building blocks in code, and let the library size the hall, test fit it, draw it and check it,
in place of a sizing spreadsheet and a CAD test fit (#197). Started in
[`planning`](reference/planning/index.md): BICSI 002 availability classes and compute rack data
(#198), and ICT, electrical, mechanical and architectural modules that compose a capacity plan
(#199), parameter sweeps (#200), a test fit generated from the plan (#201), review drawings
(#202), graphs for failure analysis (#203) and case files run by `ictutils plan` (#204); see
the [post](blog/posts/2026-12-09-planning.md). Next: the classes checked against BICSI 002
itself, and stress tests on synthetic layouts from one hall to many.

**NetBox and integrations.** NetBox exports that load into NetBox 4.7 as they are
(#122, #123, #132), and `ictutils` for data pipelines (#105, #125). The MCP server for
agent-driven design (#58) follows 0.5.2.

**Copper and Power over Ethernet.** Coaxial and twisted-pair channels, and PoE bundle heating
and NEC limits on top of the port and switch budgets (#74, #135).

**Power.** The circuits that feed ICT equipment, in a [`power`](reference/power/index.md)
package (#324). Started: the PoE calculations moved into
[`power.poe`](reference/power/poe.md), with the endpoints left in `copper.poe`, and one table
of conductor sizes, materials and resistance with voltage drop in
[`power.conductors`](reference/power/conductors.md), branch circuits shaped as NetBox power
feeds in [`power.circuits`](reference/power/circuits.md), −48 V plants and their feeds in
[`power.dc`](reference/power/dc.md), conductor ampacity in
[`power.ampacity`](reference/power/ampacity.md), battery runtime in
[`power.batteries`](reference/power/batteries.md), and rack-scale UPS in
[`power.ups`](reference/power/ups.md), with DC plant single lines and UPS one-lines drawn from
them by [`schematic.models`](reference/schematic/models.md), and a UPS's and a plant's
failure paths checked by [`planning.graphs`](reference/planning/graphs.md), and fault managed
power (NEC Class 4, VoltServer first) in [`power.fmp`](reference/power/fmp.md), single-pair
power over SPE in [`power.podl`](reference/power/podl.md), OCP Open Rack V3 48 V racks in
[`power.ocp`](reference/power/ocp.md), 380 V DC plants (from the failure graphs on, these are
in the 0.5.2 package but provisional, and announced with 0.6), and power panels, feeds and
cables for NetBox in [`power.netbox`](reference/power/netbox.md), with an optional power plane
in [TRACE](standards/trace.md#annex-c-normative-optional-the-power-plane). Next: row and room
UPS, and OCP battery backup units.

**Optical links.** OSNR and amplifier cascades (#68), an optical interface catalog with
application codes and FEC thresholds (#69), and installed-link test limits and acceptance
reports (#70).

**Drawings and construction documents.** TRACE 1.0 draft 2, from an outside review of the draft (#258 to #264), then TRACE detail sheets and row bedsheets (#53, #54).
Sheets with scales, title blocks and numbering (#55) are in: [`draw.sheets`](reference/draw/sheets.md)
puts any drawing on ISO, ANSI or ARCH sheets at standard scales, with a UDS title block,
revisions, sheet numbers, a cover sheet and index, and print checks, shown in a
[Division 27 set for a DGX H100 SU](blog/posts/2026-12-10-h100-su-drawing-set.md). Single line diagrams and schematics in
code (#161): the `schematic` package, its generic elements, telecom and power symbols, and
diagrams drawn from the models are in, with a how-to guide, a topic guide with a gallery of
every element, and a page for readers coming from schemdraw. Standards conformance (M6) is in
too: a legend and notes, ratings and IEEE C37.2 device numbers, TIA-606 identifiers and
TIA-607 bonding, ISO 128 line weights, NCS layer names and an IEC 60617 look (from public
sources, to be validated); title and revision blocks come from `draw.sheets` (#55). A TIA-607 bonding riser drawn from a model that sizes and
checks it (#178), a backbone riser (#179), a logical network diagram (#185), a cross-connect map (#186) and
the fiber of GPU cluster fabrics (#189) are in too; every NVIDIA DGX SuperPOD compute fabric
from DGX H100 to Vera Rubin NVL72 is modeled and checked against its published counts, with
storage, management and a NetBox build to come (#190, #194).

**Outside plant data.** More MicroDuct and bundle makers (#24).

**Reference sheets.** ICT topics on one page, drawn from the models and data with their sources, the same every time, for the docs, social posts and print, as a test bed for drawing ICT data rigorously ([guide](howto/reference-sheets.md), #328). First: RJ45 pinouts. Next: a connector field guide, PoE classes, MPO polarity and optical cable constructions.

**Documentation.** Tutorials on MPO trunks, testing and acceptance, outside plant splicing, WDM
channels, and pathways and conduit (#98 to #102); topic guides for each area (#118); and
versioned documentation (#119).

**0.6: IFC, pathways in 3D, security and A/V (released 2026-12-20; [post](blog/posts/2026-12-20-0-6-ifc-pathways-security-av.md), [press kit](press/0.6/ictdesign-0.6-feature-catalog.pdf)).** Export and import a layout as IFC through IfcOpenShell, as an optional extra, with the enhancements that enable BIM-style tools: one 3D description of a layout, stable element keys and a plan-to-3D coordinate frame, and the OCP data hall profile (#181, #184, #221 to #225, [milestone](https://github.com/eronlloyd/ictdesign/milestone/3)). Telecom rooms with their cabinets, runway, tray, conduit, J-hooks, supports and connected cords write as IFC4X3 or IFC4 that validates, with fill and load on each segment and the same GlobalIds on every issue; files read back, architects' and MEP models read as the site a layout is planned on, and floor plans carry each part's GlobalId ([post](blog/posts/2026-12-13-ifc-telecom-rooms.md), [how-to](howto/ifc.md)). Still to come: the OCP data hall profile (#181, #184). Stable element keys, the plan-to-3D frame, pathway components and reading and writing IFC files are in [`ifc`](reference/ifc/index.md); PON design (#374) and the rest of the power package (#324) are part of 0.6 too, and so is the work moved from 0.5.3: the `spaces.floor` split (#130), type checking (#282), transceivers and parts in the catalog (#364, [how-to](howto/parts-catalog.md)), the rest of wireless (RF over fiber links, active and hybrid DAS, Wi-Fi, RF catalogs, NetBox export and CBRS; #448, #373), the physical channel steps that miss 0.5.3 (#571), the reference sheet library (#417) and the content plans (#422 to #425). Two new disciplines arrive in 0.6 as well. Physical security (#412, [topic guide](topics/security.md)): door openings and hardware sets with egress, fire door and plan checks, door plans and schedules, then cameras with their DORI distances, coverage on the plan, lighting, recording storage and a camera schedule ([door hardware](howto/door-hardware.md), [camera coverage](howto/camera-coverage.md)). A/V rooms (#411, [topic guide](topics/av.md)): rooms with their occupant loads, seating layouts, displays sized by DISCAS, sightlines over a rake, panels and floor boxes, and the room plan, seating chart, elevation and schedule ([display sizing](howto/av-display-size.md), [room drawings](howto/av-room-drawings.md)). Both cite IBC 2021, and every code value in them is pending validation. The style engine closes 0.6 (#540): symbols, renderers and portable style files in the QGIS manner, for 2D drawings, 3D model views and IFC surface styles, with built-in styles for phases, tray fill, colorblind-safe and monochrome prints, and the Revit-like tray look ([how-to](howto/style-files.md)). Still to come: generators in 3D, line caps and joins, layer opacity and blend modes. What missed the 0.6.0 cutoff (posts, how-tos and the content plans, RF over fiber and the rest of wireless, the parts catalog, submittal sheets, the OCP data hall profile and the ERCES clause validation) moves to [0.6.1](https://github.com/eronlloyd/ictdesign/milestone/11).

**0.6.x: wireless design, refined.** A series of 0.6 releases, five or more, each taking
wireless design further: RF over fiber and active and hybrid DAS; Wi-Fi access point counts,
channel plans and cabling; measured surveys and multi-floor coverage; RF catalogs, schedules
and NetBox export; CBRS, private 5G, small cells and neutral host; and validation against the
fire and public safety codes, with antennas, remotes and coax in the IFC model (#373).

**0.7: a routing engine, and security and A/V in the models.** One deterministic engine,
`ictdesign.routing`, that routes pathways and cables in 3D, in either order. Route the cables
through trays and conduit that exist, or route the connections first and size the pathways
they need, with growth scenarios. Every route explains itself: which rules it met, which
values it used and where they came from, and why it beat the next best route. The same input
always gives the same route, so a design can be reviewed, diffed and approved like code. Under
it is a layered graph of pathways, equipment, cables and logical channels, checked by a catalog
of geometric tests. It routes many cables with fill in mind, plans pulls (tension, pull points
and bends), proves A/B routes diverse with any shared tray, riser or room named, and runs
failure what-ifs. On top come the reports: inspector and RCDD reviews, separation of security,
A/V and data cabling, firestop and penetration schedules, and moves, adds and changes that
touch the fewest installed cables. The core stays pure Python, with an optional solver extra
for exact answers. Routes go out through IFC with the 0.6 work, so the two are planned
together (#534). It builds on today's tray routing (#464) and the pathway graph (#271). 0.7 also
refines the physical security and A/V packages and brings them into the 2D and 3D models and
documents. Relative placement (#529), dynamic components (#493) and clash detection (#492)
serve both. And 0.7 experiments widely with the MCP server and agent functions
([milestone](https://github.com/eronlloyd/ictdesign/milestone/2)).

**0.8: focus, flow and fun.** The release is about the people using the library: staying
focused on the design, keeping in flow from idea to drawing, and enjoying the work. Design as
code is refined so that it stays deterministic code in complex models: the same inputs give
the same model, drawings and reports, however many parts, disciplines and changes are
involved. Each discipline owns small layer files in git, combined into one model by a
deterministic function, after the fragments of IFC5; two layers that disagree are an error
unless one explicitly overrides the other. Agents coordinate the design across telecom, A/V
and security, each working from the same checked model.
TopologicPy comes as an optional extra (#115), studied first against what the library's own
graphs, geometry and routing already do, to decide what it is needed for
([milestone](https://github.com/eronlloyd/ictdesign/milestone/9)).

**Later.** A project planner (#5).

## Blog posts

Every package of the library should have at least one post on the [blog](blog/index.md),
showing what it's for in code and drawings. Posts are tagged by package, and
[posts by package](blog/tags.md) lists them, with the packages still to cover. The next post
proposed for each package:

| Package | Next post, proposed |
| --- | --- |
| `optical` | Optical link design: fiber categories, budgets, dispersion and acceptance testing |
| `network` | PON split plans, leaf-spine fabrics and a ROADM path |
| `parts` | Transceivers, direct-attach cables and passive parts in the catalog (#364) |
| `geometry` | Cable cross-sections with `geometry.packing` |
| `copper` | Twisted pair and coax channels against their limits, tested and certified |
| `power` | Power over Ethernet over the real cable: bundles, heating and NEC limits |
| `refsheets` | Reference sheets: ICT topics on one page, drawn from the models, the same every time (#328) |
| `cabling` | Polarity through a channel of MPO trunks and cassettes |
| `pathways` | Sizing a duct bank and a microtrench, drawn |
| `draw` | TRACE rack and interconnect sheets to a construction-document standard (#49) |
| `spaces` | Rack elevations and cross-connects, from a NetBox site |
| `data` | How a reference table is sourced, checked and extended |
| `schematic` | Schematics drawn to the standards: symbols, a legend and identifiers (#161) |
| `ifc` | An architect's model in, a coordinated ICT model out: clashes and re-issues (#354) |
| `markups` | Comments that know what they point at: markups tied to sheets and parts (#445) |
| `security` | Doors and cameras in one plan: hardware sets checked for egress, and a lobby's coverage (#421) |
| `av` | A room from its farthest seat: display size, sightlines and the room's drawings (#420) |
| `cli` | Kept up to date in the [`ictutils` post](blog/posts/2026-12-07-ictutils.md) |

## Toward 1.0

Version 1.0 means a stable API, with no breaking changes within 1.x; data validated against
the standards it cites; and versioned documentation.
