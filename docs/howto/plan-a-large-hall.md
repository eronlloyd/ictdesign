---
index: 413
group: "Spaces and data halls"
summary: "a large GB200 hall of 12-unit pods from its two files: how many pods fit around 40 columns, how full the trays are, and what moving both MDAs into the first pod does to them."
---

# Plan a large GB200 hall

The other hall guides use a small hall, so that every step is quick to follow. This one plans a large one:
112 by 63 m, with 40 columns, and pods of 12 scalable units (SUs). Laid out by hand on four main corridors, the
hall held 18 pods. Here the library lays it out from two files, then shows why both MDAs shouldn't stand in the
first pod.

The room, the doors and the cable counts are made up. Put your own in before you rely on any of it.

## Describe the hall

An SU has eight GB200 cabinets, a leaf rack and a spine rack. A pod has 12 of them, and shares eight core racks and
four Ethernet racks. [Plan a hall from one command](plan-a-hall.md) explains every table of the file:

```pycon
>>> from pathlib import Path
>>> from ictdesign.planning.floor.hall_file import load, write_example
>>> # The example's rules are the start of this hall's
>>> files = write_example("sample")
>>> # 40 columns, in five lines of eight
>>> xs = [7830, 21660, 35490, 49320, 63150, 76980, 90810, 104640]
>>> ys = [9273, 20869, 30616, 42212, 53808]
>>> columns = "".join(
...     f'  {{name = "{"ABCDE"[j]}{i + 1}", x_mm = {x}, y_mm = {y}, width_mm = 600, depth_mm = 600}},\n'
...     for j, y in enumerate(ys)
...     for i, x in enumerate(xs)
... )
>>> # Three doors on the west wall and three on the east
>>> doors = "".join(
...     f'  {{name = "Door {n + 1}", x_mm = {x}, y_mm = {y}, width_mm = 100, depth_mm = 1828}},\n'
...     for n, (y, x) in enumerate((y, x) for y in (818, 27728, 60434) for x in (0, 112370))
... )
>>> _ = Path("sample/big-hall.toml").write_text(f"""
... format = "ictdesign.hall-layout"
... schema = 1
... name = "Large GB200 hall"
... rules = "big-rules.toml"
... cabinet = "generic-cabinet-42u-600x1070"
...
... [room]
... length_mm = 112470
... width_mm = 63081
... ceiling_mm = 5000
... column = [
... {columns}]
... door = [
... {doors}]
...
... [pods]
... su = ["SPINE", "LEAF", "GPU1", "GPU2", "GPU3", "GPU4", "GPU5", "GPU6", "GPU7", "GPU8"]
... sus = 12
... network = {{CORE = 8, ETH = 4}}
... mda = 16
... mdas = 2
...
... [[assembly]]
... name = "MPO cord"
... build = "MPO-12/APC/unpinned -> MPO-12/APC/unpinned, OS2, 50 m"
... od_mm = 3.0
...
... [[assembly]]
... name = "Cat 6 cord"
... build = "RJ45 -> RJ45, CAT6, 10 m"
... od_mm = 7.55
...
... [[assembly]]
... name = "144F trunk"
... build = "MPO-12/APC/unpinned -> MPO-12/APC/unpinned, OS2, 120 m"
... od_mm = 10.7
...
... # The compute fabric, on the first tray tier
... [[cable]]
... assembly = "MPO cord"
... a = "GPU*"
... b = "LEAF"
... quantity = 72
... within = "su"
...
... [[cable]]
... assembly = "MPO cord"
... a = "LEAF"
... b = "SPINE"
... quantity = 576
... within = "su"
...
... [[cable]]
... assembly = "MPO cord"
... a = "SPINE"
... b = "CORE"
... quantity = 72
...
... # The front end, the management cords and the trunks, on the second
... [[cable]]
... assembly = "MPO cord"
... a = "GPU*"
... b = "ETH"
... quantity = 72
... in_turn = true
... tray_tier = 2
...
... [[cable]]
... assembly = "Cat 6 cord"
... a = "GPU*"
... b = "LEAF"
... quantity = 18
... within = "su"
... tray_tier = 2
...
... [[cable]]
... assembly = "144F trunk"
... a = "ETH"
... b = "MDA-A-*"
... quantity = 12
... within = "hall"
... in_turn = true
... tray_tier = 2
...
... [[cable]]
... assembly = "144F trunk"
... a = "ETH"
... b = "MDA-B-*"
... quantity = 12
... within = "hall"
... in_turn = true
... tray_tier = 2
...
... [search]
... rows_along = "x"
... """)
```

Its [rule file](layout-rules.md) extends the example's. Rows hold 20 cabinets at most, two SUs, and the longest walk to
a door may be 76.2 m. That is a code limit for some buildings, so ask the architect for yours:

```pycon
>>> _ = Path("sample/big-rules.toml").write_text("""
... format = "ictdesign.layout-rules"
... schema = 1
... extends = "rules.toml"
... name = "Large GB200 hall"
...
... [[setting]]
... id = "row-max"
... value = 20
...
... [[limit]]
... id = "walk"
... at_most = 76.2
... """)
>>> hall = load("sample/big-hall.toml")
>>> len(hall.room.column), hall.pods.sus
(40, 12)
```

## See how many pods fit

[`fit_pods`](../reference/planning/floor/pod_fit.md) finds the most pods in a second or two, and
[`cabling`](../reference/planning/floor/pod_cables.md) lays their cables in the trays:

```pycon
>>> from ictdesign.planning.floor.pod_cables import cabling
>>> from ictdesign.planning.floor.pod_fit import fit_pods
>>> from ictdesign.planning.floor.rows import Room, Spacing
>>> # The plan with the most pods, and its cables
>>> def lay(hall):
...     ask = hall.request()
...     room, sizes = Room.of(ask["room"]), Spacing.of(ask["rules"])
...     plan = fit_pods(room, sizes, ask["racks"], ask["trays"]).best
...     return cabling(plan, plan.place(ask["room"], ask["rack"]), ask["cables"])
>>> # The stretch of tray that is nearest its limit
>>> def fullest(laid):
...     return max((s.fill for s in laid.stretches()), key=lambda f: f.fill_pct)
>>> big = lay(hall)
>>> len(big.plan.pods)
19
>>> worst = fullest(big)
>>> worst.pathway, worst.fill_pct, worst.limit_pct
('Row 86 tray', 49.94, 50.0)
```

That is one pod more than by hand, with every cabinet clear of the columns, but one tray is right at its limit.

```pycon
>>> from ictdesign.planning.floor.pod_cables import add_fills
>>> from ictdesign.spaces.floor_plan import floor_plan
>>> # Draw the trays by how full they are, with no cabinets but the MDAs'
>>> def draw(laid):
...     mdas = [r for r in laid.layout.racks if "MDA" in (r.facility_id or r.rack.name)]
...     d = floor_plan(laid.layout, show=mdas, clearances=False, problems=False)
...     return add_fills(d, laid)
>>> d = draw(big)
```

<!-- output: d as big-hall.svg -->
![The hall in plan with 19 pods, the two MDAs in blue, and every tray shaded by how much of its fill limit is used: a few stretches near the MDAs are close to it and none is over](images/big-hall.svg)

## Search for a better one

`fit_pods` counts pods only. The command also tries other ways to lay out the rows, and ranks what it finds by the
goals of the rule file:

```sh
ictutils hall-plan sample/big-hall.toml -o sample/layouts --workers 4
```

It takes about a minute on four processors. Its best layout also has 19 pods, and its fullest tray is at 39.95 % in place
of 49.94 %. The folder holds [the plan, the cables to buy and the rest](plan-a-hall.md#find-the-layouts).

## Put both MDAs in the first pod

Some designs ask for the MDAs in the first four rows of the first pod. A file that
[extends the hall's](plan-a-hall.md#keep-a-variation-in-a-file-of-its-own) says so with
[an area rule](area-rules.md):

```pycon
>>> _ = Path("sample/mdas-first.toml").write_text("""
... format = "ictdesign.hall-layout"
... schema = 1
... extends = "big-hall.toml"
... name = "Large GB200 hall, MDAs in pod 1"
...
... [[distribution.rule]]
... area = "MDA"
... rows = "1-4"
... pod = 1
... """)
>>> first = lay(load("sample/mdas-first.toml"))
>>> len(first.plan.pods)
19
>>> worst = fullest(first)
>>> worst.pathway, worst.fill_pct, worst.limit_pct
('Corridor 1 backbone tray', 168.86, 50.0)
>>> # What is in it there
>>> worst.loads
(('144F trunk', 1728), ('MPO cord', 5760))
>>> d = draw(first)
```

<!-- output: d as big-hall-mdas-first.svg -->
![The same hall with both MDAs at the top left corner: the backbone tray over corridor 1 and most of the cross tray that joins it are red, over the limit, as are the ends of some row trays](images/big-hall-mdas-first.svg)

The pods still fit on the floor, but their cables don't fit in the trays. The trunks of the other 18 pods now come in
over one corridor, which needs more than three times the tray it has. The MDAs also stand one aisle apart, so
[their trunks don't run apart](diverse-trunks.md).

`ictutils hall-plan` keeps to the limit instead. It leaves out pods until the trays are at 50 % or less. Its best
layout then has 6 pods, and its notes say how full the tray would have been.

To keep the MDAs there, give the backbone trays more room: [a tray tier of their own for the
trunks](tray-tier-sizes.md), or [a second backbone tray](diverse-trunks.md#lay-a-second-backbone-tray).

## Next steps

- [Put power and cooling on a hall plan](power-and-cooling.md): a hall this size draws far more power than its floor
  suggests, and cooling units take cabinet positions.
- [Check a hall's structural loads](structural-loads.md): what the cabinets put on the floor.
- [Use a saved layout as a template](layout-as-a-template.md): keep the layout and change its cables.
- [Hand a hall plan over](hand-a-hall-plan-over.md): the drawing set, and every value it assumes.
