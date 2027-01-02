---
date: 2027-01-26T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: superpod-cable-sheets
draft: true
description: "Every cable that one scalable unit of nine NVIDIA DGX SuperPOD architectures takes, drawn on 13 sheets, with how each count is known and what is still open."
tags:
  - network
  - cabling
---

# New feature: every cable in nine NVIDIA SuperPODs

Ask how many cables a GPU cluster takes and you get a table of part numbers, if you are lucky.
NVIDIA publishes one for some of its DGX SuperPOD designs and none for others, and the tables
have slips in them. With 0.7, the library has the counts for nine designs, and
[13 sheets](../../resources/nvidia-cable-sheets.md) that draw every cable. Each number says where it
came from.

<!-- more -->

## One block at a time

A SuperPOD grows by repeating a **scalable unit** (SU): 32 DGX H100 systems, for example, or eight
racks of GB300 NVL72. So the useful count is the one for a single SU, split by the network each
cable serves. This is the first sheet:

[![The network and the cables of each fabric, for one scalable unit of nine DGX SuperPOD reference
architectures](../../resources/images/nvidia-su-cables-overview.svg)](../../resources/files/nvidia-su-cables.pdf)

The other sheets take one architecture each, then list part numbers by length, compare our counts
with NVIDIA's, and name the documents. You can [download all 13 as a
PDF](../../resources/files/nvidia-su-cables.pdf).

The same counts are in [`network.su_cables`](../../reference/network/su_cables.md). Here is one SU of
DGX B200:

```pycon
>>> from ictdesign.network.su_cables import su_counts
>>> # The cords of one SU, and how each count is known
>>> for c in su_counts("dgx-b200"):
...     if c.item.endswith("cord"):
...         print(f"{c.fabric:12}{c.item:20}{c.quantity:4}  {c.status}")
compute     node to leaf cord    256  calculated
compute     leaf to spine cord   256  calculated
storage     node to leaf cord     64  calculated
in-band     node to leaf cord     32  inferred
out-of-band management cord      163  calculated
```

## How do we know?

The last column is the point of the whole exercise. *Published* means that the number is in
NVIDIA's document, and *calculated* means that it follows from the document's other numbers.
*Inferred* and *assumed* are weaker, and say so. The reason is kept with the count:

```pycon
>>> # Why a count is only inferred
>>> [c.basis for c in su_counts("dgx-b200") if c.status == "inferred"]
['NVIDIA lists 254 node optics but 134 cords, so each cord must serve two ports']
```

NVIDIA's documents for the GB200, GB300 and Vera Rubin NVL72 name no cables or optics at all. Every
part on those three sheets is marked *Part inferred*.

## Checked against NVIDIA's own tables

Where NVIDIA does give totals, the one-SU counts should multiply up to them:

```pycon
>>> from ictdesign.network.su_cables import architectures, published_totals
>>> # Every total that NVIDIA gives, and how many of them ours match
>>> totals = [t for slug in architectures() for t in published_totals(slug)]
>>> len(totals), sum(t.difference == 0 for t in totals)
(27, 24)
```

The other three look like slips in the tables. One lists 2,034 optics where its own cables, two to
an optic, need 2,304. NVIDIA hasn't confirmed that, so they stay on the sheets as open questions:

```pycon
>>> from ictdesign.network.su_cables import open_questions
>>> # What doesn't add up in one of them
>>> print(open_questions("dgx-rubin-nvl8")[0])
The table lists 2,034 leaf optics facing the nodes, but 4,608 cords at two to an optic need 2,304. The B300 Ethernet table follows that rule
```

## A plug that isn't full

The B200's in-band network uses a **splitter cord**: one MPO-12 plug at the switch, and two at the
servers. An MPO-12 plug has 12 positions, but only 8 carry light, so each leg gets 4. The library
used to expect a fiber in every position and refused the cord. Now an assembly line can say how many
there are, with `fibers 8`:

```pycon
>>> from ictdesign.cabling.assemblies import assembly_drawing
>>> from ictdesign.cabling.build import parse
>>> from ictdesign.network.su_cables import su_part_types
>>> # The cord as one line of text, which is all its drawing needs
>>> line = su_part_types()["mpo12-mmf-splitter"].assembly
>>> print(line)
MPO-12/APC/unpinned → 2 × MPO-12/APC/unpinned, OM4, 30 m, type B, legs 0.5 m, fibers 8, od 3 mm
>>> d = assembly_drawing(parse(line), width_mm=360)
```

<!-- output: d as mpo12-splitter-cord.svg -->
![A 30 m splitter cord with its slack coiled, one MPO-12 plug at the left and two at the right, both end faces with their unlit positions dark, and the position each of the eight fibers goes to](../images/mpo12-splitter-cord.svg)

The map under the cord matches the one NVIDIA publishes for this part. The leg length is our
assumption, since NVIDIA's text gives none, and the sheets say that too.

`width_mm` is new as well. It widens a drawing by lengthening only the straight cable, so the plugs
and the coil keep their shape. That is how the cords line up on the sheets.

## From a count to an order

A count isn't an order until the cables have lengths, and those depend on the hall. Once you have a
routed length with its slack, take the next one up:

```pycon
>>> from ictdesign.network.su_cables import cord_part_number
>>> # 17 m routed, slack included: the length to order, and its part number
>>> cord_part_number("mpo12-mmf-splitter", 17)
(20, '980-9I556-00N020')
```

The counts leave out storage arrays, uplinks shared by several SUs, trunks, patch panels and spares.
Confirm part numbers with NVIDIA before you order. This is an independent study, not made or endorsed
by NVIDIA.

## Learn more

- [NVIDIA DGX SuperPOD cable sheets](../../resources/nvidia-cable-sheets.md), with the PDF.
- [`network.su_cables`](../../reference/network/su_cables.md) and its data,
  [`su_cables.toml`](../../reference/data/su_cables.md), with a source on every row.
- The [H100](../../resources/design-guides/h100-cluster/index.md) and
  [GB300 NVL72](../../resources/design-guides/gb300-cluster/index.md) design guides, which take one
  SU from its first ideas to its cable order.
- [Cable tray per MW of IT load](2027-01-04-tray-per-mw.md), for the pathways that hold all this.
- The plan: [#1040](https://github.com/eronlloyd/ictdesign/issues/1040).
