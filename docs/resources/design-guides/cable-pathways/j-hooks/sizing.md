# Count, load and distance

A hook has two limits, and a third belongs to its fastener. All three have to hold at once:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.jhooks import check_hook, holds
>>> # How many cables each size holds
>>> for size_in in (1, 2, 4):
...     print(f"{size_in} in: {holds(size_in, [CableLine.of('cat6a', 1)])} Cat 6A")
1 in: 10 Cat 6A
2 in: 25 Cat 6A
4 in: 98 Cat 6A
>>> # The weight on one hook, beside its rating
>>> held = check_hook(4, [CableLine.of("cat6a", 98)])
>>> print(f"{held.cable_kg:.1f} kg on a hook rated {held.hook_kg:.1f} kg")
7.1 kg on a hook rated 13.6 kg
```

Those counts are the lowest of three makers' figures, so the design holds whichever one is bought.
[Check J-hooks for count and load](../../../../howto/check-j-hooks.md) compares the makers, and covers loops, slings and
U-hooks.

Leave room. A hook that is full on the first day has no place for the next cable, and moving a bundle to a bigger hook
means a second visit to every one of them. Plan to half the count, or run a second line of hooks beside the first.

## How far apart

Open cable is held at least every 5 ft (1.5 m). The library uses 4 ft (1.2 m) by default. Three things to know:

- **The load on a hook grows with the distance.** At 5 ft each one carries a quarter more than at 4 ft.
- **Farther apart, the cable sags.** A deep sag rubs on what is below it and strains the bundle at each hook.
- **Tight is no better.** A bundle pulled flat presses hard on every hook, and lifts out of the ones at a low point.

## What a tray's cables would need

```pycon
>>> from ictdesign.pathways.transitions import hook_lines
>>> # How many lines of each size the cables need
>>> for count in (24, 96, 200, 339):
...     cables = [CableLine.of("cat6a", count)]
...     print(count, "cables:", {f"{size} in": hook_lines(cables, size) for size in (1, 2, 4)})
24 cables: {'1 in': 3, '2 in': 1, '4 in': 1}
96 cables: {'1 in': 10, '2 in': 4, '4 in': 1}
200 cables: {'1 in': 20, '2 in': 8, '4 in': 3}
339 cables: {'1 in': 34, '2 in': 14, '4 in': 4}
```

Past about two lines of 4 in hooks a tray costs less, and takes the next cable more easily.
[Choosing between them](../choosing.md) compares all three.

---

Sources: ANSI/TIA-569 (distance between supports); [`data/jhooks.toml`](../../../../reference/data/jhooks.md).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
