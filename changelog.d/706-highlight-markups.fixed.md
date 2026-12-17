`add_markup(kind="highlight")` now writes a PDF Highlight annotation, see-through and
multiplied over the sheet, so it reads back as a highlight and no longer hides what it marks;
`find_flattened` with a clean copy now finds pale markups such as a flattened highlight, by
comparing the largest color channel instead of the gray level.
