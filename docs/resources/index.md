# Resources

Three kinds of reading go with the library: design guides, which teach a topic in depth over several
pages; reference sheets, which put one topic on one page to look up, print and pin up; and cable
sheets for NVIDIA's reference architectures.

## Design guides

[![One DGX H100 scalable unit: 31 nodes in eight racks, eight leaves and four
spines](design-guides/h100-cluster/images/scalable-unit.svg)](design-guides/h100-cluster/index.md)

A [design guide](design-guides/index.md) works through one system from its first ideas to a finished
design, with the reasons for each decision and code that makes every number and drawing.

- [Designing an NVIDIA H100 cluster](design-guides/h100-cluster/index.md): what a cluster is, what
  its components do and what a scalable unit is, then the fabric, racks, power, hall and cabling of
  248 GPUs, and how it grows to 1,016.
- [Designing a GB300 NVL72 cluster](design-guides/gb300-cluster/index.md): a cluster whose building
  block is a whole liquid-cooled rack, with its weight, power, water and fiber, from 576 GPUs to
  9,216.
- [Designing a telecommunications room](design-guides/telecom-room/index.md): the room behind an
  office floor, from the outlets to the rack and its addresses, and how it repeats up a building.
- [Designing a PON for a neighborhood](design-guides/pon-neighborhood/index.md): fiber to 500 homes
  over glass that takes no power, from the central office to the front door, with its streets, light,
  poles or ducts, addresses and tests.
- [Designing an animation](design-guides/animation/index.md): what should move, how fast and where
  people look, from one finished drawing to an animation that explains it.

## Reference sheets

[Reference sheets](reference-sheets.md) are drawn from the library's models and data, each with its
sources, as PDF, PNG, SVG and data files. They cover:

- [Fiber and optical](reference-sheets.md#fiber-and-optical), [testing and
  OTDR](reference-sheets.md#testing-and-otdr) and [connectors and
  pluggables](reference-sheets.md#connectors-and-pluggables)
- [Copper](reference-sheets.md#copper), [pathways and
  spaces](reference-sheets.md#pathways-and-spaces) and [power](reference-sheets.md#power)
- [PON and FTTx](reference-sheets.md#pon-and-fttx), [wireless and
  DAS](reference-sheets.md#wireless-and-das) and [networking](reference-sheets.md#networking)
- [Physical security and A/V](reference-sheets.md#physical-security-and-av), and [standards and
  units](reference-sheets.md#standards-and-units)

## NVIDIA cable sheets

[NVIDIA DGX SuperPOD cable sheets](nvidia-cable-sheets.md) list every cable that one scalable unit of
nine reference architectures takes, from the H100 to Vera Rubin, by fabric: each one drawn, with the
optic at each end, NVIDIA's part, the count and how that count is known.

## More to look up

- [Data files](../reference/data/index.md): every table of reference data in the library, each row
  with its source.
- [Record schemas](../standards/records.md#json-schemas): a JSON Schema for each model record, for
  checking them in any language.
- [Press kit: overview](../press/ictdesign-overview.pdf) (PDF): what the library is for, its
  features and its roadmap.
- [Press kit: product sheet](../press/ictdesign-product-sheet.pdf) (PDF): one page.
- [Press kit: feature catalog](../press/ictdesign-feature-catalog.pdf) (PDF): each feature with its
  code and drawing.

<script>
  // The reference sheets were on this page until they got their own: an old link to one of them
  // (/resources/#copper) goes to it there.
  if (location.hash && !document.getElementById(decodeURIComponent(location.hash.slice(1)))) {
    location.replace("reference-sheets/" + location.hash);
  }
</script>
