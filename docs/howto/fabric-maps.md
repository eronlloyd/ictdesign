---
index: 129
group: "Spaces and data halls"
summary: "lay the cables of several networks over one hall, keep each in a file that halls share, turn them on and off in scenarios, and see which one fills a tray."
---

# Lay several fabrics over one hall

A data hall carries more than one network, or **fabric**: production, storage, and out-of-band
management (OOBM). They share the trays, so a tray that is fine for one may be too full with all of
them. [`planning.floor.fabrics`](../reference/planning/floor/fabrics.md) turns fabrics on and off over
one [hall plan](plan-a-hall.md) and compares what they do to the trays.

## Put a fabric in a file of its own

A **fabric map** says what every rack of one kind sends to another: how many cables, which assembly, and
whether they stay in an SU, a pod or the hall. Several halls can use the same map. This one is made up:

```pycon
>>> from pathlib import Path
>>> from tempfile import mkdtemp
>>> from ictdesign.planning.floor.hall_file import load, write_example
>>> # Write the example hall, and a map of its management network
>>> folder = Path(mkdtemp())
>>> hall_file, _ = write_example(folder)
>>> _ = (folder / "oobm.toml").write_text("""
... format = "ictdesign.fabric-map"
... schema = 1
... name = "OOBM"
...
... [[assembly]]
... name = "Patch cord"
... build = "8P8C -> 8P8C, Cat6A, 30 m"
...
... [[cable]]
... assembly = "Patch cord"
... a = "GPU*"
... b = "NET"
... quantity = 30
... within = "su"
... """)
```

## Name the fabrics and the scenarios

The hall's file lists its maps, and gives each cable of its own a fabric. A **scenario** is a name for some
fabrics turned on together:

```pycon
>>> # Add the map to the hall's file
>>> text = hall_file.read_text()
>>> text = text.replace('rules = "rules.toml"', 'rules = "rules.toml"\nfabric_maps = ["oobm.toml"]')
>>> text = text.replace("[[cable]]", '[[cable]]\nfabric = "Production"')
>>> _ = hall_file.write_text(
...     text
...     + """
... [[cable]]
... fabric = "Storage"
... assembly = "MPO trunk"
... a = "NET"
... b = "MDA-A-*"
... quantity = 20
... within = "hall"
... in_turn = true
... tray_tier = 2
...
... [[scenario]]
... name = "Day one"
... fabrics = ["Production", "OOBM"]
... """
... )
>>> # Three networks, in two scenarios
>>> hall = load(hall_file)
>>> hall.fabrics()
('Production', 'Storage', 'OOBM')
>>> [s.name for s in hall.scenarios()]
['Day one', 'All fabrics']
```

All fabrics together is always compared too, since it is the worst case. A map that names a kind of rack
the hall doesn't have is refused, with the fabric and the rack.

## Compare the scenarios on one plan

Here is the plan with the most [pods](pods-and-trays.md), with every fabric's cables laid:

```pycon
>>> from ictdesign.planning.floor.fabrics import compare
>>> from ictdesign.planning.floor.pod_cables import cabling
>>> from ictdesign.planning.floor.pod_fit import fit_pods
>>> from ictdesign.planning.floor.rows import Room, Spacing
>>> # Lay out the hall, then route the cables
>>> ask = hall.request()
>>> plan = fit_pods(Room.of(ask["room"]), Spacing.of(ask["rules"]), ask["racks"]).best
>>> laid = cabling(plan, plan.place(ask["room"], ask["rack"]), ask["cables"])
>>> # How full the trays are in each scenario
>>> for x in compare(laid, hall.scenarios(), ask["rules"]):
...     print(
...         f"{x.scenario.name}: {x.cables:,} cables, {x.tray} {x.fill_pct} % full, keeps the "
...         f"limit: {x.keeps}, adds most: {x.adds_most}"
...     )
Day one: 63,744 cables, Row 12 tray 23.59 % full, keeps the limit: True, adds most: Production
All fabrics: 65,024 cables, Row 13 tray 80.53 % full, keeps the limit: False, adds most: Storage
```

A cable keeps its way whatever else is on, so the only thing that changes is the fabrics. The limit is the
lower of the standard's and the [rule file's](layout-rules.md).

## Draw a scenario

`on` keeps some of the fabrics, and `add_fabrics` draws each on a layer of its own. A fabric keeps its
color and its place in the tray in every scenario, over the color that says how full the tray is:

```pycon
>>> from ictdesign.planning.floor.fabrics import add_fabrics
>>> from ictdesign.planning.floor.pod_cables import add_fills
>>> from ictdesign.spaces.floor_plan import floor_plan
>>> # Show the fills, and the networks, on the plan
>>> d = add_fills(floor_plan(laid.layout, clearances=False, problems=False), laid)
>>> d = add_fabrics(d, laid, "All fabrics")
```

<!-- output: d as fabric-maps.svg -->
![The example hall with colored strips along its trays: production in purple and storage in orange along every row and both corridors, out-of-band management in teal within the rows. The trays that lead to MDA A are red, for over the limit](images/fabric-maps.svg)

## Plan for a scenario

The [search](plan-a-hall.md) plans for all the fabrics, unless the hall's file names a scenario:

```toml
[search]
scenario = "Day one"
```

`ictutils hall-plan hall.toml -o layouts` then lists the scenarios side by side for the best layout, draws
the one it planned for, and writes `layout-1-cables.csv`: every cable with its fabric, its assembly, the
cabinets it joins and its length. When no layout, or a smaller one, keeps the tray limit, it says which
fabric adds most to the fullest tray, with the fill and the limit.

[Count the cables to buy for a hall](cable-bom.md) adds the same cables up by fabric and stock length.
