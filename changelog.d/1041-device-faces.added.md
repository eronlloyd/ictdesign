`spaces.device_faces` keeps where the ports, module bays, inlets, vents and labels of a device sit
as data (`data/device_faces.toml`, or `Slot`s of your own), for rack-scale parts and 19-inch
devices: `face_layout`, `FaceLayout.check`, and `face_drawing` to draw any of them. Rack
elevations, IFC ports and the cable lengths in a fitted rack read the same places, and drive bays
and card slots go to NetBox as module bays. The compute tray's I/O bays have their published widths
([how-to](https://www.ictdesign.dev/howto/device-faces/)) (#1041).
