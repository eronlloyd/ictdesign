`draw.sequence` keeps an explanation of a design as data: a `Sequence` of steps, each with a caption,
the clauses behind it and what the drawing's parts do. `timeline` plays it as an SVG, a GIF or a
video, `stills` draws each step, `script` lists the steps as text, and `check` finds the steps that
name a missing part. It is a record in the `.ict` package, `ictdesign.sequence`, and
[Explain a design step by step](docs/howto/explain-in-steps.md) shows one for a planned hall
(#1280).
The MCP server lists `sequence` among the kinds of record it reads.
