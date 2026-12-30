---
date: 2027-01-20T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: av-package
draft: true
description: "The A/V package from room to handover: one conference room framed by its camera, booked from the panel by its door and verified against its design, with a map of all seventeen modules."
tags:
  - av
---

# New feature: the A/V package, from an empty room to a verified one

The last two posts followed an A/V system from the ceiling loudspeakers to the network switch.
This one steps back to the whole [`av`](../../reference/av/index.md) package: seventeen modules
that take a room from its walls and seats to a checklist the commissioning agent signs. It
follows one conference room through the three parts no post has shown yet, the camera, the
scheduling panel and the verification, and ends with a map of everything else.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. Camera fields of view, panel heights and
    checklist items are rows of the library's data files, marked as needing validation. The
    checklist follows the phases of ANSI/AVIXA D402.02, cited by reference.

## One room

Conference 2.104 is 6 by 8 meters, seats 13 at one table, and has its door on wall 3.
[`av.rooms`](../../reference/av/rooms.md) holds the room and
[`av.seating`](../../reference/av/seating.md) lays out the seats for its type:

```pycon
>>> from ictdesign.av.rooms import Opening, Room
>>> from ictdesign.av.seating import arrange
>>> from ictdesign.spaces.floor import rect
>>> # A conference room for 13
>>> room = Room(
...     "Conference 2.104",
...     rect(0, 0, 6000, 8000),
...     type="conference",
...     seats=13,
...     openings=(Opening(3, 915, 2135, offset_mm=800, hinge="start", swing="in"),),
... )
>>> # Place the seats
>>> seats = arrange(room)

```

## Frame every face

A video call is only as good as the faces the far end can read.
[`av.conferencing`](../../reference/av/conferencing.md) works out the seats each camera frames
from its field of view and the distance at which a face still fills enough pixels. A fixed HD
camera under the display misses the far end of the table; a 12× PTZ camera frames everyone:

```pycon
>>> from ictdesign.av.conferencing import PlacedCamera, camera, camera_plan, check
>>> # One camera doesn't see everyone
>>> for p in check(room, [PlacedCamera("CAM-1", (3000, 150), camera("fixed-hd"))], seats):
...     print(p)
error (unframed): Conference 2.104: 5 seats (L5, L6, R5...) no camera frames: outside every field of view or too far for a readable face. Add a camera, or one with a narrower view.
>>> # A camera that turns
>>> ptz = [PlacedCamera("CAM-1", (3000, 150), camera("ptz-12x"))]
>>> # An empty list: that solved it
>>> check(room, ptz, seats)
[]
>>> # Draw what it sees
>>> d = camera_plan(room, ptz, seats)

```

<!-- output: d as av-package-camera.svg -->
![Conference 2.104 in plan with a 12x PTZ camera CAM-1 on the front wall, its dashed field of view reaching past the far end of the table, all 13 seats filled blue as framed, the door on the back wall swinging in, and the key: 0 of 13 seats unframed](../images/av-package-camera.svg)

## Book it from the door

[`av.scheduling`](../../reference/av/scheduling.md) places the scheduling panel beside the
door, on the corridor side and within reach, and checks the day's bookings against the room's
capacity and the buffer between meetings. The door card is what the panel shows at 9:20:

```pycon
>>> from datetime import datetime, timezone
>>> from ictdesign.av.scheduling import BookableRoom, Booking, door_card, panel
>>> from ictdesign.av.scheduling import check as check_bookings
>>> # A booking panel by the door
>>> sp = panel(room)
>>> # Which wall, how far along, outside, and how high
>>> sp.wall, sp.offset_mm, sp.outside, sp.top
(3, 1995.0, True, 1220.0)
>>> # The room as people book it
>>> bookable = BookableRoom("2.104", "Conference 2.104", capacity=13)
>>> # A time on that day
>>> def at(h, m=0):
...     return datetime(2027, 1, 12, h, m, tzinfo=timezone.utc)
>>> # Three meetings
>>> day = [
...     Booking("2.104", at(9), at(10), "Design review", "Lee", attendees=8),
...     Booking("2.104", at(11), at(12), "Vendor call", "Sam", attendees=6),
...     Booking("2.104", at(14), at(15, 30), "Training", "Ana", attendees=10),
... ]
>>> # An empty list: none clash
>>> check_bookings(bookable, day)
[]
>>> # Draw the panel as it looks at 9:20
>>> d = door_card(bookable, day, at(9, 20))

```

<!-- output: d as av-package-door-card.svg -->
![The scheduling panel's door card for Conference 2.104, 13 seats, red for in use until 10:00, with Design review 09:00 to 10:00 by Lee now and Vendor call and Training later today, at Tuesday 12 January, 09:20](../images/av-package-door-card.svg)

The same bookings round-trip through iCalendar, so a calendar system can feed the panel, and
the utilization report says how hard the room works; the guide
[Schedule a bookable A/V room](../../howto/av-room-scheduling.md) shows both.

## Verify it against the design

[`av.verify`](../../reference/av/verify.md) builds the room's checklist in the D402.02 phases.
The design checks decide themselves from the model; the on-site items stay open for the
commissioning agent to record. An 86 inch display fails the farthest seat, a 98 inch one
passes:

```pycon
>>> from ictdesign.av.display import Display, Image
>>> from ictdesign.av.verify import room_checklist
>>> # This screen is a little small
>>> small = Display("D-1", Image.from_diagonal(diagonal_in=86))
>>> # Go through the checklist
>>> c = room_checklist(room, seats, [small], [sp])
>>> # One point fails
>>> c.summary()
{'pass': 3, 'fail': 1, 'open': 7}
>>> # Which one?
>>> [i.id for i in c.items if i.result == "fail"]
['PRE-5']
>>> # Try a larger screen
>>> c = room_checklist(room, seats, [Display("D-1", Image.from_diagonal(diagonal_in=98))], [sp])
>>> # Nothing fails now
>>> c.summary()
{'pass': 4, 'fail': 0, 'open': 7}

```

On site, each item gets its result and a note, and the table goes in the handover:

```pycon
>>> from ictdesign.draw import Drawing
>>> # Write down what was tested on site
>>> c.record("SYS-1", "pass", note="Image 1220 mm high at 1100 mm, measured.")
>>> c.record("POST-2", "fail", note="Text unreadable from E1 with the blinds open.")
>>> # The new totals
>>> c.summary()
{'pass': 5, 'fail': 1, 'open': 5}
>>> # Put the checklist on a sheet
>>> d = Drawing(title="Conference 2.104: verification").add(*c.table().draw(0, 0)).fit(4)

```

<!-- output: d as av-package-verification.svg -->
![The verification checklist for Conference 2.104 in the D402.02 phases, with design checks PRE-3 to PRE-6 passed, SYS-1 passed and POST-2 failed with their site notes, and the other site items open](../images/av-package-verification.svg)

## The whole package

| Part | Modules | Shown in |
| --- | --- | --- |
| The room and its seats | [`av.rooms`](../../reference/av/rooms.md), [`av.seating`](../../reference/av/seating.md), [`av.devices`](../../reference/av/devices.md), [`av.drawings`](../../reference/av/drawings.md) | [A room you can see from every seat](2026-12-24-av-rooms.md) |
| Seeing | [`av.display`](../../reference/av/display.md), [`av.sightlines`](../../reference/av/sightlines.md) | [A room you can see from every seat](2026-12-24-av-rooms.md) |
| Hearing | [`av.audio`](../../reference/av/audio.md), [`av.loads`](../../reference/av/loads.md), [`av.acoustics`](../../reference/av/acoustics.md), [`av.microphones`](../../reference/av/microphones.md) | [Hearing every seat](2027-01-18-av-sound.md) |
| The system | [`av.signal`](../../reference/av/signal.md), [`av.equipment`](../../reference/av/equipment.md), [`av.network`](../../reference/av/network.md) | [One model behind the signal flow, rack and network](2027-01-19-av-system.md) |
| Using and handing over the room | [`av.conferencing`](../../reference/av/conferencing.md), [`av.scheduling`](../../reference/av/scheduling.md), [`av.verify`](../../reference/av/verify.md) | This post |

Every check in every module returns the library's one
[`Problem`](../../reference/av/problems.md) shape, so a room's problems from the display, the
loudspeakers, the camera and the signal graph can be listed, numbered and drawn together.

Every value from a standard or a code ships as a planning value, pending validation, and every
standard is cited by reference rather than quoted. The [A/V topic guide](../../topics/av.md)
lists which standards each part rests on.

## Learn more

- The [A/V topic guide](../../topics/av.md), with every A/V how-to in the order to read them.
- [Frame a conference room's cameras](../../howto/av-conference-cameras.md),
  [Schedule a bookable A/V room](../../howto/av-room-scheduling.md) and
  [Verify an A/V room against its design](../../howto/av-verification.md).
- The A/V reference sheets on the [Resources](../../resources/index.md) page.
- The API reference for the [`av`](../../reference/av/index.md) package.
