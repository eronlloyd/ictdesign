---
index: 340
group: "Drawings and sheets"
summary: "one ICT topic on one page, drawn from the library's models with its sources, the same every time, sized for the docs, social posts and print."
---

# Make a reference sheet

A reference sheet explains one ICT topic on one page, such as which pins of an RJ45 plug each
application uses, for the docs, for print or for a post. The library draws these sheets from
its own models and data instead of anyone drawing them by hand, so they are rigorous in ways a
hand-made or AI-generated infographic isn't:

- **The same every time.** One library version draws a sheet the same way, byte for byte, so
  a test can pin it and a reviewer sees every change.
- **Computed, not typed.** Every pin, color and number on a sheet comes from a model call or
  a data row, and the sheet changes when the data does.
- **Sourced.** Each sheet lists where its values come from, and says which standards they
  still have to be checked against.

This recipe uses [`refsheets`](../reference/refsheets.md), which holds the sheets, and
[`refsheets.layout`](../reference/refsheets/layout.md), which puts them on a page.
[#328](https://github.com/eronlloyd/ictdesign/issues/328) tracks the topics planned. Every
sheet in the library is on the [Reference sheets](../resources/reference-sheets.md) page, to print or download.

## Draw a sheet from the library

`sheet()` draws a sheet by its name, and `SHEETS` lists them all:

```pycon
>>> from ictdesign.refsheets import SHEETS, sheet
>>> # Every sheet in the library
>>> sorted(SHEETS)
['25-pair-color-code', 'a-door-wired', 'aerial-clearances', 'ai-interconnects', 'av-transports', 'bend-radius', 'bonding-riser', 'breakouts', 'busbar-and-liquid-loop', 'cable-categories', 'cable-listings', 'cable-tray-parts', 'cable-tray-sizes', 'common-equations', 'conduit-pulling', 'connector-field-guide', 'connector-splice-loss', 'connector-types', 'connector-variants', 'copper-certification', 'copper-channel', 'das-link-budget', 'das-passives', 'dc-plants', 'dispersion-limits', 'display-size', 'door-hardware-at-a-glance', 'dori-at-a-glance', 'duct-banks', 'dwdm-grids', 'end-face-zones', 'erces-at-a-glance', 'fault-managed-power', 'fiber-cables', 'fiber-color-code', 'fiber-per-gpu', 'fiber-reach', 'hand-holes-and-vaults', 'horizontal-cabling', 'horizontal-pathways', 'ipv4-subnetting', 'ipv6-addressing', 'leaf-spine-fabrics', 'link-fault-guide', 'messenger-strand', 'mpo-polarity', 'optical-loss-budget', 'osp-cables', 'otdr-event-signatures', 'outside-plant-symbols', 'placing-by-statements', 'plug-id-card', 'pluggable-form-factors', 'poe-at-a-glance', 'poe-bundle-limits', 'pon-at-a-glance', 'power-side-by-side', 'rack-anatomy', 'radio-bands', 'rail-optimized-fabrics', 'reading-a-splice-diagram', 'reading-an-otdr-trace', 'rf-basics', 'rf-connectors', 'rj45-pinouts', 'room-acoustics', 'seating-and-access', 'spe-and-podl', 'speaker-lines', 'split-plans', 'telco-console', 'tia-606-identifiers', 'tier1-testing', 'transceiver-names', 'tray-fill-and-spans', 'units-for-ict', 'ups-topologies', 'vehicle-barrier-ratings', 'wavelength-bands', 'which-standard', 'wifi-bands-and-walls', 'working-clearances']
>>> # Pick one by its name
>>> s = sheet("rj45-pinouts")
>>> s.title
'RJ45 pinouts: T568A, T568B and the pins each application uses'
>>> # The page sizes it comes in
>>> s.formats
('wide', 'letter', 'a4')
>>> # Draw it at one of them
>>> d = s.page("wide")
>>> d.view
(0.0, 0.0, 480.0, 270.0)
```

<!-- output: d as rj45-pinouts-wide.svg -->
![The RJ45 pinouts reference sheet: T568A and T568B plug faces with their wires in pin order, and a table of each pin's wire and pair in both schemes, its 10/100BASE-T and 1000BASE-T signal and its polarity under PoE Alternative A, Alternative B and 4-pair, with notes, sources and a mark that the values are still to be verified](images/rj45-pinouts-wide.svg)

`page()` lays the sheet out on a format and gives a `Drawing`. The pins come from
[`copper.pinouts`](../reference/copper/pinouts.md) and its data file
[`copper_pinouts.toml`](../reference/data/copper_pinouts.md), and so does the sources line
under the drawing.

The connector field guide draws every plug in
[`parts.plugs`](../reference/parts/plugs.md) at one scale, so their sizes compare, with the
ferrule, fiber and contact facts its data file [`plugs.toml`](../reference/data/plugs.md)
cites:

```pycon
>>> d = sheet("connector-field-guide").page("wide")
```

<!-- output: d as connector-field-guide-wide.svg -->
![The connector field guide: LC, SC, MU, FC, ST, E2000, SN, CS, MDC, MPO, MMC, RJ45 and F plugs, each with its face and side view at one scale and the ferrule, fiber, contact or thread facts its source cites, and a legend of the housing colors for singlemode UPC and APC, multimode OM1 and OM2, OM3 and OM4, OM5 and copper](images/connector-field-guide-wide.svg)

Connector types groups the same plugs by family (one round ferrule, two ferrules in one plug,
MT multi-fiber, copper) and draws each fiber plug's face in both singlemode housing colors, UPC
blue and APC green, with the standard or maker that defines it. A panel draws the end-face
polishes in profile, PC, UPC and APC with its 8° angle, each with the least mated return loss
that [`parts.joins`](../reference/parts/joins.md) gives for an adapter:

```pycon
>>> types = sheet("connector-types")
>>> # The title counts its rows, so it stays right
>>> types.title
'Connector types: 13 plugs and 3 end-face polishes'
>>> # Look up one item's data
>>> types.item("apc")[1]["return_loss_db"]
60
>>> # Draw the sheet
>>> d = types.page("wide")
```

<!-- output: d as connector-types-wide.svg -->
![Connector types: LC, SC, MU, FC, ST and E2000 with one round ferrule, SN, CS and MDC with two ferrules in one plug, MPO and MMC with an MT ferrule, and RJ45 and F copper plugs, each with its standard or maker, its face in UPC blue and APC green, its side view and its facts, beside a panel of the PC, UPC and APC end faces in profile with their least mated return loss of 20, 40 and 60 dB](images/connector-types-wide.svg)

Pluggable form factors draws every transceiver module size in
[`parts.formfactors`](../reference/parts/formfactors.md), from the top, the side and the
front, to one scale, with the sizes its data file
[`form_factors.toml`](../reference/data/form_factors.md) cites from the MSA and SFF
specifications. Form factors that share a module, such as SFP28 and SFP56, share a row, each
with its lanes, speeds, management interface and power:

```pycon
>>> ff = sheet("pluggable-form-factors")
>>> ff.title
'Pluggable form factors: SFP, QSFP and OSFP families'
>>> # The speeds an OSFP can run
>>> ff.item("osfp")[1]["speeds"]
'8 × 50G = 400G, 8 × 100G = 800G, 8 × 200G = 1.6T'
>>> # Draw the sheet
>>> d = ff.page("wide")
```

<!-- output: d as pluggable-form-factors-wide.svg -->
![Pluggable form factors: the SFP, SFP-DD, QSFP, QSFP-DD, OSFP, OSFP-RHS and OSFP-XD modules drawn from the top, the side and the front at one scale with their width, height and overall length dimensioned, and beside each the form factors that use it with their lanes, speeds, management interface and power](images/pluggable-form-factors-wide.svg)

PoE at a glance charts the power each class gets at the switch and at the device, from
[`copper.poe`](../reference/copper/poe.md), with the most each PSE type allocates at a port
from [`power.poe`](../reference/power/poe.md):

```pycon
>>> d = sheet("poe-at-a-glance").page("wide")
```

<!-- output: d as poe-at-a-glance-wide.svg -->
![PoE at a glance: a bar chart of the power allocated at the PSE and available at the device for classes 1 to 8, from 4 and 3.84 W for Class 1 to 90 and 71.3 W for Class 8, beside a table of PSE types 1 to 4 with their standard, voltage, pairs, classes, most power at a port and current per pair set](images/poe-at-a-glance-wide.svg)

MPO polarity traces every fiber of methods A, B and C through its parts, with
`polarity_drawing` from [`cabling.polarity`](../reference/cabling/polarity.md), so each
crossing is where the model puts it. Its best format is a portrait page:

```pycon
>>> d = sheet("mpo-polarity").page("portrait")
```

<!-- output: d as mpo-polarity-portrait.svg -->
![MPO polarity: methods A, B and C, each a channel of an A-to-B cord, a transition, an adapter, a trunk, an adapter, a transition and a cord, with twelve fibers drawn in their TIA-598 colors, crossing in the cord for method A, turned over in the trunk and KU-KU adapters for method B, and pair by pair in the trunk for method C, every transmit fiber reaching a receive lane](images/mpo-polarity-portrait.svg)

Optical cable sizes compares loose tube, flat ribbon and rollable ribbon cables by fiber
count, from [`cabling.constructions`](../reference/cabling/constructions.md) and its data
file [`fiber_constructions.toml`](../reference/data/fiber_constructions.md), where each
cable is a row from its maker's data sheet. The cross-sections are drawn at one scale:

```pycon
>>> d = sheet("fiber-cables").page("wide")
```

<!-- output: d as fiber-cables-wide.svg -->
![Optical cable sizes: a bar chart of the outside diameter of twenty loose tube, flat ribbon and rollable ribbon cables from 72 to 6912 fibers, labeled with fibers per square millimeter, from 0.7 for loose tube to 9.9 for a 6912-fiber rollable ribbon cable, beside four cables drawn end on at one scale: a 288-fiber loose tube, an 864-fiber flat ribbon, a 1728-fiber and a 6912-fiber rollable ribbon cable](images/fiber-cables-wide.svg)

Fiber color code gives the twelve TIA-598 colors that number fibers and tubes, the tracer
stripes for positions 13 to 48, and how a fiber is found by its tube's color and its own,
worked out for fiber 37 of a 144-fiber cable by `cabling.splices.strand`. The colors come from
[`fiber_colors.toml`](../reference/data/fiber_colors.md), with the premises jacket colors:

```pycon
>>> d = sheet("fiber-color-code").page("wide")
```

<!-- output: d as fiber-color-code-wide.svg -->
![Fiber color code: the twelve colors 1 blue, 2 orange, 3 green, 4 brown, 5 slate, 6 white, 7 red, 8 black, 9 yellow, 10 violet, 11 rose and 12 aqua, each repeated with a black, orange and green tracer stripe for positions 13 to 48; beside them fiber 37 of a 144-fiber cable found as the blue fiber in tube 4, brown, and the premises jacket colors yellow for OS1 and OS2, orange for OM1 and OM2, aqua for OM3 and OM4 and lime green for OM5](images/fiber-color-code-wide.svg)

Reading an OTDR trace draws a synthetic trace of a designed campus link with
[`optical.otdr`](../reference/optical/otdr.md), the designed events from
[`optical.testing`](../reference/optical/testing.md) above it, then zooms in on each kind of
event: a connection's spike and step, a splice's step, a bend shot at 1310 and 1550 nm, and
the end of the fiber. Every loss and reflectance on it is read from the traces:

```pycon
>>> otdr = sheet("reading-an-otdr-trace")
>>> # One event on the trace, and its loss
>>> otdr.item("1550-3")[1]["what"], otdr.item("1550-3")[1]["loss_db"]
('Bend', 0.6)
>>> # Draw the sheet
>>> d = otdr.page("wide")
```

<!-- output: d as reading-an-otdr-trace-wide.svg -->
![Reading an OTDR trace: the whole 1310 nm trace of a 2.7 km campus link with its event table, beside four zoomed panels: a connection at 150 m with a spike and a 0.38 dB step, a splice at 1,350 m with a 0.15 dB step, a bend at 1,950 m losing 0.10 dB at 1310 nm and 0.60 dB at 1550 nm, and the end of the fiber at 2,700 m](images/reading-an-otdr-trace-wide.svg)

Fiber reach charts how far each Ethernet application goes on each fiber, from the rows in
[`ethernet_pmds.toml`](../reference/data/ethernet_pmds.md) that
[`optical.ethernet`](../reference/optical/ethernet.md) reads, multimode in meters on the left
and single-mode in kilometers on the right:

```pycon
>>> from ictdesign.optical.ethernet import pmd
>>> # The sheet and the library use the same numbers
>>> pmd("400GBASE-SR4.2").reach_m("OM4")
100
>>> # Draw the sheet
>>> d = sheet("fiber-reach").page("wide")
```

<!-- output: d as fiber-reach-wide.svg -->
![Fiber reach: bars for seven multimode applications from 10GBASE-SR to 800GBASE-SR8 on OM3, OM4 and OM5, falling from 300 to 400 m at 10 Gb/s to 60 to 150 m above it, beside bars for nine single-mode applications from 500 m for DR to 10 km for LR](images/fiber-reach-wide.svg)

IPv4 subnetting is a portrait sheet for print: a worked address in binary, every prefix
length from /8 to /32 as [`network.subnet`](../reference/network/subnet.md) calculates it,
and the special-purpose blocks from
[`ipv4_special.toml`](../reference/data/ipv4_special.md):

```pycon
>>> from ictdesign.network.subnet import special_range
>>> # What a special address is for
>>> special_range("100.70.1.2").use
'Shared address space (carrier-grade NAT)'
>>> subnetting = sheet("ipv4-subnetting")
>>> # This one is made for upright paper
>>> subnetting.formats
('letter-portrait', 'a4-portrait')
>>> d = subnetting.page("letter-portrait")
```

<!-- output: d as ipv4-subnetting-letter-portrait.svg -->
![IPv4 subnetting: the worked example 192.168.10.77/26 in binary with 26 network bits and 6 host bits, its network 192.168.10.64, broadcast 192.168.10.127 and 62 usable hosts; tables of prefix lengths /8 to /32 with mask, wildcard, addresses and usable hosts; and the special-purpose blocks from 0.0.0.0/8 to 255.255.255.255/32 with the RFC that sets each aside](images/ipv4-subnetting-letter-portrait.svg)

Optical loss budget, worked sets each step as an equation with
[`draw.equations`](../reference/draw/equations.md): the link attenuation from
[`optical.budget`](../reference/optical/budget.md)'s `calculate_loss`, the attenuation a
10GBASE-LR pair allows from `calculate_power`, the power at the receiver and the spare. The
numbers are the library's, not the drawn expression's:

```pycon
>>> # The loss of the worked link, and the most allowed
>>> budget = sheet("optical-loss-budget")
>>> budget.item("total")[1]["loss_db"], budget.item("allowed")[1]["loss_db"]
(2.4, 6.2)
>>> d = budget.page("wide")
```

<!-- output: d as optical-loss-budget-wide.svg -->
![Optical loss budget, worked: four steps for a 2.5 km 10GBASE-LR link at 1310 nm. Link loss A = α·L + n_c·a_c + n_s·a_s = 0.4 dB/km × 2.5 km + 2 × 0.5 dB + 4 × 0.1 dB = 2.4 dB; allowed A_max = P_min − S_rx − P_pen − M = 6.2 dB; received power −10.6 dBm against −14.4 dBm; 3.8 dB spare; beside a stacked bar of fiber, connectors, splices and the margin to keep against the 6.2 dB allowed, and a table of the components](images/optical-loss-budget-wide.svg)

Anatomy of a copper channel draws the parts from the switch to the device, which of them
make the permanent link, and the limits [`copper.transmission`](../reference/copper/transmission.md)
holds each to:

```pycon
>>> from ictdesign.copper.transmission import combined_cord_length_m
>>> # The longest cords this 90 m link allows
>>> combined_cord_length_m(90, cord_awg=26)
8.0
>>> d = sheet("copper-channel").page("wide")
```

<!-- output: d as copper-channel-wide.svg -->
![Anatomy of a copper channel: switch, equipment cord, patch panel 1, patch cord, patch panel 2, horizontal cable, an optional consolidation point 3, cable, outlet 4, work area cord and device; the permanent link from patch panel 2 to the outlet, at most 90 m with 3 connections, and the channel from cord end to cord end, at most 100 m with 4; a chart of channel insertion loss across frequency for Categories 5e, 6 and 6A, and a table of the length, connection, cord and skew rules](images/copper-channel-wide.svg)

PON at a glance puts the wavelengths of GPON and XGS-PON on one scale, the attenuation
range of every class from [`network.pon`](../reference/network/pon.md), and a 1:32
split worked to the loss at one ONT with `ont_losses`:

```pycon
>>> from ictdesign.refsheets.pon import worked
>>> # The worked example: loss, allowed range, and does it pass
>>> ont = worked()
>>> round(ont.loss.nominal_db, 2), ont.range_db, ont.passes
(22.34, (13, 28), True)
>>> d = sheet("pon-at-a-glance").page("wide")
```

<!-- output: d as pon-at-a-glance-wide.svg -->
![PON at a glance: downstream and upstream bands on a 1250 to 1600 nm scale for GPON B+ (1480 to 1500 and 1260 to 1360 nm), GPON C+ (1480 to 1500 and 1290 to 1330 nm) and XGS-PON (1575 to 1580 and 1260 to 1280 nm); the attenuation ranges of classes B+ 13 to 28 dB, C+ 17 to 32, N1 14 to 29, N2 16 to 31, E1 18 to 33 and E2 20 to 35 dB with the worked split's 22.34 dB marked; a table of the systems' rates and bands; and the 1:32 split's loss item by item](images/pon-at-a-glance-wide.svg)

## Pick a format

`FORMATS` has the sizes for sharing and for print. A social format is drawn so that its PNG
comes out at exactly its size in pixels:

```pycon
>>> from ictdesign.refsheets import FORMATS
>>> # Sizes made for social media
>>> for f in FORMATS.values():
...     print(f"{f.name:9} {f.width_px} × {f.height_px}  {f.use}")
square    1080 × 1080  1080 × 1080 px: Instagram, LinkedIn, X
portrait  1080 × 1350  1080 × 1350 px (4:5): Instagram, LinkedIn
wide      1920 × 1080  1920 × 1080 px (16:9): docs, slides, X, LinkedIn
card      1200 × 630  1200 × 630 px: link previews (Open Graph)
letter    2200 × 1700  US Letter, landscape: print and PDF
a4        2339 × 1654  ISO A4, landscape: print and PDF
letter-portrait 1700 × 2200  US Letter, portrait: print and PDF
a4-portrait 1654 × 2339  ISO A4, portrait: print and PDF
```

The paper formats (`paper` is true) are the ones printed from a PDF, and the Reference sheets page
offers a PDF of each one a sheet is made for.

Type is sized to the page's short side, so every format has the same proportions. A sheet
lists the formats it's made for, best first; `check()` says when text would be too small to
read on one, which is why the RJ45 sheet, with its wide pin table, isn't offered as a square:

```pycon
>>> # No problems on the wide page
>>> s.check("wide")
[]
>>> # The square page is too small for this sheet
>>> s.check("square")[0].message
"93 text item(s) under 11 px, the smallest 5.8 px ('1')."
```

## Write it out

`svg()`, `png()` and `pdf()` give the file's bytes, and `digest()` the SHA-256 of its SVG.
The PDF is written without a timestamp or random file id, so it is as repeatable as the SVG:

```python
from ictdesign.refsheets import sheet

s = sheet("rj45-pinouts")
# A drawing for the web
with open("rj45-pinouts.svg", "wb") as f:
    f.write(s.svg("wide"))
# A picture for a slide or a post
with open("rj45-pinouts.png", "wb") as f:
    f.write(s.png("wide"))  # 1920 × 1080, needs Pillow
# A page to print
with open("rj45-pinouts.pdf", "wb") as f:
    f.write(s.pdf("letter"))  # needs reportlab
# The same sheet always gives the same drawing
assert s.digest("wide") == sheet("rj45-pinouts").digest("wide")
```

Every sheet credits the library with the ictdesign.dev logo and its version, and carries a notice,
by default © the release's year ictdesign.dev · CC BY 4.0. Both are in the footer, in the
SVG's `<metadata>` (Dublin Core and the Creative Commons license, which Inkscape reads) and in
the PDF's document information:

```pycon
>>> from ictdesign.refsheets import notice
>>> # The credit line in the footer
>>> notice("2026")
'© 2026 ictdesign.dev · CC BY 4.0'
>>> # The license is recorded in the file too
>>> s.metadata(version="0.5.0", year="2026")["license"]
'https://creativecommons.org/licenses/by/4.0/'
```

The footer's logo links to [ictdesign.dev](https://www.ictdesign.dev/) in the SVG and the PDF
([links in drawings](links.md)). The year is the library release's, not the clock's, so a sheet doesn't change when the year
does. Give your own sheet a `notice` and `license_url` for your own terms.

Each sheet has its own revision, which the footer shows after its name (`r1`) and its data
names. It goes up whenever what the sheet shows changes, so a printed copy can be told from
a newer one; the tests fail when a sheet's drawing changes and its revision doesn't. A topic
that needs more than one page gives the bodies of its further pages as `more`: each is drawn
under the same title, notes and sources, the footer numbers the pages, and the PDF holds them
all. Its Producer and Author are ictdesign.dev.

```pycon
>>> # How many times it changed, and its pages
>>> s.revision, s.pages
(3, 1)
```

The sheet's alt text is the SVG's description, ready for the `alt` of an image or a post:

```pycon
>>> # A description for people who can't see it
>>> print(s.alt[:96])
RJ45 plug faces and a pin table. T568A wires pins 1 to 8 white/green, green, white/orange, blue,
```

## Use the data behind a sheet

Every sheet carries the data it draws, so the same facts can be looked up, linked and reused
without the drawing. `data` holds its tables, one per kind of item (the pins, plugs, classes,
methods or cables it shows), and each item has an id that stays the same while the item is on
the sheet. An item's path, `<sheet>/<item>`, is the stable name to link to:

```pycon
>>> s = sheet("poe-at-a-glance")
>>> # The tables behind the sheet
>>> [t.name for t in s.data]
['classes', 'types']
>>> # Every row has a name of its own
>>> s.items()[:4]
['class-1', 'class-2', 'class-3', 'class-4']
>>> s.item_path("class-4")
'poe-at-a-glance/class-4'
>>> # One row, as a list of labels and values
>>> table, row = s.item("class-4")
>>> [(f.label, table.text(row, f)) for f in table.fields]
[('Class', 'Class 4'), ('Allocated at the PSE', '30 W'), ('Available at the device', '25.5 W'), ('Needs four pairs', 'No')]
```

Each table's fields carry their unit in their name and say it again in `unit`, and every row
cites its `source`. `data_csv()` writes a table as CSV, and `data_json()` writes every table
with the sheet's credit, notice, license, sources and the standards still to be verified, as
repeatably as the sheet itself:

```pycon
>>> # A table for a spreadsheet: its first line names the columns
>>> print(s.data_csv("classes").decode().splitlines()[0])
id,name,pse_w,pd_w,four_pair,source
>>> import json
>>> # All tables as JSON, with the credit and what to verify
>>> doc = json.loads(s.data_json(version="0.5.0", year="2026"))
>>> doc["rights"], doc["verify"]
('© 2026 ictdesign.dev · CC BY 4.0', ['IEEE 802.3 Clauses 33 and 145 (#82)'])
>>> doc["tables"][0]["items"][3]["path"]
'poe-at-a-glance/class-4'
```

`item_sheet()` makes a one-page data sheet for one item, for print or a PDF: every value it
has with its unit, its source and what is still to be verified, with its path in the footer:

```pycon
>>> # One row as a page of its own
>>> d = s.item_sheet("type-3").page("letter")
```

<!-- output: d as poe-at-a-glance-type-3-letter.svg -->
![A Letter data sheet titled Type 3, with a table of its standard, IEEE 802.3bt, its voltages, pairs, highest class, the most it allocates at a port, 60 W, its current per pair set and loop resistance, over its source and the standards still to be verified](images/poe-at-a-glance-type-3-letter.svg)

The data of every sheet in the library is here to download, written by
`scripts/refsheet_data.py`, which also writes the [Reference sheets](../resources/reference-sheets.md) page
that lists them. The sheets' PDF, PNG and SVG files are drawn when the docs site is built
(`scripts/refsheet_data.py --downloads`), and each GitHub release carries a zip of every
sheet's PDFs:

| Sheet | Data |
| --- | --- |
| RJ45 pinouts | [JSON](data/rj45-pinouts.json) · [pins CSV](data/rj45-pinouts-pins.csv) |
| Connector field guide | [JSON](data/connector-field-guide.json) · [plugs CSV](data/connector-field-guide-plugs.csv) |
| Connector types | [JSON](data/connector-types.json) · [types CSV](data/connector-types-types.csv) · [polishes CSV](data/connector-types-polishes.csv) |
| Pluggable form factors | [JSON](data/pluggable-form-factors.json) · [form factors CSV](data/pluggable-form-factors-form-factors.csv) |
| PoE at a glance | [JSON](data/poe-at-a-glance.json) · [classes CSV](data/poe-at-a-glance-classes.csv) · [types CSV](data/poe-at-a-glance-types.csv) |
| MPO polarity | [JSON](data/mpo-polarity.json) · [methods CSV](data/mpo-polarity-methods.csv) |
| Optical cable sizes | [JSON](data/fiber-cables.json) · [cables CSV](data/fiber-cables-cables.csv) |
| Fiber color code | [JSON](data/fiber-color-code.json) · [positions CSV](data/fiber-color-code-positions.csv) · [jackets CSV](data/fiber-color-code-jackets.csv) |

## Make a sheet of your own

A `ReferenceSheet` takes a title, the drawing it explains, alt text and at least one source;
a lede, notes, the standards still to be verified and its formats are optional. Draw the body
with the library and take every value on it from a model, so the sheet stays right:

```pycon
>>> from ictdesign.copper.poe import power_class
>>> from ictdesign.draw.chart import Axis, BarChart, Series
>>> from ictdesign.refsheets import ReferenceSheet
>>> # Get the data from the library
>>> classes = [power_class(n) for n in range(9)]
>>> # Chart it
>>> chart = BarChart(
...     [f"Class {c.number}" for c in classes],
...     [Series("Power at the device", [c.pd_w for c in classes])],
...     value_axis=Axis("W"),
...     value_labels=True,
... )
>>> # Put the chart on a sheet of your own
>>> mine = ReferenceSheet(
...     "poe-classes",
...     "PoE classes: power at the device",
...     chart.drawing(),
...     alt="Bar chart of the power each PoE class delivers to the device.",
...     sources=("ictdesign data/poe.toml",),
...     verify=("IEEE 802.3bt (#82)",),
...     formats=("square",),
... )
>>> # An empty list: the text is large enough
>>> mine.check("square")
[]
>>> d = mine.page("square")
```

<!-- output: d as poe-classes-square.svg -->
![A square sheet titled PoE classes: power at the device, with a bar chart of the power at the device for classes 0 to 8](images/poe-classes-square.svg)

To add a sheet to the library, put its function in a module of `refsheets`, give it the
`data` it draws (a `DataTable` per kind of item, from the same model calls as the drawing),
give it a `category` for the Reference sheets page, list it in `SHEETS`, run
`scripts/refsheet_data.py` (which lists it on that page), and pin it in
`tests/test_refsheets.py`, which checks each sheet's text sizes, its SVG digest on every format, a golden image, its
values against the model it draws, and its data.

## License

Reference sheets that the ictdesign project generates and publishes are licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/): share and adapt them, crediting
ictdesign.dev. That covers the generated sheet content only; the library's code is under the
Apache License 2.0. The details are in
[`LICENSE-sheets.md`](https://github.com/eronlloyd/ictdesign/blob/main/LICENSE-sheets.md).
