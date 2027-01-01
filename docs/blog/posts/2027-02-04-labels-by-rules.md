---
date: 2027-02-04T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: labels-by-rules
draft: true
description: "Say once which parts get a label, what it says and how it looks. The same rules work on plans and elevations, and change as the design does."
tags:
  - draw
  - spaces
  - pathways
---

# Label a plan by rules, not by hand

Labels are the last thing to go on a drawing and the first thing to go out of date. Someone adds a server, and the power
written beside the cabinet is wrong. QGIS solved this for maps long ago: a layer's labels follow rules over the
attributes of its features. In ictdesign every cabinet, device, tray, conduit and cable has attributes now, and
[label rules](../../howto/style-rules.md) write from them.

<!-- more -->

## A row and its power

Six cabinets in a row, each with a power budget of 8 kW, a few servers, and a ladder rack overhead:

```pycon
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, RackGroup, floor_plan, rect
>>> from ictdesign.spaces.racks import Device, Rack, device_type, rack_type
>>> # An empty room
>>> room = Layout(Floor("Server room", rect(0, 0, 8000, 5000), ceiling_mm=3600))
>>> cabinet, server = rack_type("generic-cabinet-42u-600x1070"), device_type("server-2u")
>>> row = RackGroup("row-a", "Row A")
>>> # Six cabinets, with more servers in some than in others
>>> for n, servers in enumerate((2, 6, 11, 14, 8, 3)):
...     devices = [Device(server, 1 + 2 * i, name=f"SRV-{n + 1}{i + 1:02}") for i in range(servers)]
...     rack = Rack(cabinet, devices, name=f"A{n + 1}", power_budget_w=8000)
...     room.place(rack, 1800 + 600 * n, 2400).group = row
>>> # A ladder rack over them
>>> room.pathways.append(
...     Pathway("LR-1", ((900, 2935), (7200, 2935)), 304.8, 2700, product="generic:ladder-12x4")
... )
```

[`attributes`](../../reference/spaces/attributes.md) lists what each part can be asked. A condition picks parts from it:

```pycon
>>> from ictdesign.spaces.attributes import attributes, where
>>> table = attributes(room)
>>> # Cabinets with over 80 % of their budget in use
>>> where(table, "part = 'rack' and power_w > 0.8 * power_budget_w")
['rack:A3', 'rack:A4']
```

## One rule for the plan

The rule says what to write on a cabinet, and in which color. `plan-labels` is a built-in style that holds the plan's own
labels as rules, so a rule with the same name takes the place of one:

```pycon
>>> from ictdesign.draw import Style
>>> from ictdesign.draw.label_rules import LabelRule
>>> from ictdesign.draw.styles import apply_style, builtin_style
>>> # Each cabinet's power, in red from 80 % of its budget
>>> power = LabelRule(
...     "rack-label",
...     "name || '\n' || round(power_w / 1000, 1) || ' kW'",
...     when="part = 'rack'",
...     place="around",
...     size=130,
...     color="if(power_w > 0.8 * power_budget_w, '#c92a2a', '#1b1b1b')",
... )
>>> look = builtin_style("plan-labels").relabeled(power)
>>> plan = apply_style(floor_plan(room), look, table)
```

<!-- output: plan as labels-by-rules-plan.svg -->
![The room in plan: six cabinets, each with its name and power beside it, two of them in red, under a ladder rack with its own label](../images/labels-by-rules-plan.svg)

The ladder rack keeps its label, and nobody placed any of them: each one finds a spot clear of the others. Add a server
to A5, make the table again, and its label changes too.

## The same row from the front

The parts on an elevation have the ids they have on the plan, so the same table works. Here every server in a cabinet
near or over its budget is shaded, by a rule over the cabinet each one is in:

```pycon
>>> from ictdesign.draw.styles import Rule, RuleBased, StyleSheet
>>> from ictdesign.spaces.hall import row_elevation
>>> # The cabinets over 80 %
>>> busy = ", ".join(
...     f"'{table[key]['name']}'"
...     for key in where(table, "part = 'rack' and power_w > 0.8 * power_budget_w")
... )
>>> shade = Rule("busy", Style(fill="#ffa8a8", stroke="#c92a2a"), f"rack in ({busy})")
>>> front = apply_style(
...     row_elevation(room, "row-a"),
...     StyleSheet("Busy", renderers=(RuleBased("busy", (shade,)),), renderers_merge="over"),
...     table,
... )
```

<!-- output: front as labels-by-rules-front.svg -->
![The front of Row A, with the servers of cabinets A3 and A4 shaded red](../images/labels-by-rules-front.svg)

## Keep it in a file

A style is text, so it goes in the project's repository beside the design, and the next plan looks like the last one:

```pycon
>>> from ictdesign.draw.styles import dumps_style
>>> # The rule for cabinets, as it is in the file
>>> print(dumps_style(StyleSheet("Power", labels=(power,))).split("\n\n")[-1].strip())
[[labels]]
name = "rack-label"
text = "name || '\n' || round(power_w / 1000, 1) || ' kW'"
when = "part = 'rack'"
size = 130
color = "if(power_w > 0.8 * power_budget_w, '#c92a2a', '#1b1b1b')"
place = "around"
```

## Learn more

- [Color and label a layout by rules](../../howto/style-rules.md) has the rest: one label for a whole pathway system,
  labels repeated on a long run, and the same rules in 3D and on IFC models.
- [Rules, not if statements](2026-12-27-rules-not-if-statements.md) does for color what this post does for labels.
- [No more overlapping labels](2026-12-31-no-more-overlapping-labels.md) shows how each label finds its place.
- The references: [`draw.label_rules`](../../reference/draw/label_rules.md),
  [`draw.styles`](../../reference/draw/styles.md) and [`spaces.attributes`](../../reference/spaces/attributes.md).
