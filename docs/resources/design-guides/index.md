# Design guides

A design guide takes one system from its first ideas to a finished design, over several pages. It
explains the concepts and the vocabulary, works through each decision with its reasons, and draws
the result. Every number and drawing is made by code on the page that you can run and change.

## The guides

### [Designing an NVIDIA H100 cluster](h100-cluster/index.md)

A scalable unit of 31 DGX H100 systems and 248 GPUs, from the fundamentals to the last fiber cord,
then grown to four units and 1,016 GPUs.

[![One DGX H100 scalable unit: 31 nodes in eight racks, eight leaves and four
spines](h100-cluster/images/scalable-unit.svg)](h100-cluster/index.md)

- [Cluster fundamentals](h100-cluster/fundamentals.md): what a cluster is, [what each key component
  does](h100-cluster/components.md) and [the scalable unit](h100-cluster/scalable-unit.md).
- [The compute fabric](h100-cluster/compute-fabric.md) and [the other three
  networks](h100-cluster/other-networks.md).
- [Racks, power and cooling](h100-cluster/racks.md), [the hall and its cable
  routes](h100-cluster/hall.md), and [optics and cabling](h100-cluster/cabling.md).
- [The cable assembly catalog](h100-cluster/cable-catalog.md), with a specification sheet for each
  part number and a PDF to download.
- [From one SU to four](h100-cluster/scaling.md).

## Which page do you need?

| You want to | Read |
| --- | --- |
| Learn a topic and design a whole system | A design guide |
| Do one task with the library | A [how-to guide](../../howto/index.md) |
| Look up a value or a rule at your desk or on site | A [reference sheet](../reference-sheets.md) |
| Know what a function takes and returns | The [API reference](../../reference/index.md) |

---

© 2026 ictdesign.dev · CC BY 4.0
