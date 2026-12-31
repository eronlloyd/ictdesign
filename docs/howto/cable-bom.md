---
index: 132
group: "Spaces and data halls"
summary: "turn a hall plan's routed cables into a bill of materials: how many of each assembly in each stock length, by fabric, with the runs no stock length reaches."
---

# Count the cables to buy for a hall

Preterminated cables come in fixed lengths. Once a [hall is planned](plan-a-hall.md), each cable's route is
known, so [`planning.floor.cable_bom`](../reference/planning/floor/cable_bom.md) can pick the shortest stock
length that reaches, and count how many of each to buy.

## Give the stock lengths

Each assembly in the hall's file can list the lengths it comes in. These are made up: put your maker's in
their place.

```pycon
>>> from ictdesign.planning.floor.hall_file import example, example_texts, loads
>>> # Give each cable its stock lengths in the hall's file
>>> text = example_texts()[0]
>>> text = text.replace("od_mm = 3.0", "od_mm = 3.0\nlengths_m = [5, 10, 15]")
>>> text = text.replace("od_mm = 10.7", "od_mm = 10.7\nlengths_m = [10, 20, 30, 40]")
>>> text = text.replace("[search]", "[search]\nslack_mm = 500")
>>> hall = loads(text)
>>> hall.stock_lengths()
{'MPO cord': (5, 10, 15), 'MPO trunk': (10, 20, 30, 40)}
```

`slack_mm` is the slack left at each end of every cable. It counts in the length, as do both drops from the
tray to the cabinets.

## Make the bill

```pycon
>>> from ictdesign.planning.floor.cable_bom import cable_bill
>>> from ictdesign.planning.floor.pod_cables import cabling
>>> from ictdesign.planning.floor.pod_fit import fit_pods
>>> from ictdesign.planning.floor.rows import Room, Spacing
>>> # Plan the hall, then route its cables with slack
>>> rules = example().ruleset()
>>> ask = hall.request(rules)
>>> plan = fit_pods(Room.of(ask["room"]), Spacing.of(rules), ask["racks"]).best
>>> placed = plan.place(ask["room"], ask["rack"])
>>> laid = cabling(plan, placed, ask["cables"], slack_mm=ask["slack_mm"])
>>> # Round every run up to a stock length
>>> bill = cable_bill(laid, hall.stock_lengths())
>>> for line in bill.summary():
...     print(line)
18,432 × MPO cord: stock length 5 m, for runs of 3.5 m to 4.7 m
20,160 × MPO cord: stock length 10 m, for runs of 5.3 m to 9.7 m
11,520 × MPO cord: stock length 15 m, for runs of 10.1 m to 14.9 m
5,184 × MPO cord: not covered: runs of 15.5 m to 19.1 m, longer than any stock length
96 × MPO trunk: stock length 10 m, for runs of 8.5 m to 9.7 m
288 × MPO trunk: stock length 20 m, for runs of 10.3 m to 16.7 m
384 × MPO trunk: stock length 40 m, for runs of 30.1 m to 38.4 m
```

The last cords are longer than any stock length given. The bill never leaves such cables out, and never
cuts them short. `lines` has each length they need:

```pycon
>>> # Runs longer than the longest stock cable
>>> [(x.longest_run_m, x.quantity) for x in bill.lines if x.listed_by == "not covered"]
[(15.464, 864), (15.494, 864), (16.094, 864), (17.894, 864), (18.494, 864), (19.094, 864)]
```

Add a longer stock length, or plan for shorter runs. An assembly with no stock lengths is listed by its
routed lengths, and `notes` says so.

## Add it up

```pycon
>>> # The same total, by assembly and by who lists it
>>> bill.total("assembly"), bill.total("listed_by")
({'MPO cord': 55296, 'MPO trunk': 768}, {'stock': 50880, 'not covered': 5184})
```

In a hall with [several fabrics](fabric-maps.md), each line names its fabric, and `total("fabric")` adds
them up. For one scenario, keep its fabrics first: `cable_bill(laid.on("Production", "OOBM"), ...)`.

## Compare products you can buy

The hall's file gives a cable a line and some lengths. A
[`cabling.products`](../reference/cabling/products.md) product adds what you know from a data sheet and a
quote: the real diameter, and a part number and price for each length. The library has no prices, and those
here are made up.

[`planning.floor.cable_products`](../reference/planning/floor/cable_products.md) lays each set of products in
the same trays, along the same routes, so only the cables differ:

```pycon
>>> from ictdesign.cabling.products import CableProduct, SoldLength
>>> from ictdesign.planning.floor.cable_products import compare_products
>>> # Two trunks to choose from, each with a price for every length
>>> def trunk(name, od_mm, prices):
...     sold = tuple(SoldLength(m, price=p, priced_on="2026-12-01") for m, p in prices.items())
...     return CableProduct(name, "MPO-12/APC/unpinned -> MPO-12/APC/unpinned, OS2, 60 m", sold, od_mm)
>>> slim = trunk("Slim trunk", 8.0, {20: 210, 40: 330})
>>> armored = trunk("Armored trunk", 14.0, {20: 260, 30: 340})
>>> options = {"Slim": {"MPO trunk": slim}, "Armored": {"MPO trunk": armored}}
>>> for x in compare_products(hall, laid, options, rules=rules):
...     left_out = sum(line.quantity for line in x.not_covered)
...     print(
...         f"{x.name}: {x.at.fill_pct:.1f} % full at most, {left_out} not covered, {x.priced.totals}"
...     )
Slim: 19.7 % full at most, 5184 not covered, {'USD': Decimal('207360.00')}
Armored: 38.2 % full at most, 5568 not covered, {'USD': Decimal('99840.00')}
```

The total counts only what has a price, so the armored trunk isn't the cheaper one here: no armored length
reaches 384 of the trunks, so the total leaves them out. `priced.problems` names each line that has no
price. The other 5,184 are the cords from above, which neither option changes.

The trays stay as they were planned. If thicker cables overfill them, `keeps` is false. Then give
`with_products(hall, ...)` to a new search, which can choose other trays or another layout.

## Print the assembly schedule

The bill counts; a schedule also says what each assembly is.
[`planning.floor.assembly_schedule`](../reference/planning/floor/assembly_schedule.md) gives every assembly
a row, under its fabric: a drawing, the [line that makes it again](../reference/cabling/build.md), whether
it is simplex, duplex or multifiber, its diameter, and the bill's counts by stock length.

```pycon
>>> from ictdesign.planning.floor.assembly_schedule import schedule_pages
>>> # The first page of the schedule
>>> d = schedule_pages(hall, laid)[0]
```

<!-- output: d as cable-assembly-schedule.svg -->
![The schedule's sheet: the cord and the trunk drawn with their plugs and coil, their fibers, diameter and library line, and how many of each stock length, the runs no length reaches in orange](images/cable-assembly-schedule.svg)

What isn't known stands out: a diameter that is only typical of the cable's type, an assembly with no stock
lengths, and runs that none reaches. Each fabric starts its own sheet, and a long one goes on to the next.

## From the command line

`ictutils hall-plan hall.toml -o layouts` lists the cables to buy for the best layout, and writes every line
to `layout-1-bom.csv`. `--assemblies` also writes the schedule, as `layout-1-assemblies.pdf`. The quantities are what the routes need, with no spares: add your own.
