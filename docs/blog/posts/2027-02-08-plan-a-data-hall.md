---
date: 2027-02-08T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: plan-a-data-hall
draft: true
description: "Describe a data hall in one file and get its best layouts, drawn and checked, with the most pods the room could hold and the one rule to change for the next pod."
tags:
  - planning
  - cli
---

# New feature: plan a data hall from one file

How many pods fit in this room? Somebody asks it in the first week of every data hall, and the answer is usually a
test fit: a day of sliding rows around columns by hand. Then the aisle changes, or a column moves, and the day starts
again. Release 0.7 does the test fit from a file. It also answers the two questions that come next: could
another pod fit, and what would it take?

<!-- more -->

## Two files

One command writes an example to start from:

```console
$ ictutils hall-plan --example hall-1
written: hall-1/hall.toml, hall-1/rules.toml
```

`hall.toml` says what there is: the room, what a pod is made of, and which cabinets send how many cables to which.
Here is its pod, eight scalable units of five cabinets each, with four racks for the spines they share:

```toml
[pods]
su = ["NET", "GPU1", "GPU2", "GPU3", "GPU4"]
sus = 8                                     # scalable units in a pod
network = {SPINE = 4}                       # racks the pod shares
mda = 8                                     # racks in an MDA
mdas = 2
```

`rules.toml` says what a good layout is: how wide the aisles may be, how full a tray may get, how far the longest walk
to a door is, and what to get the most of. Every rule carries a reason and the name of who can change it. This is the
one for the aisles:

```toml
[[setting]]
id = "aisle-min"
name = "Narrowest aisle"
value = 1829
unit = "mm"
basis = "assumed"
tied_to = "NFPA 70, 110.26 working space: wider"
why = "People and carts pass between the rows"
ask = "owner"
try = [1676, 1524]
```

The room in the example is made up: 50 by 26 m, with three columns down the middle and two doors. In a real project
two lines name [the architect's IFC model](../../howto/one-hall.md) and the room in it, and its walls, columns and doors
are read from there.

## The best layout

The search sets out rows clear of the columns. It puts the pods and the two main distribution areas (MDAs) in
them and the trays over them, lays every cable, and holds the result to the rules:

```pycon
>>> from ictdesign.planning.floor.hall_file import load, write_example
>>> from ictdesign.planning.floor.hall_results import plan
>>> from ictdesign.planning.floor.search import search
>>> # The same two files, read in Python
>>> files = write_example("hall")
>>> hall = load("hall/hall.toml")
>>> found = search(**hall.request())
>>> # The pods it holds, and how full the fullest tray is, in percent
>>> found.best.goals
{'pods': 8, 'tray-room': 22.3}
>>> # What the rules limit: that tray, and the walk to a door in meters
>>> found.best.limits
{'tray-fill': 22.3, 'walk': 37.6925}
>>> d = plan(hall, found.best)
```

<!-- output: d as plan-a-data-hall-8.svg -->
![The example hall with eight pods in rows either side of two main corridors, the two MDAs in blue along the middle, the three columns standing in an aisle clear of the cabinets, and the trays over the rows and corridors shaded by how full they are](../images/plan-a-data-hall-8.svg)

Green cabinets are scalable units, orange are the spines and blue are the MDAs. A darker tray is a fuller one.

## Is eight the most?

A test fit by hand ends when you run out of ideas, so it can't tell you that there is no better one. The planner works
out a ceiling as well, from the floor alone:

```pycon
>>> # No layout can pass this under these rules
>>> found.at_most
9
```

Nine isn't ruled out, and eight is the most it found. So ask for nine. `--target` changes one rule at a time, to the
values its author listed under `try`, and searches again:

```console
$ ictutils hall-plan hall-1/hall.toml --target 9 --quiet
...
Pods: 8 under the rules as they are; 9 asked for.
- Narrowest aisle from 1829 to 1676 mm: reaches 9. Ask: owner.
- Narrowest corridor from 1830 to 1524 mm: no layout found reaches it, and none can pass 9.
- Widest corridor from 3050 to 3660 mm: no layout found reaches it, and none can pass 9.
- Widest aisle from 2440 to 3050 mm: no layout found reaches it, and none can pass 9.
...
```

Now there is something to take to a meeting. The ninth pod costs 153 mm of aisle, and the owner is the one to ask.

## Nine pods

Say the owner agrees. Nothing in the first two files has to change. A variation names the file it `extends` and holds
only what differs, so both halls stay on record:

```pycon
>>> from pathlib import Path
>>> # The rules, with one value of their own
>>> _ = Path("hall/narrow.toml").write_text("""
... format = "ictdesign.layout-rules"
... schema = 1
... extends = "rules.toml"
... name = "Hall 1, narrower aisles"
...
... [[setting]]
... id = "aisle-min"
... value = 1676
... """)
>>> # The same hall under those rules
>>> _ = Path("hall/hall-9.toml").write_text("""
... format = "ictdesign.hall-layout"
... schema = 1
... extends = "hall.toml"
... name = "Hall 1, narrower aisles"
... rules = "narrow.toml"
... """)
>>> nine = load("hall/hall-9.toml")
>>> best = search(**nine.request()).best
>>> best.goals
{'pods': 9, 'tray-room': 20.91}
>>> d = plan(nine, best)
```

<!-- output: d as plan-a-data-hall-9.svg -->
![The same room with nine pods: rows closer together, the aisle with the three columns wider than the rest, the MDAs in different rows, and trays joined round the ends of the hall](../images/plan-a-data-hall-9.svg)

This isn't the first plan with a pod squeezed in. The MDAs moved, the aisle with the columns in it is kept wider than
the rest, and the trays join up around the outside of the rows. The fullest tray is a little emptier than before.

## What you get for it

With `-o`, the command writes the layouts and a folder of things to hand over:

- a plan of the best layout, a section through what hangs over its rows, and
  [the cables to buy](../../howto/cable-bom.md), by assembly and length;
- with `--sheets`, [a numbered drawing set](../../howto/hand-a-hall-plan-over.md#issue-the-hall-as-a-drawing-set), and
  with `--handoff`, a list of every value the plan assumed, sorted by the person who has to confirm it;
- each layout as a record, to [give back to the architect as IFC](../../howto/hall-ifc.md),
  [load into NetBox](../../howto/hall-netbox.md), or
  [check again when the building changes](../../howto/building-changes.md).

The same file can also say where [the power and cooling](../../howto/power-and-cool-a-planned-hall.md) go, what
[the doors](../../howto/hall-doors.md) are for, and which pods [open first](../../howto/open-a-hall-in-phases.md).

## Where it stops

- **The numbers are yours to give.** Every room, rule and cable count in the example is made up. The plan says which
  values it assumed, and the adopted code always wins over a rule in the file.
- **It has planned only made-up rooms so far.** We are looking for a real one. If you have a model you can share,
  [open an issue](https://github.com/eronlloyd/ictdesign/issues).
- **Eight is the most it found, not the most there is.** The ceiling is proved and the layout is checked, but
  between the two there is room for a better idea. If you have one,
  [move a row yourself](../../howto/search-a-hall.md#move-a-row-yourself) and every rule is measured again.

## Learn more

- [Plan a hall from one command](../../howto/plan-a-hall.md) explains every table of the file, and
  [Judge a hall's designs by a rule file](../../howto/layout-rules.md) every rule.
- [Plan a large GB200 hall](../../howto/plan-a-large-hall.md): 19 pods around 40 columns.
- [Compare two hall layouts](../../howto/compare-hall-layouts.md), by their megawatts, their cables and where the floor
  goes.
- [Cable tray per MW of IT load](2027-01-04-tray-per-mw.md) and
  [modules of repeatable infrastructure](2027-01-06-modules.md), two other ways to size a hall early.
- The reference: [`planning.floor.search`](../../reference/planning/floor/search.md),
  [`planning.floor.hall_file`](../../reference/planning/floor/hall_file.md) and
  [`planning.floor.advice`](../../reference/planning/floor/advice.md).
