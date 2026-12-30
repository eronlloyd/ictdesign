# Cables, cords and their catalog

This page counts everything to buy for Level 3. The horizontal cable comes in boxes and is ended on site. The cords come
finished, so each needs a part number, and the page writes a catalog with a specification sheet for each. You can [download
the catalog as a PDF](files/telecom-room-catalog.pdf).

## Materials

| Item | Quantity | From |
| --- | --- | --- |
| Category 6A cable, 305 m boxes | 15 | [The floor](floor.md) |
| Jacks, Category 6A | 168 | Two for each of 84 outlets |
| Patch panels, 48 ports | 4 | [The rack](rack.md) |
| Riser cable, 24 fibers OS2 | 2, one on each path | [The whole building](scaling.md) |
| Basket tray, 6 in by 4 in | Two runs, west and east | [Pathways](pathways.md) |
| Racks, 42 units | 2 | [The room](room.md) |

Buy 5 % more jacks than you need, and the cable from a single maker as part of the same system as the jacks and the
panels. The warranty usually depends on it.

## The cords

Cords are the part that people touch, and the part most often at fault. Buy them finished and tested. A cord made on
site is rarely as good, and costs more once you count the time.

```pycon
>>> from ictdesign.cabling import catalog
>>> # What each cord is for, its build text, and how many
>>> uses = [
...     ("Panel to switch", "RJ45 → RJ45, Cat6A, 0.5 m", 88),
...     ("Desk and meeting table", "RJ45 → RJ45, Cat6A, 3 m", 80),
...     ("Access point", "RJ45 → RJ45, Cat6A, 1.5 m", 8),
...     ("Switch uplink", "2 × LC/UPC → 2 × LC/UPC, OS2, 2 m", 6),
... ]
>>> heading = """
... [catalog]
... title = "Cords for one floor, TR-3"
... revision = "A"
... date = "2026-12-25"
... notice = "© 2026 ictdesign.dev · CC BY 4.0"
... """
>>> rows = [f'[[sku]]\nname = "{name}"\ntext = "{text}"\n' for name, text, _ in uses]
>>> cat = catalog.read(heading + "\n".join(rows))
>>> # An empty result: every entry can be built
>>> cat.problems
[]
>>> for a in cat.assemblies:
...     print(f"{a.part_number:22} {a.name}")
RJ45-RJ45-C6A-0.5M-A   Panel to switch
RJ45-RJ45-C6A-3M-A     Desk and meeting table
RJ45-RJ45-C6A-1.5M-A   Access point
2LCU-2LCU-OS2-2M-B     Switch uplink
```

The part numbers are generic, not a manufacturer's.

## The specification sheets

```pycon
>>> # One drawing for each assembly
>>> sheets = catalog.sheets(cat)
>>> panel_cord = sheets[0]
```

<!-- output: panel_cord as sheet-panel-cord.svg -->
![Specification sheet of the cord between panel and switch: the cord, both RJ45 plugs, its construction, its limits and its part number](images/sheet-panel-cord.svg)

```pycon
>>> uplink = sheets[3]
```

<!-- output: uplink as sheet-uplink.svg -->
![Specification sheet of the 2 m duplex LC cord for the switch uplinks](images/sheet-uplink.svg)

## What to order

This guide adds 5 % of each part number as spares, and never fewer than two:

```pycon
>>> from math import ceil
>>> from ictdesign.draw import Drawing
>>> from ictdesign.draw.sheets import Column, Table
>>> columns = [
...     Column("Part number", 56),
...     Column("Assembly", 60),
...     Column("Needed", 18, "end"),
...     Column("Spare", 16, "end"),
...     Column("Order", 16, "end"),
... ]
>>> schedule = Table(cat.title, columns, size=2.6)
>>> for a, (name, _, count) in zip(cat.assemblies, uses, strict=True):
...     # Spares: 5 %, and at least two
...     spare = max(2, ceil(count * 0.05))
...     schedule.rows.append((a.part_number, name, str(count), str(spare), str(count + spare)))
>>> schedule.notes = ["Each desk also needs a short cord from the phone to the computer.", cat.notice]
>>> d = Drawing(title=schedule.title, units="mm").add(*schedule.draw(12, 12))
```

<!-- output: d as cord-order.svg -->
![The order: each part number, where it is used, how many are needed, the spares and how many to order](images/cord-order.svg)

## The whole catalog

```pycon
>>> from ictdesign.draw.pdf import pdf_pages
>>> # The order on a letter page, landscape, with the drawings behind it
>>> order = Drawing(view=(0, 0, 279.4, 215.9), title=schedule.title, units="mm")
>>> _ = order.add(*schedule.draw(24, 20))
>>> pages = [order, *sheets]
>>> book = pdf_pages(pages, title=cat.title, author="ictdesign.dev", subject=cat.notice, invariant=True)
```

<!-- output: book as files/telecom-room-catalog.pdf -->
[Download the catalog (PDF)](files/telecom-room-catalog.pdf)

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. The building in it is fictional.
