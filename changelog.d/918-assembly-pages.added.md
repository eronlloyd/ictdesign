**Long assemblies over pages and sheets.** `cabling.assemblies.assembly_pages` draws an assembly or
hybrid cable to scale over as many pages as it needs, never cutting a plug, leg or slack coil.
`sheets=` on it, `channel_pages` and `draw.paginate` names the sheets of a `SheetSet`, so match lines
link between them, and `draw.paginate.fit_problems` warns when one page would print text too small.
See [Spread a long cable drawing over pages](https://www.ictdesign.dev/howto/long-drawings/) (#918).
