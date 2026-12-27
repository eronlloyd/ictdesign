# The cable assembly catalog

The purchase order for this cluster's cords is short once the design is done: nine part numbers.
This page works them out. It routes all four networks through [the hall](hall.md), rounds each cord
up to a length that is made, writes a catalog with a specification sheet for each part number, and
counts what to order. You can [download the catalog as a PDF](files/h100-su-cable-catalog.pdf).

## Three kinds of cable

| Cable | Where it is used | Why |
| --- | --- | --- |
| MPO-12/APC cord, OM4 | Compute and storage fabrics, every link | It is what the 400 Gb/s multimode [transceivers](cabling.md) take, at both ends |
| QSFP28 cable, 100 Gb/s | In-band network | The plugs are part of the cable, so there are no transceivers to buy |
| RJ45 cord, Cat6 | Out-of-band network | 1 Gb/s over copper needs no more |

The QSFP28 cable comes in two forms. A **direct attach copper** cable (DAC) is the cheapest and uses
almost no power, but reaches only a few meters, so it serves links within a rack. An **active
optical cable** (AOC) has fiber inside and a small transceiver built into each plug, and serves the
rest. The nodes' in-band ports are QSFP112 cages, which also accept the older QSFP28 plug.

## Every link of every network

The hall again, with only what routing needs, which is where the racks and trays are:

```pycon
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, RackType
>>> cabinet = RackType(
...     "Cabinet, 48U, 800 × 1200 mm",
...     48,
...     outer_width_mm=800,
...     outer_height_mm=2286,
...     outer_depth_mm=1200,
...     mounting_depth_mm=1000,
... )
>>> hall = Layout(Floor("SU-1", rect(0, 0, 9600, 8400), ceiling_mm=4500), name="SU-1")
>>> for row, names, y, facing in (
...     ("A", "CR-01 CR-02 NR-01 MR-01 CR-03 CR-04", 2400, "north"),
...     ("B", "CR-05 CR-06 NR-02 SR-01 CR-07 CR-08", 4800, "south"),
... ):
...     for i, name in enumerate(names.split()):
...         hall.place(Rack(cabinet, name=name), 2400 + 800 * i, y, facing=facing)
...     hall.pathways.append(Pathway(f"Tray {row}", ((2400, y + 600), (9300, y + 600)), 600))
PlacedRack(rack=Rack(rack_type=RackType(model='Cabinet, 48U, 800 × 1200 mm', u_height=48, form_factor='4-post-cabinet', width=19, starting_unit=1, desc_units=False, outer_width_mm=800, outer_height_mm=2286, outer_depth_mm=1200, mounting_depth_mm=1000, weight_kg=None, max_weight_kg=None, slug='', source='', unit_mm=44.45, openings=(), managers=()), devices=[], name='CR-01', power_budget_w=None), x_mm=2400, y_mm=2400, facing='north', group=None, role=None, status='planned', tenant='', tags=(), facility_id='', space=None, clearance=None, source_id='')
PlacedRack(rack=Rack(rack_type=RackType(model='Cabinet, 48U, 800 × 1200 mm', u_height=48, form_factor='4-post-cabinet', width=19, starting_unit=1, desc_units=False, outer_width_mm=800, outer_height_mm=2286, outer_depth_mm=1200, mounting_depth_mm=1000, weight_kg=None, max_weight_kg=None, slug='', source='', unit_mm=44.45, openings=(), managers=()), devices=[], name='CR-02', power_budget_w=None), x_mm=3200, y_mm=2400, facing='north', group=None, role=None, status='planned', tenant='', tags=(), facility_id='', space=None, clearance=None, source_id='')
PlacedRack(rack=Rack(rack_type=RackType(model='Cabinet, 48U, 800 × 1200 mm', u_height=48, form_factor='4-post-cabinet', width=19, starting_unit=1, desc_units=False, outer_width_mm=800, outer_height_mm=2286, outer_depth_mm=1200, mounting_depth_mm=1000, weight_kg=None, max_weight_kg=None, slug='', source='', unit_mm=44.45, openings=(), managers=()), devices=[], name='NR-01', power_budget_w=None), x_mm=4000, y_mm=2400, facing='north', group=None, role=None, status='planned', tenant='', tags=(), facility_id='', space=None, clearance=None, source_id='')
PlacedRack(rack=Rack(rack_type=RackType(model='Cabinet, 48U, 800 × 1200 mm', u_height=48, form_factor='4-post-cabinet', width=19, starting_unit=1, desc_units=False, outer_width_mm=800, outer_height_mm=2286, outer_depth_mm=1200, mounting_depth_mm=1000, weight_kg=None, max_weight_kg=None, slug='', source='', unit_mm=44.45, openings=(), managers=()), devices=[], name='MR-01', power_budget_w=None), x_mm=4800, y_mm=2400, facing='north', group=None, role=None, status='planned', tenant='', tags=(), facility_id='', space=None, clearance=None, source_id='')
PlacedRack(rack=Rack(rack_type=RackType(model='Cabinet, 48U, 800 × 1200 mm', u_height=48, form_factor='4-post-cabinet', width=19, starting_unit=1, desc_units=False, outer_width_mm=800, outer_height_mm=2286, outer_depth_mm=1200, mounting_depth_mm=1000, weight_kg=None, max_weight_kg=None, slug='', source='', unit_mm=44.45, openings=(), managers=()), devices=[], name='CR-03', power_budget_w=None), x_mm=5600, y_mm=2400, facing='north', group=None, role=None, status='planned', tenant='', tags=(), facility_id='', space=None, clearance=None, source_id='')
PlacedRack(rack=Rack(rack_type=RackType(model='Cabinet, 48U, 800 × 1200 mm', u_height=48, form_factor='4-post-cabinet', width=19, starting_unit=1, desc_units=False, outer_width_mm=800, outer_height_mm=2286, outer_depth_mm=1200, mounting_depth_mm=1000, weight_kg=None, max_weight_kg=None, slug='', source='', unit_mm=44.45, openings=(), managers=()), devices=[], name='CR-04', power_budget_w=None), x_mm=6400, y_mm=2400, facing='north', group=None, role=None, status='planned', tenant='', tags=(), facility_id='', space=None, clearance=None, source_id='')
PlacedRack(rack=Rack(rack_type=RackType(model='Cabinet, 48U, 800 × 1200 mm', u_height=48, form_factor='4-post-cabinet', width=19, starting_unit=1, desc_units=False, outer_width_mm=800, outer_height_mm=2286, outer_depth_mm=1200, mounting_depth_mm=1000, weight_kg=None, max_weight_kg=None, slug='', source='', unit_mm=44.45, openings=(), managers=()), devices=[], name='CR-05', power_budget_w=None), x_mm=2400, y_mm=4800, facing='south', group=None, role=None, status='planned', tenant='', tags=(), facility_id='', space=None, clearance=None, source_id='')
PlacedRack(rack=Rack(rack_type=RackType(model='Cabinet, 48U, 800 × 1200 mm', u_height=48, form_factor='4-post-cabinet', width=19, starting_unit=1, desc_units=False, outer_width_mm=800, outer_height_mm=2286, outer_depth_mm=1200, mounting_depth_mm=1000, weight_kg=None, max_weight_kg=None, slug='', source='', unit_mm=44.45, openings=(), managers=()), devices=[], name='CR-06', power_budget_w=None), x_mm=3200, y_mm=4800, facing='south', group=None, role=None, status='planned', tenant='', tags=(), facility_id='', space=None, clearance=None, source_id='')
PlacedRack(rack=Rack(rack_type=RackType(model='Cabinet, 48U, 800 × 1200 mm', u_height=48, form_factor='4-post-cabinet', width=19, starting_unit=1, desc_units=False, outer_width_mm=800, outer_height_mm=2286, outer_depth_mm=1200, mounting_depth_mm=1000, weight_kg=None, max_weight_kg=None, slug='', source='', unit_mm=44.45, openings=(), managers=()), devices=[], name='NR-02', power_budget_w=None), x_mm=4000, y_mm=4800, facing='south', group=None, role=None, status='planned', tenant='', tags=(), facility_id='', space=None, clearance=None, source_id='')
PlacedRack(rack=Rack(rack_type=RackType(model='Cabinet, 48U, 800 × 1200 mm', u_height=48, form_factor='4-post-cabinet', width=19, starting_unit=1, desc_units=False, outer_width_mm=800, outer_height_mm=2286, outer_depth_mm=1200, mounting_depth_mm=1000, weight_kg=None, max_weight_kg=None, slug='', source='', unit_mm=44.45, openings=(), managers=()), devices=[], name='SR-01', power_budget_w=None), x_mm=4800, y_mm=4800, facing='south', group=None, role=None, status='planned', tenant='', tags=(), facility_id='', space=None, clearance=None, source_id='')
PlacedRack(rack=Rack(rack_type=RackType(model='Cabinet, 48U, 800 × 1200 mm', u_height=48, form_factor='4-post-cabinet', width=19, starting_unit=1, desc_units=False, outer_width_mm=800, outer_height_mm=2286, outer_depth_mm=1200, mounting_depth_mm=1000, weight_kg=None, max_weight_kg=None, slug='', source='', unit_mm=44.45, openings=(), managers=()), devices=[], name='CR-07', power_budget_w=None), x_mm=5600, y_mm=4800, facing='south', group=None, role=None, status='planned', tenant='', tags=(), facility_id='', space=None, clearance=None, source_id='')
PlacedRack(rack=Rack(rack_type=RackType(model='Cabinet, 48U, 800 × 1200 mm', u_height=48, form_factor='4-post-cabinet', width=19, starting_unit=1, desc_units=False, outer_width_mm=800, outer_height_mm=2286, outer_depth_mm=1200, mounting_depth_mm=1000, weight_kg=None, max_weight_kg=None, slug='', source='', unit_mm=44.45, openings=(), managers=()), devices=[], name='CR-08', power_budget_w=None), x_mm=6400, y_mm=4800, facing='south', group=None, role=None, status='planned', tenant='', tags=(), facility_id='', space=None, clearance=None, source_id='')
>>> hall.pathways.append(Pathway("Cross", ((4400, 5400), (4400, 300)), 600))
```

The storage switches stand in the storage rack, SR-01. The in-band and out-of-band switches stand in
the management rack, MR-01. Each row below is a network, the two racks and the number of links, as
[the compute fabric](compute-fabric.md) and [the other three networks](other-networks.md) count
them:

```pycon
>>> links = []
>>> for n in range(1, 9):
...     name, nodes = f"CR-0{n}", 3 if n == 8 else 4
...     links += [("compute", name, network_rack, 4 * nodes) for network_rack in ("NR-01", "NR-02")]
...     links.append(("storage", name, "SR-01", 2 * nodes))
...     links.append(("in-band", name, "MR-01", 2 * nodes))
...     links.append(("out-of-band", name, "MR-01", nodes + 3))  # three PDUs in each rack
>>> links += [("compute", "MR-01", network_rack, 2) for network_rack in ("NR-01", "NR-02")]
>>> links += [("compute", "NR-01", "NR-02", 128)]  # leaf to spine, the half that crosses
>>> links += [("out-of-band", network_rack, "MR-01", 6 + 2) for network_rack in ("NR-01", "NR-02")]
>>> links += [("out-of-band", "SR-01", "MR-01", 4 + 2)]  # four switches and two PDUs
```

The rest never leave their rack: half of the compute fabric's leaf-to-spine cords, the storage
switches' links to each other and to the storage system, and the management rack's own.

```pycon
>>> in_rack = {"compute": 128, "storage": 48 + 16, "in-band": 2 * 5, "out-of-band": 2 + 5 + 2 + 2}
>>> for network, inside in in_rack.items():
...     between = sum(count for name, _, _, count in links if name == network)
...     print(f"{network}: {between} between racks + {inside} within = {between + inside}")
compute: 380 between racks + 128 within = 508
storage: 62 between racks + 64 within = 126
in-band: 62 between racks + 10 within = 72
out-of-band: 77 between racks + 11 within = 88
```

Those are the totals of the earlier pages. The storage system's own management ports, and the
in-band network's uplinks to the building, are left out because they depend on your choices.

## The lengths to stock

Few lengths make for a simple stock, and too few leave coils of slack in the cabinets. This guide
uses four: 3 m within a rack, and 5, 10 or 15 m between racks. Each routed length, with its 3 m of
slack, goes up to the next one:

```pycon
>>> from collections import Counter
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.routing import Cable, route_cables
>>> thickness_mm = {"compute": 3.0, "storage": 3.0, "in-band": 3.0, "out-of-band": 6.0}
>>> cables = [
...     Cable(f"{net} {a} to {b}", a, b, CableLine(net, thickness_mm[net], count), slack_m=3)
...     for net, a, b, count in links
... ]
>>> plan = route_cables(hall, cables)
>>> stock_m = (3, 5, 10, 15)
>>> need = Counter({(network, 3): inside for network, inside in in_rack.items()})
>>> for c in plan.cables:
...     length_m = next(s for s in stock_m if s >= c.length_m)
...     need[c.cable.line.label, length_m] += c.cable.line.count
>>> for (network, length_m), count in sorted(need.items()):
...     print(f"{network:12} {length_m:2} m {count:4}")
compute       3 m  128
compute      10 m  254
compute      15 m  126
in-band       3 m   10
in-band      10 m   32
in-band      15 m   30
out-of-band   3 m   11
out-of-band  10 m   36
out-of-band  15 m   41
storage       3 m   64
storage      10 m   30
storage      15 m   32
>>> round(max(c.length_m for c in plan.cables), 1), round(max(s.fill_pct for s in plan.segments), 1)
(12.4, 5.7)
```

Nothing needs the 5 m length here: the shortest route between two racks is already 8.1 m. The
longest is 12.4 m, from the farthest compute rack to the storage or management rack. The last number
is the fullest tray with all four networks in it, in percent. The cord thicknesses are this guide's
allowances, so check them against the cable you buy.

## Write the catalog

A catalog lists each assembly once, as a line of text that says what is on each end, the cable and
the length. [`cabling.catalog`](../../../reference/cabling/catalog.md) reads the lines, checks that
each can be made, and gives each a generic part number:

```pycon
>>> from ictdesign.cabling import catalog
>>> mpo = "MPO-12/APC/unpinned"
>>> lines = [
...     ("MPO-12/APC cord, OM4", f"{mpo} → {mpo}, OM4, {{}} m, type B", "compute storage", (3, 10, 15)),
...     ("QSFP28 passive DAC", "QSFP28 → QSFP28, dac-passive, {} m", "in-band", (3,)),
...     ("QSFP28 AOC", "QSFP28 → QSFP28, aoc, {} m", "in-band", (10, 15)),
...     ("RJ45 cord, Cat6", "RJ45 → RJ45, Cat6, {} m", "out-of-band", (3, 10, 15)),
... ]
>>> rows, wanted = [], []
>>> for name, line, networks, lengths_m in lines:
...     for length_m in lengths_m:
...         rows.append(f'[[sku]]\nname = "{name}, {length_m} m"\ntext = "{line.format(length_m)}"\n')
...         count = sum(need[network, length_m] for network in networks.split())
...         wanted.append((networks.replace(" ", ", "), count))
>>> sum(count for _, count in wanted) == need.total()  # every link has its cable
True
>>> heading = """
... [catalog]
... title = "Cable assemblies for one H100 scalable unit"
... revision = "A"
... date = "2026-12-25"
... notice = "© 2026 ictdesign.dev · CC BY 4.0"
... """
>>> cat = catalog.read(heading + "\n".join(rows))
>>> cat.problems
[]
>>> for a in cat.assemblies:
...     print(a.part_number)
MPO12AF-MPO12AF-OM4-3M-B
MPO12AF-MPO12AF-OM4-10M-B
MPO12AF-MPO12AF-OM4-15M-B
QSFP28-QSFP28-DAC-3M
QSFP28-QSFP28-AOC-10M
QSFP28-QSFP28-AOC-15M
RJ45-RJ45-C6-3M-A
RJ45-RJ45-C6-10M-A
RJ45-RJ45-C6-15M-A
```

A part number reads from left to right: the two ends, the cable, the length and the polarity. In
`MPO12AF-MPO12AF-OM4-10M-B`, each end is an MPO with 12 fibers, angled (A) and without pins (F, for
female), on OM4 fiber, 10 m long, with Type B polarity. The two transceivers have the pins, so the
cord must not. The copper cords end in A, for straight through.

These are generic numbers, not a manufacturer's. Give the lines or the sheets to your supplier and
ask for theirs, and check that the transceiver and switch vendor supports each one, above all the
DAC and AOC.

## The specification sheets

`spec_sheet` draws a sheet for an assembly. This is the cord that the cluster uses the most:

```pycon
>>> sheets = catalog.sheets(cat)
>>> cord = sheets[1]
```

<!-- output: cord as sheet-mpo.svg -->
![Specification sheet of the 10 m MPO-12/APC cord on OM4: the cord and both end faces, the position each fiber goes to, its construction, loss limits and part number](images/sheet-mpo.svg)

The table under the drawing is the polarity: position 1 at end A arrives at position 12 at end B,
and so on. The loss limits are the grades of the connector standards that the library carries, and
not NVIDIA's requirements for a link.

The 100 Gb/s cables of the in-band network, copper and optical:

```pycon
>>> dac = sheets[3]
```

<!-- output: dac as sheet-dac.svg -->
![Specification sheet of the 3 m QSFP28 passive copper cable, with its four lanes](images/sheet-dac.svg)

```pycon
>>> aoc = sheets[4]
```

<!-- output: aoc as sheet-aoc.svg -->
![Specification sheet of the 10 m QSFP28 active optical cable, with its four lanes](images/sheet-aoc.svg)

And the copper cord of the out-of-band network:

```pycon
>>> cat6 = sheets[6]
```

<!-- output: cat6 as sheet-cat6.svg -->
![Specification sheet of the 3 m RJ45 cord, Category 6](images/sheet-cat6.svg)

## What to order

Order spares with the cords, because one that arrives damaged shouldn't hold up a node. This guide
adds 5 % of each part number, and never fewer than two:

```pycon
>>> from math import ceil
>>> from ictdesign.draw import Drawing
>>> from ictdesign.draw.sheets import Column, Table
>>> columns = [
...     Column("Part number", 62),
...     Column("Assembly", 78),
...     Column("Network", 38),
...     Column("Links", 16, "end"),
...     Column("Spare", 16, "end"),
...     Column("Order", 16, "end"),
... ]
>>> schedule = Table("Cable assemblies for one H100 scalable unit", columns, size=2.6)
>>> for a, (network, count) in zip(cat.assemblies, wanted, strict=True):
...     spare = max(2, ceil(count * 0.05))
...     schedule.rows.append(
...         (a.part_number, a.name, network, str(count), str(spare), str(count + spare))
...     )
>>> total = sum(int(row[5]) for row in schedule.rows)
>>> schedule.notes = [f"{total} assemblies in all.", cat.notice]
>>> d = Drawing(title=schedule.title, units="mm").add(*schedule.draw(12, 12))
```

<!-- output: d as cable-order.svg -->
![The order: nine part numbers with the network each serves, the links it covers, its spares and how many to order](images/cable-order.svg)

`schedule.csv()` gives the same rows for a spreadsheet.

## The whole catalog

The order and the nine sheets together make one PDF of ten pages, ready to send:

```pycon
>>> from ictdesign.draw.pdf import pdf_pages
>>> order = Drawing(view=(0, 0, 279.4, 215.9), title=schedule.title, units="mm")
>>> _ = order.add(*schedule.draw(26, 20))
>>> pages = [order, *sheets]
>>> book = pdf_pages(pages, title=cat.title, author="ictdesign.dev", subject=cat.notice, invariant=True)
```

<!-- output: book as files/h100-su-cable-catalog.pdf -->
[Download the catalog (PDF, ten pages)](files/h100-su-cable-catalog.pdf)

To make a catalog of your own, change the lines or the stocked lengths above and run the page again,
or see [Make a cable assembly catalog](../../../howto/catalog.md). `catalog.write` also writes the
index as CSV and HTML and each sheet as an SVG. The next page [grows the cluster](scaling.md) to
four SUs, where trunks replace many of these cords.

## Sources

The counts are those of the earlier pages, with their sources. The transceivers' connectors are rows
of [`transceivers.toml`](../../../reference/data/transceivers.md), and the loss grades are those of
IEC 61753-1. The stocked lengths, the 3 m limit for passive copper, the spares and where the
switches of the other three networks stand are this guide's own.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
