# The floor as a building block

A cluster is built from scalable units and a fiber network from serving areas. An office building is built
from **floors**: one telecommunications room and the outlets it serves. Design one well, and a tower is the
same drawing repeated.

![How the cabling is nested: a desk with two jacks, a row of nine desks, a floor of 84 outlets on one room, and a building of four such floors over an equipment room](images/building-levels.svg)

## What goes into one floor

This guide's floor has 72 desks, four meeting rooms and eight access points:

```pycon
>>> # Two jacks at every outlet
>>> outlets = {"desks": 72, "meeting rooms": 4, "access points": 8}
>>> jacks_each = 2
>>> cables = sum(outlets.values()) * jacks_each
>>> sum(outlets.values()), cables
(84, 168)
```

**Every jack gets a cable and a panel port**, whether it is used or not. Switch ports are different. They
cost more and are easy to add, so count only those in use on the first day, plus a quarter for growth:

```pycon
>>> from math import ceil
>>> # Panels for every cable, and switches for the ports in use and 25 % more
>>> panels = ceil(cables / 48)
>>> in_use = 72 * 1 + 4 * 2 + 8 * 1
>>> switches = ceil(in_use * 1.25 / 48)
>>> panels, in_use, switches
(4, 88, 3)
```

Each desk uses one port: the computer plugs into the phone, and the phone into the wall. A meeting table
uses both of its jacks. An access point uses one, and the second is there for the generation that will need
it.

## The counts, side by side

| Part | One floor | What it follows from |
| --- | --- | --- |
| Outlets | 84 | The furniture plan and the Wi-Fi design |
| Cables and panel ports | 168 of 192 | Two for each outlet |
| Patch panels | 4 of 48 ports | The cables |
| Switch ports | 88 used of 144 | Devices on day one, plus a quarter |
| Backbone fibers | 2 cables of 24 | Two paths, and room to grow |
| Rack units | 15 of 42 | The equipment |
| Racks | 2 | One filled, one for what comes later |

## What to do when a floor doesn't fit

- **More than 1,000 m², or any link over 90 m**: add a second room, not a bigger one. Two rooms also share
  the load if one is lost.
- **A small floor with few outlets**: serve it from the floor below, or from a [wall-mounted
  enclosure](../../../howto/horizontal-cabling.md#serve-a-floor-from-an-enclosure).
- **An open office whose furniture moves often**: put consolidation points in the ceiling, so that only the
  last few meters are recabled.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. The building in it is fictional.
