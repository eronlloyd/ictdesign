---
index: 250
group: "Security"
summary: "cameras chosen by their DORI distances, mounted and placed on the plan, coverage checked past a screen and drawn in bands, the light and the recorder's storage checked, and the camera schedule."
---

# Cover a lobby with cameras

[`security`](../reference/security/index.md) works out video surveillance the way the rest of
the library works out a fiber link: from the parts and their ratings to a check that says what
falls short. This guide takes a building lobby from the cameras' data sheets to a coverage
plan, a lighting check, the recorder's storage and the camera schedule, using
[`security.video`](../reference/security/video.md),
[`security.coverage`](../reference/security/coverage.md),
[`security.lighting`](../reference/security/lighting.md),
[`security.recording`](../reference/security/recording.md) and
[`security.sheets`](../reference/security/sheets.md).

The observation tasks (detect, observe, recognize and identify, DORI) and their pixel
densities are the categories of IEC 62676-4, by reference, in
[`security_video.toml`](../reference/data/security_video.md). Every row there is a planning
value marked `needs_validation` until it has been checked against the edition it cites.

## Pick the cameras

A camera is its resolution and its horizontal field of view. Its pixel density on a target
falls with distance, so each task has a farthest distance. A wide 4 MP camera for the room and
a narrower 8 MP camera for the entrance:

```pycon
>>> from ictdesign.security.video import Camera, dori
>>> # Two cameras: pixels across and up, and the width of the view
>>> wide = Camera("C1", h_px=2560, v_px=1440, hfov_deg=100)
>>> entry = Camera("C2", h_px=3840, v_px=2160, hfov_deg=60)
>>> # How far away each task still works, in meters
>>> {t: round(d, 1) for t, d in dori(wide).items()}
{'detect': 43.0, 'observe': 17.2, 'recognize': 8.6, 'identify': 4.3}
>>> {t: round(d, 1) for t, d in dori(entry).items()}
{'detect': 133.0, 'observe': 53.2, 'recognize': 26.6, 'identify': 13.3}

```

The narrow camera identifies a face three times as far away, over a third of the width.

## Mount them

A `Mount` puts the camera at a height, tilted down. `view` says where on the floor a standing
person's head comes into the bottom of the view, and `task_range` the stretch of floor where
their face gets a task's pixel density, taken at the slant distance from the lens:

```pycon
>>> from ictdesign.security.video import Mount, task_range, view
>>> # Mounted 3 m up and tilted down 15 degrees
>>> high = Mount(height_m=3.0, tilt_deg=15)
>>> # What it sees on the ground, from near to far
>>> v = view(wide, high)
>>> round(wide.vfov_deg, 1), round(v.near_m, 2), v.far_m
(67.7, 1.05, inf)
>>> # Where it can identify a face
>>> [round(x, 2) for x in task_range(wide, high, "identify")]
[1.05, 4.06]

```

The top of the view is above level, so a person is seen however far away they stand; the first
1.05 m under the camera is blind to their face.

A section through a camera shows the same numbers on the drawing:
[`security.elevations.camera_section`](../reference/security/elevations.md) draws the lens at
its mount height, the top and bottom of its view at its tilt, a standing person's head and face,
the blind zone under the camera and the stretch of floor where the face gets a task's pixel
density, on the same section view as the A/V sightlines:

```pycon
>>> from ictdesign.security.elevations import camera_section
>>> # The same view from the side, with its dimensions
>>> c1_section = camera_section(wide, high, "identify")
>>> [it.text for it in c1_section.items if type(it).__name__ == "Dim"]
['3000 mm lens height', 'blind 1.05 m', 'identify 1.05 to 4.06 m']

```

<!-- output: c1_section as camera-section.svg -->
![Camera C1 in section, 3 m up and tilted 15 degrees down: the bottom ray of its view meets a standing person's head 1.05 m out, the floor under it shaded gray as the zone where the head is not seen, then a red band from 1.05 to 4.06 m where the face gets identify, with the head and face heights dashed across and both stretches dimensioned below the floor](images/camera-section.svg)

## Place them on the plan

A `Placement` puts a camera on its mount at a point of the plan, in millimeters with y down the
page, facing a direction in degrees counter-clockwise from east. The lobby is 14 m by 9 m with a
reception desk's 4 m screen across its middle. One wide camera in each of two opposite corners,
and the entrance camera in the north-east corner, looking across the room:

```pycon
>>> from ictdesign.security.coverage import Placement, bands, check, gaps
>>> from ictdesign.spaces.floor import rect
>>> # A lobby with a screen in the middle that blocks the view
>>> lobby = rect(0, 0, 14000, 9000)
>>> desk = [((5000, 4000), (9000, 4000))]
>>> east = Camera("C3", h_px=2560, v_px=1440, hfov_deg=100)
>>> door_mount = Mount(height_m=2.7, tilt_deg=20)
>>> # Where each camera stands, and the way it faces
>>> cams = [
...     Placement(wide, high, (300, 300), facing_deg=-40),
...     Placement(entry, door_mount, (13700, 300), facing_deg=-135),
...     Placement(east, high, (13700, 8700), facing_deg=140),
... ]
>>> # Each task's distances for the first camera
>>> for t, a, b in bands(cams[0]):
...     print(f"{t:10} {a / 1000:5.1f} {b / 1000:5.1f} m")
identify     1.0   4.1 m
recognize    4.1   8.5 m
observe      8.5  17.1 m
detect      17.1  42.9 m

```

## Check the coverage

`gaps` samples the floor on a grid and finds where no camera serves a task, seen past the
desk's screen; `check` turns a shortfall into a problem. The owner asks for recognition over
90 % of the lobby:

```pycon
>>> # The share of the floor covered for each task
>>> for t in ("observe", "recognize", "identify"):
...     print(t, gaps(cams, lobby, t, occluders=desk).covered_pct)
observe 97.0
recognize 88.3
identify 58.9
>>> # One finding: part of the floor isn't covered
>>> (p,) = check(cams, lobby, "recognize", occluders=desk, required_pct=90)
>>> print(p.message)
The cameras serve recognize over 88.3 % of the area; 90 % is asked for. 59 sample points of 500 mm are not served.

```

Turning the two corner cameras 5 degrees toward the walls they miss closes most of the gap:

```pycon
>>> # Turn two of the cameras a few degrees, and it is
>>> cams[0] = Placement(wide, high, (300, 300), facing_deg=-45)
>>> cams[2] = Placement(east, high, (13700, 8700), facing_deg=135)
>>> check(cams, lobby, "recognize", occluders=desk, required_pct=90)
[]
>>> gaps(cams, lobby, "recognize", occluders=desk).covered_pct
93.5

```

## Draw the coverage plan

`coverage_plan` draws the walls, each camera's field of view in its DORI bands, cut short
behind the desk's screen, the points where recognition is not served, and a legend with the
share of the room covered:

```pycon
>>> from ictdesign.security.coverage import coverage_plan
>>> from ictdesign.spaces.walls import walls
>>> d = coverage_plan(
...     walls(lobby),
...     cams,
...     occluders=desk,
...     task="recognize",
...     outline=lobby,
...     title="Lobby: camera coverage",
... )

```

<!-- output: d as camera-coverage.svg -->
![The lobby in plan: cameras C1 and C3 in opposite corners and C2 in the north-east corner, each with its field of view banded from identify nearest through recognize and observe to detect, cut short behind the reception desk's screen in the middle of the room, purple squares where no camera serves recognition, mostly along the walls, and a legend giving recognition over 93.5 % of the area](images/camera-coverage.svg)

## Map the pixel density

The bands say which task each camera serves along its own view; a heat grid of pixel density
says what the face of a person standing anywhere in the lobby gets from the best camera that
sees it. `pixel_density` gives the px/m at a point, seen past the desk's screen, and
[`draw.heat.heat_grid`](../reference/draw/heat.md) samples it in 250 mm cells, steps it by the
DORI tasks (`dori_scale`) and clips it to the lobby's outline. A cell no camera sees a face in
is left out. The same grid draws sound levels
over an A/V room or signal over a floor, clipped to any polygon:

```pycon
>>> from ictdesign.draw import Drawing, Layer, Line, Polygon, Text, standard_layers
>>> from ictdesign.draw.heat import heat_grid, legend
>>> from ictdesign.security.coverage import dori_scale, pixel_density
>>> scale = dori_scale()
>>> # Color the floor by the pixels the best camera puts on a face
>>> cells, looks = heat_grid(
...     lobby,
...     250,
...     lambda x, y: pixel_density(cams, (x, y), occluders=desk),
...     scale,
...     layer="security/video",
... )
>>> layers = {"security/video": Layer(1, label="Pixel density"), **standard_layers("spaces", "labels")}
>>> density = Drawing(title="Lobby: pixel density", styles=looks, layers=layers).add(*cells)
>>> density = density.add(
...     Polygon(tuple(lobby), stroke="#000000", width=40, layer="spaces"),
...     Line(5000, 4000, 9000, 4000, stroke="#000000", width=80, layer="spaces"),
...     Text(7000, 3750, "Reception screen", 220, halo="#ffffff", layer="labels"),
... )
>>> # Name each camera on the drawing
>>> for p in cams:
...     density = density.add(Text(p.at[0], p.at[1], p.name, 260, halo="#ffffff", layer="labels"))
>>> density = density.add(*legend(scale, 14600, 0, 450, title="Face px/m, best camera")).fit(400)
>>> sorted({c.title for c in cells})
['Identify', 'Observe', 'Recognize']

```

<!-- output: density as camera-density.svg -->
![The lobby in plan as a grid of 250 mm cells colored by the pixel density the best camera gives a face there: identify in dark red near each camera, recognize and observe farther out, white where no camera sees a face (each camera's blind zone and the shadow behind the reception screen), with a legend of the five steps to the east](images/camera-density.svg)

## Cover a corridor round a corner

Most corridors turn. The usual layout puts two cameras on the outside corner, one looking down
each leg, and one at each far end looking back, so each camera covers the stretch under the
camera that faces it, where that one can't see. With a 45° lens on 2.7 m mounts, four cameras
recognize a face anywhere along an L of 20 m and 14 m legs (C21 and C22 on the corner, C23
and C24 at the ends):

```pycon
>>> from ictdesign.security.coverage import Placement, coverage_plan, gaps
>>> from ictdesign.security.video import Camera, Mount
>>> from ictdesign.spaces.walls import walls
>>> # An L-shaped corridor, by its corners
>>> hall = ((0, 0), (20000, 0), (20000, 14000), (17600, 14000), (17600, 2400), (0, 2400))
>>> mount = Mount(height_m=2.7, tilt_deg=10)
>>> def camera(name):
...     return Camera(name, h_px=2560, v_px=1440, hfov_deg=45)
>>> # Two at the bend, and one at each end
>>> cameras = [
...     Placement(camera("C21"), mount, (19700, 1200), facing_deg=180),
...     Placement(camera("C22"), mount, (18800, 300), facing_deg=270),
...     Placement(camera("C23"), mount, (300, 1200), facing_deg=0),
...     Placement(camera("C24"), mount, (18800, 13700), facing_deg=90),
... ]
>>> for t in ("observe", "recognize", "identify"):
...     print(t, gaps(cameras, hall, t).covered_pct)
observe 100.0
recognize 100.0
identify 82.2
>>> d = coverage_plan(
...     walls(hall), cameras, task="recognize", outline=hall, title="Corridor 2: four cameras"
... )
```

<!-- output: d as camera-corridor.svg -->
![An L-shaped corridor in plan, 20 m and 14 m legs: cameras C21 and C22 on the outside corner looking down each leg, C23 and C24 at the far ends looking back toward the corner, their recognize bands meeting along both legs, and a legend giving recognition over 100 % of the area](images/camera-corridor.svg)

Identification still misses the middle of each leg, farthest from both of its cameras, so a
door there that needs faces identified gets a camera of its own.

## Check the light

A camera's `Sensitivity` comes from its data sheet: the least scene light, in lux, for a usable
color image and, for a day/night camera, a monochrome one, and the reach of its own infrared.
At night, with the lobby lights off, each camera sees by its infrared, which has to reach as far
as its recognition band:

```pycon
>>> from ictdesign.security import lighting
>>> # The least light it needs for color, for black and white, and its infrared range
>>> s = lighting.Sensitivity(color_lux=0.3, mono_lux=0.03, ir_range_m=30)
>>> # What it records at noon, at dusk and in the dark
>>> [lighting.mode(s, lux=lux) for lux in (300, 0.1, 0)]
['color', 'monochrome', 'infrared']
>>> [lighting.check(p, s, lux=0, task="recognize") for p in cams]
[[], [], []]
>>> # Shorter infrared leaves the far end dark
>>> short = lighting.Sensitivity(color_lux=0.3, ir_range_m=20)
>>> for p in lighting.check(cams[1], short, lux=0, task="recognize"):
...     print(p.message)
C2: at 0 lx it sees by its own infrared, which reaches 20 m; its recognize band runs to 26.58 m. Add infrared or visible light, or move the camera nearer.

```

## Size the recorder

A `Stream` is a camera's recorded stream: its bit rate from the data sheet, the share of the
day it records and how many days it is kept. A `Recorder` is its disks and RAID level, and
`check` keeps 20 % of it free by default:

```pycon
>>> from ictdesign.security import recording
>>> # How much each camera records, and for how long
>>> streams = [
...     recording.Stream("C1", mbps=6.0, retention_days=30),
...     recording.Stream("C2", mbps=12.0, retention_days=30),
...     recording.Stream("C3", mbps=6.0, duty=0.5, retention_days=30),
... ]
>>> round(recording.total_tb(streams), 2), recording.total_mbps(streams)
(6.8, 24.0)
>>> # Too little disk for 30 days
>>> small = recording.Recorder("NVR-1", disks=4, disk_tb=2, raid="raid5")
>>> for p in recording.check(small, streams):
...     print(p.message)
NVR-1: the streams need 6.80 TB for their retention; its 4 disks hold 6 TB as raid5, 4.8 TB less 20 % headroom.
>>> # Larger disks, and the list is empty
>>> recording.check(recording.Recorder("NVR-1", disks=4, disk_tb=4, raid="raid5"), streams)
[]

```

The cameras' power comes from their switch ports: see
[`power.poe`](../reference/power/poe.md) for the switch's PoE budget.

## Issue the camera schedule

`camera_schedule` gives one row per camera, with the stretch of floor it serves each task at
and its stream's bit rate and storage, as a [`Table`](../reference/draw/sheets.md) that draws
on a sheet and writes CSV:

```pycon
>>> from ictdesign.draw import Drawing
>>> from ictdesign.security.sheets import camera_schedule
>>> # The cameras as a table, first as text, then on a sheet
>>> table = camera_schedule(cams, streams=streams, title="Lobby: camera schedule")
>>> print(table.csv().splitlines()[1])
C1,2560 x 1440,100,3,15,-45,1.0-4.1,4.1-8.5,8.5-17.1,17.1-42.9,6,1.94
>>> schedule = Drawing().add(*table.draw(0, 0)).fit(4)

```

<!-- output: schedule as camera-schedule.svg -->
![The lobby's camera schedule: one row each for C1, C2 and C3 with resolution, field of view, mounting height, tilt and facing, the stretch of floor in meters served for identify, recognize, observe and detect, and the bit rate and storage of each stream](images/camera-schedule.svg)

To place the plan and the schedule on sheets of a construction set, see
[Put drawings on sheets as a construction set](drawing-sets.md). The
[DORI distances at a glance](../resources/reference-sheets.md#physical-security-and-av) reference sheet
tabulates the farthest distance for each task for common cameras, and
[Schedule a building's door hardware](door-hardware.md) covers the doors the cameras watch.
In a data hall, [the hall planner places the cameras](hall-devices.md) under and between the trays.
