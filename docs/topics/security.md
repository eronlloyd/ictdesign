# Physical security in ICT designs

Cameras, card readers, door hardware and the cabling, power and network that serve them share
the ceiling, the walls and the telecom rooms with the rest of an ICT design, and they are often
designed by the same team. The [`security`](../reference/security/index.md) package, new in
0.6, treats electronic security systems (ES&S) the way the rest of the library treats a fiber
link: the parts with their ratings, placed in a plan, and checks that say what falls short and
where, from cited data. It is a top-level package, `ictdesign.security`, because security is a
discipline of its own, not a kind of network.

<figure markdown>
[![Office 104 in plan with a single door from the corridor and a pair to the stair, each door tagged with its number and hardware set](../howto/images/door-plan.svg){ width="360" }](../howto/door-hardware.md)
<figcaption markdown>A door plan from [*Schedule a building's door hardware*](../howto/door-hardware.md).</figcaption>
</figure>

## What 0.6 covers

The package covers openings and their hardware, video, access control, intrusion detection and
the perimeter.

| The designer works out | The library |
| --- | --- |
| Openings and their hardware sets, by BHMA category, grade, lock function and finish | [`security.doors`](../reference/security/doors.md), from [`security_hardware.toml`](../reference/data/security_hardware.md) |
| A project's door schedule, and that its openings and sets agree and each set is complete | [`security.schedule`](../reference/security/schedule.md) |
| Egress and fire door rules for locked openings: panic hardware, delayed egress, sensor release, magnetic locks, stair re-entry, latching | [`security.egress`](../reference/security/egress.md), each rule citing its edition and clause |
| Hardware that fits its door, accessible heights, and each door checked against the plan's swing and hand | [`security.fit`](../reference/security/fit.md), with the walls of [`spaces.walls`](../reference/spaces/walls.md) |
| A camera's field of view, pixel density and farthest distance for each observation task (DORI), and what it sees of a standing person | [`security.video`](../reference/security/video.md), from [`security_video.toml`](../reference/data/security_video.md) |
| Each camera's coverage on the plan, cut short behind walls, the share of a room served at a task and its gaps | [`security.coverage`](../reference/security/coverage.md) |
| Whether the light lets each camera serve its task, in color, monochrome or by its own infrared | [`security.lighting`](../reference/security/lighting.md) |
| Recording storage over the retention, a recorder's usable capacity after RAID, and the streams' load on its uplink | [`security.recording`](../reference/security/recording.md) |
| Readers and their links, the points each door takes, and whether the controllers hold them | [`security.access`](../reference/security/access.md) |
| Lock power supplies, their standby batteries, and the voltage left at each lock | [`security.lock_power`](../reference/security/lock_power.md), with the loads of [`security.locks`](../reference/security/locks.md) |
| Each door's conductors, cables and wiring detail | [`security.wiring`](../reference/security/wiring.md) |
| The system floor by floor as a riser, with its hosts, VLANs and NetBox objects | [`security.riser`](../reference/security/riser.md) |
| Intrusion zones, partitions, panel capacity, delays and motion sensor coverage | [`security.intrusion`](../reference/security/intrusion.md) |
| Fence zones, gates, vehicle barriers, clear zones and standoff | [`security.perimeter`](../reference/security/perimeter.md) |
| Whether a response force can interrupt an adversary on a path | [`security.analysis`](../reference/security/analysis.md) |
| Doors, devices and the perimeter in a building model | [`security.ifc`](../reference/security/ifc.md) |
| The door plan, door schedule, hardware sets and camera schedule, as sheets and CSV | [`security.sheets`](../reference/security/sheets.md) |

Each check returns problems, not prose, in the one `Problem` shape the rest of the library
uses, so a security design is checked in the same pipeline as the cabling that serves it. The
cameras' power is a PoE load on their switch ([`power.poe`](../reference/power/poe.md)), and
their cabling is horizontal cabling like any other outlet's.

<figure markdown>
[![A lobby in plan with three cameras, each field of view banded from identify to detect and cut short behind a reception desk's screen, and the points where recognition is not served marked](../howto/images/camera-coverage.svg)](../howto/camera-coverage.md)
<figcaption markdown>A coverage plan from [*Cover a lobby with cameras*](../howto/camera-coverage.md).</figcaption>
</figure>

## Codes, editions and validation

The package rests on the 2021 International Building Code (IBC 2021) for egress, NFPA 80
(2022) for fire doors, the 2010 ADA Standards for Accessible Design for reach and hardware
heights, the BHMA A156 series for hardware categories and finishes, UL 294 for access control
units, and IEC 62676-4 for the observation categories. Clauses are cited by reference: the
library says which clause a rule rests on, in its own words, and never reproduces a standard's
text.

**Every code value is a planning value, pending validation.** Each data row carries
`needs_validation` until it has been checked against the edition it cites, and the clause
numbers have not yet been checked against the published codes. Use the checks to find what
needs a closer look, and confirm each finding against the code your jurisdiction has adopted
before it goes on a drawing for permit. The project's edition is IBC 2021; other editions are
not modeled yet.

## Where to start

- [Schedule a building's door hardware](../howto/door-hardware.md): openings and sets, egress
  and fire door checks, each door against the plan, and the door plan and schedules.
- [Lock an egress door within the code](../howto/egress-locks.md): magnetic locks, delayed
  egress, panic hardware and stair re-entry, each package checked against its clause.
- [Cover a lobby with cameras](../howto/camera-coverage.md): cameras chosen, mounted and
  placed, coverage checked and drawn, the light and the recorder checked, and the camera
  schedule.
- [Draw a perimeter security plan](../howto/perimeter-plan.md): the fence in detection zones,
  gates, crash-rated barriers, clear zones and standoff, checked and drawn.
- [Put security devices on their own VLANs](../howto/security-vlans.md): the riser, and the
  controllers and cameras in the site's address plan and NetBox.
- The [door hardware](../resources/reference-sheets.md#physical-security-and-av), DORI,
  [door wiring](../resources/reference-sheets.md#a-door-wired-devices-conductors-and-lock-power) and
  [vehicle barrier](../resources/reference-sheets.md#vehicle-barrier-ratings-what-m50-p1-means) reference
  sheets, on one page each.
- The [API reference](../reference/security/index.md), module by module.

## What's next

0.7 refines the package and brings it further into the 2D and 3D models and the drawing set.
The plan is on the [roadmap](../roadmap.md) and in
[#412](https://github.com/eronlloyd/ictdesign/issues/412).
