# License for generated reference sheets

The reference sheets that `ictdesign.refsheets` draws, and the images and PDFs of them
published in the documentation and elsewhere by the ictdesign project, are licensed under the
**Creative Commons Attribution 4.0 International License (CC BY 4.0)**:
<https://creativecommons.org/licenses/by/4.0/>.

Each sheet carries its notice, by default `© <year> ictdesign.dev · CC BY 4.0`, where the year
is that of the library release that drew it. To credit a sheet, keep that notice, or credit
"ictdesign.dev" with a link to <https://www.ictdesign.dev/> and the license, and say if you
changed it.

This license covers the **generated sheet content only**: the pages, drawings, text and data
values as laid out on a sheet. It is separate from the license of the code. The ictdesign
library itself, including the code that draws the sheets, is licensed under the Apache License
2.0 in [`LICENSE`](LICENSE), and its bundled third-party parts keep the licenses listed in
[`NOTICE`](NOTICE).

Things a sheet shows that are not ours to license stay under their own terms:

- Values a sheet takes from published standards and maker data are facts cited on the sheet's
  sources line; the standards themselves are the property of their publishers.
- Text is set in IBM Plex Sans and IBM Plex Math, and in DejaVu Sans for characters they lack.
  Their licenses (`LICENSE-IBM-Plex.txt` and `LICENSE-DejaVu.txt` in `src/ictdesign/draw/fonts`)
  allow embedding them in documents, as SVG and PDF files do.

A sheet you make with the library from your own `ReferenceSheet` is yours: set its `notice`
and `license_url` to your own terms.
