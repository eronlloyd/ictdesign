# Optics, cords and their catalog

The fiber of one scalable unit is 1,888 links, and all of them can use the same kind of cord. This
page chooses the optics, routes and rounds every cord, and writes a catalog with a specification
sheet for each part number. You can [download the catalog as a
PDF](files/gb300-su-cable-catalog.pdf).

## One link

An 800 Gb/s port here sends its signal over **eight fibers** at once, four each way, at 200 Gb/s on
each. The Ethernet ports do the same at 100 Gb/s on each:

```pycon
>>> from ictdesign.network.topology import optic
>>> # The two optics, by connector, fibers and reach
>>> for slug in ("xdr-800g-dr4", "400gbase-dr4"):
...     port = optic(slug)
...     print(
...         slug, port["connector"], port["fibers_per_connector"], port["lit_fibers"], port["reach_m"]
...     )
xdr-800g-dr4 mpo 12 8 500
400gbase-dr4 mpo 12 8 500
```

Both take a single-mode cord with an MPO-12 connector that holds 12 fibers and lights 8. So one kind
of cord serves both fabrics. The reach of 500 m is far more than this hall needs, and
[scaling](scaling.md) says why it is still the right choice.

## Count the transceivers

A switch's cage takes a twin-port transceiver, with two links. A tray's takes a single-port one:

```pycon
>>> from ictdesign.network.rail import fabric_counts, superpod
>>> c = fabric_counts(superpod("dgx-gb300", sus=1))
>>> # A node link has a port at one end, a leaf-to-spine link at both
>>> switch_ports = c.node_links + 2 * c.spine_links
>>> c.node_links, switch_ports // 2  # single-port in the trays, twin-port in the switches
(576, 864)
```

For the Ethernet fabric, the trays have 288 single-port modules, of the smaller QSFP112 shape. The
switches have 1,008 ports in use, on 504 twin-port ones. The storage and management ends come with
those systems.

## Every link of every network

The hall again, with only what routing needs. The racks and trays stand where [the hall](hall.md)
put them:

```pycon
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, RackType
>>> widths_mm = {"CR": 600, "CD": 900}  # the others are 800 mm wide
>>> # Two rows of eight cabinets, back to back over the hot aisle
>>> hall = Layout(Floor("SU-1", rect(0, 0, 10200, 9000), ceiling_mm=5000), name="SU-1")
>>> for names, y, facing in (
...     ("CD-01 CR-01 CR-02 NR-01 ER-01 CR-03 CR-04 SR-01", 2400, "north"),
...     ("CD-02 CR-05 CR-06 NR-02 MR-01 CR-07 CR-08 SR-02", 5400, "south"),
... ):
...     # Each cabinet starts where the last one ended
...     x = 2100
...     for name in names.split():
...         width_mm = widths_mm.get(name[:2], 800)
...         cabinet = RackType(
...             "Cabinet", 48, outer_width_mm=width_mm, outer_height_mm=2495, outer_depth_mm=1200
...         )
...         _ = hall.place(Rack(cabinet, name=name), x, y, facing=facing)
...         x += width_mm
>>> # A tray over each row, and one that joins them
>>> hall.pathways = [
...     Pathway("Tray A", ((2100, 2600), (9900, 2600)), 300),
...     Pathway("Tray B", ((2100, 6400), (9900, 6400)), 300),
...     Pathway("Cross", ((4700, 6400), (4700, 2600)), 300),
... ]
```

Each row is a network, the two racks and the number of links. The out-of-band spines stand in the
management rack, and every out-of-band switch has an uplink to both:

```pycon
>>> # Kind, from, to and number of cords
>>> links = [("fiber", "NR-01", "NR-02", 288), ("fiber", "MR-01", "ER-01", 48)]
>>> links += [("fiber", storage, "ER-01", 64) for storage in ("SR-01", "SR-02")]
>>> # Each compute rack: four rails of trays, then Ethernet, then management
>>> for n in range(1, 9):
...     links.append(("fiber", f"CR-0{n}", "NR-01" if n <= 4 else "NR-02", 72))
...     links.append(("fiber", f"CR-0{n}", "ER-01", 36))
...     links.append(("uplink", f"CR-0{n}", "MR-01", 2 * 2))
>>> links += [("uplink", name, "MR-01", 2) for name in ("NR-01", "NR-02", "ER-01")]
>>> # Cords that stay inside a rack
>>> in_rack = {"fiber": 288 + 272, "copper": 8 * 71 + 2 * (6 + 2) + (12 + 2)}
```

The copper is all inside the racks: 71 ports in each compute rack, and in the network racks one for
each switch and two for the power strips. The storage and management racks aren't counted, because
their contents are your vendor's.

## The lengths to stock

This guide stocks cords of 3 m for links inside a rack, and of 5, 10 or 15 m between racks. Each
routed length, with 3 m of slack, goes up to the next one:

```pycon
>>> from collections import Counter
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.routing import Cable, route_cables
>>> # 3 m of slack on each cord, for the drops and dressing
>>> cables = [
...     Cable(f"{kind} {a} to {b}", a, b, CableLine(kind, 3.0, count), slack_m=3)
...     for kind, a, b, count in links
... ]
>>> # Count the cords by kind and stock length, 3 m inside a rack
>>> need = Counter({(kind, 3): count for kind, count in in_rack.items()})
>>> for c in route_cables(hall, cables).cables:
...     # The shortest stock length that reaches
...     length_m = next(stock for stock in (3, 5, 10, 15) if stock >= c.length_m)
...     need[c.cable.line.label, length_m] += c.cable.line.count
>>> for (kind, length_m), count in sorted(need.items()):
...     print(f"{kind:7} {length_m:2} m {count:4}")
copper   3 m  598
fiber    3 m  560
fiber   10 m 1072
fiber   15 m  256
uplink  10 m   18
uplink  15 m   20
```

## Write the catalog

A catalog lists each assembly once, as a line of text that says what is on each end, the cable and
the length. [`cabling.catalog`](../../../reference/cabling/catalog.md) reads the lines, checks that
each can be made, and gives each a generic part number:

```pycon
>>> from ictdesign.cabling import catalog
>>> mpo = "MPO-12/APC/unpinned"
>>> # A name and a build text for each kind of cord
>>> lines = {
...     "copper": ("RJ45 cord, Cat6", "RJ45 → RJ45, Cat6, {} m"),
...     "fiber": ("MPO-12/APC cord, OS2", f"{mpo} → {mpo}, OS2, {{}} m, type B"),
...     "uplink": ("QSFP28 AOC", "QSFP28 → QSFP28, aoc, {} m"),
... }
>>> rows = []
>>> # One catalog entry for each kind and length
>>> for kind, length_m in sorted(need):
...     name, line = lines[kind]
...     rows.append(f'[[sku]]\nname = "{name}, {length_m} m"\ntext = "{line.format(length_m)}"\n')
>>> heading = """
... [catalog]
... title = "Cable assemblies for one GB300 NVL72 scalable unit"
... revision = "A"
... date = "2026-12-25"
... notice = "© 2026 ictdesign.dev · CC BY 4.0"
... """
>>> cat = catalog.read(heading + "\n".join(rows))
>>> # An empty result: every entry can be built
>>> cat.problems
[]
>>> for a in cat.assemblies:
...     print(a.part_number)
RJ45-RJ45-C6-3M-A
MPO12AF-MPO12AF-OS2-3M-B
MPO12AF-MPO12AF-OS2-10M-B
MPO12AF-MPO12AF-OS2-15M-B
QSFP28-QSFP28-AOC-10M
QSFP28-QSFP28-AOC-15M
```

The numbers are generic, not a manufacturer's. In `MPO12AF-MPO12AF-OS2-10M-B`, each end is an MPO
with 12 fibers, angled (A) and without pins (F, for female), on OS2 single-mode fiber, with Type B
polarity. The transceivers have the pins, so the cord must not. Type B is *crossed*, so that each
transmitting fiber arrives at a receiver.

## The specification sheets

```pycon
>>> # One drawing for each assembly
>>> sheets = catalog.sheets(cat)
>>> cord = sheets[2]
```

<!-- output: cord as sheet-mpo.svg -->
![Specification sheet of the 10 m MPO-12/APC cord on OS2 single-mode fiber: the cord and both end faces, the position each fiber goes to, its construction, loss limits and part number](images/sheet-mpo.svg)

The green housing is the usual sign of an angled connector on single-mode fiber. Angled ends must
never be mated with flat ones: it spoils the link and can damage both.

```pycon
>>> uplink = sheets[4]
```

<!-- output: uplink as sheet-aoc.svg -->
![Specification sheet of a QSFP28 active optical cable, with its four lanes](images/sheet-aoc.svg)

## What to order

This guide adds 5 % of each part number as spares, and never fewer than two:

```pycon
>>> from math import ceil
>>> from ictdesign.draw import Drawing
>>> from ictdesign.draw.sheets import Column, Table
>>> columns = [
...     Column("Part number", 62),
...     Column("Assembly", 62),
...     Column("Used for", 58),
...     Column("Links", 16, "end"),
...     Column("Spare", 16, "end"),
...     Column("Order", 16, "end"),
... ]
>>> # Label each kind of cord with its network
>>> uses = {
...     "copper": "Out-of-band management",
...     "fiber": "Compute and Ethernet fabrics",
...     "uplink": "Out-of-band uplinks",
... }
>>> schedule = Table(cat.title, columns, size=2.6)
>>> for a, (key, count) in zip(cat.assemblies, sorted(need.items()), strict=True):
...     # Spares: 5 %, and at least two
...     spare = max(2, ceil(count * 0.05))
...     schedule.rows.append(
...         (a.part_number, a.name, uses[key[0]], f"{count:,}", str(spare), f"{count + spare:,}")
...     )
>>> schedule.notes = ["Storage and management racks' own copper is not counted.", cat.notice]
>>> d = Drawing(title=schedule.title, units="mm").add(*schedule.draw(12, 12))
```

<!-- output: d as cable-order.svg -->
![The order: each part number with what it is used for, the links it covers, its spares and how many to order](images/cable-order.svg)

## The whole catalog

```pycon
>>> from ictdesign.draw.pdf import pdf_pages
>>> # The order on a letter page, landscape, with the drawings behind it
>>> order = Drawing(view=(0, 0, 279.4, 215.9), title=schedule.title, units="mm")
>>> _ = order.add(*schedule.draw(24, 20))
>>> pages = [order, *sheets]
>>> book = pdf_pages(pages, title=cat.title, author="ictdesign.dev", subject=cat.notice, invariant=True)
```

<!-- output: book as files/gb300-su-cable-catalog.pdf -->
[Download the catalog (PDF)](files/gb300-su-cable-catalog.pdf)

## Install them

- **Clean and inspect** every connector before it is mated, new ones too. Dirt is the usual cause of
  a slow link, and here one slow link slows the job.
- **Label both ends** with rack, device and port. The 18 cords from a rack to one leaf are alike, so
  give them consecutive ports in tray order, and a technician can find the far end without a list.
- **Leave the trays free to slide.** A compute tray comes out at the front, where its cords are.
  Dress them to the side with enough slack to unplug, never across the tray above.
- **Test** each link before the racks are handed over: first light and error counts for each port,
  then a traffic test of all of them together.

## Compare with the other architectures

NVIDIA's document for this cluster names no cables or optics. The [NVIDIA cable
sheets](../../nvidia-cable-sheets.md) show which parts can be inferred for one scalable unit, how
each count is known, and the same for eight other DGX SuperPOD architectures. They infer multimode
cords for the Ethernet network, where this guide chooses single-mode.

## Sources

The 800 Gb/s optics are NVIDIA's
[MMS4A00](https://networking-docs.nvidia.com/9iahx00xmosfptcvr1600/) in the switches and
[MMS4A20](https://networking-docs.nvidia.com/9iat0mosfp800sprhs) in the trays, both with MPO-12/APC
connectors and a reach of 500 m. The optics' rows are in
[`transceivers.toml`](../../../reference/data/transceivers.md). The stocked lengths, spares and rack
positions are this guide's own.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
