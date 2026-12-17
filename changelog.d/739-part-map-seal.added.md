The part map that `pdf_pages` and `SheetSet.pdf` embed now carries a seal: a SHA-256
fingerprint of each page's drawn objects and of each part's, with markup colors left out.
`check_integrity` reports `seal-broken` when a page's drawing no longer matches, and
`part-changed` with the box of each part that differs, so a redaction, white-out or paste over
a part names that part from the file alone. Pass `seal=False` (or `part_map=False`) for a copy
to share without it. `check_integrity(mask=True)` replaces leaked or removed text in findings
with its length.
