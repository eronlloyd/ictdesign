---
index: 245
group: "Security"
summary: "a magnetic lock released by a sensor, delayed egress, panic hardware and a stair door that unlocks for re-entry, each written as a hardware set and checked against the clause it rests on."
---

# Lock an egress door within the code

A door on the way out of a building can still be locked, as long as the lock never stops
anyone from leaving. The building code allows a few packages for that: a magnetic lock released
by a sensor and a push button, delayed egress, panic hardware, and stair doors that unlock on
fire alarm. Each comes with conditions that are easy to miss on a hardware schedule. This
recipe writes each package as a hardware set and checks it with
[`security.egress`](../reference/security/egress.md), which names the rule each one breaks and
the clause it rests on.

The rules are rows in [`data/security_hardware.toml`](../reference/data/security_hardware.md),
cited to IBC 2021 and NFPA 80 2022 and summarized in our words. Every one is marked
`needs_validation` until it has been checked against the edition, so check each package with
the authority having jurisdiction before issuing. The openings and sets are written as in
[Schedule a building's door hardware](door-hardware.md), which this recipe follows.

## Say how the door is used

The rules depend on how an opening is used, which a door schedule doesn't say. A
[`Use`](../reference/security/egress.md) gives the IBC occupancy group, the occupant load the
door serves, whether it is on a means of egress or a stair door, and whether the building has
automatic sprinklers. The office floor below is Group B with 30 people:

```pycon
>>> from ictdesign.security import egress
>>> from ictdesign.security.doors import Hardware, HardwareSet, Opening
>>> # One door, and how many people use it to get out
>>> door = Opening(
...     "120",
...     width_mm=915,
...     height_mm=2134,
...     from_space="Lobby",
...     to_space="Corridor",
...     hardware_set="10",
... )
>>> office = egress.Use(occupancy="B", occupant_load=30)
```

## A magnetic lock released by a sensor

A magnetic lock holds the door with no latch, so the code asks for more than a motion sensor:
a push button on the egress side, a release on fire alarm, and a lock that lets go when the
power fails. A set with only the sensor breaks two rules:

```pycon
>>> # Hold the door with a magnet, released by a sensor
>>> maglock = HardwareSet(
...     "10",
...     (
...         Hardware("hinge", quantity=3),
...         Hardware("electromagnetic-lock", fail="safe"),
...         Hardware("request-to-exit"),
...         Hardware("power-supply"),
...     ),
... )
>>> # What the code still asks for
>>> for p in egress.check(door, maglock, office):
...     print(p.source, p.message)
IBC 2021 1010.2.11 Opening 120: a sensor-released magnetic lock also needs a manual release (push to exit) on the egress side.
IBC 2021 1010.2.11 Opening 120: a sensor-released lock must release on fire alarm or sprinkler activation.
```

Adding the manual release and tying the set to the fire alarm clears them:

```pycon
>>> # Add what was missing, and it passes
>>> maglock = HardwareSet(
...     "10",
...     (*maglock.items, Hardware("manual-release")),
...     fire_alarm_release=True,
... )
>>> egress.check(door, maglock, office)
[]
```

A magnetic lock written with `fail="secure"` is an error on any egress door, since it would
stay locked without power.

## Delayed egress

Delayed egress holds the door for a few seconds after someone pushes the bar, with an alarm, so
staff can respond. It is allowed only in some occupancy groups and only in a building with
sprinklers or fire detection, and it releases on fire alarm. The same set is fine on the office
floor and wrong in an assembly space:

```pycon
>>> # Delayed egress: fine in an office
>>> delayed = HardwareSet(
...     "11",
...     (
...         Hardware("hinge", quantity=3),
...         Hardware("exit-device", function="exit-only"),
...         Hardware("delayed-egress"),
...         Hardware("power-supply"),
...     ),
...     fire_alarm_release=True,
... )
>>> egress.check(door, delayed, office)
[]
>>> # Not where people gather, nor without sprinklers
>>> for p in egress.check(door, delayed, egress.Use(occupancy="A", occupant_load=200)):
...     print(p.source, p.message)
IBC 2021 1010.2.12 Opening 120: delayed egress isn't allowed in Group A.
>>> for p in egress.check(door, delayed, egress.Use(occupancy="B", sprinklers=False)):
...     print(p.source, p.message)
IBC 2021 1010.2.12 Opening 120: delayed egress needs a building with automatic sprinklers or fire detection.
```

## Panic hardware for an assembly room

A door with a latch serving an assembly or school space of 50 people or more, or any Group H
space, takes panic hardware: an exit device rather than a lever. A classroom lock on the door of
a 120 seat hall is an error, and an exit device with the same function is not:

```pycon
>>> # A room for 120 people, with an ordinary lever lock
>>> hall = egress.Use(occupancy="A", occupant_load=120)
>>> lever = HardwareSet(
...     "12",
...     (Hardware("hinge", quantity=3), Hardware("bored-lock", function="classroom")),
... )
>>> for p in egress.check(door, lever, hall):
...     print(p.source, p.message)
IBC 2021 1010.2.9 Opening 120: a door with a latch serving Group A (120 people) takes panic hardware (an exit device), or fire exit hardware on a fire door.
>>> # Panic hardware instead, and it passes
>>> panic = HardwareSet(
...     "12",
...     (
...         Hardware("hinge", quantity=3),
...         Hardware("exit-device", function="classroom"),
...         Hardware("closer"),
...     ),
... )
>>> egress.check(door, panic, hall)
[]
```

## A stair door that lets people back in

A stair door locked from the stair side must unlock on fire alarm, so people in the stair can
re-enter a floor. It is often a fire door as well, which must close and latch: a magnetic lock
alone doesn't latch it. An exit device that is always locked outside gets a warning, since the
code has exceptions a designer may claim; a magnetic lock gets two errors:

```pycon
>>> # A fire door in a stair
>>> stair_door = Opening(
...     "S2-3",
...     width_mm=915,
...     height_mm=2134,
...     fire_rating_min=90,
...     from_space="Stair 2",
...     to_space="Corridor 3",
...     hardware_set="20",
... )
>>> in_stair = egress.Use(occupancy="B", stair=True)
>>> # Exit only: a warning about getting back in
>>> exit_only = HardwareSet(
...     "20",
...     (
...         Hardware("hinge", quantity=3),
...         Hardware("exit-device", function="exit-only"),
...         Hardware("closer"),
...     ),
... )
>>> for p in egress.check(stair_door, exit_only, in_stair):
...     print(p.severity, p.source)
warning IBC 2021 1010.2.6
>>> # A magnet alone can't hold a fire door shut
>>> magnetic = HardwareSet(
...     "20",
...     (
...         Hardware("hinge", quantity=3),
...         Hardware("electromagnetic-lock", fail="safe"),
...         Hardware("request-to-exit"),
...         Hardware("manual-release"),
...         Hardware("power-supply"),
...     ),
...     fire_alarm_release=True,
... )
>>> for p in egress.check(stair_door, magnetic, in_stair):
...     print(p.source, p.message)
NFPA 80 2022 chapter 6 Opening S2-3: a 90 min fire door takes a closer.
NFPA 80 2022 chapter 6 Opening S2-3: a fire door takes an active latch (a lock or exit device); a magnetic lock alone doesn't latch it.
```

The package that passes is a fail-safe electrified lock, which keeps its latch and unlocks the
stair side when the fire alarm drops its power, with a power transfer across the hinge edge and
a closer:

```pycon
>>> # A lock that latches and lets people back in passes
>>> reentry = HardwareSet(
...     "20",
...     (
...         Hardware("hinge", quantity=3),
...         Hardware("power-transfer"),
...         Hardware("electrified-lock", function="electrified", fail="safe"),
...         Hardware("closer"),
...         Hardware("power-supply"),
...     ),
...     fire_alarm_release=True,
... )
>>> egress.check(stair_door, reentry, in_stair)
[]
```

## Issue the sets

The packages that pass go on the hardware schedule like any other set, each under a heading
naming its openings, with the note that says how it releases:

```pycon
>>> from ictdesign.draw import Drawing
>>> from ictdesign.security.schedule import Schedule
>>> from ictdesign.security.sheets import hardware_schedule
>>> # Both doors and their sets on one sheet
>>> schedule = Schedule(openings=(door, stair_door), sets=(maglock, reentry))
>>> sets = Drawing().add(*hardware_schedule(schedule).draw(0, 0)).fit(4)
```

<!-- output: sets as egress-sets.svg -->
![The hardware schedule: set 10 with its magnetic lock and push button, set 20 with its fail-safe electrified lock](images/egress-sets.svg)

To check every opening of a building at once, with the plan and the schedule, see
[Schedule a building's door hardware](door-hardware.md). The
[physical security topic guide](../topics/security.md) says what the package covers and how its
code values are validated.
