---
date: 2026-12-13T12:00:00
authors:
  - eronlloyd
categories:
  - Articles
slug: infrastructure-as-code
description: "Servers and networks have been described as code for a decade. The cabling, pathways and racks underneath are not. Why the physical layer needs it."
tags:
  - cabling
  - optical
  - network
  - draw
---

# ICT design as code: why the physical layer needs it, and what it changes

Servers, networks and cloud accounts have been described as code for more than a decade: a
file in version control says what should exist, a program makes it so, and every change is
reviewed as a diff. The cabling, pathways, racks and optical links underneath them are still
designed the way they were in the 1990s, as drawings and spreadsheets that people keep in step
by hand. This article is about why that gap matters, what closing it does to the speed and
scale of design work, why handing the whole job to generative AI is not the answer, and why
the answer needs a shared library with open data formats that anyone can build on.
`ictdesign` is our attempt at that library, and every example below runs against it.

<!-- more -->

!!! info "Update, December 25, 2026"

    The MCP server this article calls a roadmap item shipped in 0.5.3, so agents can now call the
    library directly: see [the MCP server post](2026-12-17-mcp-server.md) and the
    [how-to guide](../../howto/mcp-server.md). The TRACE draft, 1.0 when this was written, is now
    numbered 0.1.

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, and
    every drawing under a block is the drawing that block makes. Nothing here is a mockup.

## How ICT design is done today

A typical structured cabling or data center package is a set of documents, each made by hand
in its own tool:

- **Drawings** are drafted in CAD, or in Visio and slide decks for smaller jobs: plans,
  elevations, riser diagrams and details, each line placed by a person.
- **Calculations** live in spreadsheets: loss budgets, conduit fill, rack power, cable counts.
  The limits in them were typed in from a standard someone had open on the day, and the
  spreadsheet rarely says which edition.
- **Schedules and bills of materials** are more spreadsheets, copied from the drawings or the
  drawings from them.
- **Records** go to a DCIM or a source-of-truth system such as NetBox, typed in again from the
  issued drawings, or not at all.

Each document holds its own copy of the same facts: that cabinet AD02 holds a 24-port panel,
that the backbone is 1.2 km of OS2, that the trunk is method B. Nothing ties the copies
together. When the design changes, someone has to find every copy and change it, and the
ones they miss are how a cable schedule ends up disagreeing with the elevation it was drawn
from, and how the as-built records drift from what is in the ceiling. Review happens by eye,
so it checks what a reviewer has time to look at. And because every sheet is drawn by hand,
the cost of a design grows with its size: twice the racks, roughly twice the drafting.

That was tolerable when a building had a few telecom rooms. It is not when a single AI
cluster has thousands of fibers per scalable unit and is redesigned for each new GPU
generation.

## What "as code" means for ICT design

Infrastructure as code moved the source of truth from the running system to a description of
it. Design as code does the same for documents: the design is a model, held as data, and every
drawing, schedule, calculation and export is a function of that model. Change the model and
every output follows, because there is nothing else to change.

A channel, for example, is a list of parts, here by their
[part numbers](../../howto/catalog.md#read-a-part-number):

```pycon
>>> from ictdesign.cabling.catalog import channel
>>> # Write the link down
>>> link = channel(
...     [
...         "2LCU-2LCU-OS2-3M-B",
...         "lc-adapter",
...         "2LCU-2LCU-OS2-1.2KM-B",
...         "lc-adapter",
...         "2LCU-2LCU-OS2-3M-B",
...     ],
...     "Building 1 to building 2",
... )
>>> # Its length in meters
>>> round(link.length_m, 2)
1206.04
>>> # Where the loss comes from
>>> for row in link.loss(1310):
...     print(row.what, round(row.db, 3))
Fiber, 1206 m 1.206
Mated pairs, 2 × 0.75 dB 1.5
>>> # An empty list: no problems
>>> link.problems()
[]
```

The loss comes from the fiber and connection limits in the library's
[reference data](../../topics/data.md), where every row names its source. The drawing comes
from the same object, so it can't disagree with the numbers:

```pycon
>>> from ictdesign.cabling.channels import channel_drawing
>>> # Draw it
>>> d = channel_drawing(link)
```

<!-- output: d as iac-channel.svg -->
![The channel drawn from its model: a 3 m LC duplex cord, an LC adapter, 1.2 km of yellow OS2 cable shown coiled, a second adapter and a 3 m cord, with a dimension for each part and the channel's 1.206 km overall](../images/iac-channel.svg)

The drawing is a [`Drawing`](../../reference/draw/index.md): shapes with names and metadata,
not pixels, which the engine writes as SVG for the web, PDF for a submittal and DXF for CAD.

## The same input gives the same output

A model drawn by a program is deterministic: the same library version and the same input give
the same file, byte for byte. The SVG writer puts no timestamps or random ids in the file, so
drawing the link twice gives the same text:

```pycon
>>> from ictdesign.draw import to_svg
>>> # The same design always gives the same drawing
>>> to_svg(channel_drawing(link)) == to_svg(channel_drawing(link))
True
```

That sounds like a small property, and it is the one everything else rests on. It means a
drawing can be checked into version control and reviewed as a change. It means tests can
pin what a drawing looks like: the library's test suite compares reference drawings with
golden images, and the documentation's tests fail when any image on these pages no longer
matches the code under it.
And it means a reviewer can ask exactly what a revision changed, and get an answer from the
models rather than from squinting at two PDFs. Lengthen the backbone to 2.4 km and
[`draw.diff`](../../reference/draw/diff.md) compares the two drawings shape by shape:

```pycon
>>> from ictdesign.draw.diff import compare
>>> # Make the link longer
>>> longer = channel(
...     [
...         "2LCU-2LCU-OS2-3M-B",
...         "lc-adapter",
...         "2LCU-2LCU-OS2-2.4KM-B",
...         "lc-adapter",
...         "2LCU-2LCU-OS2-3M-B",
...     ],
...     "Building 1 to building 2",
... )
>>> # The loss goes up
>>> round(longer.total_loss(1310), 2)
3.91
>>> # What changed on the drawing?
>>> diff = compare(channel_drawing(link), channel_drawing(longer))
>>> print(diff.summary())
3 changes: 0 added, 0 removed, 3 changed, 0 moved; 172 shapes unchanged.
1. Changed: Text "LC/UPC–LC/UPC duplex cord, OS2, 1.2 km" to "LC/UPC–LC/UPC duplex cord, OS2, 2.4 km" (cabling/labels)
2. Changed: Text "1.195 km coiled" to "2.395 km coiled" (cabling/labels)
3. Changed: 4 dims on cabling (cabling/dimensions)
>>> # Draw the changes
>>> review = diff.drawing()
```

<!-- output: review as iac-review.svg -->
![The comparison of the two revisions: the unchanged channel in gray, and three numbered revision clouds around the backbone's label, its coiled length and the dimensions, with a key listing each change](../images/iac-review.svg)

Three changes, each clouded and listed, and 172 shapes confirmed unchanged. The
[visual diff post](2026-12-09-visual-diff.md) shows more of it.

## Checks instead of eyeballs

Because the design is a model, it can be checked by the same code that calculates it, every
time it changes, not only when someone has time to look. The library's checks return problems
that say what is wrong and where, as values a program can act on.

The model keeps paying after construction too. The design says what an OTDR should see on the
installed fiber, so it becomes the acceptance test. Here a trace of the link, synthesized with
a splice the design doesn't have planted 600 m in (a `.sor` file from an instrument reads the
same way, through [`optical.otdr`](../../reference/optical/otdr.md)), is compared with the
design:

```pycon
>>> from ictdesign.optical import otdr
>>> # Make up a test with a bad spot in it
>>> shot = otdr.synthetic(link, 1310, 10, seed=4, extra=[otdr.SyntheticEvent(600.0, 0.4)])
>>> # Compare it with the design
>>> result = otdr.compare(shot, link)
>>> # It fails
>>> result.passes
False
>>> # The report says where
>>> print("\n".join(result.lines()))
OTDR acceptance at 1310 nm: FAIL (fiber 1,206 m, design 1,206 m)
  connection at 3 m (LC adapter): 0.38 dB, limit 0.75 dB
  connection at 1203 m (LC adapter): 0.38 dB, limit 0.75 dB
  error: a non-reflective event at 600 m the design does not have (0.4 dB): a splice, or a bend if it loses more at 1550 nm
```

And the trace is drawn with the designed events above it and the failing event in red, by
[`optical.otdr.draw`](../../reference/optical/otdr/draw.md):

```pycon
>>> from ictdesign.optical.otdr.draw import Limits, trace_drawing
>>> from ictdesign.optical.testing import otdr_events
>>> # Draw the test with its limits
>>> trace = trace_drawing(
...     shot,
...     expected=otdr_events(link, 1310),
...     limits=Limits(event_loss_db=0.3, reflective_loss_db=0.75),
... )
```

<!-- output: trace as iac-otdr.svg -->
![An OTDR trace at 1310 nm: the backscatter falls slowly along 1.2 km, with reflective events at 3 m and 1203 m marked as designed, a red dashed marker at 600 m for the unplanned 0.40 dB event, and an event table below in which event 2 fails against its 0.30 dB limit](../images/iac-otdr.svg)

The [OTDR acceptance guide](../../howto/otdr-acceptance.md) goes further: telling a bend
from a splice with a second wavelength, and averaging both directions.

## Speed and scale

When every output is a function of the model, the cost of a design stops growing with the
number of sheets. A change is made once. A second hall, a second scalable unit or a second
option is a loop, not a second drafting job. Here is the same NVIDIA DGX H100 cluster at one,
two and four scalable units, turned into NetBox objects by
[`network.netbox`](../../reference/network/netbox.md): the devices, the interfaces and the
cables a contractor would pull:

```pycon
>>> from ictdesign.network import netbox
>>> # Count the parts of larger and larger systems
>>> for sus in (1, 2, 4):
...     # Devices, ports and cables
...     n = netbox.counts(netbox.to_netbox(netbox.superpod_build("dgx-h100", sus)))
...     print(sus, sum(n["devices"].values()), n["interfaces"], sum(n["cables"].values()))
1 56 1976 572
2 109 3649 1146
4 215 6995 2294
```

Nobody types 2,294 cable records, and nobody has to check that they agree with the
elevations, because both come from the same build. The same approach scales to whole drawing
sets: the [Division 27 set for one DGX H100 scalable unit](2026-12-10-h100-su-drawing-set.md)
is 23 sheets, with plans, elevations, single lines and schedules inside a title block, drawn
in about five seconds by one script.

![Sheet T-102 of the H100 drawing set: an enlarged plan of the hall with the scalable unit's cabinets in rows, the colocation cage, a key plan, general notes and a title block](../images/h100-su-t-102.svg)

Speed changes what a designer does with their time. Studying three layouts instead of one,
checking every link instead of a sample, and reissuing the whole set after a late change stop
being luxuries.

## The risk of design made entirely by generative AI

Large language models are good at reading a brief, writing code and explaining a standard.
It is tempting to go one step further and ask one for the design itself: the drawing, the loss
budget, the cable schedule. For infrastructure that people build from and certify, that is a
mistake, for reasons that have nothing to do with how capable the models are:

- **Not reproducible.** Ask twice and get two designs. There is no way to regenerate the
  drawing that was issued, or to tell whether a reissue changed anything else.
- **Numbers with no provenance.** A generated loss budget or conduit fill looks right and
  cites nothing. A wrong limit is as fluent as a right one, and there is nothing to check it
  against.
- **No audit trail.** A stamped drawing has to say where its values came from. A model's
  output can't say which edition of which standard it used, because it didn't use one.
- **Nothing to review.** Without a model underneath, a change is a new picture, not a diff,
  and the reviewer is back to comparing PDFs by eye.

The [principle behind our reference sheets](https://github.com/eronlloyd/ictdesign/issues/328)
puts it plainly: the same inputs always give the same sheet, every value on it traces to a
calculation or a sourced data row, and when the data is corrected the sheet follows. The
sheets it has drawn so far are on the [Reference sheets](../../resources/reference-sheets.md) page.

None of that means leaving AI out. It means putting it in the right place: an agent should
write the design, in a form the library can check, and let deterministic code do the
calculating and drawing. That is why the library's inputs are written to be read and written
by people and agents alike, such as the
[one-line form of a cable assembly](2026-12-12-assembly-lines.md), and why its errors say what
to change:

```pycon
>>> from ictdesign.cabling.build import BuildError, parse
>>> # A typing mistake
>>> try:
...     parse("2 x LC/UPC -> 2 x LC/UPC, OM6, 3 m")
... except BuildError as e:
...     print(e)
“OM6” is not a cable type. Did you mean OM5?
  2 x LC/UPC -> 2 x LC/UPC, OM6, 3 m
                            ^^^
```

An agent that gets that message fixes the line in one step, and the assembly it ends up with
is checked and drawn by code that gives the same answer every time. The model proposes;
the library decides. An MCP server, so that agents can call the library directly, is on the
[roadmap](../../roadmap.md).

## Open data and exchange formats

A library is only half of it. If every tool keeps the design in its own private format, the
copies and the drift come back at the boundaries between tools. So the library's models are
written down as open formats, with versions and published schemas, that anything can read:

- **Records.** [`serialize`](../../reference/serialize.md) writes racks, assemblies, cables,
  splice plans and topologies as JSON, each naming its format and schema version, with a
  [JSON Schema](../../standards/records.md#json-schemas) for each so programs in any language
  can check them.
- **TRACE 0.1.** [TRACE](../../standards/trace.md) documents every connection in a rack, port
  to port, with the assembly, polarity and plane, so a patching record can travel between
  tools and be checked on the way.
- **The assembly line.** One line of text names an assembly the same way in a catalog, a
  TRACE record, a NetBox custom field and a drawing's description.
- **NetBox.** Devices, interfaces, modules, racks and cables map to NetBox objects, so a
  design can become the source of truth for operations.
- **Drawings.** SVG, PDF and DXF from one description, with names and metadata on every
  part, so a web app can make them interactive and CAD can take them further.
- **Reference data.** TOML tables, one per published table or product family, with a
  `source` on every row.

A record goes out and comes back unchanged:

```pycon
>>> from ictdesign import serialize
>>> from ictdesign.cabling.build import describe, parse
>>> # A cord as text
>>> cord = parse("2 × LC/UPC → 2 × LC/UPC, OS2, 3 m, type B")
>>> # Save it as data
>>> record = serialize.to_dict(cord)
>>> # The kind of record, and its version
>>> record["format"], record["schema"]
('ictdesign.assembly', 1)
>>> # Read back, it is the same cord
>>> serialize.from_dict(record) == cord
True
>>> # The rules for that record, for other programs
>>> serialize.json_schema("assembly")["$id"]
'https://ictdesign.dev/schemas/assembly-1.schema.json'
>>> # The same cord as a part number and as text
>>> cord.part_number, describe(cord)
('2LCU-2LCU-OS2-3M-B', '2 × LC/UPC → 2 × LC/UPC, OS2, 3 m, type B')
```

## A foundation for tools the community builds

Open formats on top of a tested library turn every new tool into a thin layer. A calculator
on a website, a NetBox plugin, a check in a CI pipeline, a training simulator or an agent
needs a form and a few calls, not its own copy of the standards and its own drawing code.
The library keeps the drawings and the rules; the apps keep the interaction and the state.
The [live equipment drawings](2026-12-12-live-equipment.md) are an example: the library draws
a rack and its cords, and a small web page built with HTMX lets a person patch it, with every
cord checked by the library as it goes in:

![A browser page with a rack. Clicking a panel port and then a switch port draws a yellow cord that fits; a cord that is too short is drawn red; a cord with angled ends is refused against flat-polished ports](../images/htmx-patching.gif)

Each tool built this way makes the others better, because a fix to a limit, a new connector or
a clearer drawing lands in the library once and reaches every tool that uses it.

## Where it stops

Design as code doesn't replace an engineer's judgment; it gives that judgment more to work
with and less to retype. The library is before 1.0, its API may still change between minor
versions, and some of its reference values are still being checked against the standards
they cite: the [data files reference](../../reference/data/index.md) marks those as
provisional. A design it checks is a design checked against what the library knows, and the
person who signs the drawings is still responsible for them.

## Learn more

- [Overview](../../intro/overview.md) and the [tutorial](../../intro/tutorial01.md): design a
  point-to-point fiber link from scratch.
- [Reference data and citations](../../topics/data.md): how every value is sourced.
- [TRACE 0.1](../../standards/trace.md) and [records](../../standards/records.md): the open
  formats.
- [Cable assemblies in one line of text](2026-12-12-assembly-lines.md),
  [compare two revisions of a drawing](2026-12-09-visual-diff.md) and
  [the H100 drawing set](2026-12-10-h100-su-drawing-set.md).
- [Accept a fiber link from its OTDR traces](../../howto/otdr-acceptance.md).
- Reference: [`cabling.catalog`](../../reference/cabling/catalog.md),
  [`draw.diff`](../../reference/draw/diff.md), [`optical.otdr`](../../reference/optical/otdr.md),
  [`network.netbox`](../../reference/network/netbox.md) and
  [`serialize`](../../reference/serialize.md).
- The [roadmap](../../roadmap.md), for what comes next.
