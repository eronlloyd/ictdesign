A design stamp for sheets (#964, phase 3): `draw.stamp.DesignStamp.of(design, url)` draws a QR code
with your link and a short id of the design, and `SheetSet(stamp=...)` puts it in every title
block. It is what survives printing and scanning: `read_stamps` finds it in a PDF, an SVG, a scan
or a photo, and `Embedded.id` says whether a file is the design a sheet names. Needs the new `qr`
extra.
