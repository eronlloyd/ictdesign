---
date: 2026-12-26T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: camera-coverage
draft: true
description: "Cameras from their data sheets to DORI distances, coverage on the plan past shelving, light at night, recorder storage and the PoE budget, all checked and drawn."
tags:
  - security
  - power
  - spaces
  - draw
---

# New feature: pixels on target, camera coverage you can check

A camera layout is usually a set of cones drawn on a floor plan. The cones look full, and the
footage disappoints: a face is a dozen pixels wide, an aisle behind a rack is never seen, the
lights go off at night, or the recorder fills up in a week. Release 0.6 works video
surveillance out the way the library works out a fiber link, from the parts' ratings to a
check that says what falls short. [`security`](../../reference/security/index.md) gives each
camera its DORI distances, puts it on the plan with its field of view cut by walls and
shelving, finds the floor it doesn't serve, and checks the light, the recorder and the PoE
budget it runs on.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. The observation tasks and their pixel
    densities are the categories of IEC 62676-4, by reference, marked as needing validation
    against the edition you work to. The cameras are generic and the stockroom is made up.

## Who it's for

Security designers who place cameras and have to defend the placement, ICT designers who
provide the switch ports, the PoE and the recorder's storage, and owners who want to know what
a camera will actually show before it is installed.

## Pixels on target

A camera is its resolution and its horizontal field of view. Its pixel density on a target
falls with distance, so each observation task (detect, observe, recognize, identify) has a
farthest distance, from [`security.video`](../../reference/security/video.md). A wide 4 MP
camera for a corner and a narrow 8 MP camera to look down an aisle:

```pycon
>>> from ictdesign.security.video import Camera, Mount, dori, task_range
>>> # A wide camera for the corners, a narrow one for the aisles
>>> corner = Camera("C1", h_px=2560, v_px=1440, hfov_deg=100)
>>> aisle = Camera("C5", h_px=3840, v_px=2160, hfov_deg=40)
>>> # How far the wide one can see, in meters, for each task
>>> {t: round(d, 1) for t, d in dori(corner).items()}
{'detect': 43.0, 'observe': 17.2, 'recognize': 8.6, 'identify': 4.3}
>>> # The narrow one sees much further
>>> {t: round(d, 1) for t, d in dori(aisle).items()}
{'detect': 211.0, 'observe': 84.4, 'recognize': 42.2, 'identify': 21.1}
```

Mounted 4 m up and tilted down 12 degrees, a camera can't see a standing person's head right
under it. `task_range` gives the stretch of floor where a person is seen well enough for a
task, in meters from the wall:

```pycon
>>> # Hang them 4 m up, looking down a little
>>> high = Mount(height_m=4.0, tilt_deg=12)
>>> # From where to where the wide one is useful
>>> [round(x, 2) for x in task_range(corner, high, "observe")]
[2.14, 17.02]
>>> # and the narrow one
>>> [round(x, 2) for x in task_range(aisle, high, "observe")]
[5.04, 84.37]
```

## On the plan, past the shelving

The stockroom is 24 m by 15 m with two long rows of shelving. A `Placement` puts a camera on
its mount at a point of the plan, facing a direction in degrees from east, and
[`security.coverage`](../../reference/security/coverage.md) samples the floor on a grid,
seeing past the shelving only where a line of sight is clear. The owner wants activity
observed over 95 % of the floor. Four corner cameras look full, and aren't:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.security.coverage import Placement, check, coverage_plan, gaps
>>> from ictdesign.spaces.floor import rect
>>> from ictdesign.spaces.walls import walls
>>> # The store and its shelves
>>> store = rect(0, 0, 24000, 15000)
>>> shelving = [((4000, 5000), (20000, 5000)), ((4000, 10000), (20000, 10000))]
>>> # A camera in each corner
>>> cams = [
...     Placement(replace(corner, name=name), high, xy, facing_deg=facing)
...     for name, xy, facing in (
...         ("C1", (300, 300), -45),
...         ("C2", (23700, 300), -135),
...         ("C3", (300, 14700), 45),
...         ("C4", (23700, 14700), 135),
...     )
... ]
>>> # Do they see enough?
>>> (p,) = check(cams, store, "observe", occluders=shelving, required_pct=95)
>>> # No: the shelves are in the way
>>> print(p.message)
The cameras serve observe over 85.8 % of the area; 95 % is asked for. 204 sample points of 500 mm are not served.
>>> # Draw what they see
>>> before = coverage_plan(
...     walls(store), cams, occluders=shelving, task="observe", outline=store, title="Corners only"
... )
```

<!-- output: before as camera-post-corners.svg -->

![The stockroom in plan with a camera in each corner, each field of view banded from identify to detect and cut short by the two rows of shelving, and purple squares filling the middle aisle between the shelving, where no camera observes](../images/camera-post-corners.svg)

The middle aisle, between the shelving, is where no corner can see. One narrow camera at each
end of it, looking down its length, closes the gap:

```pycon
>>> # Add two narrow cameras along the aisle
>>> cams += [
...     Placement(aisle, high, (300, 7500), facing_deg=0),
...     Placement(replace(aisle, name="C6"), high, (23700, 7500), facing_deg=180),
... ]
>>> # An empty list: that solved it
>>> check(cams, store, "observe", occluders=shelving, required_pct=95)
[]
>>> # The share of the store they see, in %
>>> gaps(cams, store, "observe", occluders=shelving).covered_pct
100.0
>>> # Draw it again
>>> after = coverage_plan(
...     walls(store),
...     cams,
...     occluders=shelving,
...     task="observe",
...     outline=store,
...     title="With aisle cameras",
... )
```

<!-- output: after as camera-post-aisles.svg -->

![The same stockroom with two more cameras at the ends of the middle aisle looking down its length, and no purple squares left: the whole floor is observed](../images/camera-post-aisles.svg)

## At night

A camera's `Sensitivity` comes from its data sheet: the least light for a color image and for
a monochrome one, and how far its own infrared reaches.
[`security.lighting`](../../reference/security/lighting.md) checks that the camera can still
do its task in the light it gets. With the stockroom dark, the aisle cameras' infrared falls
short of their reach; with the night lighting the owner keeps on, about 1 lx, every camera
sees in color:

```pycon
>>> from ictdesign.security import lighting
>>> # How much light the cameras need
>>> s = lighting.Sensitivity(color_lux=0.3, mono_lux=0.03, ir_range_m=30)
>>> # Check them in the dark
>>> for p in cams:
...     for q in lighting.check(p, s, lux=0, task="observe"):
...         print(q.message)
C5: at 0 lx it sees by its own infrared, which reaches 30 m; its observe band runs to 84.37 m. Add infrared or visible light, or move the camera nearer.
C6: at 0 lx it sees by its own infrared, which reaches 30 m; its observe band runs to 84.37 m. Add infrared or visible light, or move the camera nearer.
>>> # With a little light all of them work
>>> lighting.mode(s, lux=1), [lighting.check(p, s, lux=1, task="observe") for p in cams]
('color', [[], [], [], [], [], []])
```

## The recorder and the switch

[`security.recording`](../../reference/security/recording.md) adds up the streams: each
camera's bit rate from its data sheet, the share of the day it records and the days it is
kept, against the recorder's disks less 20 % headroom. The cameras' power comes from a
switch, so [`power.poe`](../../reference/power/poe.md) checks its budget. By class allocation,
the way most switches reserve power without LLDP, the six cameras are 6 W over; by what each
draws over its 60 m cable, they fit:

```pycon
>>> from ictdesign.copper.poe import Switch
>>> from ictdesign.power.poe import Port, budget
>>> from ictdesign.security import recording
>>> # What each camera records
>>> streams = [
...     recording.Stream(p.camera.name, mbps=6.0 if p.camera.h_px == 2560 else 10.0, retention_days=30)
...     for p in cams
... ]
>>> # Disk space in TB, and the network load in Mb/s
>>> round(recording.total_tb(streams), 2), recording.total_mbps(streams)
(14.26, 44.0)
>>> # An empty list: the recorder is large enough
>>> recording.check(recording.Recorder("NVR-1", disks=4, disk_tb=8, raid="raid5"), streams)
[]
>>> # A switch to power them
>>> switch = Switch("SEC-SW1", budget_w=110, pse="Type 2")
>>> ports = [Port(p.camera.name, pd_class=4 if p.camera.h_px == 3840 else 3, length_m=60) for p in cams]
>>> # Plan by the class of each camera
>>> b = budget(switch, ports)
>>> # It is 6 W short, so one gets no power
>>> b.demand_w, b.headroom_w, b.denied
(116.0, -6.0, ('C6',))
>>> # Plan by what they really draw
>>> b = budget(switch, ports, method="draw")
>>> # Now it fits
>>> b.passes, round(b.headroom_w, 2)
(True, 1.82)
```

## The camera schedule

[`security.sheets`](../../reference/security/sheets.md) issues one row per camera: its
resolution and field of view, how it is mounted and faces, the stretch of floor it serves each
task at, and its stream's bit rate and storage. Like every schedule, it draws on a sheet and
writes CSV:

```pycon
>>> from ictdesign.draw import Drawing
>>> from ictdesign.security.sheets import camera_schedule
>>> # List the cameras
>>> table = camera_schedule(cams, streams=streams, title="Stockroom: camera schedule")
>>> # Put the list on a sheet
>>> sched = Drawing().add(*table.draw(0, 0)).fit(4)
```

<!-- output: sched as camera-post-schedule.svg -->

![The stockroom's camera schedule: six rows, C1 to C6, with resolution, field of view, height, tilt and facing, the floor served for identify, recognize, observe and detect, and each stream's bit rate and storage](../images/camera-post-schedule.svg)

## What's next

Release 0.7 brings cameras into the 2D and 3D models with the rest of security: access
control, lock power and risers, and the devices on their own VLANs and in NetBox. The door
hardware side of 0.6 has a post of its own.

## Learn more

- [*Cover a lobby with cameras*](../../howto/camera-coverage.md), the step-by-step recipe
- [*Physical security in ICT designs*](../../topics/security.md), the topic guide
- The [DORI distances reference sheet](../../resources/reference-sheets.md#physical-security-and-av):
  the farthest distance for each task, for common cameras
- [`security`](../../reference/security/index.md) in the API reference, with
  [`video`](../../reference/security/video.md),
  [`coverage`](../../reference/security/coverage.md),
  [`lighting`](../../reference/security/lighting.md),
  [`recording`](../../reference/security/recording.md) and
  [`sheets`](../../reference/security/sheets.md)
- [*0.6: IFC, pathways in 3D, security and A/V*](2026-12-20-0-6-ifc-pathways-security-av.md),
  the release post

*Text and drawings © 2026 ictdesign.dev · CC BY 4.0*
