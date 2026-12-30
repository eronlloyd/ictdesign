---
date: 2027-01-15T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: busbar-and-liquid-loop
draft: true
description: "What 120 kW does to a rack: over 2,000 amps on its busbar, some 170 liters of water a minute, and heat that still leaves by air."
tags:
  - power
  - spaces
  - refsheets
---

# What 120 kW does to a rack: busbars and liquid loops

A rack that draws 120 kW is a different machine from the one beside it that draws 10. Its power
comes down a copper bar and its heat leaves in water. People who have cabled racks for twenty years
now work next to both. A new [one-page sheet](../../resources/reference-sheets.md#power) gives the numbers.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today.

```pycon
>>> from ictdesign.refsheets import sheet
>>> # Draw the sheet
>>> d = sheet("busbar-and-liquid-loop").page("wide")
```

<!-- output: d as busbar-and-liquid-loop-post.svg -->
![The busbar and liquid loop sheet: a rack from behind with its busbar, supply and return manifolds and coolant distribution unit, tables of current by supply voltage and water flow by temperature rise, and the heat left to the air](../images/busbar-and-liquid-loop-post.svg)

## Two thousand amps

Power is voltage times current. At about 50 V, a lot of power is a lot of current.
[`power.ocp`](../../reference/power/ocp.md) has the voltage window of an Open Rack busbar, and the
current is highest at the bottom of it:

```pycon
>>> from ictdesign.power.ocp import bus_window
>>> # Amps for 120 kW on this busbar
>>> round(120_000 / bus_window("orv3-51v").min_v)
2609
```

Nobody wires that through a plug and a cord. It takes a bar, and each server clips on to it.

## A bathtub a minute

[`spaces.cooling`](../../reference/spaces/cooling.md) does the other half. Say the cold plates take
85 % of the heat:

```pycon
>>> from ictdesign.spaces.cooling import split
>>> # 120 kW, 85 % of it to liquid
>>> s = split(120, 0.85)
>>> # Liters a minute, heat left for the air, and whether the room can take it
>>> s.flow_lpm, s.air_kw, s.room_air_enough
(146.9, 18.0, False)
```

The water does most of the work. The last value is the one people miss. The parts with no cold plate
still leave 18 kW in the air, more than a contained aisle usually handles.

## Before you work near one

- Lock out the rack's feeds by your site's written procedure. A busbar stays live as long as one
  power shelf does.
- Know where the coolant shuts off, and where a leak would run.
- Keep cable trays out from under pipes and their joints.

## Learn more

- [Survey a hall for 120 kW racks](../../howto/hall-survey.md): what to measure before one arrives
- [Balance a rack PDU and check its failover](../../howto/pdu-phases.md): the AC side
- [`power.ocp`](../../reference/power/ocp.md) and
  [`spaces.cooling`](../../reference/spaces/cooling.md): the reference
