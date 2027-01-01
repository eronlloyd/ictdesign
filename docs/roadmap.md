# Roadmap

Where `ictdesign` is going, and in what order. The plan is tracked in
[issue #149](https://github.com/eronlloyd/ictdesign/issues/149), where the order is open
for discussion. Each finished milestone gets a post on the [blog](blog/index.md), and every
change is under [releases](releases/index.md).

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
| 0.5.1 | 2026-12-13 | [OTDR traces, power and reference sheets](blog/posts/2026-12-13-0-5-1-traces-power-sheets.md): SR-4731 files read, written and compared with the design, the start of the `power` package, and channels, racks and assemblies as text |
| 0.5.2 | 2026-12-13 | [Connectors and pluggable form factors](blog/posts/2026-12-13-0-5-2-connectors-and-form-factors.md): six more connectors, form factors from SFP to OSFP-XD, each with a reference sheet |
| 0.5.3 | 2026-12-16 | [Agents, wireless, IP plans and the physical channel](blog/posts/2026-12-16-0-5-3-wireless-ip-plans-problems.md): an [MCP server](howto/mcp-server.md), one `Problem` type for every check, passive DAS and ERCES coverage, an IP address planner, and cabling from the outlet to the entrance |
| 0.6 | 2026-12-20 | [IFC, pathways in 3D, security and A/V](blog/posts/2026-12-20-0-6-ifc-pathways-security-av.md): layouts written and read as IFC, cables routed through tray, physical security and A/V packages, PON design, the rest of the power package and style files ([press kit](press/0.6/ictdesign-0.6-feature-catalog.pdf)) |
| 0.6.1 | 2026-12-26 | [Python 3.12, AI racks and design guides](blog/posts/2026-12-26-0-6-1-python-3-12-ai-racks.md): Python 3.12 and 3.13, the tools to install and check AI racks, three [design guides](resources/design-guides/index.md), long drawings over pages, tray offsets and route elevations, and Wi-Fi channel plans |
| 0.6.2 | 2027-01-01 | [Long assemblies, PON orders and a Wi-Fi survey](blog/posts/2027-01-01-0-6-2-long-assemblies-pon-orders.md): assemblies and hybrid cables spread over pages and sheets, generic [PON parts](reference/network/pon/parts.md) with your own part numbers, [markups cloned](howto/markups.md#clone-markups-to-other-sets) from one drawing set to others, a guide to calibrating a Wi-Fi prediction, and closer supports for PVC conduit |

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

## Next

Each milestone lists its open and closed issues on GitHub. The order is open for discussion in
[the roadmap issue](https://github.com/eronlloyd/ictdesign/issues/149).

**Carried over from 0.6.2.** Open work that 0.6.2 leaves for the releases after it:

- **AI halls:** Open Rack frames and the OCP hall profiles (#935, #181), DC power for AI halls
  (#936) and liquid cooling (#937).
- **IFC:** adding a design to an architect's model without losing any of the building (#945).
- **Validation:** the ERCES clauses against IFC 510, NFPA 1225 and BICSI 006 (#565).
- **Docs:** the rest of the content plans (#421 to #423, #426, #428, #978).

**0.6.x: wireless design, refined.** A series of 0.6 releases, five or more, each taking
wireless design further: RF over fiber and active and hybrid DAS; Wi-Fi access point counts,
channel plans and cabling; measured surveys and multi-floor coverage; RF catalogs, schedules
and NetBox export; CBRS, private 5G, small cells and neutral host; and validation against the
fire and public safety codes, with antennas, remotes and coax in the IFC model (#373). The
first piece, [RF over fiber links](reference/network/wireless/rfof.md), is in 0.6.0.

**0.7: a routing engine, outside plant, and security and A/V in the models**
([milestone](https://github.com/eronlloyd/ictdesign/milestone/2)).

The [routing engine](reference/routing.md) (#534) is deterministic: it routes pathways and
cables in 3D, in either order, through trays and conduit that exist, or from the connections
first, sizing the pathways they need with growth scenarios. Every route explains itself: which
rules it met, which values it used and where they came from, and why it beat the next best
route. The same input always gives the same route, so a design can be reviewed, diffed and
approved like code. Its first version is in 0.6.0
([post](blog/posts/2026-12-20-routing-engine.md)). In 0.7 it gives way and tries again when
trays fill, proves A/B routes diverse with any shared tray, riser or room named, takes its
demand from the network fabric, and is measured against an exact solver, an optional extra
(#605). Reports follow: inspector and RCDD reviews, separation of security, A/V and data
cabling, firestop and penetration schedules, and moves, adds and changes that touch the fewest
installed cables.

The milestone has been closed to new ideas since December 26. It keeps the work underway,
defects, and what the data hall planner needs. Much of it is merged to the 0.7 branch, and none
of it is released yet:

- **A data hall planner** (#980): from a layout file or a short brief to a numbered sheet set.
  Merged so far are the brief, which infers and recommends the rest (#1185), and the sheet set
  (#1288). Rows, corridors and pods fitted around a room's columns (#994), halls that mix
  several kinds of block (#1188) and racks placed by rules (#967) are open.
- **AI halls:** cable tray capacity per MW and tray density branch by branch (#705, #969), Open
  Rack frames (#935), DC power (#936) and liquid cooling (#937).
- **Pathways and supports:** strut frames, trapezes and pod racking with load checks
  (#1099, #1110), J-hooks and other open supports (#1092, #1095), and fiber raceway (#1081)
  are merged.
  Raised floors (#1140) and more tray fittings and supports (#1082 to #1084) are open.
- **Outside plant** (#670), merged: poles, strand, duct systems, hand holes and their cables on
  one site model, with PON designs on it (#768) and fiber routes laid over civil plans (#743).
- **Drawings:** both unit systems on a sheet set (#1015) and any length unit read and shown
  (#1011) are merged. Style and label rules on every object (#1222, #1223), a firm's own title
  block (#1294), revision clouds (#1293) and drawings that carry their design (#964) are open.
- **Designs explained step by step:** a record of a design's steps, drawn one at a time
  (#1280), played, stepped and paused (#1281).
- **Models:** a design added to an architect's IFC model without losing any of the building
  (#945), modules stamped many times (#548), and one catalog of racks, devices, modules and
  cables (#1041).
- **Security and A/V** refined and brought into the 2D and 3D models and documents.
- **Agents:** experiments with the MCP server and agent functions, and design corrections kept
  as rules the library checks (#763).
- **A simpler API:** the packages split into clearer modules, names settled and calls simplified,
  on the way to a stable 1.0.

**0.7.1** ([milestone](https://github.com/eronlloyd/ictdesign/milestone/15)) is the first of
several dot releases that refine what 0.7 brings, before 0.8. It has fiber to the home tested on
whole neighborhoods (#758, #772), guide lines that pathways follow (#1152), a tray's type and
finish chosen from its environment and load (#1085), pulling heads on cable assemblies (#971),
one command that validates a design (#1289), and BCF and IDS, the companion formats to IFC
(#1316).

**0.8: focus, flow and fun** ([milestone](https://github.com/eronlloyd/ictdesign/milestone/9)).
The release is about the people using the library: staying
focused on the design, keeping in flow from idea to drawing, and enjoying the work. Design as
code is refined so that it stays deterministic code in complex models: the same inputs give
the same model, drawings and reports, however many parts, disciplines and changes are
involved. Each discipline owns small layer files in git, combined into one model by a
deterministic function, after the fragments of IFC5; two layers that disagree are an error
unless one explicitly overrides the other. Agents coordinate the design across telecom, A/V
and security, each working from the same checked model, and product, design, install and
operations teams each read that model in their own terms (#943). Routing goes on to geographic
graphs, PON trees and trays sized from their cables (#606). Codes and standards become checks a
design is assessed against (#639), devices are modeled as NetBox does it (#625), and elements
are placed relative to each other (#529) from one definition for every view (#493). The API,
element ids, the [file format](https://github.com/eronlloyd/ictdesign/issues/991) and the
command line (#105) settle on the way to 1.0, and the repositories are made ready for outside
contributors (#675).
TopologicPy comes as an optional extra (#115), studied first against what the library's own
graphs, geometry and routing already do, to decide what it is needed for.

**Later** ([milestone](https://github.com/eronlloyd/ictdesign/milestone/12)). New ideas and work
for after 1.0, which hold up no release: telecom room elements (#624), high-density optical
distribution frames (#904), a small telecom building's generator, cooling, lighting and costs
(#946), clash detection between two models (#492), project phasing (#553), and redactions and
pasted copies detected in PDFs (#739). A project planner (#5) has no milestone yet.

**Content** ([milestone](https://github.com/eronlloyd/ictdesign/milestone/13)). Posts, how-tos,
guides and reference sheets are written when there is time, and hold up no release.

## By area

Work that runs across the milestones, and what is still open in each area.

**Validation against the published standards.** Check every provisional value against the
standard it cites: ANSI/TIA-568.3, multimode fiber categories, IEC connector grades, TIA-606,
TIA-598, IEEE 802.3, the NEC, TIA-569 and its peers, OIF 400ZR, the floor and hall checks and
the copper limits (#77 to #85, #126, #136).

**Consistency across the library.** One way to do each thing before 1.0. One set of loss
constants (#127), one `Problem` type and `check()` shape (#128), units in every name (#129) and
NumPy docstrings throughout (#117) are done; locality of concern in `spaces` is still open
(#130).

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
[`spaces.capacity`](reference/spaces/capacity.md)), and a layout checked for drift from its plan
([`planning.fit`](reference/planning/fit.md)). Next: racks and fiber rollup built from it, a capacity stack drawing and a plan-driven
power single line.

**Data hall planning tool.** State a compute requirement and the design rules once, as
building blocks in code, and let the library size the hall, test fit it, draw it and check it,
in place of a sizing spreadsheet and a CAD test fit (#197). Started in
[`planning`](reference/planning/index.md): BICSI 002 availability classes and compute rack data
(#198), ICT, electrical, mechanical and architectural modules that compose a capacity plan
(#199), parameter sweeps (#200), a test fit generated from the plan (#201), review drawings
(#202), graphs for failure analysis (#203) and case files run by `ictutils plan` (#204); see
the [post](blog/posts/2026-12-09-planning.md). Next: the classes checked against BICSI 002
itself, and stress tests on synthetic layouts from one hall to many.

**NetBox and integrations.** NetBox exports that load into NetBox 4.7 as they are
(#122, #123, #132), and `ictutils` for data pipelines (#105, #125). The MCP server for
agent-driven design (#58) shipped in 0.5.3 ([guide](howto/mcp-server.md)).

**Copper and Power over Ethernet.** Coaxial and twisted-pair channels, and PoE bundle heating
and NEC limits on top of the port and switch budgets (#74, #135).

**Power.** The circuits that feed ICT equipment, in the [`power`](reference/power/index.md)
package (#324), done in 0.6: [PoE](reference/power/poe.md),
[conductors](reference/power/conductors.md) and their [ampacity](reference/power/ampacity.md),
[branch circuits](reference/power/circuits.md), [−48 V and 380 V DC plants](reference/power/dc.md),
[batteries](reference/power/batteries.md) and [rack-scale UPS](reference/power/ups.md),
[fault managed power](reference/power/fmp.md), [single-pair power](reference/power/podl.md),
[Open Rack V3 48 V racks](reference/power/ocp.md) and
[power for NetBox](reference/power/netbox.md), with single lines drawn by
[`schematic.models`](reference/schematic/models.md), failure paths checked by
[`planning.graphs`](reference/planning/graphs.md) and an optional power plane in
[TRACE](standards/trace.md#annex-c-normative-optional-the-power-plane). Next: row and room
UPS, and OCP battery backup units.

**Optical links.** OSNR and amplifier cascades (#68), an optical interface catalog with
application codes and FEC thresholds (#69), and installed-link test limits and acceptance
reports (#70).

**Drawings and construction documents.** The next TRACE draft, from an outside review of the draft (#258 to #264), then TRACE detail sheets and row bedsheets (#53, #54).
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
from DGX H100 to Vera Rubin NVL72 is modeled and checked against its published counts, and
built in NetBox down to every port, with the storage fabrics of the earlier generations still to
come (#190, #194).

**Outside plant data.** More MicroDuct and bundle makers (#24).

**Reference sheets.** ICT topics on one page, drawn from the models and data with their sources, the same every time, for the docs, social posts and print, as a test bed for drawing ICT data rigorously ([guide](howto/reference-sheets.md), #328). They are on the [Reference sheets](resources/reference-sheets.md) page to download; the catalog of what comes next is in #417.

**Documentation.** Next: tutorials on MPO trunks, testing and acceptance, outside plant splicing, WDM
channels, and pathways and conduit (#98 to #102); topic guides for each area (#118); and
versioned documentation (#119).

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
