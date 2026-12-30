---
index: 240
group: "Security"
summary: "openings and hardware sets that agree, egress and fire door checks, each door checked against the plan's swing, and the door plan, door schedule and hardware sets issued as sheets and CSV."
---

# Schedule a building's door hardware

A door hardware package says, for every opening, what door hangs in it, which way it swings, and
the set of hardware it takes: hinges, a lock or exit device, a closer, a stop, the electrified
items and their power. This recipe builds one with [`security`](../reference/security/index.md).
It writes the openings and hardware sets, checks that they agree, checks each locked opening
against the egress and fire door rules and each door against the plan, then issues the door
plan, the door schedule and the hardware sets as sheets.

Every code value here is a planning value marked `needs_validation` in
[`data/security_hardware.toml`](../reference/data/index.md) until it has been checked against
the edition it cites (IBC 2021 and NFPA 80 2022 for now). Check them with the authority having
jurisdiction before issuing.

## Write the openings and their sets

An [`Opening`](../reference/security/doors.md) is a door as the schedule lists it: its tag,
size in mm, leaves, fire rating, hand (seen from its outside, the `from_space`) and the hardware
set it takes. A `HardwareSet` holds `Hardware` items by BHMA category, each with a quantity, a
lock function where it locks, a grade and a finish. One set serves many openings. A
[`Schedule`](../reference/security/schedule.md) holds them both, and `check` finds where they
disagree or a set is incomplete:

```pycon
>>> from ictdesign.security.doors import Hardware, HardwareSet, Opening
>>> from ictdesign.security.schedule import Schedule, check
>>> # What goes on the office door
>>> office = HardwareSet(
...     "01",
...     (
...         Hardware("hinge", quantity=3, grade=1, finish="652"),
...         Hardware("mortise-lock", function="office", grade=1, finish="626", height_mm=1016),
...         Hardware("stop", finish="626"),
...     ),
... )
>>> # The stair door needs more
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
>>> # Which door gets which set
>>> schedule = Schedule(
...     openings=(
...         Opening(
...             "104A",
...             width_mm=915,
...             height_mm=2134,
...             handing="LH",
...             from_space="Corridor",
...             to_space="Office 104",
...             hardware_set="01",
...         ),
...         Opening(
...             "104B",
...             width_mm=1830,
...             height_mm=2134,
...             leaves=2,
...             fire_rating_min=90,
...             handing="LHR",
...             from_space="Stair 2",
...             to_space="Office 104",
...             hardware_set="02",
...         ),
...     ),
...     sets=(office, stair),
... )
>>> # An empty list: every opening is complete
>>> check(schedule, min_grade=1)
[]
```

`min_grade` is the owner's standard: any graded item below it is a problem. The check also
counts hinges for each leaf's height, and asks every electrified item for a power supply and a
way across the hinge edge.

## Check egress and fire doors

The egress rules need to know how an opening is used, which the schedule doesn't say. A
[`Use`](../reference/security/egress.md) gives the occupancy group, the occupant load it
serves, whether it is a stair door and whether the building has sprinklers. The stair pair is
fine, with a warning to confirm stair re-entry:

```pycon
>>> from ictdesign.security import egress
>>> # Can people get out, and back in from the stair?
>>> for p in egress.check(schedule.openings[1], stair, egress.Use(occupancy="B", stair=True)):
...     print(p.kind, p.severity, p.source)
stair-reentry warning IBC 2021 1010.2.6
```

An error names a rule the opening breaks. A warning names a code exception the designer may be
claiming, for the designer to confirm. [Lock an egress door within the code](egress-locks.md)
works through each locking package the rules allow.

## Check each door against the plan

The plan is the shared wall model, [`spaces.walls`](../reference/spaces/walls.md): each door
is a `WallOpening` in a wall of the room, with the end its hinges are at and whether it swings
into the room. [`security.fit`](../reference/security/fit.md) works out the hand the plan
draws and compares it, with the size, leaves and hardware heights, to the schedule. If the
schedule had 104A as `RH`, it would say so:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.security import fit
>>> from ictdesign.spaces.floor import rect
>>> from ictdesign.spaces.walls import WallOpening, walls
>>> # The same doors on the floor plan
>>> room = walls(rect(0, 0, 6000, 4500))
>>> plan = [
...     WallOpening(4, 915, 2134, offset_mm=600, hinge="end", swing="in", tag="104A"),
...     WallOpening(1, 1830, 2134, leaves=2, hinge="end", swing="out", tag="104B"),
... ]
>>> # Does each schedule row match its door on the plan?
>>> for o, w in zip(schedule.openings, plan, strict=True):
...     hw = schedule.hardware_set(o.hardware_set)
...     print(o.tag, fit.check(o, hw, plan=(w, room[w.wall - 1], "Office 104")))
104A []
104B []
>>> # The wrong hand is caught
>>> wrong = replace(schedule.openings[0], handing="RH")
>>> for p in fit.check(wrong, office, plan=(plan[0], room[3], "Office 104")):
...     print(p.message)
Opening 104A: the schedule says RH; the plan draws LH (seen from Corridor).
```

## Draw the door plan

[`security.sheets`](../reference/security/sheets.md) draws the room's walls with each door
standing open on its swing, tagged with its number in a circle and its hardware set in a
hexagon, placed clear of the swings:

```pycon
>>> from ictdesign.security.sheets import door_plan
>>> doors = door_plan(room, plan, schedule, title="Office 104")
```

<!-- output: doors as door-plan.svg -->
![Office 104 with a single door from the corridor and a pair to the stair, tagged](images/door-plan.svg)

## Draw the door elevations

A door elevation shows the opening from its outside with each item of its set where it mounts,
so a reviewer sees the lock, the strike, the closer and the switches at their heights and
checks the operable parts against the accessible hardware band.
[`security.elevations.door_elevation`](../reference/security/elevations.md) draws one on the
same elevation view as the A/V wall elevations ([`draw.elevations`](../reference/draw/elevations.md)):
hinges on the side the hand says, each item lettered at its mounting height (an item's own
`height_mm`, else its category's in
[`security_mounting.toml`](../reference/data/security_mounting.md), design practice pending
validation), a card reader on the wall by the latch, the heights of the operable parts
dimensioned from the floor and the 864 to 1219 mm band of the 2010 ADA Standards 404.2.7
shaded, with a key of the codes:

```pycon
>>> from ictdesign.security.elevations import door_elevation, mounting
>>> # A door with a card reader
>>> access = HardwareSet(
...     "03",
...     (
...         Hardware("hinge", quantity=3, grade=1, finish="652"),
...         Hardware("power-transfer"),
...         Hardware("electrified-lock", function="storeroom", grade=1, fail="secure", height_mm=1016),
...         Hardware("closer", grade=1, finish="689"),
...         Hardware("protective-plate", finish="630"),
...         Hardware("door-position-switch"),
...         Hardware("request-to-exit"),
...     ),
... )
>>> lab = Opening(
...     "110",
...     width_mm=915,
...     height_mm=2134,
...     handing="RH",
...     from_space="Corridor",
...     to_space="Lab 110",
...     hardware_set="03",
... )
>>> # Where each part goes on the door
>>> mounting("closer").on, mounting("request-to-exit").on
('head-hinge', 'wall')
>>> elevation_110 = door_elevation(lab, access, wall_devices=(("R", 1016, "Card reader"),))
>>> # The heights shown on the drawing
>>> [it.text for it in elevation_110.items if type(it).__name__ == "Dim"]
['2700 mm', '1016 mm AFF', '2134 mm', '915 mm']

```

<!-- output: elevation_110 as door-elevation.svg -->
![Door 110 from the corridor: the leaf in its frame with three hinges and a power transfer on the right, the electrified lock on the latch edge inside the shaded accessible hardware band, the closer and door position switch at the head, a kick plate at the bottom, a request-to-exit sensor above the door, a card reader on the wall by the latch with its 1016 mm height dimensioned, and a key of the codes to the right](images/door-elevation.svg)

## Issue the schedules

The door schedule and the hardware sets are [`Table`](../reference/draw/sheets.md)s: they draw
on a sheet, split across sheets with each set's heading repeated, and write CSV for the
specification or a hardware supplier:

```pycon
>>> from ictdesign.draw import Drawing
>>> from ictdesign.security.sheets import door_schedule
>>> # The door schedule, as a table on a drawing
>>> doors_table = Drawing().add(*door_schedule(schedule).draw(0, 0)).fit(4)
```

<!-- output: doors_table as door-schedule.svg -->
![The door schedule, one row per opening](images/door-schedule.svg)

```pycon
>>> from ictdesign.draw import Drawing
>>> from ictdesign.security.sheets import hardware_schedule
>>> # One row for each set and door
>>> sets = hardware_schedule(schedule)
>>> sets_table = Drawing().add(*sets.draw(0, 0)).fit(4)
>>> print(sets.csv().splitlines()[3])
Set 01: 104A,1,Wall or floor stop,,,626 (US26D),,
```

<!-- output: sets_table as hardware-sets.svg -->
![The hardware sets, each set's items under a heading naming its openings](images/hardware-sets.svg)

The sheets carry the tables as they are. To lay them out in a construction set, see
[Put drawings on sheets as a construction set](drawing-sets.md).

The [Door hardware at a glance](../resources/reference-sheets.md) reference sheet draws the four hands of
a door, with the same swing model the door plan uses, beside the lock functions and what each
does outside and inside.
