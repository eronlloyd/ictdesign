Pen tables (`draw.pens`): `PenTable` names pens by print width and the pen each layer takes,
and `PenTable.standard()` reads the ISO 128-2 widths and this library's layer pens from
`data/pens.toml`. A `SheetSet` given `pens` prints each view's lines in its layer's pen and moves
every other line to the nearest pen; `check` reports lines on no pen, and `pen_table` prints the
table on a sheet.
