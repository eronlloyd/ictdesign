---
index: 154
group: "Spaces and data halls"
summary: "a planned hall's cabinets, trays, supports and cables counted in one list with your own prices, and its pods, rows and cabinets as files that NetBox's import reads."
---

# Count a planned hall and load it into NetBox

The hall is planned. Now someone has to order it, and someone has to record it. This recipe counts what the
layout takes, puts your own prices on it, and writes the pods, rows and cabinets as files that NetBox
imports. It starts from the files that [`ictutils hall-plan`](plan-a-hall.md) writes: a layout, and its bill
of cables.

To follow along, make those two files from the example hall, with stock lengths for its cords and trunks:

```pycon
>>> import csv
>>> from pathlib import Path
>>> from ictdesign.planning.floor.cable_bom import cable_bill
>>> from ictdesign.planning.floor.hall_file import example, example_texts, loads
>>> from ictdesign.planning.floor.pod_cables import cabling
>>> from ictdesign.planning.floor.pod_fit import fit_pods
>>> from ictdesign.planning.floor.rows import Room, Spacing
>>> from ictdesign.serialize import dumps
>>> # The example hall, with cables in stock lengths
>>> text = example_texts()[0]
>>> for od in ("3.0", "10.7"):
...     text = text.replace(f"od_mm = {od}", f"od_mm = {od}\nlengths_m = [5, 10, 20, 40]")
>>> # Lay it out, and count its cables
>>> hall, rules = loads(text), example().ruleset()
>>> ask = hall.request(rules)
>>> plan = fit_pods(Room.of(ask["room"]), Spacing.of(rules), ask["racks"]).best
>>> layout = plan.place(ask["room"], ask["rack"])
>>> bill = cable_bill(cabling(plan, layout, ask["cables"]), hall.stock_lengths())
>>> # Save the layout and the count
>>> _ = Path("layout-1.json").write_text(dumps(layout), encoding="utf-8")
>>> with open("layout-1-bom.csv", "w", newline="", encoding="utf-8") as f:
...     csv.writer(f).writerows(bill.rows())
```

## Count it

```console
$ ictutils hall-bom layout-1.json --cables layout-1-bom.csv -o quantities.csv
Section         Quantity  Unit  Part                                     For
--------------  --------  ----  ---------------------------------------  -------------
Cabinets        320       each  generic-cabinet-42u-600x1070             Scalable unit
Cabinets        32        each  generic-cabinet-42u-600x1070             Network
Cabinets        16        each  generic-cabinet-42u-600x1070             MDA
Pathway pieces  44        each  generic:basket-30x6-straight
Pathway pieces  100       each  generic:basket-24x6-straight
Pathway pieces  368       each  generic:basket-24x6-waterfall
Accessories     556       each  generic:hold-down-clip
Accessories     644       each  generic:basket-splice-kit
Accessories     240.2     m     generic:strut-41x41-12ga-slotted
Accessories     774.2     m     generic:rod-3-8
Accessories     11.9      m     generic:strut-41x41-12ga-double-slotted
Hardware        120       each  generic:basket-field-bend-kit
Hardware        736       each  generic:waterfall-bolt
Hardware        556       each  generic:beam-clamp-3-8
Hardware        1,112     each  generic:hex-nut-3-8
Hardware        1,112     each  generic:square-washer-3-8
Cables          25,056    each  MPO cord, 5 m
Cables          17,568    each  MPO cord, 10 m
Cables          12,672    each  MPO cord, 20 m
Cables          120       each  MPO trunk, 10 m
Cables          264       each  MPO trunk, 20 m
Cables          384       each  MPO trunk, 40 m
Written: quantities.csv
```

A planned tray has a size and no maker, so its pieces are named by both, `generic:basket-24x6-straight`, and
every tray of that size is in one line. A straight section is counted for each turn, tee and cross that is
cut from one in the field. A cable that no stock length reaches has a line of its own, *not covered*, so it
can't pass for one you can buy.

Cameras, access points and lights aren't in this list. For those on the best layout, with their poles and
supports, run `ictutils hall-plan` with `--model`: it writes a parts list of its own beside the building
model, `layout-1-parts.csv`. That list has the trays again, under slightly different part names, so don't add
the two together.

The same list in Python, as a schedule for a sheet:

```pycon
>>> from ictdesign.planning.floor.quantities import quantities
>>> # Everything to buy, on one drawing
>>> q = quantities(layout, bill)
>>> d = q.drawing(title="Hall 1 quantities")
```

<!-- output: d as hall-quantities.svg -->
![A table headed Hall 1 quantities with a heading for cabinets, pathway pieces, accessories, hardware and cables, and for each part its quantity, unit, name, description and use](images/hall-quantities.svg)

Three things to know before you order from it:

- Nothing is added for spares or waste.
- The clips, bolts and splice kits are typical counts. Confirm them against the tray you buy.
- What is on the layout but not counted, such as aisle containment or a raised floor, is named in a note
  under the list.

`share=True` hangs trays that line up from [one trapeze](../reference/pathways/trapezes.md).

## Put your prices on it

The library has no prices. Keep a list of your own, a CSV with one line for each part, named as the
quantities name it:

```pycon
>>> # Your own prices, in a file (these are made up)
>>> _ = Path("prices.csv").write_text(
...     """part,unit,unit_price,currency,date
... generic-cabinet-42u-600x1070,each,1000.00,USD,2026-12-01
... generic:basket-24x6-straight,each,100.00,USD,2026-12-01
... generic:basket-30x6-straight,each,120.00,USD,2026-12-01
... "MPO cord, 5 m",each,20.00,USD,2026-12-01
... """,
...     encoding="utf-8",
... )
```

These prices are made up. With `--prices` the list has one line for each part, and a total that says it is
not the whole when a part has no price:

```console
$ ictutils hall-bom layout-1.json --cables layout-1-bom.csv --prices prices.csv -o budget.csv
Part                                     Quantity  Unit  Unit price  Amount      Currency
---------------------------------------  --------  ----  ----------  ----------  --------
generic-cabinet-42u-600x1070             368       each  1,000.00    368,000.00  USD
generic:basket-30x6-straight             44        each  120.00      5,280.00    USD
generic:basket-24x6-straight             100       each  100.00      10,000.00   USD
generic:basket-24x6-waterfall            368       each
generic:hold-down-clip                   556       each
generic:basket-splice-kit                644       each
generic:strut-41x41-12ga-slotted         240.2     m
generic:rod-3-8                          774.2     m
generic:strut-41x41-12ga-double-slotted  11.9      m
generic:basket-field-bend-kit            120       each
generic:waterfall-bolt                   736       each
generic:beam-clamp-3-8                   556       each
generic:hex-nut-3-8                      1,112     each
generic:square-washer-3-8                1,112     each
MPO cord, 5 m                            25,056    each  20.00       501,120.00  USD
MPO cord, 10 m                           17,568    each
MPO cord, 20 m                           12,672    each
MPO trunk, 10 m                          120       each
MPO trunk, 20 m                          264       each
MPO trunk, 40 m                          384       each
Total: 884,400.00 USD, without the parts that have no price
Note: 16 parts with no price in the list: generic:basket-24x6-waterfall; generic:hold-down-clip; generic:basket-splice-kit; generic:strut-41x41-12ga-slotted; generic:rod-3-8; generic:strut-41x41-12ga-double-slotted; generic:basket-field-bend-kit; generic:waterfall-bolt; generic:beam-clamp-3-8; generic:hex-nut-3-8; generic:square-washer-3-8; MPO cord, 10 m; MPO cord, 20 m; MPO trunk, 10 m; MPO trunk, 20 m; MPO trunk, 40 m.
Written: budget.csv
```

## Load it into NetBox

`ictutils hall-netbox` writes one CSV for each kind of object, numbered in the order NetBox needs them. The
site has to be there first; `--site` is its slug.

```console
$ ictutils hall-netbox layout-1.json --site hq -o netbox
Import in this order  Objects
--------------------  -------
1-custom-fields.csv   8
2-manufacturers.csv   1
3-locations.csv       11
4-rack-roles.csv      3
5-rack-groups.csv     24
6-rack-types.csv      1
7-racks.csv           368
The site hq has to be in NetBox first.
Written in netbox
```

In NetBox, open each kind's list, choose *Import*, and paste or upload its file. What becomes what:

| In the hall | In NetBox |
|---|---|
| The hall, or its story and the room in it | A location in the site |
| A pod or an MDA | A location inside the hall |
| A row | A rack group. NetBox keeps one list of these for all sites, so the hall's name comes first: *Hall 1 Row 13* |
| A cabinet | A rack, planned, in its pod, row and role, with its rack type |
| Where a cabinet stands and which way it faces | Custom fields `plan_x_mm`, `plan_y_mm` and `facing`. The first file defines them |
| The id of a pod, an MDA, a row or a cabinet | Custom field `part_id`, [the same id as in every other output](#find-a-part-in-every-output) |

The files find other objects by slug (`location.slug`), so *Pod 1* in two halls is never mixed up:

```pycon
>>> from ictdesign.planning.floor.hall_netbox import hall_netbox, import_tables
>>> # The tables to import, in order
>>> tables = import_tables(hall_netbox(layout, "hq"))
>>> for row in tables["7-racks.csv"][:2]:
...     print(row[:6])
('site.slug', 'location.slug', 'group.slug', 'name', 'status', 'role.slug')
('hq', 'hall-1-mda-a', 'hall-1-row-13', 'MDA-A-01', 'planned', 'mda')
```

[`spaces.netbox.from_netbox`](../reference/spaces/netbox.md) reads the objects back as a layout.

## Find a part in every output

Someone points at a cabinet on the plan and asks which rack in NetBox it is. Each part has one id, made from
its name, and every output writes it:

| Output | Where the id is |
|---|---|
| A [floor plan](floor-plan.md) or any other SVG | `data-id` on the part |
| [The IFC model](hall-ifc.md) | The property `Id` of `ICT_Id`. The GlobalId is made from the same id, but can't be read back into it |
| A sheet set's PDF | The map of its parts inside the file, with each part's id, page and place. A copy made with `pdf(parts=False)` has none |
| NetBox | The custom field `part_id` |
| The list of parts | Its first column |

The bill at the top of this page has one line for all the parts of a kind.
[`part_list`](../reference/planning/floor/part_list.md) has the same bill part by part, so you can see what
each support is made of:

```pycon
>>> from ictdesign.planning.floor.part_list import check_ids, ids_in, part_list
>>> parts = part_list(layout)
>>> # What one support of a tray takes
>>> for x in parts:
...     if x.id == "pathway:Row 1 tray:1:support:1":
...         print(x.quantity, x.unit, x.part)
2 each generic:hold-down-clip
0.8636 m generic:strut-41x41-12ga-slotted
2.7826 m generic:rod-3-8
2 each generic:beam-clamp-3-8
4 each generic:hex-nut-3-8
4 each generic:square-washer-3-8
```

`ictutils hall-bom layout-1.json --parts parts.csv` writes that list as a CSV, beside the bill.
Cables aren't in that list, as the layout doesn't hold them one by one.

To check that two files are from the same issue of a design, compare their ids.
[`check_ids`](../reference/planning/floor/part_list.md) has a problem for each id of one that the other
doesn't know:

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.spaces.floor import floor_plan
>>> # Everything on the plan and in the NetBox files is in the building model
>>> model = ids_in(ifc_model(layout))
>>> check_ids(ids_in(floor_plan(layout)), model)
[]
>>> check_ids(ids_in(hall_netbox(layout, "hq")), model)
[]
>>> # A cabinet of another issue isn't
>>> check_ids(["rack:P99-NET"], model)[0].message
'rack:P99-NET is not a part of this design: make the two from the same issue of it.'
```

- **An id lasts as long as the name.** Rename a cabinet and it has another id. One with no name is known by
  its place, so it gets another id when it moves.
- **Two halls may share an id.** Both may have a `rack:MDA-A-01`: in NetBox its location says which hall it
  is in, and [an IFC file beside a building](hall-ifc.md#globalids-that-last) gives each its own GlobalId.

## A second hall

The next hall of the building shares its story, rack types and roles with the first. Name each hall that is
already imported with `--after`, and what they share is left out. Two rooms of one building have names of
their own. When two halls have one name, `ictutils` stops and says so.

```pycon
>>> from dataclasses import replace
>>> # The same layout in a second hall
>>> room = replace(ask["room"], floor=replace(ask["room"].floor, name="Hall 2"))
>>> _ = Path("hall-2.json").write_text(dumps(plan.place(room, ask["rack"])), encoding="utf-8")
```

```console
$ ictutils hall-netbox hall-2.json --site hq --after layout-1.json -o netbox-2
Import in this order  Objects
--------------------  -------
3-locations.csv       11
5-rack-groups.csv     24
7-racks.csv           368
The site hq has to be in NetBox first.
Written in netbox-2
```

## What it doesn't do

- It doesn't talk to a NetBox server, and it only adds. To change what you imported, export the objects from
  NetBox with their ids and edit those.
- NetBox has no object for a cable tray, so trays stay in the layout. Cables need ports to end on, and a
  planned cabinet has no devices yet.
- The files were imported into NetBox 4.7.8, from made-up halls. Try them on a test server first.

The functions are in [`planning.floor.quantities`](../reference/planning/floor/quantities.md),
[`planning.floor.part_list`](../reference/planning/floor/part_list.md) and
[`planning.floor.hall_netbox`](../reference/planning/floor/hall_netbox.md), and the prices in
[`parts.prices`](../reference/parts/prices.md).
