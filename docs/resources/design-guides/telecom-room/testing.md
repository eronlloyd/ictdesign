# Testing

A cable that works on the first day can still be out of specification, and it will fail when the next generation of
switches asks more of it. So every link is certified before the floor is handed over: 168 of copper, and each backbone
fiber.

## Copper

A certifier sends signals through the permanent link and measures them at every frequency up to 500 MHz. The main results:

| Result | What it catches |
| --- | --- |
| Wire map | A pair that is open, crossed or on the wrong pin |
| Length | A cable over 90 m |
| Insertion loss | A cable that is too long, or damaged |
| NEXT | Pairs untwisted too far at the jack, the most common fault |
| Return loss | A kink, a tight tie or a poor termination |

[`copper.testing`](../../../reference/copper/testing.md) holds the limits, and grades a tester's readings against them:

```pycon
>>> from ictdesign.copper.testing import Reading, certify
>>> # A cable that passes, with the margin of each reading
>>> good = certify(
...     "3TR.A01-39:01",
...     "Cat 6A",
...     [
...         # A quantity, the frequency in MHz and the reading in dB
...         Reading("insertion_loss", 500, 28.4),
...         Reading("next", 355, 34.0),
...         Reading("return_loss", 410, 11.2),
...     ],
...     link="permanent-link",
...     wiremap=[1, 2, 3, 4, 5, 6, 7, 8],
...     accuracy_db={"next": 1.0},
...     length_m=24.6,
...     tester_level="IIIe",
... )
>>> print("\n".join(good.lines()))
3TR.A01-39:01: Category 6A permanent link, PASS
  Insertion loss: 28.4 dB at 500 MHz; limit 43.8 dB; margin 15.4 dB (PASS)
  NEXT: 34 dB at 355 MHz; limit 31.6 dB; margin 2.4 dB (PASS)
  Return loss: 11.2 dB at 410 MHz; limit 8 dB; margin 3.2 dB (PASS)
  Wire map: pass
  Length: 24.6 m; at most 90 m
  Tester: Level IIIe; Category 6A needs Level IIIe
```

The readings on this page are made up, to show what a report looks like. Here is a jack that was finished in a hurry:

```pycon
>>> # A cable with two pairs crossed and too much crosstalk
>>> poor = certify(
...     "3TR.A01-39:02",
...     "Cat 6A",
...     [Reading("next", 355, 30.2)],
...     link="permanent-link",
...     wiremap=[1, 2, 3, 6, 5, 4, 7, 8],
...     accuracy_db={"next": 1.0},
...     length_m=24.6,
...     tester_level="IIIe",
... )
>>> print("\n".join(poor.lines()))
3TR.A01-39:02: Category 6A permanent link, FAIL
  NEXT: 30.2 dB at 355 MHz; limit 31.6 dB; margin -1.4 dB (FAIL)
  Wire map: Miswire: pin 4 to 6, pin 6 to 4.
  Length: 24.6 m; at most 90 m
  Tester: Level IIIe; Category 6A needs Level IIIe
```

Two wires are swapped, and too much of the pairs was untwisted. Both are repaired in five minutes: cut the end off and
make it again. A result with a star, such as `PASS*`, lies within the accuracy of the tester. Decide in the contract
whether you accept those.

## Fiber

The backbone is short, so its loss comes almost entirely from the connectors. Work out the limit before you measure:

```pycon
>>> # Fiber: 0.4 dB for each km, and 0.75 dB for each mated pair
>>> length_km, connector_pairs = 0.035, 2
>>> limit_db = length_km * 0.4 + connector_pairs * 0.75
>>> round(limit_db, 2)
1.51
```

This allows 0.4 dB for each kilometer and 0.75 dB for each pair of connectors, the most that ANSI/TIA-568.3 accepts. A
clean pair loses 0.2 dB, so a reading near the limit means that something is dirty. Inspect and clean every connector
before you test, and again before you plug it in.

## Everything else

- Pull on the labels, and compare ten of them, chosen at random, with the schedule.
- Open the ceiling in three places. Look for cables lying on the tiles, and for tight ties.
- Check every firestop, on both sides of the wall.
- Measure the bonds at the busbar with a low-resistance tester.
- Pull the mains plug of the UPS, and time it with the real load.
- Restart one distribution switch in working hours. Nobody should notice.

## What to hand over

The certifier's files in their original format, the as-built plan, the cable schedule, the rack elevation, the firestop
records and the address plan. Leave a printed elevation and plan in the room, because the network may be down when
someone needs them.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. The building in it is fictional.
