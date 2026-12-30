---
date: 2026-12-13T09:00:00
authors:
  - eronlloyd
categories:
  - Milestones
slug: 0-5-1-traces-power-sheets
card_layout: grid
highlights:
  - OTDR traces: ../images/otdr-clean.svg
  - Power single lines: ../images/power-single-line.svg
  - Reference sheets: ../images/0-5-1-fiber-color-code.svg
  - Designs as text: ../images/text-rack-post.svg
description: "Version 0.5.1 reads, writes, draws and checks OTDR traces, starts a power package, draws one-page reference sheets and writes cabling as plain text."
tags:
  - optical
  - power
  - refsheets
  - cabling
  - draw
---

# 0.5.1: OTDR traces, power and reference sheets

Version 0.5.1 is the first release under the new name to add to what the library does. It
reads, writes, draws and checks OTDR trace files, starts a `power` package for branch
circuits, −48 V plants and UPSs, draws one-page reference sheets with the data behind them,
and writes channels, racks, assemblies, cross-connects and splice plans as plain text.
Everything [0.5](2026-12-12-0-5-ictdesign.md) offered works as it did.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. Install the release with
    `pip install ictdesign==0.5.1`.

## Objectives

- Close the loop from design to field test: the design says what an OTDR should see, and the
  trace says whether it did.
- Give the design the power it runs on, with the same checks and NetBox shapes as the
  cabling.
- Put the library's cited facts on a page a technician can pin up, and the data behind it in
  files anyone can reuse.
- Let a design be typed as text, so it can be reviewed in a pull request and written by an
  agent.

## What's new

- **OTDR traces.** [`optical.otdr`](../../reference/optical/otdr.md) reads SR-4731 `.sor`
  files, writes them back byte for byte, finds a trace's events in its samples, draws it,
  and accepts a link against its design from both ends. The
  [post](2026-12-12-otdr-traces.md) and the
  [how-to guide](../../howto/otdr-acceptance.md) walk through it. Two real long-haul traces
  shaped the analysis; the field table's quirks for that instrument are provisional until
  more files from it are read.
- **Power.** [`power.conductors`](../../reference/power/conductors.md) has one table of
  conductor sizes and resistance, [`power.ampacity`](../../reference/power/ampacity.md)
  gives their ampacity by NEC Table 310.16 with its corrections,
  [`power.circuits`](../../reference/power/circuits.md) checks branch circuits fed as NetBox
  power feeds against the 2020, 2023 or 2026 NEC, [`power.dc`](../../reference/power/dc.md)
  sizes −48 V plants, and [`power.batteries`](../../reference/power/batteries.md) and
  [`power.ups`](../../reference/power/ups.md) give UPS load and battery runtime. The PoE
  calculations moved to [`power.poe`](../../reference/power/poe.md), and still import from
  `copper.poe`.
- **Reference sheets.** [`refsheets`](../../reference/refsheets.md) draws six sheets (RJ45
  pinouts, connectors, PoE, MPO polarity, fiber cables and the fiber color code), each with
  its data as JSON and CSV, as the [guide](../../howto/reference-sheets.md) shows. The
  [Reference sheets](../../resources/reference-sheets.md) page has every sheet to print or download.
- **Text formats.** Channels, racks, cable assemblies, cross-connects and splice plans each
  read from and write to a line of text per item, as in the
  [guide](../../howto/text.md) and the posts on
  [assembly lines](2026-12-12-assembly-lines.md),
  [network items](2026-12-12-network-items-in-text.md) and
  [cross-connects and splices](2026-12-12-cross-connects-and-splices-in-text.md).
- **Hybrid cables** with fiber and copper under one jacket, sold in catalogs with their own
  spec sheets, and [live equipment drawings](2026-12-12-live-equipment.md): link lights,
  curved cords and screens, in animated SVG.

The full list is in the [release notes](../../releases/index.md).

## How far to trust the numbers

The power data is cited row by row, but from published summaries and makers' papers rather
than from the NEC, IEC 62040-3 or ETSI EN 300 132-2 themselves: every row of
[`circuits.toml`](../../reference/data/circuits.md),
[`ampacity.toml`](../../reference/data/ampacity.md), [`ups.toml`](../../reference/data/ups.md) and
[`conductors.toml`](../../reference/data/conductors.md) says *needs validation* until it
is checked against the code (#324). Use the checks to find problems early, and have an
electrical engineer sign off the design.

## Sample code

A 30 A, 208 V branch circuit, shaped as NetBox keeps a power feed, with a 4.2 kW rack on
30 m of 10 AWG copper:

```pycon
>>> from ictdesign.power.circuits import Circuit, Feed, Load
>>> from ictdesign.power.conductors import conductor
>>> # A 30 A feed at 208 V
>>> a = Feed("PP-1A-12", voltage_v=208, amperage_a=30, power_panel="PP-1A")
>>> # The watts it may carry all the time
>>> a.available_w
4992
>>> # One rack on 30 m of cable
>>> r = Circuit(a, conductor("10 AWG Cu"), length_m=30, loads=[Load("A01", 4200)]).calculate()
>>> # Amps, share of the feed, volts lost in %, and it passes
>>> r.current_a, r.utilization_pct, r.drop_pct, r.passes
(20.19, 67.3, 1.91, True)
```

A heavier rack on a thinner, longer run fails, and the check says why, down to the
conductor's ampacity against its breaker:

```pycon
>>> # Thinner wire, further away, with more load
>>> big = Circuit(a, conductor("12 AWG Cu"), 45, loads=[Load("A02", 5200)]).calculate()
>>> # Both problems are named
>>> for problem in big.failures:
...     print(problem)
PP-1A-12 carries 5200 W, over its 4992 W available (80 % of 30 A at 208 V).
PP-1A-12 drops 5.6 % over 45 m of 12 AWG Cu; NEC 210.19 advises at most 3 %.
PP-1A-12: 12 AWG Cu may have at most 20 A protection (NEC 240.4(D)), not 30 A.
PP-1A-12 needs 31.25 A (125 % of continuous); 12 AWG Cu carries 20 A (NEC 210.19(A)).
```

A modular UPS with N+1 redundancy, checked with one module failed:

```pycon
>>> from ictdesign.power.ups import Ups, calculate
>>> # A UPS with four modules
>>> n1 = Ups(
...     "UPS-1",
...     module_kw=50,
...     module_kva=50,
...     modules=4,
...     redundancy="N+1",
...     efficiency=((0.5, 0.96), (1.0, 0.96)),
... )
>>> # A load of 140 kW
>>> rr = calculate(n1, [140_000])
>>> # It still passes with one module out
>>> n1.capacity_kw, rr.module_pct, rr.failed_module_pct, rr.passes
(150, 70.0, 93.3, True)
```

## Graphical results

The fiber color code sheet, drawn by [`refsheets`](../../reference/refsheets.md) from the
library's TIA-598 colors:

```pycon
>>> from ictdesign.refsheets import sheet
>>> # A reference sheet
>>> s = sheet("fiber-color-code")
>>> # Draw it
>>> d = s.page("wide")
>>> # The first of its page sizes
>>> s.formats[0]
'wide'
```

<!-- output: d as 0-5-1-fiber-color-code.svg -->
![The fiber color code sheet: the twelve TIA-598 fiber and tube colors in order, blue, orange, green, brown, slate, white, red, black, yellow, violet, rose and aqua, positions 13 to 48 repeating them with a black, orange or green stripe, a worked example finding fiber 37 of a 144-fiber cable in tube 4, brown, as its blue fiber, and the premises jacket colors for singlemode and each multimode grade](../images/0-5-1-fiber-color-code.svg)

## What's next

0.5.2 brings one `Problem` type across the library's checks, keyword-only quantities and
the MCP server for agent-driven design (#58), so an agent can design with the library and
correct itself from the problems it returns. See the [roadmap](../../roadmap.md).

## Learn more

- [*OTDR traces, read and checked against the design*](2026-12-12-otdr-traces.md)
- [Reference sheets](../../resources/reference-sheets.md): every reference sheet, to print or download
- [*Make a reference sheet*](../../howto/reference-sheets.md)
- [*Write cabling and racks as text*](../../howto/text.md)
- [0.5: the library is now ictdesign](2026-12-12-0-5-ictdesign.md)
