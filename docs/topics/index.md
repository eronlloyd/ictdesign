# Topic guides

Topic guides explain the ideas behind the library: why it works the way it does, and how the
pieces fit together. For the details of a function, see the [reference](../reference/index.md).

- [Units and naming](units.md): metric first, imperial as a translation layer, and units in
  every name.
- [Precision](precision.md): how numbers are held, compared, written and reported.
- [Errors and problems](errors-and-problems.md): when a function raises, and when a design that
  breaks a rule comes back as an answer.
- [API stability](stability.md): which modules are stable, which may still change, and what is
  public.
- [Reference data and citations](data.md): where the numbers come from, and how to add more.
- [The `.sor` trace file format](sor-format.md): how an OTDR trace file is laid out, how each
  fact about it was learned without the standard, and how sure it is.
- [Schematics](schematics.md): how single line diagrams are placed, anchored, labeled and
  layered, with a gallery of every element.
- [Power in ICT designs](power.md): where the ICT designer's power work ends and the
  electrical engineer's begins, what the library checks, and where its numbers come from.
- [How the library maps to IFC](ifc.md): what each part of a layout becomes in an IFC file,
  the two schemas, property sets, GlobalIds and the model's frame.
- [Physical security in ICT designs](security.md): what the `security` package covers in
  0.6, from door hardware to camera coverage and recording, the codes it cites and what is
  still pending validation.
- [A/V rooms in ICT designs](av.md): what the `av` package covers in 0.6, from rooms and
  seating to displays, sightlines and devices, the standards it cites and what is still
  pending validation.
- [Coming from schemdraw](schemdraw.md): the schematic API next to schemdraw's.

For the idea behind the library as a whole, see the article
[ICT design as code](../blog/posts/2026-12-13-infrastructure-as-code.md).

More guides, one for each area of the library, are on the way.
