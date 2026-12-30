---
index: 402
group: "A/V"
summary: "the verification checklist in the D402.02 phases, design checks decided first, site results recorded."
---

# Verify an A/V room against its design

[`av.verify`](../reference/av/verify.md) starts a room's verification checklist in the phases
of ANSI/AVIXA D402.02, the A/V performance verification standard: pre-integration, systems
integration, post-integration and closeout. The library's design checks decide some items
before anyone is on site. The rest are items someone verifies there and records. The on-site
items are rows of [`av_verify.toml`](../reference/data/av_verify.md), in the library's own
words. The standard's reference items are not reproduced, so a project takes its full list
from the standard and its own requirements. Every value is pending validation (#411).

## A room's checklist

`room_checklist` adds an item for each design check that applies, from
[`av.rooms`](../reference/av/rooms.md), [`av.seating`](../reference/av/seating.md),
[`av.display`](../reference/av/display.md) and [`av.devices`](../reference/av/devices.md).
It adds the on-site items for the room, its seating, each display and each device too:

```pycon
>>> from ictdesign.av.devices import Device
>>> from ictdesign.av.display import Display, Image
>>> from ictdesign.av.rooms import Room
>>> from ictdesign.av.seating import arrange
>>> from ictdesign.av.verify import room_checklist
>>> from ictdesign.spaces.floor import rect
>>> # Work out every design check of the room at once
>>> room = Room("Conference 2.104", rect(0, 0, 6000, 8000), type="conference", seats=13)
>>> seats = arrange(room)
>>> sp = Device("SP-1", "scheduler", wall=3, offset_mm=2000, outside=True)
>>> c = room_checklist(room, seats, [Display("D-1", Image.from_diagonal(diagonal_in=86))], [sp])
>>> c.summary()
{'pass': 3, 'fail': 1, 'open': 7}
>>> # Only the ones that failed
>>> for i in c.items:
...     if i.result == "fail":
...         print(i.id, i.note)
PRE-5 Conference 2.104: seat E1 is 6.89 m from D-1; an image 1070.9 mm high at 3 % element height reaches 6.43 m (basic decision making). Use an image at least 1148 mm high.

```

The 86 in panel is too small for the end seat, so the design fails before anyone installs
it. A 98 in panel passes:

```pycon
>>> # A larger display, and nothing fails
>>> c = room_checklist(room, seats, [Display("D-1", Image.from_diagonal(diagonal_in=98))], [sp])
>>> c.summary()
{'pass': 4, 'fail': 0, 'open': 7}

```

## Other checks and site results

Every other check adds its own item. Here the signal graph's result from
`av.signal` would go in as `av.signal.check(graph)`. The person
verifying on site records each result, and the checklist is drawn as a
[`draw.sheets.Table`](../reference/draw/sheets.md) to sign off:

```pycon
>>> from ictdesign.draw import Drawing
>>> # Add the checks for the system in the field
>>> c.add_check(
...     "Signal", "Signal flow: ports, transports and lengths checked.", [], phase="systems-integration"
... )
'SYS-2'
>>> # Record what was measured on site
>>> c.record("SYS-1", "pass", note="Image 1220 mm high at 1100 mm, measured.")
>>> c.record("POST-2", "fail", note="Text unreadable from E1 with the blinds open.")
>>> c.summary()
{'pass': 6, 'fail': 1, 'open': 5}
>>> d = Drawing(title="Verification checklist").add(*c.table().draw(0, 0)).fit(4)

```

<!-- output: d as av-verification.svg -->
![The verification checklist for Conference 2.104: items PRE-1 to PRE-6 in pre-integration (room ready and mounting for SP-1 still open, and the room, seating, display and device design checks passing), SYS-1 and SYS-2 in systems integration, both passing, POST-1 to POST-3 in post-integration with POST-2 failed for unreadable text from E1, and CLOSE-1 for the as-built documents, still open](images/av-verification.svg)

## Learn more

- [`av.verify`](../reference/av/verify.md) in the API reference.
- [Size a room's display from its farthest seat](av-display-size.md) for the display check.
