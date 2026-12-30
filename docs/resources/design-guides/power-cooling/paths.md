# Paths and redundancy

This page settles how many power paths reach a rack and which of them each cord goes to. The electrical
engineer and the owner choose the paths. **You** choose the cords of every switch, and that is where a good design
is most often undone.

## What a path is

A **path** is one complete chain from the source to the rack: switchgear, UPS, busway, tap box and cord. Two paths
are separate only if nothing is shared between them. One shared breaker makes them one path with two cables.

!!! mep "MEP for ICT: N, N+1, 2N and 4 to make 3"

    **N** is what the load needs, with nothing to spare. **N+1** adds one unit, whatever the size of N. **2N** is
    two complete sets, each able to carry everything.

    **Four to make three**, also written 4N/3 or 3+1, splits the load over four paths. Any three of them carry it.
    It gives the same protection against one failure as 2N does, with a third more equipment than the load needs
    where 2N has twice as much.

    You know the same idea from networks: 2N is like two complete fabrics, and four to make three is like four spines
    of which any three carry the traffic.

## What each path carries

A 120 kW rack on two paths, and on four:

```pycon
>>> # The load on each path that is left
>>> def each(load_kw, paths, lost=0):
...     return load_kw / (paths - lost)
>>> for paths in (2, 4):
...     print(
...         paths, "paths:", each(120, paths), "kW each, and", each(120, paths, lost=1), "with one lost"
...     )
2 paths: 60.0 kW each, and 120.0 with one lost
4 paths: 30.0 kW each, and 40.0 with one lost
```

With two paths the survivor doubles its load at once. With four, each survivor takes a third more. That is
why each half of a two-path design may be loaded to only half of its rating, and each of four to three quarters.

```pycon
>>> from ictdesign.draw.chart import Axis, BarChart, Series
>>> step = BarChart(
...     ("Two paths", "Four paths"),
...     (
...         Series("All paths up", (each(120, 2), each(120, 4))),
...         Series("One path lost", (each(120, 2, lost=1), each(120, 4, lost=1))),
...     ),
...     value_axis=Axis("Load on each path (kW)", lo=0, hi=125),
...     title="What one path carries for a 120 kW rack",
...     value_labels=True,
...     across=True,
...     height_mm=52,
... )
```

<!-- output: step as path-step.svg -->
![Bar chart: with two paths each carries 60 kW and 120 kW after a loss; with four, 30 kW and 40 kW](images/path-step.svg)

## Your switches have two cords, not four

A GPU rack can take a feed from all four paths. Most switches have two power supplies. So the network racks have
to be dealt over *pairs* of paths, and every pair has to be used about equally. A pod's 12 network racks, 16 kW
each, first with every one on A and B:

```pycon
>>> from itertools import combinations, cycle
>>> # The most any path carries, whichever one is lost
>>> def worst(pairs, racks=12, kw=16):
...     # Deal the pairs out over the racks in turn
...     cords = [pair for pair, _ in zip(cycle(pairs), range(racks))]
...     after = {}
...     for lost in "ABCD":
...         on = dict.fromkeys("ABCD".replace(lost, ""), 0)
...         for pair in cords:
...             # A switch with both paths alive splits its load between them
...             alive = [path for path in pair if path != lost]
...             for path in alive:
...                 on[path] += kw / len(alive)
...         after[lost] = max(on.values())
...     return max(after.values())
>>> # Every way to pick two paths of four
>>> pairs = list(combinations("ABCD", 2))
>>> pairs
[('A', 'B'), ('A', 'C'), ('A', 'D'), ('B', 'C'), ('B', 'D'), ('C', 'D')]
>>> worst([("A", "B")]), worst(pairs)
(192.0, 64.0)
```

All 12 racks on A and B put 192 kW on one path when the other fails. Dealt over the six pairs, no path ever
carries more than 64 kW of them. The electrical engineer sized each path for a third of the row, so the first way
can trip the survivor, and it takes GPU racks down with it.

Write the pair on the rack's label and in the cable schedule, next to the port, the way you would write a fabric's
side. `A–C` on a label is worth more than a color that somebody runs out of.

## Find what is shared

Draw the chain as a graph and ask what one failure cuts off. Here the B feed of a switch comes from a second UPS,
but both UPSs stand behind one switchboard:

```pycon
>>> from ictdesign.planning.graphs import Graph, disjoint_paths, single_points_of_failure
>>> # One switch and everything upstream of it, as a graph
>>> chain = Graph("Switch 1")
>>> for a, b in (
...     ("utility", "switchboard"),
...     ("switchboard", "UPS A"),
...     ("switchboard", "UPS B"),
...     ("UPS A", "busway A"),
...     ("UPS B", "busway B"),
...     ("busway A", "switch"),
...     ("busway B", "switch"),
... ):
...     for name in (a, b):
...         if name not in chain.nodes:
...             _ = chain.add(name, "part")
...     chain.link(a, b)
>>> # What takes the switch down on its own?
>>> single_points_of_failure(chain, ["utility"], ["switch"])
['switchboard', 'utility']
>>> # Two routes that share nothing but their ends
>>> disjoint_paths(chain, "utility", "switch")
1
```

Two cords, two busways and two UPSs, and still one path. You don't have to fix that. You do have to ask where the
paths meet, and to write the answer on your drawing, because the owner thinks the switch has two.

The same question applies to your own work. Two fibers to a rack that lie in one tray are one path too:
the trunks from two MDAs need two routes for the same reason.

## What this means for your design

- Ask for the paths' names and use them unchanged. If the electrical drawings say A to D, yours do too.
- Give each switch of a redundant pair a **different pair** of paths, so that one lost path never touches both of a
  server's uplinks in the same way.
- Put the management network on the UPS as well. When a path fails, the team needs to see it.
- Don't put a transfer switch in a rack to hide a missing path without asking. It moves the whole load from one path
  to another at once.

## What goes wrong

**Both cords of a switch go to the nearest tap boxes, and those are on one path.** Everything works on the day
of the handover. Test it: before the network is accepted, turn off one path at a time and count the switches
that stay up.

## Still to confirm

| Value | Used here | Who confirms it |
| --- | --- | --- |
| Paths | Four, one spare | Owner and electrical engineer |
| Where the paths meet upstream | Not known here | Electrical engineer |
| A network rack's load | 16 kW, a planning default | Network designer |
| Power supplies in each switch | Two | The switch's maker |

## Sources

Four paths of which three carry the load is how the Open Compute Project's [Project
Deschutes](https://www.opencompute.org/documents/ocp-specification-deschutes-v1-0-pdf), version 1.0.0, feeds a row
(sections 18.7 and 18.8). The graph is [`planning.graphs`](../../../reference/planning/graphs.md).

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
