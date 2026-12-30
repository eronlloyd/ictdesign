---
index: 397
group: "A/V"
summary: "the seats each camera frames, windows in the picture, camera tilt and zoom close-ups."
---

# Frame a conference room's cameras

[`av.conferencing`](../reference/av/conferencing.md) works out which seats each conference
camera frames, and finds the seats no camera frames. It also warns about a window in the
picture, a camera that looks down too steeply at the nearest face, and a zoom camera that
cannot close up on a far talker. The camera classes and framing rules are rows of
[`av_cameras.toml`](../reference/data/av_cameras.md), and every value is pending validation
(#411). Use the maker's published field of view for a real design.

## Seats a camera frames

A camera frames a seat when the seat is inside its widest horizontal field of view and close
enough for a readable face: the camera's pixels across the picture, spread over the picture's
width at that seat, must keep at least 200 pixels a meter. A fixed HD camera at the front of
a 14-seat conference room keeps that out to 4.8 m, which leaves the far end of the table
unframed:

```pycon
>>> from ictdesign.av.conferencing import PlacedCamera, camera, camera_plan, check
>>> from ictdesign.av.conferencing import framing_reach_mm
>>> from ictdesign.av.rooms import Room
>>> from ictdesign.av.seating import arrange
>>> from ictdesign.spaces.floor import rect
>>> # A room with its seats, and a camera on the front wall
>>> room = Room("Conference 2.104", rect(0, 0, 6000, 8000), type="conference", seats=14)
>>> seats = arrange(room)
>>> hd = [PlacedCamera("CAM-1", (3000, 150), camera("fixed-hd"))]
>>> # How far away the camera still frames a face well
>>> framing_reach_mm(camera("fixed-hd"))
4800.0
>>> for p in check(room, hd, seats):
...     print(p)
error (unframed): Conference 2.104: 5 seats (L5, L6, R5...) no camera frames: outside every field of view or too far for a readable face. Add a camera, or one with a narrower view.
>>> d = camera_plan(room, hd, seats)

```

<!-- output: d as av-cameras-hd.svg -->
![Conference 2.104 in plan with camera CAM-1 at the middle of the front wall: its dashed 90 degree view reaches 4.8 m and covers seats L1 to L4 and R1 to R4 in blue, while L5, L6, R5, R6 and the end seat E1 are orange; the caption reads 5 of 13 seats unframed](images/av-cameras-hd.svg)

A PTZ camera's narrower widest view keeps a readable face farther away, and frames every
seat:

```pycon
>>> # The same place, with a camera that zooms
>>> ptz = [PlacedCamera("CAM-1", (3000, 150), camera("ptz-12x"))]
>>> check(room, ptz, seats)
[]
>>> d = camera_plan(room, ptz, seats)

```

<!-- output: d as av-cameras-ptz.svg -->
![The same room with a 12x PTZ camera: its narrower dashed view reaches past the end seat and every seat is blue](images/av-cameras-ptz.svg)

## Windows and mounting height

A window in the picture puts the participants against the light, and a camera mounted high
above the display looks down on the nearest faces. With a window in the back wall and the
camera at 2100 mm:

```pycon
>>> from ictdesign.av.rooms import Opening
>>> # The same room with a window behind the people
>>> sunny = Room(
...     "Conference 2.104",
...     rect(0, 0, 6000, 8000),
...     type="conference",
...     seats=14,
...     openings=(Opening(3, 3000, 1500, kind="window", sill_mm=900),),
... )
>>> # Mounted higher, and facing the light
>>> high = [PlacedCamera("CAM-1", (3000, 150), camera("ptz-12x"), height_mm=2100)]
>>> for p in check(sunny, high, seats):
...     print(p)
warning (backlit): Conference 2.104: CAM-1 looks toward the window on wall 3, so the participants sit against the light. Put the camera on the window wall, or shade the window during calls.
warning (camera-tilt): Conference 2.104: CAM-1 looks down 20.5° at the nearest face (L1), past 15°. Mount it nearer eye height.
>>> d = camera_plan(sunny, high, seats)

```

<!-- output: d as av-cameras-window.svg -->
![The same room with a window drawn as a thick blue line in the back wall, straight ahead of the PTZ camera and past the end of its dashed view, so it is in the picture behind every participant](images/av-cameras-window.svg)

Mounted below the display at 1300 mm, the camera looks at the faces nearly level. The window
still needs shades, or the camera belongs on the window wall.

## Learn more

- [`av.conferencing`](../reference/av/conferencing.md) in the API reference, and the camera
  classes in [`av_cameras.toml`](../reference/data/av_cameras.md).
- [Size a room's display from its farthest seat](av-display-size.md) for the display the
  far end appears on.
