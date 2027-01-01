# Reference data and citations

The library's numbers live in TOML files in `ictdesign/data`, one per product family or
published table, read by the module that uses them. Every row names its `source`: the
standard, clause and edition, or the data sheet, that the values came from.

## Rules for data

- **Cite every row.** A value without a source can't be checked, so it isn't added.
- **Write values as published.** Keep the published unit in the key (`od_in`, `max_il_db`), and
  let the module convert them. This makes each row easy to check against its source.
- **Prefer public sources.** ITU-T Recommendations are free to read, and so are many data
  sheets. Where a value comes from a standard that isn't freely available, it is tracked in an
  issue with the [`needs-validation`](https://github.com/eronlloyd/ictdesign/labels/needs-validation)
  label until it can be checked. The row's
  `source` says *needs validation* until then, and [`validation.pending`](../reference/validation.md)
  lists every such row, with the kind of source it cites (a code, a standard, an owner's
  requirement and so on) from [`source_kinds.toml`](../reference/data/source_kinds.md).
- **Test every row.** The test suite loads every file and checks every row's fields, so a
  typo fails a pull request.

## Design resources: NVIDIA, AMD and OCP

Standards set the rules; the platforms that AI data halls are built for set much of the rest.
The library takes the published specifications and reference architectures (RAs) of NVIDIA,
AMD and the Open Compute Project (OCP) into its core data as design resources, alongside
TIA, BICSI, IEEE and ITU-T:

- **NVIDIA:** the DGX SuperPOD and GB200 NVL72 reference architectures and transceiver
  documents give the scalable units, rails, switch and cable counts, optics and rack power
  that `network.rail`, `planning` and the fabric fiber counts build on (`data/superpods.toml`,
  `data/racks.toml`, `data/transceivers.toml`). [`su_cables.toml`](../reference/data/su_cables.md)
  adds the cords and optics one scalable unit takes, read by
  [`network.su_cables`](../reference/network/su_cables.md), and drawn as the
  [NVIDIA cable sheets](../resources/nvidia-cable-sheets.md).
- **AMD:** the Helios rack-scale platform gives its compute trays, scale-out ports and
  switches, provisional until AMD publishes its reference architecture in full.
- **OCP:** where an OCP document applies, it is the primary reference for AI hall layout,
  rack and power: the Open Data Center ML design principles (the `ocp-ml` hall profile in
  `data/clearances.toml`, checked by `spaces.hall`) and Open Rack V3 (`data/ocp.toml`,
  `power.ocp`), whose frame and accessories are in `data/assemblies_racks.toml`.
  [`ocp_documents.toml`](../reference/data/ocp_documents.md) lists every OCP document in use.
  TIA, BICSI and NVIDIA fill the gaps, and where a standard or the adopted code
  is stricter, it still governs.

These follow the same rules as every other row: each value cites its document, revision and
section, is written as published, and is marked provisional until it has been checked. Values
are cited, never copied: the documents' text and tables are not reproduced, and no vendor
product data (names, part numbers, prices) is scraped or shipped. The one exception is
`su_cables.toml`: it gives NVIDIA's part numbers, never prices, for the cords and optics that its
reference architectures list or need, and marks each number the document itself doesn't give. Issue
[#181](https://github.com/eronlloyd/ictdesign/issues/181) tracks each OCP document from
review to adoption.

## Editions

Standards are revised. A row's `source` names the edition it was taken from, and when a new
edition appears the rows are checked against it before the citation changes.

## Every file, with its sources

The [data files reference](../reference/data/index.md) shows every table of every file, with
each row's source. It is generated from the TOML when the documentation is built, so it can't
drift from the data. Files whose values are still being checked against their standard are
marked provisional there.
