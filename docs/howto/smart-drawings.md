---
index: 186
group: "Drawings and sheets"
summary: "a design or a floor layout embedded in the sheet drawn from it, as a PDF, SVG, DXF or PNG, read back, edited and redrawn, checked against the drawing, tied to the issue it shows, stamped with a QR link for printing, and stripped or masked before the file is shared."
---

# Put a design in its drawing file and open it again

A sheet usually outlives the files it was made from. Someone finds the PDF two years later and
has to redraw the rack to change one panel. This guide embeds the design in the drawing, so the
PDF, SVG, DXF or PNG opens as a design again. [`draw.embed`](../reference/draw/embed.md) reads it back,
says whether the drawing still matches it, and takes it out before the file leaves the project.

You need the `pdf` extra to write a PDF and `markups` to read one, `dxf` for a DXF and `png` for a
PNG. SVG needs none of them:

```console
$ pip install "ictdesign[pdf,markups,dxf,png]"
```

## Draw a design

The [`design`](../reference/design.md) here is one rack with two fiber enclosures and a cord
between them:

```pycon
>>> from ictdesign.design import Design, add_rack, connect, cross_connect, move, place
>>> # A design with one rack
>>> d = add_rack(Design("Level 1"), "A", "generic-4-post-42u")
>>> # Two fiber enclosures, and a cord between them
>>> d = place(d, "A", "fiber-enclosure-1u", 40, name="FP-A1")
>>> d = place(d, "A", "fiber-enclosure-1u", 38, name="FP-A2")
>>> d = connect(d, "FP-A1 1-2 to FP-A2 1-2, lc-lc-duplex-om4-2m")
>>> # Draw it
>>> sheet = cross_connect(d).drawing()
```

<!-- output: sheet as smart-drawing-before.svg -->
![Rack A with fiber enclosure FP-A1 in U40, FP-A2 in U38 and a cord between their first ports](images/smart-drawing-before.svg)

## Embed it

Pass the design to [`pdf_pages`](../reference/draw/pdf.md), or to `pdf_file`, `SheetSet.pdf` or
[`svg_file`](../reference/draw/svg.md). It can be any model
[`serialize`](../reference/serialize.md) writes, or a list of them:

```pycon
>>> from ictdesign.draw.pdf import pdf_pages
>>> from ictdesign.draw.svg import svg_file
>>> # Save it as a PDF, with the design inside
>>> pdf = pdf_pages([sheet], design=d)
>>> # Or as an SVG
>>> svg = svg_file(sheet, design=d)
```

In the PDF it is an attachment named `ictdesign-design.json`, which a viewer lists with the
file's attachments. It is compressed, as the page content is, and a viewer unpacks it when it
saves it out. `compress=False` leaves it as plain text inside the file. In the SVG it is JSON in
a `<metadata>` element, which can be read and searched; `packed=True` compresses it. A design
with 200 devices and 480 cables adds about 7 kB to a PDF compressed and 47 kB plain.

## Open it, change it, draw it again

```pycon
>>> from ictdesign.draw.embed import read_design
>>> # Read the design back out of the drawing
>>> back = read_design(pdf)
>>> # It is the same design, and the drawing hasn't changed
>>> back.design == d, back.matches
(True, True)
>>> # Move an enclosure
>>> new = move(back.design, "FP-A2", 36)
>>> # Draw it again
>>> redrawn = cross_connect(new).drawing()
>>> pdf = pdf_pages([redrawn], design=new)
```

<!-- output: redrawn as smart-drawing-after.svg -->
![The same rack redrawn from the design in the PDF, with FP-A2 moved down to U36](images/smart-drawing-after.svg)

`matches` is True while the pages are drawn as they were when the design went in. Comments and
other markups don't change it. An edit to the page does, and so can a program that rewrites the
page's content, as Ghostscript does, so False means "check before you rely on it", not "someone
changed this". It is a fingerprint, not a signature: anyone who can write the file can write a
new one.

## Send it to CAD, or as a picture

[`to_dxf`](../reference/draw/dxf.md) and [`png_file`](../reference/draw/png.md) take the design the
same way, and `read_design` opens them the same way:

```pycon
>>> from ictdesign.draw.dxf import read_parts, to_dxf
>>> from ictdesign.draw.png import png_file
>>> # It works in DXF
>>> dxf = to_dxf(redrawn, design=new)
>>> read_design(dxf).design == new, read_design(dxf).matches
(True, True)
>>> # It works in a picture too
>>> png = png_file(redrawn, dpi=100, design=new)
>>> read_design(png).design == new, read_design(png).matches
(True, True)
```

In the DXF, each entity also names the part it draws. A DXF has one place for the design, so
entities copied into another drawing leave it behind, but they keep their part's details and the
design's id:

```pycon
>>> # Each part in the drawing has a name
>>> parts = read_parts(dxf)
>>> # The two devices
>>> sorted({dict(p.data)["name"] for p in parts if p.kind == "device"})
['FP-A1', 'FP-A2']
>>> # Every part says which design it came from
>>> {p.design for p in parts} == {read_design(dxf).id}
True
```

`read_design` reads an ASCII DXF. Save a DWG or a binary DXF as one first.

## What survives

Every page points to the same copy of the design, so a page taken out of a set into a new file
usually still carries it, though the attachment is left behind. A file put together from several
sets carries several designs, and `read_designs` gives them all.

Printing to a new PDF, or scanning, keeps only what is drawn: the design is gone. An SVG loses it
too in a tool that strips metadata, as SVGO does by default. A PNG keeps it through optipng, which
doesn't touch the picture, and loses it when Pillow or ImageMagick saves it again or it becomes a
JPEG. A DXF keeps it when ezdxf saves it again, from R2000 on; LibreCAD drops it, and
the part details with it. AutoCAD, BricsCAD and Revit are not tested yet. What each program keeps is listed in
[#964](https://github.com/eronlloyd/ictdesign/issues/964).

## Say which issue it shows

A design kept in a `*.ict` file can hold its own [versions](design-versions.md). `for_drawing` gives
what a drawing of one of them carries: its records, and the version itself. Everything the design
holds goes along, so a [floor layout](../reference/spaces/floor.md) does too:

```pycon
>>> from ictdesign import package, versions
>>> from ictdesign.spaces.floor import (
...     Floor,
...     Keepout,
...     Layout,
...     PlacedRack,
...     Space,
...     floor_plan,
...     rect,
... )
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # A room with a door and a rack
>>> walls = rect(0, 0, 4000, 3000)
>>> door = Keepout("Door D1", rect(2800, 2900, 900, 200), "door")
>>> room = Space("telecommunications-room", "TR-1", walls)
>>> cabinet = Rack(rack_type("generic-4-post-42u"), name="A")
>>> floor = Layout(
...     Floor("Level 1", walls, keepouts=[door]),
...     [room],
...     racks=[PlacedRack(cabinet, 1500, 900, space=room)],
... )
>>> # Put the design and the floor in one package
>>> p = package.package("Level 1", new, floor)
>>> # Save it as an issue for construction
>>> p = versions.save(p, "C01", purpose="For construction", date="2026-12-10", by="Sam")
>>> # Draw the floor, and stamp it with that issue
>>> plan = floor_plan(floor)
>>> issued = pdf_pages([plan], design=versions.for_drawing(p, "C01"))
```

<!-- output: plan as smart-drawing-floor.svg -->
![Plan of room TR-1 with rack A and its doorway, drawn from the layout in issue C01](images/smart-drawing-floor.svg)

The file says which issue it is, so you can ask what has changed since it went out:

```pycon
>>> # Which issue is this drawing?
>>> shown = read_design(issued).version
>>> shown.said
'issue C01, for construction, 2026-12-10, by Sam'
>>> # Change something after the issue
>>> p = p.replace(move(new, "FP-A1", 30))
>>> # What changed since?
>>> for change in versions.diff(versions.at(p, shown.name), p):
...     print(change.message)
FP-A1 moves from U40 to U30 in rack A.
```

The records have to be the ones the version holds, and a drawing that would name the wrong issue is
refused. To carry only some of them, name their kinds: `versions.for_drawing(p, "C01", "layout")`.
Whichever they are, the drawing's id is the version's own, so a design stamp made with
`DesignStamp.of` prints the same id on every sheet of an issue. The version's note and the name of
who saved it go into the file too.

## Stamp the sheet, for when it is printed

A design stamp is drawn on the sheet, so it survives paper. It is a QR code that holds a link you
choose, with the design's id printed beside it. It needs the `qr` extra:

```console
$ pip install "ictdesign[qr]"
```

[`DesignStamp`](../reference/draw/stamp.md) makes one, and a sheet set given it as `stamp` puts it
in every title block:

```pycon
>>> from ictdesign.draw.logos import ictdesign_logo
>>> from ictdesign.draw.sheets import Project, Sheet, SheetSet, View
>>> from ictdesign.draw.stamp import DesignStamp, read_stamps
>>> # A stamp with the address of the full design
>>> stamp = DesignStamp.of(new, "https://files.example.com/level-1")
>>> # A sheet set that carries the stamp
>>> ss = SheetSet(
...     Project("Level 1", firm="Example firm", logo=ictdesign_logo()),
...     [],
...     paper="ANSI B",
...     cover=False,
...     index_number="",
...     stamp=stamp,
... )
>>> # Add one sheet
>>> ss.sheets = [Sheet("T-401", "Rack A", [View(redrawn, ss.area, "fit", title="Rack A", number="1")])]
>>> # Draw its page
>>> stamped = ss.pages()[0]
```

<!-- output: stamped as smart-drawing-stamped.svg -->
![Sheet T-401 with rack A, and in its title block a QR code beside the design's id and the address of its link](images/smart-drawing-stamped.svg)

Point the link at wherever you keep the design: a project share, a document system, a page that
asks for a sign-in. The code holds only that address and the id, never the design, so whoever
runs the address decides who may open it. Anyone who holds the sheet can read the address. Leave
`url` out for a code that holds only the id.

`read_stamps` finds the stamp in the PDF, and in a scan or a photo of the print. Its id says which
design to look for, and `read_design` gives the same id for a file that still carries it:

```pycon
>>> # Save the set, with the design inside
>>> pdf = ss.pdf(design=new)
>>> # Read the stamp back
>>> found = read_stamps(pdf)[0]
>>> # The address, and proof that it is the same design
>>> found.url, found.id == stamp.id == read_design(pdf).id
('https://files.example.com/level-1', True)
```

Schedules, label files and NetBox imports can carry the same id: see
[Tell whether two outputs came from the same design](same-design.md).

The code read from pictures of the sheet at 150 dpi and up when they were tilted and blurred, and
at 100 dpi when they were clean. Those were pictures made from the PDF, not paper from a printer,
so test a print of your own. At its 22 mm it takes a link of about 100 characters; a longer one is
refused, not drawn too fine to scan.

## When it comes back without the design

A program that saves the drawing again can take the design out. [`recover`](../reference/draw/recover.md)
looks in every place the file could hold it and says what is left:

```pycon
>>> from ictdesign.draw.embed import strip_design
>>> from ictdesign.draw.recover import recover
>>> # What if someone's software removes the design?
>>> returned = strip_design(dxf)
>>> # See what is left
>>> report = recover(returned)
>>> print(report)
  Design record  lost     the parts still name the design, so it was there
  Named parts    found    101 parts
  Design stamp   absent
  Layers         found    14 layers
  Words          found    46 texts
The design is not in the file. Look for ict-d24a-5070-8992 among your designs.
```

The parts still name the design, so its id is known. Give `recover` the designs you keep, and it
finds the one the drawing was made from. `designs_in` reads them from a folder of `.json` files and
`.ict` packages, with every [version](design-versions.md) a package holds, so a sheet leads back to
the issue it was printed from:

```pycon
>>> from pathlib import Path
>>> from ictdesign.draw.recover import designs_in
>>> from ictdesign.serialize import save
>>> # Keep a copy of your designs in a folder
>>> Path("designs").mkdir(exist_ok=True)
>>> save(new, "designs/level-1.json")
>>> # Compare the drawing with them
>>> report = recover(returned, known=designs_in("designs"))
>>> # It found the right one
>>> report.source.name, report.source.model == new
('level-1.json', True)
```

LibreCAD leaves only the lines, the layers and the words. Then there is no id, and `recover` compares
the names drawn on the sheet with those in your designs. That is a guess to check, so it is not
given as the `source`:

```pycon
>>> # Now with the part names gone too
>>> bare = strip_design(dxf, parts=True)
>>> report = recover(bare, known=designs_in("designs"))
>>> # The text on the drawing still points to the right file
>>> report.level, report.source, report.known[0].name, report.known[0].by
('drawing', None, 'level-1.json', 'names')
```

A scan or a photo works too, when the sheet has a stamp. With no names, no stamp and no design to
compare, a vector PDF can still be [measured and drawn again](recreate-drawing.md).

## From the command line

`ictutils design` does the same without any Python. Say the sheet from above is saved as `level-1.pdf`:

```pycon
>>> # Save the PDF
>>> _ = Path("level-1.pdf").write_bytes(pdf)
```

```console
$ ictutils design level-1.pdf
Design ..., embedded by ictdesign ...
  Drawing: as it was when the design went in
  Holds: design “Level 1”: 1 rack, 2 devices, 1 cable
$ ictutils design level-1.pdf -o level-1.json
...
Wrote level-1.json
$ ictutils design level-1.pdf --strip to-share.pdf
...
Wrote to-share.pdf, without the design
$ ictutils design to-share.pdf
to-share.pdf carries no design.
$ ictutils design to-share.pdf --known designs
  Attachment    absent
  Page data     absent
  Part map      found    101 parts
  Design stamp  found    ict-d24a-5070-8992
  Layers        found    6 layers
  Words         found    68 texts
The design is not in the file, but you have it: level-1.json.
```

It exits 1 when the file carries no design, and with `--fail-on-change` also when the drawing was
edited since, so a script can stop there. `-o` takes a `.json` file, or a `.ict` package for a
drawing that holds several records. `--recover` prints the report above, and `--known` adds a folder
of designs to look among.

An AI agent gets the design back with the [MCP server's](mcp-server.md) `design_from_drawing`.

## Before you share it

The design says more than the sheet shows, and a redaction in a viewer doesn't touch it. That is
why nothing is embedded unless you ask. Send a stripped copy:

```pycon
>>> from ictdesign.draw.embed import read_design, strip_design
>>> # A stripped file has no design in it
>>> read_design(strip_design(pdf)) is None
True
```

`strip_design` takes the data out of the file, not only out of the list of attachments. A sheet
set also carries a map that names its parts (see
[Check a marked-up PDF](pdf-integrity.md#the-seal)); `strip_design(pdf, parts=True)` takes that
out too, and the part details on a DXF's entities. It leaves the drawing as it is, a stamp's link included, and since it writes the PDF again, a signature on it no
longer holds.

To share the design without some of its names, mask them first, then draw and embed the masked
one. Each name gets the same stand-in everywhere, so the cables still land:

```pycon
>>> from ictdesign.draw.embed import mask
>>> # Hide some names before you share it
>>> public = mask(new, ["FP-A1", "Level 1"])
>>> # Those names are gone everywhere
>>> public.name, public.cables
('MASKED-2', ('MASKED-1 1-2 to FP-A2 1-2, lc-lc-duplex-om4-2m',))
>>> # The hidden version is what goes into the file
>>> read_design(svg_file(cross_connect(public).drawing(), design=public)).design == public
True
```
