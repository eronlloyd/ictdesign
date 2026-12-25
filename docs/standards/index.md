# Standards

The library follows published standards wherever they exist: TIA-606 for identifiers,
TIA-568 for cabling and polarity, the National CAD Standard for sheets. Where no standard
exists, or where one leaves a gap that drawings from data need filled, the library writes its
own rules down here, in normative text, so the rules and the code that enforces them live
together.

- [The ictdesign format 1.0](format.md) (draft): the file a design is kept in, `*.ict`. What a
  package and a record are, what each part of a design holds, field by field, and the rules for
  the programs that write and read them.
- [TRACE 0.1](trace.md) (draft, also as a [PDF](trace-0.1.pdf)): how to document rack connections so that people can read
  them on a sheet and programs can read them as data. Rack sheets, row bedsheets, detail
  sheets, path traces and the patching schedule, all made from one record.
- [TRACE records](trace-format.md): the record itself, in TOML or JSON, and how
  [`cabling.trace`](../reference/cabling/trace.md) reads, checks and writes it.
- [Model records](records.md): racks, device types, splice plans, assemblies, cables,
  topologies, planning graphs, room plans, markups, versions and design documents as JSON, each with a
  versioned header and a JSON Schema, and the NetBox payloads for device types and cables.

These are the library's own standards, not ANSI/TIA documents, and nothing here claims
compliance with a standard it isn't. Each credits the work it builds on.
