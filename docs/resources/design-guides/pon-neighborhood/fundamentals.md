# PON fundamentals

A passive optical network, or PON, connects many homes to one port with fiber and a few pieces of
glass. This page explains how that works. The next two cover [the key components](components.md) and
[the serving area](serving-area.md).

## What a PON is

There are three ways to connect 500 homes with fiber:

- **A fiber for each home**, all the way back. It is simple, but the central office needs 500 ports
  and the street needs a cable with 500 fibers.
- **A switch in the street.** One fiber feeds it and short ones leave it. But now there is a cabinet
  on every corner that needs power, batteries, cooling and a visit when it fails.
- **A splitter in the street.** One fiber feeds it and short ones leave it, and it is only glass. It
  divides the light among its outputs without power. This is a PON.

![The path from a central office to a home: the OLT and the ODF, a feeder through a splice case to a 1:32 splitter in a hub, a distribution fiber to a terminal, and a drop to the ONT at the home](images/light-path.svg)

A PON therefore has electronics only at its two ends. The one in the central office is the **OLT**,
the optical line terminal. The one at each home is the **ONT**, the optical network terminal. All
that lies between them is passive.

## What the splitter costs

A splitter with 32 outputs gives each one a thirty-second of the light. Engineers count that in
decibels, because then the losses along a path simply add up. Halving the light costs 3 dB, and
a 1:32 splitter halves it five times:

![A 1:32 splitter drawn as five stages that each halve the light: 50, 25, 12.5, 6.25 and 3.125 percent are left, a loss of 3 to 15.1 dB if perfect](images/splitter-stages.svg)

```pycon
>>> from math import log10
>>> from ictdesign.optical.components import pon_splitter
>>> # Splitting costs 10 log10(outputs) at best, and a real splitter a little more
>>> for outputs in (8, 16, 32, 64):
...     least_db, most_db = pon_splitter(outputs).il_db(1577)
...     print(f"1:{outputs:<2}  perfect {10 * log10(outputs):4.1f} dB, real up to {most_db} dB")
1:8   perfect  9.0 dB, real up to 10.6 dB
1:16  perfect 12.0 dB, real up to 14.1 dB
1:32  perfect 15.1 dB, real up to 17.5 dB
1:64  perfect 18.1 dB, real up to 20.9 dB
```

Nothing else in the network costs nearly as much. A kilometer of fiber loses 0.3 to 0.5 dB, a splice
0.1 dB and a pair of connectors 0.5 dB. In a neighborhood, **the splitter decides the budget, not the
distance**.

## How the homes share one fiber

All the homes on a splitter share one port of the OLT, in both directions over a single fiber. Two
colors of light keep the directions apart: 1577 nm toward the homes and 1270 nm back.

![Downstream, every home receives all the blocks and keeps its own. Upstream, each home sends in turn and the blocks interleave at the splitter](images/sharing.svg)

- **Downstream is a broadcast.** The splitter can't choose who gets what, so every home receives
  everything. Each ONT keeps only its own, and the data is encrypted so that it can't read the rest.
- **Upstream takes turns.** If two homes sent at once, their light would collide in the splitter. So
  the OLT tells each ONT when to send, and allows for its distance, so that the bursts arrive one
  after another. A home with more to send gets more turns.

An ONT that ignores its turn can silence everyone on its splitter. That is why an operator accepts
only ONTs it has tested.

## Which PON

| Technology | Down, Gb/s | Up, Gb/s | Colors, nm | In this guide |
| --- | --- | --- | --- | --- |
| G-PON | 2.5 | 1.25 | 1490 and 1310 | The one many networks have today |
| **XGS-PON** | **10** | **10** | **1577 and 1270** | **What we design for** |
| 25G and 50G PON | 25 or 50 | up to the same | Others again | What may follow, on the same glass |

The colors differ on purpose. A new generation can use the same fibers and splitters while the old
one still runs. The glass in the street should last for decades, and the electronics will be
replaced several times.

## The words you will meet

| Word | Meaning |
| --- | --- |
| ODN | Optical distribution network: everything passive between the OLT and the ONTs |
| Feeder | The cable from the central office to the hub. Here it has two parts, F1 and F2 |
| Hub, or FDH | Fiber distribution hub: the cabinet that holds the splitters |
| Terminal, or FAT | Fiber access terminal: the small box that a few homes' drops plug into |
| Drop | The last cable, from the terminal to one home |
| Class | A named range of loss that the OLT and ONT are built for. Ours is N1, from 14 to 29 dB |
| Homes passed, take rate | The homes that could be connected, and the share that are |

## Three rules that shape the design

1. **Homes at the end, not in the middle, decide the glass.** Every home on the street gets a fiber
   and a port, whether it buys the service or not. Coming back for one more is the expensive part.
2. **Loss must be neither too high nor too low.** A weak signal can't be read, and a strong one
   blinds the receiver. [The loss budget](loss-budget.md) checks both.
3. **Leave spare at every step.** This guide keeps 15 % of each cable, splitter, terminal and hub.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. The town in it is fictional.
