---
date: 2027-01-11T09:00:00
authors:
  - eronlloyd
categories:
  - Articles
slug: ai-rack-reading-guide
draft: true
description: "A free reading list for people who install AI racks and their cables: what each source is good for, what to skip, and where the sources disagree."
tags:
  - cabling
  - power
  - spaces
---

# What to read before you install an AI rack

NVIDIA publishes a [reading list](https://www.nvidia.com/en-us/learn/certification/ai-rack-and-interconnect-professional/)
for people who install its racks and the cables between them. It has about 60 links, most of them
free, from makers, government labs and trade groups. It is a good list for anyone who works on a
high-density hall, whether or not they sit an exam. We read all of it. This is what each part is
good for, what to read first, and where the sources disagree.

<!-- more -->

!!! note "Independent"

    This guide is ours. NVIDIA didn't review or endorse it, and it has nothing from any exam or
    practice test. It sends you to each source rather than repeating it.

## If you read only five

1. **[Cabling Data Centers Design Guide](https://docs.nvidia.com/dgx-superpod/design-guide-cabling-data-centers/latest/),
   NVIDIA.** The most useful item on the list. It covers how to bundle, label, route and clean
   hundreds of cables in one rack. The page on
   [deploying bundles](https://docs.nvidia.com/dgx-superpod/design-guide-cabling-data-centers/latest/deploying-bundles.html)
   is worth a print.
2. **[Data center design networking page](https://docs.nvidia.com/dgx-superpod/design-guides/dgx-superpod-data-center-design-h100/latest/networking.html),
   NVIDIA.** The size and weight of the cables, and how full a tray should be.
3. **[Troubleshoot Layer 1](https://docs.nvidia.com/networking-ethernet-software/cumulus-linux-516/Monitoring-and-Troubleshooting/Troubleshooting-Network-Interfaces/Troubleshoot-Layer-1/),
   NVIDIA Cumulus Linux.** What a switch tells you about a dead or noisy link, reading by reading.
4. **[Installation guide](https://www.foa.org/tech/guides/INSTL.pdf), the Fiber Optic
   Association.** The basics of handling fiber, from people with no product to sell.
5. **[Best Practices Guide for Energy-Efficient Data Center Design](https://www.energy.gov/sites/default/files/2024-07/best-practice-guide-data-center-design_0.pdf),
   US Department of Energy.** Air, water and power for the whole room, in plain terms.

## Power and cooling

Start with [three-phase power explained](https://synaccess.com/resources/3-phase-power-explained),
then Server Technology's paper on
[alternating the phases](https://cdn10.servertech.com/assets/documents/documents/823/original/Alternating_Phase_New_Look.pdf?1565385050)
of a rack PDU's outlets. Schneider Electric's short answer on
[80 % and 100 % rated breakers](https://www.se.com/us/en/faqs/FA104355/) clears up a number that
people often repeat without knowing where it comes from. For high-voltage DC, read
[380 Vdc architectures](https://datacenters.lbl.gov/sites/default/files/380VdcArchitecturesfortheModernDataCenter.pdf)
from Lawrence Berkeley National Laboratory. Its numbers are for one 400 A busway: 304 kVA on DC,
against 130 kW at 208 V AC.

On cooling, nVent's page on
[coolant distribution units](https://www.nvent.com/en-us/data-solutions/coolant-distribution-unit)
explains the two kinds, liquid to liquid and liquid to air. Legrand's
[aisle containment guide](https://www.legrand.com/datacenter/tr-en/news/crac-with-aisle-containment-classic-still-in-use)
says where air alone runs out, at around 8 to 15 kW a rack. That one number is the reason for all
the plumbing.

The arithmetic behind a liquid loop is short enough to check. A 120 kW rack whose water warms by
10 °C needs this many liters a minute:

```pycon
>>> from ictdesign.spaces.cooling import flow_lpm
>>> # Liters a minute for 120 kW, warmed by 10 K
>>> flow_lpm(120, 10)
172.8
```

## Cables and plugs

The list has four articles on single-mode and multimode fiber and three on OSFP and QSFP-DD. One
of each is enough. [Connectors and cages](https://docs.nvidia.com/networking/display/cableovpub/connectors%2Band%2Bcages)
shows which module fits which cage. After that, read NVIDIA's page on
[maintaining connectors](https://docs.nvidia.com/dgx-superpod/design-guide-cabling-data-centers/latest/ndr-maintenance.html)
and Fluke Networks on
[cleaning and inspecting MPO plugs](https://www.flukenetworks.com/knowledge-base/multifiber-pro/cleaning-and-inspecting-mpompt-connectors).
If you take one habit from the whole list, take that one: clean the plug and the port, every time.

Cable type decides distance, and it decides power too. At 40 m, passive copper is long gone:

```pycon
>>> from ictdesign.cabling.interconnects import options
>>> # What can join two ports 1.5 m apart, and the watts at each end
>>> [(i.name, i.end_w) for i in options(1.5, 400)][:2]
[('Passive copper (DAC)', 0.1), ('Active copper (ACC)', 1.5)]
>>> # At 40 m copper is out
>>> [(i.name, i.end_w) for i in options(40, 400)]
[('Multimode fiber, SR4', 17), ('Singlemode fiber, DR4', 17)]
```

## Safety

ABB's [lockout in eight steps](https://new.abb.com/news/detail/129861/lockout-tagout-procedures-in-8-steps)
and Grace's [seven steps](https://www.graceport.com/blog/lockout-tagout) describe the same job.
They count it differently. Your site's written procedure is the one that counts. For cable jackets,
the short version of the two articles is that plenum cable goes where air for breathing moves,
and riser cable goes between floors.

## Where the sources disagree

Read enough of these together and they stop matching. These are the ones that could cost you:

- **How often to support a cable.** NVIDIA's guide says every 60 cm in one place and every 2 m in
  another. The first is strain relief beside the rack. The second is for the run.
- **How tight a bend.** 30 mm is the limit for fiber only. The same guide gives copper 70 mm at the
  plug. Check which cable a number is for.
- **Which intake temperature.** One maker's paper calls 5 to 32 °C recommended. The Department of
  Energy's guide gives ASHRAE's recommended range as 18 to 27 °C. Design to the narrower one.
- **Which labeling standard.** The list explains ANSI/TIA-606-B. The current edition is 606-D, from
  2021.
- **Which generation.** The cabling guide's PDF dates from 2023, before 800G XDR switches. Its
  methods still hold, but its reach tables don't cover the new ports.
- **A stray link.** *Delay and Power Calculation Standards* opened a standard on chip timing when we
  followed it. The list probably means IEEE 1100, on powering and grounding electronic equipment.

## Turn it into work

Reading is the start. These guides take the same subjects and do them with a design:

- [Plan the fiber for a GPU cluster fabric](../../howto/ai-fabric.md)
- [Dress the cables of an AI switch rack](../../howto/rack-dressing.md)
- [Balance a rack PDU and check its failover](../../howto/pdu-phases.md)
- [Survey a hall for 120 kW racks](../../howto/hall-survey.md)
- [Follow a fabric's cable weight to the hanger](../../howto/cable-weight.md)
- [Check an installed fabric against its design](../../howto/cable-validation.md)

## Learn more

- [Resources](../../resources/index.md): one-page sheets on AI interconnects, link faults, and the
  busbar and liquid loop
- [`cabling.interconnects`](../../reference/cabling/interconnects.md) and
  [`spaces.cooling`](../../reference/spaces/cooling.md): the calculations used here
