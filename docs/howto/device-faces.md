---
index: 116
group: "Spaces and data halls"
summary: "where each port, module bay and inlet sits on a device, kept as data and drawn by one function."
---

# Lay out a device's face

A device's list of ports says what it has, and not where. [`spaces.device_faces`](../reference/spaces/device_faces.md)
keeps the places as data, for the front and the rear of any device. The same places draw its face,
put the ports on its 3D model, and set the length of each cable in
[a fitted rack](fitted-racks.md).

## Look at a face

`face_drawing` takes a rack-scale part or a device type that mounts in a 19-inch rack:

```pycon
>>> from ictdesign.spaces.device_faces import face_drawing, face_layout
>>> from ictdesign.spaces.rack_equipment import equipment
>>> # Draw the tray with two of its cages filled
>>> tray = equipment("mgx-compute-tray")
>>> d = face_drawing(tray, seated=["osfp1", "osfp2"])
```

<!-- output: d as device-face-tray.svg -->
![Front of a compute tray with three I/O bays: a card slot over two transceiver cages at each side, and eight drive bays and a management port in the middle](images/device-face-tray.svg)

`seated` puts transceivers in cages. The tray's three bays have the widths the MGX 1.2
specification gives. What is inside them is there too, in places that are assumed, and the drawing
says so.

`places` gives each thing by name, its middle measured from the lower left corner:

```pycon
>>> # Where one port is on the face, in millimeters
>>> front = face_layout(tray)
>>> cage = front.places("port")["osfp3"]
>>> cage.x_mm, cage.z_mm, cage.width_mm, cage.height_mm, cage.assumed
(347.2, 12.0, 22.58, 13.0, True)
```

## Write a layout

A `Slot` is a group of one kind of thing in rows and columns. It has the place of the first one and
the distance to the next, and its size comes from the form factor or the connector. This front has
32 cages in two rows, numbered down each column, with a wider gap after every eight cages, and two
management ports:

```pycon
>>> from ictdesign.spaces.device_faces import FaceLayout, Slot
>>> # One slot can stand for a whole grid of cages
>>> cages = Slot(
...     "port",
...     28,
...     32,
...     "osfp{n}",
...     32,
...     shape="osfp",
...     rows=2,
...     pitch_x_mm=24,
...     pitch_y_mm=20,
...     group=4,
...     group_gap_mm=5,
... )
>>> mgmt = Slot("port", 450, 32, "mgmt{n}", 2, shape="8p8c-jack", rows=2, pitch_y_mm=20)
>>> # A 19 in switch, 1 RU high, with both groups on it
>>> switch = FaceLayout(482.6, 44.45, (cages, mgmt), name="Switch, 32 cages")
>>> d = face_drawing(switch)
```

<!-- output: d as device-face-switch.svg -->
![Front of a 1U switch with 32 cages in two rows of four groups and two management ports at the right](images/device-face-switch.svg)

`check` compares a layout with the device's own ports, and finds what overlaps or goes over the
edge:

```pycon
>>> # Check the face against the switch's list of ports
>>> names = [*(f"osfp{n}" for n in range(1, 34)), "mgmt1", "mgmt2"]
>>> for problem in switch.check(names):
...     print(problem)
error (port): Port osfp33 has no place on the face.
```

## Give it to a device

A layout for a cataloged device is a row for each slot in
[`device_faces.toml`](../reference/data/device_faces.md), with the source of its places. A
rack-scale part of your own takes its slots directly:

```pycon
>>> from dataclasses import replace
>>> # Start from a tray the library has, and change its slots
>>> mine = replace(
...     equipment("mgx-switch-tray"),
...     slots=(
...         Slot("vent", 250, 22, "vent", width_mm=330, height_mm=34),
...         Slot("port", 25, 22, "mgmt{n}", 3, shape="8p8c-jack", pitch_x_mm=15),
...     ),
... )
>>> d = face_drawing(mine)
```

<!-- output: d as device-face-own.svg -->
![Front of a switch tray with three management ports at its left and a vent across the rest](images/device-face-own.svg)

Besides `port`, `bay`, `inlet`, `vent` and `label`, a slot can be a `connector` that is no network
port, a `handle`, a `latch`, a `light` or a `button`. A connector's `contacts` draw its blades
(`H` high power, `L` low power) and signal pins (`S`):

```pycon
>>> # Or place each part yourself
>>> rear = FaceLayout(
...     83.4,
...     40,
...     (
...         Slot("vent", 41.7, 28.5, "exhaust", width_mm=76, height_mm=19),
...         Slot("connector", 41.7, 10, "power", width_mm=66, height_mm=13, contacts="HHHSLL"),
...     ),
...     side="rear",
...     name="My power supply",
... )
>>> rear.check()
[]
>>> d = face_drawing(rear)
```

<!-- output: d as device-face-connector.svg -->
![Rear of a power supply with an exhaust vent over a connector of three high-power blades, signal pins and two low-power blades](images/device-face-connector.svg)

A device with no layout still gets a face. The library arranges its ports and modules at their real
sizes, and marks the places as assumed:

```pycon
>>> from ictdesign.spaces.racks import device_type
>>> # This face is only a sketch: nobody measured it
>>> face_layout(device_type("nvidia-sn5600")).schematic
True
```

See also [Build a rack from its parts](fitted-racks.md) and the
[rack elevations](../reference/spaces/racks.md), which draw ports from the same layouts with
`ports=True`.
