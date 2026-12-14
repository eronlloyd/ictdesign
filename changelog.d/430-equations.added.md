`draw.equations` sets equations on drawings (#430): `Sym`, `Op`, `Row`, `Frac`, `Sub`, `Sup`,
`Sqrt`, `Paren` and `Unit` set from the drawing's own text and lines in the bundled font, so an
equation is vector in SVG and PDF and byte-reproducible. `Equation` measures and draws one,
`Aligned` and `worked()` line several up on their equals signs (formula, values, result), every
equation reads aloud for alt text, and `from_sympy()` sets a SymPy expression (SymPy optional).
A how-to, *Set equations on a drawing*, shows each construct.
