---
date: 2026-12-31T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: find-and-check-systems
draft: true
description: "discover makes a pathway system of each connected network of trays, and check finds members that are missing, shared, of another service or not joined."
tags:
  - pathways
  - spaces
---

# Find and check the systems in a layout

A layout that comes from someone else, or from an old drawing, has trays but no systems. Naming every system by hand is slow, and a list of members typed by hand goes stale as soon as a tray is renamed or moved. `discover` makes the systems from what is joined, and `check` says where a system and its trays no longer agree.

<!-- more -->

## Discover the systems

The hall from [Color the plan by system](2026-12-30-color-the-plan-by-system.md), with T-1 named by hand. `discover` makes a system of each connected network of pathways not yet in one, named with a prefix and a number:

```pycon
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, floor_plan, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # A hall with three rows
>>> lay = Layout(Floor("Hall 2", rect(0, 0, 16000, 10000), ceiling_mm=3600))
>>> cab = rack_type("generic-cabinet-42u-600x1070")
>>> for row, y in (("A", 1600), ("B", 4600), ("C", 7600)):
...     for i in range(8):
...         _ = lay.place(Rack(cab, name=f"{row}{i + 1}"), 2400 + i * 600, y)
>>> # The spine
>>> lay.pathways.append(
...     Pathway(
...         "Spine",
...         ((1200, 600), (14000, 600), (14000, 9400)),
...         457.2,
...         product="generic:ladder-18x4",
...         elevation_mm=2700,
...     )
... )
>>> # A tray over each row
>>> for row, y in (("A", 1600), ("B", 4600), ("C", 7600)):
...     lay.pathways.append(
...         Pathway(
...             f"Row {row}",
...             ((2000, y + 535), (14000, y + 535)),
...             304.8,
...             product="generic:ladder-12x4",
...             elevation_mm=2700,
...         )
...     )
>>> # One tray for power
>>> lay.pathways.append(
...     Pathway("Power", ((2000, 3400), (14000, 3400)), 304.8, service="power", elevation_mm=3000)
... )
>>> from ictdesign.pathways import systems as ps
>>> # Name the first system yourself
>>> t1 = ps.create(lay, "T-1", ["Spine", "Row A", "Row B"])
>>> # Let the library find the others
>>> [(s.name, s.pathway_names) for s in ps.discover(lay, prefix="S")]
[('S1', ('Row C',)), ('S2', ('Power',))]
>>> # An empty list: no problems
>>> ps.check(lay)
[]
```

Row C is joined to the spine, but the spine is in T-1 already, so Row C gets a system of its own. To discover only one service, pass `service="power"`.

## Check them

`check` reads every system against the layout. A member that is no pathway, and a pathway in two systems, are errors; a member of another service, and one not joined to the rest, are warnings:

```pycon
>>> # Take one of them
>>> s1 = ps.get(lay, "S1")
>>> _ = s1.update(service="telecom")
>>> # Add two trays that don't belong
>>> s1.record.pathways += ["Row Z", "Power"]
>>> # It finds both
>>> for p in ps.check(lay):
...     print(p.severity, p.kind, p.message)
error member System S1 lists Row Z, which is no pathway.
warning service Pathway Power carries power, not system S1's telecom.
warning connected Pathway Power of system S1 is not joined to Row C.
error shared Pathway Power is in systems S1 and S2.
```

Each problem names the system and pathway it is about, so a sheet or a review tool can mark them. `remove` takes members out again:

```pycon
>>> # Take them out
>>> _ = s1.remove("Row Z", "Power")
>>> # An empty list again
>>> ps.check(lay)
[]
```

## Learn more

The series started with [Pick a tray system like a Python list](2026-12-28-pick-a-tray-system.md). [Work with a pathway system](../../howto/pathway-systems.md) covers systems on one page, and the reference is [`pathways.systems`](../../reference/pathways/systems.md).
