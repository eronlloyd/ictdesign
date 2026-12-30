---
index: 145
group: "Power and bonding"
summary: "the servers of a rack spread over a three-phase PDU's legs, each line's current against the breaker, and what each PDU carries when the other fails."
---

# Balance a rack PDU and check its failover

A rack can be well under its feed's rating and still trip a breaker. The breaker watches each
phase, and a rack PDU gives each outlet only one or two of them. This recipe plugs a rack in
evenly, then fails one feed to see whether the other holds. It uses
[`power.phases`](../reference/power/phases.md) with the feeds of
[`power.circuits`](../reference/power/circuits.md).

## See one phase overload

Two servers of 11 kW on one 415 V, 60 A feed is an easy load for it. On the same phase, it
isn't:

```pycon
>>> from ictdesign.power.circuits import Feed
>>> from ictdesign.power.phases import Outlet, balance
>>> # A 60 A feed with three phases, and what it can give
>>> a = Feed("PDU-A", voltage_v=415, amperage_a=60, phase="three-phase")
>>> a.available_w
34501
>>> # Two servers on the same phase are too much
>>> r = balance(a, [Outlet("GPU-1", 11000, ("A",)), Outlet("GPU-2", 11000, ("A",))])
>>> r.load_w, r.line_a
(22000.0, {'A': 91.82, 'B': 0.0, 'C': 0.0})
>>> print(r.problems[0].message)
PDU-A phase A carries 91.8 A, over the 48 A it may (80 % of 60 A).
```

Legs `A`, `B` and `C` are the outlets of a *wye* PDU, each between a phase and neutral. A *delta*
PDU's outlets are between two phases: `AB`, `BC` and `CA`.

## Spread the servers

`assign` puts the largest load on the emptiest leg, then the next, and uses the same leg on both
PDUs:

```pycon
>>> from ictdesign.power.phases import Supply, assign
>>> # Spread the loads instead
>>> loads = [
...     Supply("GPU-1", 10200),
...     Supply("GPU-2", 10200),
...     Supply("GPU-3", 10200),
...     Supply("Switch-1", 900),
...     Supply("Switch-2", 900),
... ]
>>> # The phase the library puts each on
>>> plugged = assign(loads)
>>> for s in plugged:
...     print(s.name, *s.legs_a)
GPU-1 A
GPU-2 B
GPU-3 C
Switch-1 A
Switch-2 B
```

A server with a supply on every phase takes `cords=3`.

## Fail a feed

With both feeds up, each carries half. With one down, the other carries everything:

```pycon
>>> from ictdesign.power.phases import failover
>>> # A second feed, for when the first one fails
>>> b = Feed("PDU-B", voltage_v=415, amperage_a=60, phase="three-phase", kind="redundant")
>>> f = failover(a, b, plugged)
>>> # Amps on each phase with both feeds up
>>> f.normal[0].line_a
{'A': 23.16, 'B': 23.16, 'C': 21.29}
>>> # Then with one of them down
>>> f.a_down.line_a, f.passes
({'A': 46.33, 'B': 46.33, 'C': 42.57}, True)
```

Every line stays under 48 A, so either feed can hold the rack. Draw it for the record:

```pycon
>>> from ictdesign.draw.chart import Axis, BarChart, Series
>>> # Both cases in one chart
>>> chart = BarChart(
...     ("Phase A", "Phase B", "Phase C"),
...     (
...         Series("Both feeds up", tuple(f.normal[1].line_a.values())),
...         Series("Feed A down", tuple(f.a_down.line_a.values())),
...     ),
...     value_axis=Axis("Current on PDU-B (A), limit 48 A", lo=0, hi=60),
...     value_labels=True,
... )
>>> d = chart.drawing()
```

<!-- output: d as pdu-phases.svg -->
![Bar chart of the current on PDU-B's three phases: about 23 A each with both feeds up, and 43 to 46 A with feed A down, against a limit of 48 A](images/pdu-phases.svg)

## Catch a crossed cord

The mistake that hides best is a B cord in the wrong outlet. With both feeds up, nothing trips.
Here GPU-3's B cord is on phase A:

```pycon
>>> from dataclasses import replace
>>> # One plug on the wrong phase
>>> crossed = [replace(s, legs_b=("A",)) if s.name == "GPU-3" else s for s in plugged]
>>> g = failover(a, b, crossed)
>>> # Fine with both feeds up, too much with one
>>> g.normal[1].passes, g.a_down.passes
(True, False)
>>> print(g.a_down.problems[0].message)
PDU-B phase A carries 88.9 A, over the 48 A it may (80 % of 60 A).
```

## Check the outlet banks

A PDU's outlets are in banks, each with its own breaker, often 20 A. Two loads can suit the phase
and still trip the bank:

```pycon
>>> from ictdesign.power.phases import check_banks
>>> # Two switches on one 20 A breaker
>>> two = [Outlet("Switch-1", 2500, ("A",), "A1"), Outlet("Switch-2", 2500, ("A",), "A1")]
>>> balance(a, two).passes
True
>>> # The feed is fine, but the breaker isn't
>>> print(check_banks(a, two, 20)[0].message)
PDU-A bank A1 carries 20.9 A, over the 16 A it may (80 % of 20 A).
```

## What this leaves out

Every load is taken to have the feed's power factor. Use measured draws once the rack runs. For the
feed's conductor and voltage drop, see [`power.circuits`](../reference/power/circuits.md).
