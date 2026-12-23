---
index: 186
summary: "a design embedded in the sheet drawn from it, read back, edited and redrawn, checked against the drawing, and stripped or masked before the file is shared."
---

# Put a design in its PDF or SVG and open it again

A sheet usually outlives the files it was made from. Someone finds the PDF two years later and
has to redraw the rack to change one panel. This guide embeds the design in the drawing, so the
PDF or SVG opens as a design again. [`draw.embed`](../reference/draw/embed.md) reads it back,
says whether the drawing still matches it, and takes it out before the file leaves the project.

You need the `pdf` extra to write a PDF and `markups` to read one. SVG needs neither:

```console
$ pip install "ictdesign[pdf,markups]"
```

## Draw a design

The [`design`](../reference/design.md) here is one rack with two fiber enclosures and a cord
between them:

```pycon
>>> from ictdesign.design import Design, add_rack, connect, cross_connect, move, place
>>> d = add_rack(Design("Level 1"), "A", "generic-4-post-42u")
>>> d = place(d, "A", "fiber-enclosure-1u", 40, name="FP-A1")
>>> d = place(d, "A", "fiber-enclosure-1u", 38, name="FP-A2")
>>> d = connect(d, "FP-A1 1-2 to FP-A2 1-2, lc-lc-duplex-om4-2m")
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
>>> pdf = pdf_pages([sheet], design=d)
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
>>> back = read_design(pdf)
>>> back.design == d, back.matches
(True, True)
>>> new = move(back.design, "FP-A2", 36)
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

## What survives

Every page points to the same copy of the design, so a page taken out of a set into a new file
usually still carries it, though the attachment is left behind. A file put together from several
sets carries several designs, and `read_designs` gives them all.

Printing to a new PDF, or scanning, keeps only what is drawn: the design is gone. So does saving
an SVG through a tool that strips metadata, as SVGO does by default. What each program keeps is
listed in [#964](https://github.com/eronlloyd/ictdesign/issues/964).

## Before you share it

The design says more than the sheet shows, and a redaction in a viewer doesn't touch it. That is
why nothing is embedded unless you ask. Send a stripped copy:

```pycon
>>> from ictdesign.draw.embed import strip_design
>>> read_design(strip_design(pdf)) is None
True
```

`strip_design` takes the data out of the file, not only out of the list of attachments. A sheet
set also carries a map that names its parts (see
[Check a marked-up PDF](pdf-integrity.md#the-seal)); `strip_design(pdf, parts=True)` takes that
out too. It leaves the drawing as it is, and since it writes the PDF again, a signature on it no
longer holds.

To share the design without some of its names, mask them first, then draw and embed the masked
one. Each name gets the same stand-in everywhere, so the cables still land:

```pycon
>>> from ictdesign.draw.embed import mask
>>> public = mask(new, ["FP-A1", "Level 1"])
>>> public.name, public.cables
('MASKED-2', ('MASKED-1 1-2 to FP-A2 1-2, lc-lc-duplex-om4-2m',))
>>> read_design(svg_file(cross_connect(public).drawing(), design=public)).design == public
True
```
