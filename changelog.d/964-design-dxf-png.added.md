`draw.dxf.to_dxf` and `draw.png.png_file` take `design=`, so a DXF or a PNG carries the design it was
drawn from, as a PDF and an SVG do, and `draw.embed.read_design` and `strip_design` read and clear
all four. Each entity of such a DXF names the part it draws; `draw.dxf.read_parts` lists them, also
from a drawing they were copied into (#964).
