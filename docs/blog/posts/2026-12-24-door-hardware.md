---
date: 2026-12-24T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: door-hardware
draft: true
description: "Door openings and hardware sets written once, checked against each other, the egress code and the plan, and issued as a door plan, door schedule and hardware sets."
tags:
  - security
  - spaces
  - draw
---

# New feature: door hardware sets, checked against the egress code

A door hardware schedule is kept by hand on most projects: a spreadsheet of openings, a
specification section of hardware sets, and a floor plan that someone else changes. The three
drift apart, and that is where the expensive mistakes hide: a fire door with a magnetic lock
and no latch, a stair door that won't let anyone back onto a floor, a tall door with too few
hinges, a door the schedule calls left hand and the plan draws right hand. Release 0.6 adds
[`security`](../../reference/security/index.md), a physical security package that starts at
the door. An opening type and its hardware set are written once, and the library checks them
against each other, against the egress and fire door rules, and against the plan, then draws
the sheets.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. The rules cite IBC 2021 and NFPA 80
    2022 by clause, summarized in our words, and every one is marked as needing validation
    against the edition your authority adopted. The building is made up.

## Who it's for

Security and door hardware consultants who write hardware sets, ICT and low-voltage designers
who coordinate electrified openings with access control, and reviewers who want a schedule
checked before it reaches the fire marshal. The hardware categories follow the Door and
Hardware Institute's sequence and the ANSI/BHMA A156 series, by reference; products are rows
you supply, never scraped.

## Openings and sets, written once

An [`Opening`](../../reference/security/doors.md) is a door as the schedule lists it: its tag,
size in mm, leaves, fire rating, hand and the set it takes. A `HardwareSet` holds the items in
schedule order, each by its BHMA category. One set serves many openings, and a
[`Schedule`](../../reference/security/schedule.md) holds them both. Here two offices share a
set, and the stair pair takes a magnetic lock released by a motion sensor:

```pycon
>>> from ictdesign.security.doors import Hardware, HardwareSet, Opening
>>> from ictdesign.security.schedule import Schedule, check
>>> # The hardware for an office door
>>> office = HardwareSet(
...     "01",
...     (
...         Hardware("hinge", quantity=3, grade=1, finish="652"),
...         Hardware("mortise-lock", function="office", grade=1, finish="626", height_mm=1016),
...         Hardware("stop", finish="626"),
...     ),
... )
>>> # and for the stair door
>>> stair = HardwareSet(
...     "02",
...     (
...         Hardware("hinge", quantity=6, grade=1, finish="652"),
...         Hardware("electromagnetic-lock", quantity=2, fail="safe"),
...         Hardware("request-to-exit"),
...         Hardware("power-supply"),
...     ),
... )
>>> # The doors
>>> openings = (
...     Opening(
...         "104A",
...         width_mm=915,
...         height_mm=2134,
...         handing="LH",
...         from_space="Corridor",
...         to_space="Office 104",
...         hardware_set="01",
...     ),
...     Opening(
...         "105A",
...         width_mm=915,
...         height_mm=2438,
...         handing="RH",
...         from_space="Corridor",
...         to_space="Office 105",
...         hardware_set="01",
...     ),
...     Opening(
...         "104B",
...         width_mm=1830,
...         height_mm=2134,
...         leaves=2,
...         fire_rating_min=90,
...         handing="LHR",
...         from_space="Stair 2",
...         to_space="Office 104",
...         hardware_set="02",
...     ),
... )
>>> # A tall door needs one more hinge
>>> for p in check(Schedule(openings=openings, sets=(office, stair)), min_grade=1):
...     print(p.message)
Opening 105A: a 2438 mm leaf takes 4 hinges; set 01 gives 3 a leaf.
```

The schedule check counts hinges for each leaf's height, and it would also find an opening
naming a set that doesn't exist, a set nobody uses, one set on rated and unrated doors, an
item below the owner's grade, and electrified items with no power supply or no way across the
hinge edge. The taller door gets a set of its own, the office set with a fourth hinge:

```pycon
>>> from dataclasses import replace
>>> # A set for tall doors
>>> tall = HardwareSet("03", (replace(office.items[0], quantity=4), *office.items[1:]))
>>> # Use it on that door
>>> openings = (openings[0], replace(openings[1], hardware_set="03"), openings[2])
>>> schedule = Schedule(openings=openings, sets=(office, stair, tall))
>>> # An empty list: that solved it
>>> check(schedule, min_grade=1)
[]
```

## The egress and fire door rules

The schedule agrees with itself, but the stair door is still wrong.
[`security.egress`](../../reference/security/egress.md) needs to know how an opening is used,
which a schedule doesn't say: the occupancy group, the occupant load, whether it is a stair
door, whether the building has sprinklers. Each problem names its edition and clause:

```pycon
>>> from ictdesign.security import egress
>>> # Now the rules for getting out
>>> in_stair = egress.Use(occupancy="B", stair=True)
>>> # The stair door breaks a few
>>> for p in egress.check(openings[2], stair, in_stair):
...     print(p.source, p.message)
NFPA 80 2022 chapter 6 Opening 104B: a 90 min fire door takes a closer.
NFPA 80 2022 chapter 6 Opening 104B: a fire door takes an active latch (a lock or exit device); a magnetic lock alone doesn't latch it.
IBC 2021 1010.2.11 Opening 104B: a sensor-released magnetic lock also needs a manual release (push to exit) on the egress side.
IBC 2021 1010.2.11 Opening 104B: a sensor-released lock must release on fire alarm or sprinkler activation.
```

A 90 minute pair needs closers and a latch, so the magnetic lock gives way to exit devices.
With rods that latch and no lock on the stair side, the pair passes:

```pycon
>>> # Give it a lock that holds in a fire
>>> stair = HardwareSet(
...     "02",
...     (
...         Hardware("hinge", quantity=6, grade=1, finish="652"),
...         Hardware(
...             "exit-device", quantity=2, function="exit-only", grade=1, finish="626", height_mm=1016
...         ),
...         Hardware("closer", quantity=2, grade=1, finish="689"),
...     ),
...     note="Vertical rod exit devices, less bottom rod.",
... )
>>> # Check it again
>>> schedule = Schedule(openings=openings, sets=(office, stair, tall))
>>> for p in egress.check(openings[2], stair, in_stair):
...     # Only a warning is left
...     print(p.severity, p.source)
warning IBC 2021 1010.2.6
```

The warning asks the designer to confirm stair re-entry: an exit-only device is locked from
the stair side, which the code allows only under its exceptions. An error is a rule broken; a
warning names an exception the designer may be claiming. The how-to
[*Lock an egress door within the code*](../../howto/egress-locks.md) works through each
package the rules allow: sensor-released magnetic locks, delayed egress, panic hardware and
stair doors released by the fire alarm.

## Against the plan

The plan is the shared wall model, [`spaces.walls`](../../reference/spaces/walls.md), the same
one the A/V package draws its rooms on. Each door is a `WallOpening` with the end its hinges
are at and the way it swings. [`security.fit`](../../reference/security/fit.md) works out the
hand the plan draws and checks it, the size and the hardware heights against the schedule.
Had the schedule called 104A right hand, it would say so:

```pycon
>>> from ictdesign.security import fit
>>> from ictdesign.spaces.floor import rect
>>> from ictdesign.spaces.walls import WallOpening, walls
>>> # The room's walls
>>> room = walls(rect(0, 0, 6000, 4500))
>>> # The doors as the plan draws them
>>> plan = [
...     WallOpening(4, 915, 2134, offset_mm=600, hinge="end", swing="in", tag="104A"),
...     WallOpening(1, 1830, 2134, leaves=2, hinge="end", swing="out", tag="104B"),
... ]
>>> # An empty list: plan and schedule agree
>>> fit.check(openings[0], office, plan=(plan[0], room[3], "Office 104"))
[]
>>> # Get one wrong, and it shows
>>> for p in fit.check(
...     replace(openings[0], handing="RH"), office, plan=(plan[0], room[3], "Office 104")
... ):
...     print(p.message)
Opening 104A: the schedule says RH; the plan draws LH (seen from Corridor).
```

## The sheets

[`security.sheets`](../../reference/security/sheets.md) draws the room with each door open on
its swing, tagged with its number in a circle and its set in a hexagon:

```pycon
>>> from ictdesign.security.sheets import door_plan
>>> # Draw the doors on the plan
>>> doors = door_plan(room, plan, schedule, title="Office 104")
```

<!-- output: doors as door-hardware-post-plan.svg -->

![Office 104 in plan: a single door from the corridor swinging in, tagged 104A with set 01, and a pair to Stair 2 swinging out, tagged 104B with set 02](../images/door-hardware-post-plan.svg)

The door schedule and the hardware sets are [`Table`](../../reference/draw/sheets.md)s, so
they draw on a sheet, split across sheets with their headings repeated, and write CSV for the
specification or a supplier:

```pycon
>>> from ictdesign.draw import Drawing
>>> from ictdesign.security.sheets import door_schedule, hardware_schedule
>>> # The two lists for the drawing
>>> tables = [door_schedule(schedule), hardware_schedule(schedule)]
>>> # Put them under each other
>>> sheet = Drawing()
>>> y = 0.0
>>> for t in tables:
...     _ = sheet.add(*t.draw(0, y))
...     y += t.height() + 8
>>> sheet.view = (-5, -5, max(t.width for t in tables) + 10, y + 2)
>>> # One of them as a spreadsheet
>>> print(tables[1].csv().splitlines()[0])
Group,Qty,Item,Function,Grade,Finish,Product,Note
```

<!-- output: sheet as door-hardware-post-schedules.svg -->

![The door schedule with 104A, 105A and 104B, and the hardware sets 01, 02 and 03 under headings naming their openings](../images/door-hardware-post-schedules.svg)

## What's next

Cameras come with doors in 0.6: field of view, DORI distances, coverage on the same plan,
lighting and recording, in the next post. Release 0.7 brings security into the 2D and 3D
models: access control with lock power and panel loading, risers and wiring details, door
swings on the data hall plan, and sliding and double-egress doors.

## Learn more

- [*Schedule a building's door hardware*](../../howto/door-hardware.md), the recipe this post
  follows, and [*Lock an egress door within the code*](../../howto/egress-locks.md)
- [*Physical security in ICT designs*](../../topics/security.md), the topic guide: what the
  package covers and how its code values are validated
- The [door hardware reference sheet](../../resources/reference-sheets.md#physical-security-and-av): a
  door's four hands and what each lock function does from each side
- [`security`](../../reference/security/index.md) in the API reference, with
  [`doors`](../../reference/security/doors.md),
  [`schedule`](../../reference/security/schedule.md),
  [`egress`](../../reference/security/egress.md),
  [`fit`](../../reference/security/fit.md) and
  [`sheets`](../../reference/security/sheets.md)
- [*0.6: IFC, pathways in 3D, security and A/V*](2026-12-20-0-6-ifc-pathways-security-av.md),
  the release post

*Text and drawings © 2026 ictdesign.dev · CC BY 4.0*
