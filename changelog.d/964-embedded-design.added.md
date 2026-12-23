Drawings that carry their design (#964, phase 1): `pdf_pages`, `pdf_file`, `svg_file` and
`SheetSet.pdf` take `design=`, any model `ictdesign.serialize` writes, and `draw.embed` reads it
back. `read_design` opens a PDF or SVG as a design again and says whether the drawing still
matches it; `strip_design` takes the data out before a file is shared, and `mask` replaces chosen
names throughout a model. In a PDF the design is a compressed attachment that every page also
points to, so a page taken out of the set still carries it. Nothing is embedded unless you ask.
