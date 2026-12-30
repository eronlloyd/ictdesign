---
date: 2027-01-13T09:00:00
authors:
  - eronlloyd
categories:
  - Articles
slug: sag-and-tension
draft: true
description: "Sag and tension on a strand: the ruling span of a pole line, the stringing tension, the change of state to ice and wind in a loading district, and a sag chart to string by."
tags:
  - pathways
---

# Sag and tension on a strand

A strand between two poles is never straight. It is strung to a tension, it sags under its own
weight and the cable lashed to it, and it changes with the weather: it lengthens and sags more
in the heat, and under ice and wind it pulls hardest on its poles. The
[outside plant](2027-01-08-outside-plant.md) in 0.7 works this out the way a pole line is
designed, with [`pathways.aerial`](../../reference/pathways/aerial.md).

<!-- more -->

## A pole line and its ruling span

Mill Road has five poles and four spans of unequal length, 40 m to 70 m, strung together
between two dead ends as one tension section. A tension section shares one horizontal tension,
and it behaves like a single span of the **ruling span**'s length,
`sqrt(sum(L³) / sum(L))`, which leans toward the longer spans:

```pycon
>>> from ictdesign.cabling.osp import osp_cable
>>> from ictdesign.pathways.aerial import Span, ruling_span_m
>>> from ictdesign.pathways.structures import Pole
>>> from ictdesign.spaces.site import Site
>>> # The cable to hang
>>> fiber = osp_cable("loose-tube-144").line()
>>> # Five poles, at uneven distances
>>> xs = [0, 40000, 95000, 165000, 210000]
>>> site = Site("Mill Road", poles=[Pole(f"P-{i + 1}", x, 0, 12.2) for i, x in enumerate(xs)])
>>> # A span between each two
>>> site.pathways += [
...     Span(
...         f"S-{i + 1}",
...         ((xs[i], 0), (xs[i + 1], 0)),
...         a=f"P-{i + 1}",
...         b=f"P-{i + 2}",
...         cables=(fiber,),
...         section="A",
...         heights_m=(6.5, 6.5),
...     )
...     for i in range(4)
... ]
>>> # The spans in meters
>>> [s.length_m for s in site.pathways]
[40.0, 55.0, 70.0, 45.0]
>>> # One span that stands for all of them
>>> round(ruling_span_m([40, 55, 70, 45]), 1)
56.3
```

## Strung, lashed and loaded

[`sag_tension`](../../reference/pathways/aerial.md) takes the strand from
[`strand.toml`](../../reference/data/strand.md) (6M, a 1/4 in strand, here). It strings the
bare strand to a sag of 1 % of the ruling span at 60 °F, then lashes the cable on, then loads
it with the ice, wind and temperature of an NESC loading district, from
[`aerial_loading.toml`](../../reference/data/aerial_loading.md). Between each state it solves
the change of state: the strand's length changes with temperature and with tension, and the
sag follows from the length. The heavy district (1/2 in of radial ice and 4 lb/ft² of
wind at 0 °F) pulls the strand nearly four times as hard as it was lashed:

```pycon
>>> from ictdesign.pathways.aerial import sag_tension
>>> # The same from the site
>>> ruling = ruling_span_m([s.length_m for s in site.pathways])
>>> # The pull with ice and wind, in three climates
>>> for case in ("heavy", "medium", "light"):
...     st = sag_tension("6m", ruling, cables=(fiber,), case=case)
...     print(case, round(st.lashed.tension_n), round(st.loaded.tension_n), f"{st.loaded.fraction:.0%}")
heavy 1842 7040 26%
medium 1842 5056 19%
light 1842 4136 15%
```

The loaded tension is held to 60 % of the strand's rated breaking strength, NESC Rule 261 as
specifications restate it. Each span sags as its own length squared over the ruling span's, so
the 70 m span sags three times what the 40 m one does:

```pycon
>>> from ictdesign.pathways.aerial import SCHEDULE_HEADER, check, schedule
>>> # The last columns of the table
>>> SCHEDULE_HEADER[-3:]
('Loaded tension (kN)', 'Of breaking (%)', 'Loaded sag (m)')
>>> # How far each span hangs down, in meters
>>> [(row[0], row[-1]) for row in schedule(site)]
[('S-1', '0.61'), ('S-2', '1.16'), ('S-3', '1.88'), ('S-4', '0.78')]
>>> # An empty list: no problems
>>> check(site)
[]
```

The licensing check of the [outside plant plan](https://github.com/eronlloyd/ictdesign/issues/670)
still stands on every NESC row: they restate the code through USDA RUS bulletins and are marked
to be validated.

## A sag chart to string by

A crew strings a section at whatever the temperature is that day. The sag chart gives the
tension and each span's sag over the range, from the lashed state:

```pycon
>>> from ictdesign.draw.chart import Axis, LineChart, Series
>>> from ictdesign.pathways.aerial import sag_chart
>>> # From -20 to 50 °C
>>> temps = (-20, -10, 0, 10, 20, 30, 40, 50)
>>> # The sag at each temperature
>>> rows = sag_chart(site, temperatures_c=temps)
>>> [r[4:] for r in rows if r[2] == "S-3"][:3]
[('-20', '2.68', '0.74'), ('-10', '2.39', '0.83'), ('0', '2.15', '0.92')]
>>> # Chart it
>>> d = LineChart(
...     temps,
...     [
...         Series(f"{s.name}, {s.length_m:g} m", [float(r[6]) for r in rows if r[2] == s.name])
...         for s in site.pathways
...     ],
...     title="Mill Road, section A: sag when strung",
...     x_axis=Axis("Temperature (°C)"),
...     y_axis=Axis("Sag (m)", lo=0),
... )
```

<!-- output: d as sag-chart-mill-road.svg -->
![A line chart of sag against temperature for the four spans of Mill Road, section A: each rises steadily from −20 °C to 50 °C, the 70 m span highest, from 0.74 m, and the 40 m span lowest](../images/sag-chart-mill-road.svg)

## One span too far

A single 120 m span with three cables lashed to it shows the limits. On 6M strand its loaded
tension comes to 59 % of breaking, just inside the limit; on 10M it drops to 40 %. Either way it
sags 3 m or more under ice, and the clearance check finds it too low over the ground. The answer
is a pole in the middle, not heavier strand:

```pycon
>>> # One very long span
>>> long = Site("Long span", poles=[Pole("A", 0, 0, 12.2), Pole("B", 120000, 0, 12.2)])
>>> # A stronger strand hangs less, but still too low
>>> for strand in ("6m", "10m"):
...     long.pathways[:] = [
...         Span(
...             "S",
...             ((0, 0), (120000, 0)),
...             a="A",
...             b="B",
...             strand=strand,
...             cables=(fiber,) * 3,
...             heights_m=(6.5, 6.5),
...         )
...     ]
...     row = schedule(long)[0]
...     print(row[4], row[-2], row[-1], [p.kind for p in check(long)])
6M, 1/4 in 59 4.00 ['clearance']
10M, 5/16 in 40 3.33 ['clearance']
```

The next post takes the clearances further: over roads and rails, and to the power above.

## Learn more

- [`pathways.aerial`](../../reference/pathways/aerial.md), with the strand in
  [`strand.toml`](../../reference/data/strand.md) and the loading districts in
  [`aerial_loading.toml`](../../reference/data/aerial_loading.md).
- [Plan a campus's outside plant](../../howto/outside-plant.md) for the rest of the plant
  around a pole line, and [Guy a pole line and check its poles](../../howto/pole-guys.md) for
  what the strand's tension does to the poles.
