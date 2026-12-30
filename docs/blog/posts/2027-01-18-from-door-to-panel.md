---
date: 2027-01-18T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: from-door-to-panel
draft: true
description: "One access controlled door followed from its hardware set to the panel: conductors, controller points, lock power, standby and the building's riser, each checked."
tags:
  - security
  - refsheets
---

# New feature: from door to panel, with wiring, power and risers

A card reader turns green and a door opens. Behind that are four cables, three or four points on
a controller, a power supply that has to throw every lock at once, and a battery for when the
power fails. They are usually worked out in different places: the hardware schedule, the
security drawings, a spreadsheet for lock power. The
[`security`](../../reference/security/index.md) package works them all out from the door itself.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. Conductor counts, lock currents and
    standby hours are planning values marked `needs_validation`: use the device maker's.

## Start with the door

The door is an opening with its hardware set and its readers, the same objects the
[door schedule](2026-12-24-door-hardware.md) uses:

```pycon
>>> from ictdesign.security.access import Door, Reader
>>> from ictdesign.security.doors import Hardware, HardwareSet, Opening
>>> # What is fitted to the door
>>> hardware = HardwareSet(
...     "10",
...     (
...         Hardware("hinge", quantity=3),
...         Hardware("power-transfer"),
...         Hardware("electrified-lock", function="electrified", fail="secure"),
...         Hardware("door-position-switch"),
...         Hardware("request-to-exit"),
...         Hardware("power-supply"),
...     ),
... )
>>> # A door like that, some way from the panel
>>> def door(tag, run_m):
...     opening = Opening(
...         tag,
...         width_mm=915,
...         height_mm=2134,
...         hardware_set="10",
...         from_space="Corridor",
...         to_space=f"Lab {tag}",
...     )
...     return Door(opening, hardware, readers=(Reader(length_m=run_m),))
>>> # One door
>>> lab = door("120", 45)
>>> # What it needs at the panel
>>> lab.points
Points(readers=1, inputs=2, outputs=1)
```

That is what the door takes on its controller: a reader port, an input each for the door
position switch and the request to exit, and an output for the lock.

## The cables

[`security.wiring`](../../reference/security/wiring.md) gives each device its conductors, as a
cable each or one composite cable:

```pycon
>>> from ictdesign.security.wiring import cable_schedule, cables, wiring_detail
>>> # The cables to pull
>>> for c in cables(lab, length_m=45):
...     print(c.tag, c.use, "|", c.spec)
120-1 Lock power | 2C 18 AWG
120-2 Reader, OSDP | 2 pr 22 AWG shielded
120-3 Door position switch | 2C 22 AWG
120-4 Request to exit | 4C 22 AWG
>>> # Draw how to connect it
>>> detail = wiring_detail(lab)
```

<!-- output: detail as from-door-to-panel-detail.svg -->
![The door in elevation: reader, lock, power transfer, door position switch and request to exit wired to a junction box above the head, with runs to the panel and the lock power supply](../images/from-door-to-panel-detail.svg)

The lock's pair reaches the leaf through the power transfer at the hinges, so the drawing takes
it that way too.

## The panel

A [`Controller`](../../reference/security/access.md) has a number of ports, and `check` adds its
doors up against them. It also looks at each reader's link. OSDP runs over RS-485 and reaches
1,200 m; an older Wiegand reader is good for 150 m:

```pycon
>>> from ictdesign.security.access import Controller, check
>>> # A panel for four doors
>>> panel = Controller("ACP-1", doors=4, readers=4, inputs=8, outputs=4)
>>> # Four doors
>>> doors = [door(str(n), 45) for n in range(120, 124)]
>>> # An empty list: they fit
>>> check(panel, doors)
[]
>>> # A reader too far away
>>> far = Door(lab.opening, hardware, readers=(Reader("wiegand", length_m=200),))
>>> for p in check(panel, [*doors[1:], far]):
...     print(p.message)
Door 120: a Wiegand reader runs 200 m to its controller; the link is good for 150 m. Use OSDP or move the controller nearer.
```

## Lock power

Electrified locks draw more as they move than as they hold, and they all move together when the
fire alarm resets. [`security.lock_power`](../../reference/security/lock_power.md) checks both
moments, the voltage at the farthest lock and the battery. Four doors on one 18 AWG run fail:

```pycon
>>> from ictdesign.security import lock_power
>>> # The locks on all four doors
>>> loads = [x for d in doors for x in lock_power.door_loads(d)]
>>> # A power supply with a battery
>>> supply = lock_power.Supply("LPS-1", voltage_v=24, rated_a=6, outputs=4, output_a=2.5, battery_ah=7)
>>> # All locks on one cable
>>> one_run = [lock_power.Circuit(1, "18 AWG Cu", 45, loads)]
>>> # That is too much
>>> for p in lock_power.check(supply, one_run, standby="III"):
...     print(p.kind, "-", p.message)
output - LPS-1 output 1: its locks moving at once draw 4.42 A, past its 2.5 A fuse.
voltage - LPS-1 output 1: the far end of 45 m of 18 AWG Cu gets 15.67 V while the locks move; electrified locks need at least 20.4 V (85 % of 24 V).
voltage - LPS-1 output 1: the far end of 45 m of 18 AWG Cu gets 18.32 V on the battery at the end of standby; electrified locks need at least 20.4 V (85 % of 24 V).
```

An output for each door and 16 AWG wire clear all of them:

```pycon
>>> # A cable for each door, and thicker wire
>>> each = [
...     lock_power.Circuit(n, "16 AWG Cu", 45, lock_power.door_loads(d)) for n, d in enumerate(doors, 1)
... ]
>>> # An empty list: that solved it
>>> lock_power.check(supply, each, standby="III")
[]
>>> # The battery it needs, in Ah
>>> lock_power.battery_ah_for(each, "III")
3.5
```

## One page to keep

The *A door, wired* reference sheet puts one door on a page: the detail, what runs to each
device, and how far a lock run reaches on each wire size at 12 and 24 V. The numbers come from
the same checks as above:

```pycon
>>> from ictdesign.refsheets import sheet
>>> # Draw the sheet
>>> page = sheet("a-door-wired").page("wide")
```

<!-- output: page as from-door-to-panel-sheet.svg -->
![The A door, wired sheet: the wiring detail beside a table of each device's conductors and panel points, and the longest lock run by wire size](../images/from-door-to-panel-sheet.svg)

At 12 V the same lock draws twice the current from half the voltage, so the run it can stand is
a quarter as long. That is the argument for 24 V locks in one table.

## The building

Stack the panels by floor and [`security.riser`](../../reference/security/riser.md) draws the
riser, with the cameras and the head end:

```pycon
>>> from ictdesign.security.riser import Floor, Panel, System, riser
>>> # The building, floor by floor
>>> building = System(
...     "Building A",
...     site="campus",
...     floors=(
...         Floor("Level 1", (Panel(panel, doors, supply),), cameras=("C1-1", "C1-2")),
...         Floor("Level 2", cameras=("C2-1", "C2-2", "C2-3")),
...     ),
...     head_end="Level 1",
...     servers=("ACS-1",),
...     recorders=("NVR-1",),
... )
>>> # Draw it as a riser
>>> drawing = riser(building)
```

<!-- output: drawing as from-door-to-panel-riser.svg -->
![The riser: Level 1 with its controller, four doors, lock power supply, server and recorder, and Level 2 with three cameras](../images/from-door-to-panel-riser.svg)

## Learn more

- [Put security devices on their own VLANs](../../howto/security-vlans.md): the same system in
  the address plan and NetBox
- [Lock an egress door within the code](../../howto/egress-locks.md): before you lock it, check
  that people can leave
- [Reference sheets](../../resources/reference-sheets.md#a-door-wired-devices-conductors-and-lock-power): the
  sheet, to print or download
- [Door hardware sets, checked against the egress code](2026-12-24-door-hardware.md): the schedule this
  post starts from
- [`security.wiring`](../../reference/security/wiring.md): the cables and details of a door
