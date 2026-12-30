# Cables, cords and their catalog

This page counts everything to buy. The cable comes on reels and is cut on site. The cords and drops
come with connectors fitted, so each length needs a part number, and the page writes a catalog with a
specification sheet for each. You can [download the catalog as a PDF](files/pon-cable-catalog.pdf).

## The bill of materials

```pycon
>>> from ictdesign.draw import Drawing
>>> from ictdesign.network.pon.ftth import bom_table, design
>>> from ictdesign.spaces.towns import town
>>> # Design the network, then list what it takes
>>> net = design(town(500, seed=0), pon_class="xgs-pon-n1")
>>> table = bom_table(net, title="The neighborhood: bill of materials")
>>> d = Drawing(title=table.title, units="mm").add(*table.draw(12, 12))
```

<!-- output: d as bom.svg -->
![The bill of materials: OLTs, optics, ONTs, hubs, splitters, terminals, closures, attenuators, cable by fiber count, drops, splices and cords](images/bom.svg)

The lengths are for the plan with cables in the streets. They include slack but no waste, so order
whole reels.

## Drops in fixed lengths

A drop with connectors fitted at the factory comes in fixed lengths. This guide stocks six. Each home
gets the next longer one, and what is left over is coiled at the house:

```pycon
>>> from collections import Counter
>>> # Drops come in stock lengths: round each one up
>>> stock_m = (30, 45, 60, 90, 150, 250)
>>> drops_m = [cable.length_m for cable in net.cables if cable.level == "drop"]
>>> need = Counter(min(s for s in stock_m if s >= length_m) for length_m in drops_m)
>>> for length_m, count in sorted(need.items()):
...     print(f"{length_m:3} m  {count:3}")
 30 m  150
 45 m  172
 60 m  102
 90 m   51
150 m   18
250 m    7
>>> # The spare length left over on an average drop
>>> left_over_m = sum(length_m * count for length_m, count in need.items()) - sum(drops_m)
>>> round(left_over_m / len(drops_m), 1)
10.2
```

On average, 10 m is left over at each home. More lengths would waste less and need more shelves. The seven longest
lead to factories and other large lots. For those, a small cable of 12 fibers with a splice at each
end may be the better answer.

## Write the catalog

The other cords are all alike: one fiber with a green, angled SC connector on each end. In the
central office they join the OLT to the ODF, and in a hub they join a splitter to a home's fiber.

A catalog lists each assembly once, as a line of text that says what is on each end, the cable and
the length. [`cabling.catalog`](../../../reference/cabling/catalog.md) reads the lines, checks that
each can be made, and gives each a generic part number:

```pycon
>>> from ictdesign.cabling import catalog
>>> # What each length is for, and how many
>>> uses = {
...     3: ("Hub patch cord", 500),
...     10: ("OLT to ODF cord", len(net.splitters)),
...     **{length_m: ("Drop", need[length_m]) for length_m in stock_m},
... }
>>> heading = """
... [catalog]
... title = "PON cords and drops, 500 homes"
... revision = "A"
... date = "2026-12-25"
... notice = "© 2026 ictdesign.dev · CC BY 4.0"
... """
>>> # One catalog entry for each length
>>> rows = [
...     f'[[sku]]\nname = "{use}, {length_m} m"\ntext = "SC/APC → SC/APC, OS2, {length_m} m"\n'
...     for length_m, (use, _) in uses.items()
... ]
>>> cat = catalog.read(heading + "\n".join(rows))
>>> # An empty result: every entry can be built
>>> cat.problems
[]
>>> for a in cat.assemblies:
...     print(f"{a.part_number:18} {a.name}")
SCA-SCA-OS2-3M-A   Hub patch cord, 3 m
SCA-SCA-OS2-10M-A  OLT to ODF cord, 10 m
SCA-SCA-OS2-30M-A  Drop, 30 m
SCA-SCA-OS2-45M-A  Drop, 45 m
SCA-SCA-OS2-60M-A  Drop, 60 m
SCA-SCA-OS2-90M-A  Drop, 90 m
SCA-SCA-OS2-150M-A Drop, 150 m
SCA-SCA-OS2-250M-A Drop, 250 m
```

The numbers are generic, not a manufacturer's. `SCA-SCA-OS2-45M-A` has an SC connector with an
angled (A) end on both sides of 45 m of OS2 single-mode fiber.

The catalog describes the glass and its connectors. For the drops, add to your order what the
number can't say: an outdoor cable made for poles or for ducts, and the sealed, hardened connector
that fits your terminals. Those differ from maker to maker, so choose the terminals first.

## The specification sheets

```pycon
>>> # One drawing for each assembly
>>> sheets = catalog.sheets(cat)
>>> patch = sheets[0]
```

<!-- output: patch as sheet-patch.svg -->
![Specification sheet of the 3 m hub patch cord: the cord and both green SC/APC end faces, its construction, loss limits and part number](images/sheet-patch.svg)

```pycon
>>> drop = sheets[3]
```

<!-- output: drop as sheet-drop.svg -->
![Specification sheet of the 45 m drop, drawn with its length as a coil](images/sheet-drop.svg)

## What to order

This guide adds 5 % of each part number as spares, and never fewer than two:

```pycon
>>> from math import ceil
>>> from ictdesign.draw.sheets import Column, Table
>>> columns = [
...     Column("Part number", 48),
...     Column("Assembly", 48),
...     Column("Needed", 18, "end"),
...     Column("Spare", 16, "end"),
...     Column("Order", 16, "end"),
... ]
>>> schedule = Table(cat.title, columns, size=2.6)
>>> for a, (_, count) in zip(cat.assemblies, uses.values(), strict=True):
...     # Spares: 5 %, and at least two
...     spare = max(2, ceil(count * 0.05))
...     schedule.rows.append((a.part_number, a.name, str(count), str(spare), str(count + spare)))
>>> schedule.notes = ["Drops: outdoor cable and hardened connector to suit the terminals.", cat.notice]
>>> d = Drawing(title=schedule.title, units="mm").add(*schedule.draw(12, 12))
```

<!-- output: d as cord-order.svg -->
![The order: each part number, what it is, how many are needed, the spares and how many to order](images/cord-order.svg)

Buy the drops as customers sign up, not all at once. At a take rate of 60 %, 200 of these stay on the
shelf.

## The whole catalog

```pycon
>>> from ictdesign.draw.pdf import pdf_pages
>>> # The order on a letter page, landscape, with the drawings behind it
>>> order = Drawing(view=(0, 0, 279.4, 215.9), title=schedule.title, units="mm")
>>> _ = order.add(*schedule.draw(24, 20))
>>> pages = [order, *sheets]
>>> book = pdf_pages(pages, title=cat.title, author="ictdesign.dev", subject=cat.notice, invariant=True)
```

<!-- output: book as files/pon-cable-catalog.pdf -->
[Download the catalog (PDF)](files/pon-cable-catalog.pdf)

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. The town in it is fictional.
