---
date: 2026-12-21T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: physical-channel
description: "Every outlet, access point, sleeve, firestop, bond and label on one floor plan, from the patch panel to the work area, checked and scheduled from one model."
tags:
  - cabling
  - network
  - pathways
  - spaces
---

# New feature: the whole physical channel on the floor plan

A floor's horizontal cabling is more than cables. It includes the outlets in the work areas,
the access points and phones plugged into them, the drops and sleeves the cables pass through,
the firestop where they cross a rated wall, the bonds in the telecom room and the label on
every one of them. Each usually lives in a different drawing or spreadsheet, so a change on
one drifts from the rest. Release 0.5.3 puts them all on one
[`spaces.floor.Layout`](../../reference/spaces/floor.md). Every schedule and check reads from
it, and `floor_plan` draws it.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. The limits come from ANSI/TIA-568,
    TIA-569, TIA-606 and TIA-607 and NFPA 70 as specifications reproduce them, and are marked
    as needing validation.

## A floor with outlets and an access point

One telecom room with a cabinet, an open office and a private office. Each outlet's jacks name
the panel port their cable lands on, which is also the label on the jack
([`cabling.horizontal`](../../reference/cabling/horizontal.md)). An access point sits under
a ceiling outlet ([`network.wireless.wifi`](../../reference/network/wireless/wifi.md)), patched
to a PoE switch in the cabinet ([`cabling.devices`](../../reference/cabling/devices.md)):

```pycon
>>> from ictdesign.cabling.devices import AccessSwitch
>>> from ictdesign.cabling.devices import check as check_devices
>>> from ictdesign.cabling.horizontal import Jack, Outlet
>>> from ictdesign.cabling.horizontal import check as check_outlets
>>> from ictdesign.network.wireless.wifi import AccessPoint
>>> from ictdesign.spaces.floor import Floor, Layout, Space, floor_plan, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # The telecom room
>>> tr = Space("telecommunications-room", "TR-2", rect(16000, 8000, 4000, 4000))
>>> # The floor it serves
>>> lay = Layout(
...     Floor("Level 2", rect(0, 0, 20000, 12000)),
...     spaces=[
...         tr,
...         Space("work-area", "Open office", rect(0, 0, 14000, 12000), served_by=tr),
...         Space("work-area", "Office 201", rect(14000, 0, 6000, 8000), served_by=tr),
...     ],
... )
>>> # One rack
>>> _ = lay.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name="A01"), 18000, 9500)
>>> # Number the panel's ports as we go
>>> port = iter(range(1, 50))
>>> def jacks(n):
...     return tuple(Jack(link=f"2TR.A01-40:{next(port):02d}") for _ in range(n))
>>> # The outlets
>>> lay.outlets += [
...     Outlet("2-101", 3000, 300, served_from="TR-2", jacks=jacks(2)),
...     Outlet("2-102", 9000, 300, served_from="TR-2", jacks=jacks(2)),
...     Outlet(
...         "2-AP1",
...         7000,
...         6000,
...         faceplate="2-port-ceiling",
...         use="wireless",
...         served_from="TR-2",
...         jacks=jacks(2),
...     ),
...     Outlet("2-201", 14200, 4000, served_from="TR-2", jacks=jacks(2)),
... ]
>>> # A switch and an access point
>>> lay.switches.append(AccessSwitch("SW1", rack="A01"))
>>> lay.devices.append(AccessPoint("AP-1", 7000, 6600, outlet="2-AP1"))
>>> # An empty list: no problems
>>> check_outlets(lay) + check_devices(lay)
[]

```

## The pathway, its firestop and its bonds

The cables to Office 201 leave TR-2 in a conduit through the room's one-hour wall ([`pathways.drops`](../../reference/pathways/drops.md),
[`pathways.firestop`](../../reference/pathways/firestop.md)). The telecom room's busbar bonds
the cabinet and the conduit ([`spaces.bonding`](../../reference/spaces/bonding.md)). Each
check finds what is still missing:

```pycon
>>> from ictdesign.pathways import drops, firestop
>>> from ictdesign.spaces import bonding
>>> from ictdesign.spaces.floor import Pathway
>>> # A conduit through the room's wall
>>> lay.pathways.append(
...     Pathway(
...         "C-1",
...         ((16500, 9000), (16500, 4000), (15500, 4000)),
...         width_mm=35,
...         carrier="conduit",
...         product="conduit:emt-35",
...     )
... )
>>> # That wall is fire rated
>>> lay.barriers.append(firestop.RatedBarrier("TR-2 wall", ((14000, 8000), (20000, 8000)), 1))
>>> # A drop to one outlet
>>> lay.pathway_items.append(drops.Drop("D-201", 14300, 4000, outlets=("2-201",)))
>>> # The busbar, and the rack bonded to it
>>> lay.bonding += [
...     bonding.Busbar("SBB-2", 17000, 11700),
...     bonding.Bond("BC-1", "rbc", "SBB-2", "A01", points=((18300, 11700),)),
... ]
>>> # Two things are missing
>>> for p in firestop.check(lay) + bonding.plan_check(lay):
...     print(p)
error (sleeve): C-1 crosses the 1 h TR-2 wall at (16500, 8000) with no sleeve or opening there.
error (bond): TR-2: bond C-1 to SBB-2 (6 AWG min).

```

A rated sleeve where the conduit meets the wall, and a bond from the busbar to the conduit,
clear both. The plan then shows every element, ringed in red if a check still flags it:

```pycon
>>> # Add the sleeve
>>> lay.pathway_items.append(drops.Sleeve("S-1", 16500, 8000, diameter_mm=53, rated=True))
>>> # Bond the conduit
>>> lay.bonding.append(bonding.Bond("BC-2", "pathway", "SBB-2", "C-1", points=((16500, 11700),)))
>>> # An empty list: both are solved
>>> firestop.check(lay) + bonding.plan_check(lay)
[]
>>> # Draw the plan with its links
>>> plan = floor_plan(lay, links=True, title="Level 2: the physical channel")

```

<!-- output: plan as physical-channel-plan.svg -->

![The Level 2 plan: outlets in the open office and Office 201 linked to cabinet A01 in TR-2, access point AP-1 under its ceiling outlet, conduit C-1 through rated sleeve S-1 in the one-hour TR-2 wall with its firestop marked, and busbar SBB-2 bonding the cabinet and the conduit](../images/physical-channel-plan.svg)

## Labels and schedules from the same model

[`cabling.labels`](../../reference/cabling/labels.md) labels every element with its TIA-606
identifier and the copies it takes: both ends of a cable, a conductor or a sleeve, and both
sides of a firestop. The schedules for outlets, firestop and bonding are tables for a sheet,
and each also comes as CSV:

```pycon
>>> from ictdesign.cabling import horizontal, labels
>>> from ictdesign.draw import Drawing
>>> # An empty list: every label is right
>>> labels.check(lay)
[]
>>> # How many labels to print
>>> sum(lb.copies for lb in labels.labels(lay))
41
>>> # Three lists for one sheet
>>> tables = [horizontal.schedule_table(lay), firestop.schedule_table(lay), bonding.schedule_table(lay)]
>>> # Put them under each other
>>> sheet = Drawing()
>>> y = 0.0
>>> for t in tables:
...     _ = sheet.add(*t.draw(0, y))
...     y += t.height() + 8
>>> sheet.view = (-5, -5, max(t.width for t in tables) + 10, y + 2)

```

<!-- output: sheet as physical-channel-schedules.svg -->

![Three schedules from the same floor: the outlet schedule with each outlet's space, faceplate and jack labels, the firestop schedule with FS-1 at the TR-2 wall and its UL system category, and the bonding schedule with SBB-2 and its two bonds](../images/physical-channel-schedules.svg)

## Learn more

The same layouts carry the rest of the building's physical channel, each with its checks and
schedule:

- the entrance room's conduits, protectors and demarcation points ([`spaces.entrance`](../../reference/spaces/entrance.md));
- splice closures, wall-mount enclosures and ZDAs ([`cabling.enclosures`](../../reference/cabling/enclosures.md));
- telecom room sizes for the area each room serves ([`spaces.sizing`](../../reference/spaces/sizing.md));
- the backbone risers stacked from floor to floor ([`spaces.backbone`](../../reference/spaces/backbone.md)).

The how-to [place outlets and link them to the telecom room](../../howto/horizontal-cabling.md)
walks through all of it on one floor, step by step.
