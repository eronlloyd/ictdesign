---
date: 2026-12-23T09:00:00
authors:
  - eronlloyd
categories:
  - Milestones
slug: 0-5-3-wireless-ip-plans-problems
draft: true
description: "Version 0.5.3 adds passive DAS trees, IP address plans, one shape for every check's problems and one error type, hybrid cables as assemblies, and pairs OTDR traces from both ends."
tags:
  - cabling
  - network
  - optical
  - parts
---

# 0.5.3: wireless, IP address plans and one way to report a problem

Version 0.5.3 takes the library past the cable. It designs passive DAS trees for in-building
public safety and cellular coverage, and IP address plans sized from the hosts they serve.
Every check in the library now reports what it finds in one shape, and everything the library
rejects is one kind of error. OTDR traces from a fiber's two ends are paired event by event,
and the transceiver specifications behind each pluggable are tracked with their status.

<!-- more -->

<!--
Draft: publish it with the release by setting `draft: false` (see "Publish a post" in the
contributing guide), with or after the DAS and IP address plan posts it links to.
Before the release, add what merges to main for 0.5.3 after this draft: wireless step 5
(propagation, #409), IPAM sites and topology (#408), the OTDR mean trace, two-direction table
and acceptance sheet (#403, #404, #406), hybrid cables as assemblies (#405), the NetBox export
fixes (#401), keyword-only quantities (#399), `_mm` names in spaces (#400) and link preview
cards (#410). Leave out 0.6 work.
-->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. Install the release with
    `pip install ictdesign==0.5.3`.

## Objectives

- Treat radio the way the library treats fiber: a chain of parts with real losses, worked
  out in both directions and checked against cited limits.
- Design IP address plans from what each subnet serves, and check any plan for the mistakes
  a reviewer looks for.
- Give every check one problem shape and every rejection one error base, so a script, a web
  form or an agent handles them all the same way.
- Read a fiber's OTDR traces from both ends together, as acceptance testing does.

## What's new

- **Wireless and DAS.** A new [`network.wireless`](../../reference/network/wireless.md)
  package: RF arithmetic (dBm, EIRP and ERP, noise floors, Friis cascades, SINR, field
  strength), public safety, FirstNet, cellular, CBRS and Wi-Fi bands with the rule that
  defines each, generic 50 Ω coax, splitters, couplers and hybrids with their PIM and power
  ratings, antenna types and MSI pattern files, and passive DAS trees written in one line,
  with downlink and uplink levels at every antenna, couplers balanced for an even spread, and
  the checks a review makes. Indoor propagation through walls, predicted coverage per floor,
  ERCES (formerly ERRCS) grading against the IFC and NFPA profiles, and drawings: a block
  diagram of the tree and a coverage heat map. The
  [DAS post](2026-12-16-das-trees.md) walks through a three-floor riser, and the
  [coverage post](2026-12-17-das-coverage.md) through one floor.
- **IP address plans.** [`network.ipam`](../../reference/network/ipam.md) carves a block into
  subnets sized from their hosts with growth headroom, in IPv4 and IPv6, around any subnets
  already in service, and checks any list of subnets for overlaps, misplaced gateways,
  subnets too small or nearly full, a VLAN given two subnets and IPv6 LANs that aren't /64.
  See the [IP address plans post](2026-12-18-ip-address-plans.md).
- **One `Problem` type.** [`ictdesign.problems`](../../reference/problems.md) gives every check
  one shape: a `kind`, a `message` that says what to change, `refs` naming what it concerns,
  a `severity` and a `source`. Each module's problems are that type or a subclass of it, and
  the old field names still read, with a warning, until 0.6.
- **One error base.** No library function raises a bare `ValueError` any more:
  each module raises its own error, and every one is an `ICTDesignError`, so
  `except ICTDesignError` catches everything the library rejects. Each is still a
  `ValueError`, so existing code keeps working.
- **OTDR from both ends.** [`optical.otdr`](../../reference/optical/otdr.md)`.bidirectional()`
  pairs a fiber's traces from its two ends, lines them up by the events they share, and gives
  each event both readings and their mean, with gainers flagged. A strong end reflection is
  no longer read as a gain.
- **Transceiver specifications.**
  [`parts.specifications`](../../reference/parts/specifications.md) tracks 35 MSA and SFF
  documents in three layers (form factor, management interface, optical PMD), with each
  one's latest revision, where to get it and its status. SFP224, SFP-DD, QSFP-DD and their
  faster versions join the pluggable form factors.
- **Hybrid cables are assemblies.** A fiber cable with DC power pairs under its jacket, the
  feed to a remote radio or a camera, is now an [`Assembly`](../../reference/cabling/assemblies.md)
  with `power`, written as one line (`OS2 + 2 × 12 AWG Cu stranded`), with its voltage drop,
  its own drawing and spec sheet, and a fiber cable and a power cable in NetBox. A factory
  cable's breakouts, how far the fiber and the power legs run past the jacket at each end, go
  in the line and the part number. `cabling.hybrids` still works, with a warning, until 0.6.
  See [*Write cabling and racks as text*](../../howto/text.md#a-hybrid-cable).
- **How the project works.** Changes now carry a changelog fragment, and the development
  workflow is written down in the [contributing guide](../../contributing.md).

## Sample code

A splice between two fibers that backscatter differently reads as a 0.6 dB loss from one end
and a 0.2 dB gain from the other. Paired, the mean is the splice's real loss:

```pycon
>>> from ictdesign.optical import otdr
>>> a = otdr.synthesize([otdr.SyntheticEvent(700.0, 0.6)], 2000.0, seed=1)
>>> b = otdr.synthesize([otdr.SyntheticEvent(1300.0, -0.2)], 2000.0, seed=2)
>>> for line in otdr.bidirectional(a, b).lines():
...     print(line)
Bidirectional at 1310 nm: fiber 2,000.0 m from A, 2,000.0 m from B
  700.0 m: A 0.60 dB, B -0.20 dB, mean 0.20 dB (gainer)

```

Every check returns the same `Problem`, so one filter serves a rack and an address plan
alike:

```pycon
>>> from ictdesign.network.ipam import Subnet, check
>>> from ictdesign.problems import Problem, errors
>>> found = check([Subnet("Voice", "10.30.1.0/25", gateway="10.30.2.1", hosts=90)])
>>> [(p.kind, p.refs, isinstance(p, Problem)) for p in errors(found)]
[('gateway', ('Voice',), True)]

```

And one `except` catches whatever the library rejects:

```pycon
>>> from ictdesign.errors import ICTDesignError
>>> from ictdesign.network.ipam import Need, allocate
>>> try:
...     allocate("10.0.0.5/24", [Need("Staff", hosts=10)])
... except ICTDesignError as e:
...     print(type(e).__name__, e)
IpamError '10.0.0.5/24' is not a network: give its first address and prefix, e.g. 10.0.0.0/24.

```

A hybrid feed to a radio, with a short fiber leg and a longer power leg at each end:

```pycon
>>> from ictdesign.cabling import assemblies, build
>>> feed = build.parse(
...     "2 × LC/APC → 2 × LC/APC, OS2 + 2 × 12 AWG Cu stranded, 60 m, "
...     "breakout A fiber 1 m power 3 m, breakout B fiber 0.5 m power 2 m"
... )
>>> feed.part_number, feed.voltage_drop_v(10)
('2LCA-2LCA-OS2+2X12AWGCUSTR-60M-B-F1P3F0.5P2', 6.38)
>>> d = assemblies.assembly_drawing(feed)
```

<!-- output: d as 0-5-3-hybrid-breakout.svg -->

![A hybrid cable: one jacket breaking out at each end into duplex LC/APC fiber legs and a pair of bare 12 AWG power conductors, red and black, with each end's fiber and power leg lengths](../images/0-5-3-hybrid-breakout.svg)

Each pluggable names the document that defines it and its management interface:

```pycon
>>> from ictdesign.parts.specifications import defining, specification
>>> [(s.name, s.layer) for s in defining("qsfp28")]
[('SFF-8661', 'form-factor'), ('SFF-8665', 'form-factor'), ('SFF-8679', 'form-factor'), ('SFF-8636', 'management')]
>>> s = specification("qsfp-dd-hw")
>>> s.revision, s.status
('7.1', 'active')

```

## Graphical results

A three-floor DAS riser as drawn, with its couplers balanced, and with a pad on the last
floor, from the [DAS post](2026-12-16-das-trees.md):

![A grouped bar chart of EIRP per carrier at six antennas for three designs of a DAS riser: as drawn, floor 1 stands about 9 dB above the others; balanced, the spread is under 5 dB; with a 4 dB pad, all six sit within 2 dB](../images/das-balance.svg)

An address plan for a building's /22, from the
[IP address plans post](2026-12-18-ip-address-plans.md):

![A horizontal stacked bar chart of the six subnets of 10.20.0.0/22, each bar its usable addresses split into hosts, routers and free](../images/ipam-plan.svg)

## What's next

The MCP server for agent-driven design (#58) builds on the one `Problem` type this release
brings: see [*New feature: design with an agent, checked by the library*](2026-12-17-mcp-server.md).
0.6 comes next, with IFC, PON and the rest of wireless. See the [roadmap](../../roadmap.md).

## Learn more

- [*New feature: a passive DAS in one line, balanced and checked*](2026-12-16-das-trees.md)
- [*New feature: DAS coverage, graded and drawn*](2026-12-17-das-coverage.md)
- [*New feature: IP address plans, sized from the hosts and checked*](2026-12-18-ip-address-plans.md)
- [*New feature: design with an agent, checked by the library*](2026-12-17-mcp-server.md)
- [0.5.2: connectors, pluggable form factors and a cleaner OTDR](2026-12-13-0-5-2-connectors-and-form-factors.md)
- [*OTDR traces, read and checked against the design*](2026-12-12-otdr-traces.md)

*Text and drawings © 2026 ictdesign.dev · CC BY 4.0*
