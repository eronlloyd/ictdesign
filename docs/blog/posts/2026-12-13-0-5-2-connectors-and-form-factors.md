---
date: 2026-12-13T19:00:00
authors:
  - eronlloyd
categories:
  - Milestones
slug: 0-5-2-connectors-and-form-factors
card_layout: grid
highlights:
  - Every connector type: ../images/0-5-2-connector-types.svg
  - Pluggable form factors: ../images/0-5-2-pluggable-form-factors.svg
  - OTDR analysis to the noise floor: ../../howto/images/reading-an-otdr-trace-wide.svg
description: "Version 0.5.2 adds six fiber connectors, a reference sheet of every connector type, and pluggable form factors from SFP to OSFP-XD."
tags:
  - parts
  - refsheets
  - optical
  - draw
---

# 0.5.2: connectors, pluggable form factors and a cleaner OTDR

Version 0.5.2 draws more of what sits at the end of a cable. It adds six fiber connectors to
the plugs the library draws, a reference sheet of every connector type, and the pluggable
transceiver form factors from SFP to OSFP-XD with a sheet of their own. OTDR analysis now
stops where a trace sinks into the noise, and the README is a short tour with the drawings its
examples make. Everything [0.5.1](2026-12-13-0-5-1-traces-power-sheets.md) offered works as it
did, apart from the GPON fixes below.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. Install the release with
    `pip install ictdesign==0.5.2`.

## Objectives

- Draw every common connector to its real size, with the standard or maker that defines it.
- Give the transceiver cage the same treatment as the plug: sizes, lanes, management and
  power from the MSA or SFF specification, and a check that a module fits its cage.
- Keep OTDR analysis from reporting events that are only noise.

## What's new

- **Connectors.** [`parts.plugs`](../../reference/parts/plugs.md) draws MU, FC, ST, E2000, CS
  and MDC plugs beside LC, SC, SN, MPO and MMC, each face and side view to size, and the PC,
  UPC and APC end faces in profile. MTP is drawn and named with MPO.
- **A connector types sheet.** [`refsheets`](../../reference/refsheets.md) draws every plug the
  library knows on one page, grouped by family, with its standard and the least mated return
  loss of each polish, and the connector field guide shows the new plugs too. Every sheet is
  on the [Reference sheets](../../resources/reference-sheets.md) page, to print as a PDF or download as a PNG
  or SVG.
- **Pluggable form factors.** [`parts.formfactors`](../../reference/parts/formfactors.md) has
  SFP to OSFP-XD with their module sizes, electrical lanes, management interfaces, power
  classes and NetBox interface types, and draws a module from the top, the side and the end.
  A *pluggable form factors* sheet puts them all on one page at one scale. QSFP-DD, SFP-DD and
  CFP2 follow once their specifications are in hand (#369).
- **OTDR noise floor.** [`optical.otdr`](../../reference/optical/otdr.md) stops its analysis
  where the curve sinks into the receiver's noise, and draws that noise as a pale band. Over
  an archive of 77 real traces it reported 34 events past the end of the fiber where it had
  reported 69.
- **A legend in the open.** [`draw.layout.open_corner`](../../reference/draw/layout.md) finds
  the corner of an open area of the page for a legend or a block of notes.
- **Fixed:** the GPON power presets take the ONU's own sensitivity and overload, so the class
  B+ downstream budget closes over 28 dB, as the class sets, where it had shown 29.5.

Early work for 0.6 (IFC, PON loss classes and more of the power package) and for 0.5.3
(wireless) is in this package too, because it merged before those milestones had their own
branch. It is provisional and will be announced with them. The full list, including what that
work changes in classes 0.5.1 already had, is in the [release notes](../../releases/index.md).

## Sample code

A NetBox interface type gives its form factor, with the module's size and speeds:

```pycon
>>> from ictdesign.parts.formfactors import by_netbox
>>> # Find a form factor by its NetBox name
>>> osfp = by_netbox("400gbase-x-osfp")
>>> # Its size in mm
>>> osfp.name, osfp.width_mm, osfp.height_mm, osfp.length_mm
('OSFP', 22.58, 13.0, 100.4)
>>> # The speeds it can run
>>> osfp.speeds()
['8 × 50G = 400G', '8 × 100G = 800G', '8 × 200G = 1.6T']
>>> # How it is managed, and the most power it may draw
>>> osfp.management, osfp.max_power_w
('CMIS', 14.0)
```

A CS plug carries two ferrules side by side, and names its maker as its source:

```pycon
>>> from ictdesign.parts.plugs import plug
>>> # A small fiber connector
>>> cs = plug("cs")
>>> # Its two ferrules, and how far apart they are
>>> cs.ferrules, cs.ferrule_mm, cs.ferrule_pitch_mm, cs.ferrule_layout
(2, 1.25, 3.8, 'side-by-side')
>>> # The size of its body, and who defines it
>>> cs.housing_w_mm, cs.housing_h_mm, cs.standard
(7.85, 5.3, 'Senko')
```

## Graphical results

The connector types sheet, drawn by [`refsheets`](../../reference/refsheets.md):

```pycon
>>> from ictdesign.refsheets import sheet
>>> # Draw the sheet of connectors
>>> d = sheet("connector-types").page("wide")
```

<!-- output: d as 0-5-2-connector-types.svg -->
![The connector types sheet: every plug the library draws, grouped by family (one round ferrule: LC, SC, MU, FC, ST and E2000; two ferrules in one plug: SN, CS and MDC; MT multi-fiber: MPO and MMC; copper: RJ45 and F), each fiber face in UPC blue and APC green with its side view, its standard or maker and its facts, and a panel of the PC, UPC and APC end faces in profile with the least mated return loss of each](../images/0-5-2-connector-types.svg)

And the pluggable form factors sheet, every module at one scale:

```pycon
>>> # Draw the sheet of form factors
>>> d = sheet("pluggable-form-factors").page("wide")
```

<!-- output: d as 0-5-2-pluggable-form-factors.svg -->
![The pluggable form factors sheet: each module size from SFP to OSFP-XD drawn from the top, the side and the front at one scale, with its width, height and length dimensioned, and beside it the form factors that use it, with their lanes, speeds, management interface and power](../images/0-5-2-pluggable-form-factors.svg)

## What's next

0.5.3 carries the wireless and DAS work (#373) and the written development workflow with
changelog fragments (#380). The agent work planned for 0.5.2, one `Problem` type across the
library's checks, keyword-only quantities and the MCP server (#128, #285, #58), is still open.
See the [roadmap](../../roadmap.md).

## Learn more

- [Reference sheets](../../resources/reference-sheets.md): every reference sheet, to print or download
- [*Make a reference sheet*](../../howto/reference-sheets.md)
- [*OTDR traces, read and checked against the design*](2026-12-12-otdr-traces.md)
- [0.5.1: OTDR traces, power and reference sheets](2026-12-13-0-5-1-traces-power-sheets.md)
- [*Introducing `ictdesign`: ICT design as code you can test*](2026-12-13-introducing-ictdesign.md)
