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
>>> rules = example().ruleset()
>>> ask = hall.request(rules)
>>> plan = fit_pods(Room.of(ask["room"]), Spacing.of(rules), ask["racks"]).best
>>> placed = plan.place(ask["room"], ask["rack"])
>>> laid = cabling(plan, placed, ask["cables"], slack_mm=ask["slack_mm"])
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
>>> [(x.longest_run_m, x.quantity) for x in bill.lines if x.listed_by == "not covered"]
[(15.464, 864), (15.494, 864), (16.094, 864), (17.894, 864), (18.494, 864), (19.094, 864)]
```

Add a longer stock length, or plan for shorter runs. An assembly with no stock lengths is listed by its
routed lengths, and `notes` says so.

## Add it up

```pycon
>>> bill.total("assembly"), bill.total("listed_by")
({'MPO cord': 55296, 'MPO trunk': 768}, {'stock': 50880, 'not covered': 5184})
```

In a hall with [several fabrics](fabric-maps.md), each line names its fabric, and `total("fabric")` adds
them up. For one scenario, keep its fabrics first: `cable_bill(laid.on("Production", "OOBM"), ...)`.

## From the command line

`ictutils hall-plan hall.toml -o layouts` lists the cables to buy for the best layout, and writes every line
to `layout-1-bom.csv`. The quantities are what the routes need, with no spares: add your own.
