`draw.symbols`: a `Style` with a `symbol` draws each shape as a stack of layers, bottom to top,
as QGIS does: `SimpleLine` (color, width, dash pattern or line type, sideways offset) and
`SimpleFill` (color, opacity, offset), in SVG, PDF, PNG and DXF; views on sheets scale them
(#540, step 1).
