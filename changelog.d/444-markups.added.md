`ictdesign.markups` reads the markups reviewers leave on a PDF (Bluebeam Revu, Acrobat or any
viewer): each `Markup` with its sheet number, its place on the sheet in millimeters (after
rotation, crop box and user unit), kind, subject, author, dates, color, layer, Revu's custom
column values, replies and latest review status. `crop_png` renders the region a markup
covers, and `add_markup`, `label_pages` and `sample_pdf` write marked-up files for examples
and tests. New `markups` extra: pypdf, pypdfium2 and pillow (#444, phase 1).
