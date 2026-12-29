---
date: 2027-01-21T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: how-a-sheet-is-made
draft: true
description: "One reference sheet followed from a row of sourced data through the model and the drawing to the finished page, with the tests that keep it right."
tags:
  - refsheets
  - draw
---

# How a reference sheet is made

The [reference sheets](../../resources/index.md) look like something a designer laid out. None of
them was. This post follows one, *A door, wired*, from the row of data at the bottom to the page
at the top, because the way it is built is the reason to trust it.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. Standards values are cited by clause and marked to be verified until they are checked.

## It starts with a row

Reference values live in data files, and every row has to say where it comes from. This is the
row for the wires to an electrified lock:

```pycon
>>> from ictdesign.data import rows
>>> # One row of the data
>>> row = next(r for r in rows("security_access", "wire") if r["slug"] == "lock-power")
>>> # Two wires of 18 AWG, still to be verified
>>> row["conductors"], row["awg"], row["needs_validation"]
(2, 18, True)
>>> # Where it comes from
>>> print(row["source"])
Common access control practice; size it for the voltage at the lock (security.lock_power)
```

`needs_validation` means nobody has checked it against a maker's instructions yet. The sheet has
to say so too. Standards get the same treatment: a row cites the document and clause and never
copies the text.

## A model reads it

The sheet doesn't read data files. It asks the models a design uses. Here the wiring model lists
what runs to the example door:

```pycon
>>> from ictdesign.refsheets.door_wired import example_door
>>> from ictdesign.security.wiring import groups, wiring_detail
>>> # The cables of the example door
>>> [(g.name, g.spec) for g in groups(example_door())]
[('Lock power', '2C 18 AWG'), ('Reader, OSDP', '2 pr 22 AWG shielded'), ('Door position switch', '2C 22 AWG'), ('Request to exit', '4C 22 AWG')]
```

The longest lock run on the sheet isn't looked up anywhere. It comes from trying lengths until
the lock power check reports that the voltage is too low:

```pycon
>>> from ictdesign.refsheets.door_wired import lock_run_m
>>> # How far that wire reaches at 24 V, and at 12 V
>>> lock_run_m("18 AWG Cu", 24), lock_run_m("18 AWG Cu", 12)
(57, 14)
```

So if someone corrects the lock's current in the data, the sheet's distances move with it.

## A drawing shows it

The picture is a library drawing too, the same wiring detail that goes in a drawing set:

```pycon
>>> # Draw how to connect the door
>>> detail = wiring_detail(example_door())
```

<!-- output: detail as how-a-sheet-is-made-detail.svg -->
![The door in elevation with its reader, lock, power transfer, door position switch and request to exit wired to a junction box above the head](../images/how-a-sheet-is-made-detail.svg)

Blocks (a table, a chart, a drawing, a paragraph) are placed by their measured sizes with a gap
between, so a longer label pushes its neighbor along instead of running into it. `page` adds the
title, notes, sources and credit for the size you ask for:

```pycon
>>> from ictdesign.refsheets import sheet
>>> # The finished sheet
>>> s = sheet("a-door-wired")
>>> page = s.page("wide")
>>> # No problems, and what still has to be verified
>>> s.check("wide"), s.verify
([], ('conductor counts, lock loads and voltage limits in security_access (#412)',))
```

<!-- output: page as how-a-sheet-is-made-page.svg -->
![The finished A door, wired sheet: the wiring detail, a table of what runs to each device, the longest lock run by wire size, and the notes, sources and values still to be verified](../images/how-a-sheet-is-made-page.svg)

`check` found no text too small to read at that size.

## A test pins it

The finished page is stored as a fingerprint. If any change to the library alters the sheet, a
test fails until the author looks at it and raises the revision in the footer:

```pycon
>>> # Its fingerprint, and how often it changed
>>> len(s.digest("wide")), s.revision
(64, 4)
```

That catches the change nobody meant to make. A second test checks one number by hand, from
Ohm's law, since a fingerprint only proves the sheet is the same, not that it is right.

## Learn more

- [Make a reference sheet](../../howto/reference-sheets.md): write one of your own
- [A reference library for ICT design](2027-01-20-reference-library.md): what the library holds
- [From door to panel](2027-01-18-from-door-to-panel.md): the wiring model this sheet draws
- [`refsheets`](../../reference/refsheets.md): the sheets and the blocks they are laid out with
