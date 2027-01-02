---
date: 2027-02-05T09:00:00
draft: true
authors:
  - eronlloyd
categories:
  - Research
slug: co-packaged-optics
description: "Co-packaged optics take the transceivers out of the switch, not the cords out of the tray. What they change in the fabric cables per MW: nothing at the port, and a whole switch tier if the switches grow."
tags:
  - planning
  - draw
---

# Research: what co-packaged optics do to the fiber scaling factor

A switch with **co-packaged optics** (CPO) makes its light beside the switch chip, not in
transceivers plugged into its front. The cord then plugs straight into the faceplate. NVIDIA sells
two families of them, and the question for a cabling designer is plain: do we still need the tray?

Our [fiber scaling factor](2027-01-08-fiber-scaling-factor.md) says what to look at. Fabric cables
per MW of IT, per switch tier, are 1,000 x ports per GPU ÷ kW per GPU. A transceiver isn't in that
line. So the answer comes in three parts:

- **At the port, nothing changes.** A link is still one cord, with the same lit fibers.
- **In the switch tiers, a lot can.** Larger switches keep a big fabric at two switch tiers.
- **In the power, a little does.** Watts saved on optics can feed more GPUs, and those bring cords.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built. What NVIDIA
    publishes and what we worked out are set apart [at the end](#where-the-facts-come-from).

## At the port, nothing changes

NVIDIA's Quantum-X800 comes both ways. The Q3400 has 144 ports of 800 Gb/s in 72 twin-port
transceiver cages. The Q3450-LD has 144 ports of 800 Gb/s on 144 MPO-12 connectors of its own. Each is 4U.
Swap one for the other and every link keeps its cord, so the factor for a Vera Rubin NVL72 stays
where it was:

```pycon
>>> from ictdesign.planning.trays import fiber_scaling
>>> # Vera Rubin on 144-port switches, with or without transceivers
>>> today = fiber_scaling("dgx-vera-rubin-nvl72")
>>> print(f"{today.cables_per_tier_per_mw:.0f} cables per MW per switch tier, x {today.tiers} tiers")
576 cables per MW per switch tier, x 2 tiers
>>> # Fibers lit, and the tray the cords take
>>> print(f"{today.fibers_per_mw:,.0f} lit fibers and {today.tray_mm2_per_mw:,.0f} mm² of tray per MW")
9,216 lit fibers and 32,572 mm² of tray per MW

```

Three things do change at the faceplate:

- **The fiber is single-mode.** NVIDIA's co-packaged Ethernet switches are single-mode only. A fabric built
  on multimode cords, as NVIDIA's H100, B200 and GB200 designs are to the leaf, needs new cords and
  new optics at the GPU end. The designs from B300 on InfiniBand onward are single-mode already.
- **The connector is the switch's.** You can't change it by changing a transceiver. The Q3450-LD takes
  MPO-12; the Ethernet switches take the smaller MMC-16. Trunks and patch fields have to match, or take
  adapter cords.
- **The cords get denser.** The SN6800-LD has 512 connectors in 5U, about 102 to a rack unit, where
  the Q3400 has 36 ports to a unit. The managers beside it fill first.

## In the switch tiers, a lot can

Every switch tier adds the same cables again, and a fabric needs a third one past what its
switches serve in two. That limit goes with the square of the switch's ports. NVIDIA's SN6800-LD gives
512 ports of 800 Gb/s from one box. Put the same GPUs on 512-port switches, with everything
else unchanged:

```pycon
>>> from dataclasses import replace
>>> # The same GPUs and cords, on switches of 512 ports
>>> larger = replace(today, switch_ports=512)
>>> for f in (today, larger):
...     print(f"{f.switch_ports}-port switches: two switch tiers up to {f.max_mw_at(2):g} MW")
144-port switches: two switch tiers up to 36 MW
512-port switches: two switch tiers up to 455.1 MW
>>> # Cables at four sizes
>>> for mw in (20, 36, 40, 100):
...     small, big = today.demand(mw)[0], larger.demand(mw)[0]
...     print(f"{mw:>3} MW: {small:>7,} cables, or {big:>7,} ({1 - big / small:.0%} fewer)")
 20 MW:  23,040 cables, or  23,040 (0% fewer)
 36 MW:  41,472 cables, or  41,472 (0% fewer)
 40 MW:  69,120 cables, or  46,080 (33% fewer)
100 MW: 172,800 cables, or 115,200 (33% fewer)

```

Drawn against the IT load, the saving is a step. Up to 36 MW there is none:

```pycon
>>> from ictdesign.draw import MUTED, Drawing, Text
>>> from ictdesign.draw.chart import Axis, LineChart, Series
>>> from ictdesign.draw.svg import svg_file
>>> # Two points at 36 MW, so that the step is upright
>>> loads = (5, 20, 36, 36.01, 50, 75, 100)
>>> # One line for each switch size
>>> chart = LineChart(
...     loads,
...     [
...         Series(f"{f.switch_ports}-port switches", [f.demand(mw)[0] / 1000 for mw in loads])
...         for f in (today, larger)
...     ],
...     title="A larger switch saves cables only where it saves a switch tier",
...     x_axis=Axis("MW of IT load", lo=0, hi=100),
...     y_axis=Axis("Fabric cables, thousands", lo=0),
...     markers=False,
...     width_mm=180.0,
...     height_mm=100.0,
... )
>>> # Say where the numbers come from
>>> note = (
...     "Vera Rubin NVL72, compute fabric, two planes, non-blocking. Cables per MW from ictdesign "
...     "planning.trays.\n144 ports: NVIDIA Quantum-X800. 512 ports of 800 Gb/s: NVIDIA Spectrum SN6800."
... )
>>> # Put the chart, the note and the credit on one drawing
>>> d = Drawing(title="Fabric cables against IT load, by switch size", layers=chart.layers())
>>> d = d.add(
...     chart.group(0, 0),
...     Text(0, 107, note, 2.2, color=MUTED, anchor="start", layer="notes"),
...     Text(
...         0, 114, "© 2027 ictdesign.dev · CC BY 4.0", 2.2, color=MUTED, anchor="start", layer="notes"
...     ),
... ).fit(4)
>>> # The credit goes into the file too
>>> credit = {
...     "creator": "ictdesign.dev",
...     "rights": "© 2027 ictdesign.dev · CC BY 4.0",
...     "license": "https://creativecommons.org/licenses/by/4.0/",
... }
>>> svg = svg_file(d, metadata=credit | {"title": d.title})

```

<!-- output: svg as co-packaged-optics-cables.svg -->
![A line chart of fabric cables against MW of IT load for a Vera Rubin NVL72 fabric. Both lines rise together to about 41,000 cables at 36 MW. There the line for 144-port switches jumps to about 62,000 and climbs to 173,000 at 100 MW, while the line for 512-port switches goes straight on to 115,000](../images/co-packaged-optics-cables.svg)

Two cautions. The saving belongs to the port count, not to the optics: a pluggable switch with as many
ports would save the same cables. And the SN6800-LD is four switch chips behind a fiber shuffle, so it
serves as one 512-port switch only if the whole fabric is planned for that. Ask NVIDIA for the
topology before you take the third switch tier out of a design.

## In the power, a little does

NVIDIA puts a pluggable transceiver at "often 30W per interface" and its co-packaged switch ports at as
low as 9 W. It doesn't say how fast an interface is. Take it both ways, as one 800 Gb/s port or as the
twin-port transceiver of 1.6 Tb/s, which NVIDIA's Ethernet figures use:

```pycon
>>> # A cable from a GPU has one switch end; a cable between switches has two
>>> switch_ends = today.cables_per_tier_per_mw * (1 + 2 * (today.tiers - 1))
>>> round(switch_ends)
1728
>>> # Watts saved for each MW of compute, each way
>>> for name, ends in (("800 Gb/s port", 1), ("1.6 Tb/s twin port", 2)):
...     saved_kw = switch_ends / ends * (30 - 9) / 1000
...     print(
...         f"if an interface is one {name}: {saved_kw:.0f} kW, {saved_kw / 1000:.1%} of the compute load"
...     )
if an interface is one 800 Gb/s port: 36 kW, 3.6% of the compute load
if an interface is one 1.6 Tb/s twin port: 18 kW, 1.8% of the compute load

```

The factor counts the compute racks' load alone, so it doesn't move. The hall does. Where the utility feed
is the limit, the saved watts can go to more GPU racks, and 2 to 4 % more GPUs bring 2 to 4 % more cords.
Leave that much in the tray.

## What to do with it

- **Below two switch tiers' limit, plan the same tray.** That is 36 MW for Vera Rubin on 144-port
  switches, or about one hall.
- **Above it, settle the switch before the tray.** One choice moves the backbone by a third.
- **Buy single-mode trunks.** They serve today's DR4 transceivers and tomorrow's co-packaged ports.
- **Don't count on a smaller patch field.** Each link still lands on a port at each end; see
  [Size the patch fields](../../howto/tray-capacity.md#size-the-patch-fields).

This post is about the scale-out fabric only. Optics on the links that join GPUs inside and between racks
would add fiber where there is copper now, and we haven't counted that: we know of no published
cable count to test it against.

## Where the facts come from

| What | From |
| --- | --- |
| Q3400: 144 ports of 800 Gb/s in 72 cages, 4U | [NVIDIA's XDR switch user manual](https://docs.nvidia.com/networking/display/XDRSwitchesUM/Introduction) |
| Q3450-LD: 144 ports of 800 Gb/s on 144 MPO-12 connectors, 4U | NVIDIA's Quantum-X800 data sheet, September 2026 |
| SN6800-LD: 512 MMC-16 connectors, 5U; SN6810-LD on single-mode fiber | [NVIDIA's SN6000 hardware manual](https://networking-docs.nvidia.com/sn6000hw/introduction) |
| SN6800: 512 ports of 800 Gb/s; four chips and a shuffle; power per 1.6 Tb/s port | [NVIDIA on Spectrum-X Ethernet Photonics](https://developer.nvidia.com/blog/scaling-power-efficient-ai-factories-with-nvidia-spectrum-x-ethernet-photonics) |
| 30 W an interface, and as low as 9 W | [NVIDIA on scaling with co-packaged optics](https://developer.nvidia.com/blog/scaling-ai-factories-with-co-packaged-optics-for-better-power-efficiency) |
| Vera Rubin NVL72's ports, planes and rack load | NVIDIA's reference architecture, in [`data/superpods.toml`](../../reference/data/superpods.md) and [`data/planning.toml`](../../reference/data/planning.md) |
| The same GPUs on 512-port switches | **Inferred**: NVIDIA publishes no such design that we know of |
| The switch tier limit, and the watts saved per MW | **Inferred**: our arithmetic on the figures above |

The watts are a vendor's claims for its own product, not measurements.

## Learn more

- [Research: a fiber scaling factor](2027-01-08-fiber-scaling-factor.md): where the factor comes from.
- [Plan cable tray per MW for a GPU cluster](../../howto/tray-capacity.md): the planner, route by route.
- [`planning.trays`](../../reference/planning/trays.md) in the reference.

*Text and drawings © 2027 ictdesign.dev · CC BY 4.0*
