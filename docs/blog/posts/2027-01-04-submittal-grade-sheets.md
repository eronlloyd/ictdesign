---
date: 2027-01-04T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: submittal-grade-sheets
draft: true
description: "A sheet set that reads like a submittal: keynotes kept once and tagged everywhere, a key plan in every title block, a general sheet drawn from the set, match lines, pen tables, schedule deltas and a transmittal."
tags:
  - draw
---

# New feature: submittal-grade sheets

A drawing is only half of a submittal. The reviewer also reads the set around it: the notes
that hold on every sheet, the key plan that says where this sheet sits on the floor, the keynote
that says what to do at the tray, and the transmittal that says what was sent, to whom and why.
Drafters keep those by hand, sheet by sheet, and they drift: a keynote edited on one sheet and
not the next, an abbreviation listed that no sheet uses. With 0.6,
[`draw.sheets`](../../reference/draw/sheets.md) builds them from the set itself, following the
U.S. National CAD Standard's conventions for sheet numbers and layout.

<!-- more -->

## One set, its notes kept once

A `SheetSet` holds the sheets and what they share. Here it carries a key plan of the floor, a
register of keynotes, the general notes and the project's abbreviations. Each sheet says which
part of the key plan it shows, and each view tags the keynotes that apply to it: the tray
carries keynote T1 in its own data, so every plan of it is tagged.

```pycon
>>> from ictdesign.draw import Drawing, Meta, Rect, Text
>>> from ictdesign.draw.keynotes import KeynoteRef, KeynoteRegister
>>> from ictdesign.draw.logos import ictdesign_logo
>>> from ictdesign.draw.sheets import Project, Sheet, SheetSet, View
>>> # Notes with a number of their own
>>> notes = (
...     KeynoteRegister()
...     .add("T1", "Bond the cable tray to the TGB.", "27 05 26")
...     .add("T2", "Fire-stop the sleeve after the cables are pulled.", "27 05 28")
... )
>>> # A tray with its note
>>> tray = Rect(
...     1000,
...     2000,
...     16000,
...     600,
...     stroke="#000",
...     width=30.0,
...     meta=Meta(id="tray-1", data=(("keynote", "T1"),)),
... )
>>> # The plan
>>> plan = Drawing().add(
...     Rect(0, 0, 19200, 13200, stroke="#000", width=50.0), tray, Text(9600, 9000, "TR-1, west", 400)
... )
>>> # A small map of the whole building
>>> key = Drawing().add(
...     Rect(0, 0, 19200, 13200, stroke="#000", width=200.0, meta=Meta(id="west")),
...     Rect(19200, 0, 19200, 13200, stroke="#000", width=200.0, meta=Meta(id="east")),
... )
>>> # The set, with its project and logo
>>> ss = SheetSet(
...     Project("Example data center", "P-001", firm="Example Design Group", logo=ictdesign_logo()),
...     [],
...     cover=False,
...     index_number="",
...     keyplan=key,
...     keynotes=notes,
...     general_number="T-002",
...     general_notes=["Bond every rack to the TGB.", "Field verify dimensions before fabrication."],
...     abbreviations={
...         "TGB": "Telecommunications grounding busbar",
...         "UPS": "Uninterruptible power supply",
...     },
... )
>>> # Leave room for the notes
>>> box = ss.split(notes=True)[0]
>>> # Point a note at the sleeve
>>> sleeve = KeynoteRef("T2", (17500, 2300), tag_at=(18200, 4000))
>>> # The plan at 1:50
>>> view = View(plan, box, "1:50", "Floor plan, west", "1", keynotes=(sleeve,))
>>> # Put it on a sheet
>>> ss.sheets.append(Sheet("T-101", "Floor plan, west", [view], key_areas=("west",)))
>>> # Draw the pages
>>> general, floor = ss.pages()
>>> # An empty list: no problems
>>> [(p.kind, p.message) for p in ss.check()]
[]
```

<!-- output: floor as submittal-plan.svg -->
![Sheet T-101: keynote T1 tagged on the tray and T2 with a leader to the sleeve, the keynote list of T1 and T2 in the notes column, and a key plan in the title block with the west half shaded](../images/submittal-plan.svg)

The sheet lists only the keynotes tagged on it, and `check` reports a tag whose key the
register doesn't have, or a keynote no sheet uses.

The general sheet comes from the same set: the general notes numbered, every symbol the views
draw with its meaning, and only the abbreviations some sheet uses. UPS is in the project's list
but on no sheet, so it stays off:

```pycon
>>> # The abbreviations it found on the sheets
>>> ss.abbreviations_used()
{'TGB': 'Telecommunications grounding busbar'}
```

<!-- output: general as submittal-general.svg -->
![Sheet T-002 with the two general notes, the keynote tag symbol, and the one abbreviation used, TGB](../images/submittal-general.svg)

## What else a set does

- **Match lines** ([`draw.marks`](../../reference/draw/marks.md)) where a plan runs across two
  sheets, each naming the sheet it continues on.
- **Pen tables** ([`draw.pens`](../../reference/draw/pens.md)): line weights by layer from
  `data/pens.toml`, in the ISO 128 series of pen widths, so a plot reads the same on any printer.
- **Schedule deltas**: `compare_tables` clouds the rows of a schedule that changed since the
  last revision, and `Table.marks` puts the revision's delta beside each.
- **Checks** before it goes out: sheet numbers, views too big for their box, text too small to
  print.

## The transmittal

An issue goes out with a transmittal: who it goes to and why, every sheet issued at that
revision, and lines to sign. [`draw.transmittal`](../../reference/draw/transmittal.md) draws it
from the set:

```pycon
>>> from ictdesign.draw.sheets import Project, Sheet, SheetSet
>>> from ictdesign.draw.store import Revision
>>> from ictdesign.draw.transmittal import Transmittal, transmittal
>>> # A set of two sheets
>>> ss = SheetSet(
...     Project("Example data center", "P-001", firm="Example Design Group"),
...     [
...         Sheet("T-101", "Floor plan"),
...         Sheet("T-301", "Sections", revisions=("A",)),
...         Sheet("T-501", "Details"),
...     ],
...     revisions=[
...         Revision("A", "2026-12-01", note="Issued for review"),
...         Revision("B", "2026-12-15", note="Issued for permit"),
...     ],
... )
>>> # The letter that goes with them
>>> sent = transmittal(
...     ss, Transmittal("TR-002", "Owner's representative\nExample Owner LLC", "For approval")
... )
>>> # One page to send along
>>> [p.title for p in sent]
['TR-002 Transmittal']
```

<!-- output: sent[0] as submittal-transmittal.svg -->
![Transmittal TR-002 to the owner's representative, for approval at revision B, listing the sheets issued at that revision, with lines to sign at the foot](../images/submittal-transmittal.svg)

T-301 was issued at revision A only, so it isn't on the list. `ss.pdf(sent + ss.pages())` puts
the transmittal in front of the set in one PDF.

## Learn more

- [*Put drawings on sheets as a construction set*](../../howto/drawing-sets.md): every piece of
  the set, step by step.
- [`draw.sheets`](../../reference/draw/sheets.md), [`draw.keynotes`](../../reference/draw/keynotes.md)
  and [`draw.transmittal`](../../reference/draw/transmittal.md).
- The release this came in: [*0.6: IFC, pathways in 3D, security and A/V*](2026-12-20-0-6-ifc-pathways-security-av.md).
