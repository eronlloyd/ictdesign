# NVIDIA DGX SuperPOD cable sheets

How many cables does one scalable unit take, which ones, and what plugs into each end? These 13
sheets answer that for nine of NVIDIA's DGX SuperPOD reference architectures, fabric by fabric. Each
count says how it is known, and what NVIDIA's documents leave open is marked where it matters.

[Download the sheets (PDF, 13 pages, A3)](files/nvidia-su-cables.pdf){ .md-button }

[![Sheet 1: the network and the cables of each fabric, for one scalable unit of nine DGX SuperPOD
reference architectures](images/nvidia-su-cables-overview.svg)](files/nvidia-su-cables.pdf)

A **scalable unit** (SU) is the block an architecture repeats: 32 DGX H100 systems, for example, or
eight GB300 NVL72 racks. [The scalable unit](design-guides/h100-cluster/scalable-unit.md) explains
why clusters are built this way.

## What is on the sheets

| Sheets | What they show |
| --- | --- |
| 1 | What each fabric runs on, and its cables, for all nine |
| 2 to 10 | One architecture each: every cable drawn, what it connects, the optic at each end, NVIDIA's part, the count and what the count rests on |
| 11 | The part number of each MPO-12 cord at each length NVIDIA lists |
| 12 | The counts against NVIDIA's own totals, and the open questions |
| 13 | The documents, with their versions and dates |

Sheet 4, the DGX B200, has a cable of each main kind:

[![Sheet 4: the cables of one DGX B200 scalable unit by fabric, each cord drawn with the optic at
each end, its part, its count and the basis of the count](images/nvidia-su-cables-b200.svg)](files/nvidia-su-cables.pdf)

The line in blue under each cable is its assembly line. Give it to
[`cabling.build`](../reference/cabling/build.md) to draw the cable or to list its fibers, at any
length.

## The nine architectures

The sheets are drawn from [`su_cables.toml`](../reference/data/su_cables.md), which
[`network.su_cables`](../reference/network/su_cables.md) reads:

```pycon
>>> from ictdesign.network.su_cables import architectures, su_counts
>>> # Count the cords of one scalable unit, without the optics
>>> for slug, a in architectures().items():
...     cords = [c for c in su_counts(slug) if not c.item.endswith("optic")]
...     total = sum(c.quantity or 0 for c in cords)
...     print(f"{slug:21}{a.nodes_per_su:4} {a.node}s {total:6,} cables")
dgx-h100               32 nodes    715 cables
dgx-h200               32 nodes    715 cables
dgx-b200               32 nodes    771 cables
dgx-b300-ethernet      64 nodes  2,625 cables
dgx-b300-xdr           72 nodes  1,780 cables
dgx-gb200             144 compute trays  2,584 cables
dgx-gb300             144 compute trays  2,104 cables
dgx-vera-rubin-nvl72  144 compute trays  3,256 cables
dgx-rubin-nvl8         72 nodes  1,332 cables
```

The Rubin NVL8 total leaves out its management cords, because NVIDIA's document doesn't count them.

## How each count is known

Every count has one of these beside it:

- **Published:** the number is in NVIDIA's document.
- **Calculated:** it follows from that document's numbers. A quarter of a table for four SUs is
  calculated, for example.
- **Inferred:** it comes from a sister document, or from the type of port.
- **Assumed:** it is the best guess there is, and needs confirming.

A part number can be in question too. The documents for the GB200, GB300 and Vera Rubin NVL72 name no
cables or optics at all, so every part on those three sheets says *Part inferred*.

Scaled up to the size of NVIDIA's own tables, 24 of 27 counts match. These three don't:

```pycon
>>> from ictdesign.network.su_cables import published_totals
>>> # Print only the totals that differ from the published ones
>>> for slug in architectures():
...     for t in published_totals(slug):
...         if t.difference:
...             print(f"{slug}, {t.name}: {t.counted:,} here, {t.published:,} in NVIDIA's table")
dgx-b300-xdr, compute switch optics: 6,912 here, 6,642 in NVIDIA's table
dgx-rubin-nvl8, compute switch optics: 6,912 here, 6,642 in NVIDIA's table
dgx-rubin-nvl8, in-band cords: 301 here, 589 in NVIDIA's table
```

Sheet 12 gives the evidence for each. They look like slips in the tables, but NVIDIA hasn't
confirmed that.

## Find a part number

The counts are of cables, not lengths, because lengths depend on your hall. Route each cable, add its
slack, and take the next length up:

```pycon
>>> from ictdesign.network.su_cables import cord_part_number
>>> cord_part_number("mpo12-smf-cord", 22.5)  # meters, slack included
(30, '980-9I58G-00N030')
```

The [H100](design-guides/h100-cluster/cable-catalog.md) and
[GB300](design-guides/gb300-cluster/cabling.md) design guides do this for a whole hall, from the
trays to the order.

## Where the design guides differ

The guides design one cluster in one hall, and make choices the sheets don't:

- The [H100 guide](design-guides/h100-cluster/index.md) counts 31 nodes, since one place in the SU
  goes to the fabric manager. The sheet counts all 32.
- The [GB300 guide](design-guides/gb300-cluster/index.md) runs its Ethernet network on single-mode
  cords, so that one kind of cord serves both fabrics. The sheet infers multimode, which is what
  NVIDIA lists for the same ports on the B300. Either works, if the optics at both ends match.

## What is left out

The counts leave out storage arrays, control plane nodes, uplinks that several SUs share, trunks,
patch panels, spares and slack. Confirm part numbers with NVIDIA before you order. NVIDIA revises
these documents in place, so check sheet 13 against the current versions first.

To draw the sheets yourself, run
[`examples/sheets/su_cables.py`](https://github.com/eronlloyd/ictdesign/blob/main/examples/sheets/su_cables.py).

## Sources

NVIDIA's nine reference architectures and its product specifications for the cords and optics, each
named on its row in [`su_cables.toml`](../reference/data/su_cables.md).

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent study. It is not written, reviewed or endorsed by NVIDIA. NVIDIA and DGX are its trademarks.
