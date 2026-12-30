# Cable tray fundamentals

A cable tray is a bridge for cables. Between two supports it is a beam that carries their weight, and all along
its length it is a surface they lie on. It is a support system and not a raceway: cables are laid in, not
pulled through, and most can be reached again later. Most of the choices in this guide come from those two
jobs, the beam and the surface.

## The beam and the surface

- **The beam** is the pair of side rails, or in a basket the whole mesh. It decides the span and the load.
- **The surface** is the bottom: rungs, wires, slots or a sheet. It decides which cables lie well in it, how
  heat and water leave, and how cables come out.

A ladder puts its steel in the beam. A basket is mostly surface. A solid tray has both, at a price.

## The words

| Word | What it means |
| --- | --- |
| Side rail | The upright side of a ladder or trough, which carries the load |
| Rung | A bar across a ladder, usually 6, 9, 12 or 18 in (152 to 457 mm) from the next |
| Loading depth | The depth cables may fill, less than the height of the rail outside |
| Fitting | A made turn, tee, cross or reducer |
| Splice | The joint between two straight lengths |
| Span | The distance between two supports |
| Load class | The load a tray holds at a span, such as 12B: 75 lb/ft at 12 ft |
| Drop-out | Where cables leave the tray, over a curved plate or **waterfall** that keeps their bend |
| Trapeze | Two rods and a strut that hang a tray |
| Divider | A barrier along the tray between two kinds of cable |

## Sizes

[`data/tray_sizes.toml`](../../../../reference/data/tray_sizes.md) holds the sizes trays are commonly made in:

```pycon
>>> from ictdesign.data import by_slug
>>> # The sizes each kind of tray is made in
>>> for family in by_slug("tray_sizes", "family").values():
...     print(f"{family['label']}: {family['widths_in']} in wide, {family['depths_in']} in deep")
Ladder, ventilated and solid-bottom tray: [6, 9, 12, 18, 24, 30, 36] in wide, [3, 4, 5, 6, 8] in deep
Wire mesh (basket) tray: [2, 4, 6, 8, 12, 16, 18, 20, 24, 30, 32, 36] in wide, [2, 4, 6] in deep
Fiber raceway: [2, 4, 6, 12, 24] in wide, [2, 4] in deep
```

Fiber raceway is a plastic duct for patch cords and not a tray. It has [a part of its own](../raceway/index.md).

A 12 in ladder and a 12 in basket hold the same cables on paper. What sets them apart is the span, the turns
and the bottom.

## What the codes and standards cover

- **NFPA 70 (NEC) Article 392** covers where tray may be used, how full it may be, its supports, and its use
  as an equipment grounding conductor. Article 300 adds rules for air-handling spaces.
- **ANSI/TIA-569** covers pathways for telecommunications: fill, clearance, and separation from power.
- **NEMA** publishes how tray is made and rated (BI 50015, formerly VE 1) and installed (BI 50016, formerly
  VE 2). In 2025 it added BI 50079 on choosing a type, which was not read for this guide.
- **ANSI/TIA-607** covers bonding.

---

Sources: [`data/tray_sizes.toml`](../../../../reference/data/tray_sizes.md) and
[`pathways.tray`](../../../../reference/pathways/tray.md), with the sources of their values; Eaton, *B-Line
series Cable Tray Systems* (CA302006EN), section C.

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
