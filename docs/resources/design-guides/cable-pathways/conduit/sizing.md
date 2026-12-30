# Fill and size

A conduit with three or more cables may be 40 % full. Two cables are the awkward case: they may fill only 31 %.
[`calculate`](../../../../reference/pathways/conduit.md) gives the fill, and the smallest size that passes:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.conduit import calculate
>>> # The fill in 1 in conduit, and the smallest size that would do
>>> for count in (4, 12, 40):
...     found = calculate("emt", 27, [CableLine.of("cat6a", count)])
...     print(count, "Cat 6A in 1 in EMT:", round(found.fill_pct), "%, smallest size", found.min_size)
4 Cat 6A in 1 in EMT: 33 %, smallest size 27
12 Cat 6A in 1 in EMT: 98 %, smallest size 53
40 Cat 6A in 1 in EMT: 327 %, smallest size 78
```

Sizes are metric designators: 27 is 1 in, 53 is 2 in and 103 is 4 in. The fill limit is the most the code allows, not a
target. A long run with two bends is hard to pull at 40 %, and the next cable means pulling the old ones out.
[Size pathways for horizontal cables](../../../../howto/horizontal-pathways.md) has the drops to outlets.

## What a tray's cables would need

A conduit holds a small part of what a tray of the same outside size does. These carry the same cables:

```pycon
>>> from ictdesign.pathways.transitions import conduits_for
>>> # How many conduits of each size the cables need
>>> for count in (24, 96, 200):
...     cables = [CableLine.of("cat6a", count)]
...     print(
...         count,
...         "cables:",
...         {size: len(conduits_for(cables, f"emt-{size}")) for size in (27, 53, 78, 103)},
...     )
24 cables: {27: 6, 53: 2, 78: 1, 103: 1}
96 cables: {27: 24, 53: 6, 78: 2, 103: 2}
200 cables: {27: 50, 53: 12, 78: 4, 103: 3}
```

[Transitions](../transitions.md) starts from there. For the comparison with tray and hooks, see
[Choosing between them](../choosing.md).

## Weight

Cable in a conduit weighs on the pipe, not on a surface, and steel pipe carries it easily. The weight matters to the
[clamps and the trapeze](supports.md), and the pull matters to the cable: keep below the most tension its maker allows, or the
jacket slides and the pairs stretch.

---

Sources: NFPA 70, Chapter 9 Table 1; ANSI/TIA-569; [`data/conduit_dimensions.toml`](../../../../reference/data/conduit_dimensions.md).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
