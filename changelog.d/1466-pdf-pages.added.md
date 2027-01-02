A page of somebody else's PDF as a view on a sheet (#1466, step 1): `draw.graphics.read_graphic` takes
a PDF and a `page`. PDF output draws the page itself, its lines sharp and its words searchable; SVG,
PNG and DXF show a picture of it. A page with markups, form fields or a hidden layer is refused, not
changed. Needs `ictdesign[markups]`.
