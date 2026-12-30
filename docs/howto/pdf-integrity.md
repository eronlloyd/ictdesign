---
index: 185
group: "Drawings and sheets"
summary: "redactions with the text left underneath, boxes drawn over a detail, hidden layers, pasted copies and edits made after signing, each found with its place on the sheet."
---

# Check a marked-up PDF for redactions and pasted copies

A set that comes back from review can carry more than comments. Someone may have redacted part
of a sheet and left the text underneath, drawn a white box over a rack, hidden a note on a
layer that is off, copied a rack and pasted it elsewhere, or edited the file after it was
signed. [`check_integrity`](../reference/markups/integrity.md) reads what the file holds, not
what a viewer shows, and gives a finding for each sign of a change, with where it is on the
sheet and what it rests on.

You need the `markups` extra, and `pdf` to make the synthetic sheets this guide uses:

```console
$ pip install "ictdesign[markups,pdf]"
```

These checks are tested on synthetic sheets that ictdesign changes in known ways. How well
they do on files saved by Bluebeam Revu or other viewers is not tested yet
([#739](https://github.com/eronlloyd/ictdesign/issues/739)), so treat a finding as a lead to
look at, and no finding as no evidence either way.

## Change a sheet in known ways

[`tamper`](../reference/markups/tamper.md) takes the marked-up telecom room sheet that
[`synth`](../reference/markups/synth.md) makes (see
[Turn a marked-up PDF into a punch list](markups.md)) and changes it. Here: a redaction marked
but not applied, a black box over a rack with its label still underneath, a white box over
another, a rack copied as lines and as a picture, a note on a layer that is off, and a white
box saved after the file was signed. The signature is a stand-in with an empty value, enough to
test its byte range, never a real one:

```pycon
>>> from ictdesign.markups import add_markup, check_integrity, page_png, tamper
>>> # A made-up sheet, changed in ways that are hard to see
>>> t = tamper(
...     4,
...     kinds=(
...         "redaction-pending",
...         "redaction-leak",
...         "white-out",
...         "pasted-form",
...         "pasted-raster",
...         "hidden-layer",
...         "edited-after-signing",
...     ),
... )
>>> # What was done to it
>>> [(e.kind, e.part) for e in t.edits][:4]
[('redaction-pending', 'rack-A04'), ('redaction-leak', 'rack-A06'), ('white-out', 'rack-A01'), ('pasted-form', 'rack-A09')]
```

`t.edits` is the answer key, `t.marked` the sheet before the changes, `t.clean` the sheet before
markup and `t.to_json()` all of it as JSON.

## Check it

```pycon
>>> # What can be found
>>> found = check_integrity(t.pdf)
>>> for f in found:
...     print(f.kind, "|", f.detail)
seal-broken | Page 1 differs from its seal (146 objects sealed, 154 now); changed: rack-A01, rack-A02, rack-A06.
pasted-copy | 2 objects (A09) repeat ones at 621, 249 mm, in a form of its own.
white-out | A white box covers text still in the file: A01.
part-changed | Part rack-A01's drawing differs from its seal.
part-hidden | Part rack-A01 is blank where the part map puts it.
white-out | A white box covers text still in the file: A02.
part-changed | Part rack-A02's drawing differs from its seal.
part-hidden | Part rack-A02 is blank where the part map puts it.
raster-patch | A picture on a sheet drawn in lines, the same as the drawing at 420, 248 mm.
redaction-pending | A redaction not yet applied over text: A04.
hidden-layer | Content on a layer that is off: Hidden notes.
redaction-leak | A dark box covers text still in the file: A06.
part-changed | Part rack-A06's drawing differs from its seal.
part-hidden | Part rack-A06 is solid where the part map puts it.
edited-after-signing | A signature covers the first 53895 of 70631 bytes; 1 revision saved after it; pages changed since: 1.
revision | Revision 2 of 2 (saved over the one before) changes page 1.
>>> # Mark each place on the sheet
>>> shown = t.pdf
>>> for f in found:
...     if f.box_mm and f.kind not in ("part-hidden", "part-changed"):
...         shown = add_markup(
...             shown, f.page, kind="rectangle", box_mm=f.box_mm, text=f.kind, color="green"
...         )
>>> checked = page_png(shown, 0, dpi=40)
```

<!-- output: checked as integrity-findings.png -->
![The tampered sheet with a green rectangle round each finding: the pasted rack on the left, the white boxes over A01 and A02, the pasted picture below the row, the black box over A06 and the hidden note](images/integrity-findings.png)

Each [`Finding`](../reference/markups/integrity.md) has a `kind`, the `page` (from 0, or -1 for
the whole file), `box_mm` on the sheet (mm from the top left, as a markup's), a `detail` in
words and its `evidence`. A leaked redaction names the text still underneath, which is the
point of the check: share the findings as you would the file, or pass `mask=True` to leave the
text out:

```pycon
>>> # Say what leaked without repeating it
>>> leak = next(f for f in check_integrity(t.pdf, mask=True) if f.kind == "redaction-leak")
>>> leak.detail
'A dark box covers text still in the file: [masked, 3 characters].'
```

## The seal

When ictdesign writes a PDF with a part map, as `SheetSet.pdf` does, it seals the map: it
records a fingerprint of each page's drawing and of each part's
([`markups.seal`](../reference/markups/seal.md)), so the first finding above says exactly that
the drawing changed, and which parts. The seal is on by default; what it records and what it
doesn't:

* **Recorded:** a SHA-256 of every line, shape, text and picture on the page (each by its
  kind, box to 0.25 pt, outline, colors and text, in any order) and the same over the objects
  in each part's box, with the number of objects. Not the drawing itself, and nothing that
  isn't already in the part map.
* **Kept by a viewer's save:** it is taken from what is drawn, not from the file's bytes, so a
  save that only recompresses or rewrites the file keeps it.
* **Left out:** objects in a saturated color, taken as a reviewer's markup, so a red cloud
  flattened into the page doesn't break it (`find_flattened` finds those); and markups that
  are still markups, which aren't part of the page's drawing.
* **Not a signature:** anyone who can write a PDF can write a new map with a new seal. It
  shows that the drawing changed since ictdesign wrote it, not who changed it.

The part map itself names every part and its title, and a viewer's redaction doesn't touch
it: a redacted rack's label is still in `ictdesign-parts.json` (see below). For a copy to
share outside the project, write it without the map, `SheetSet.pdf(parts=False)` or
`pdf_pages(..., part_map=False)`, or without only the seal, `pdf_pages(..., seal=False)`.
A PDF can also carry the whole design it was drawn from, if it was written that way: see
[Put a design in its drawing file and open it again](smart-drawings.md), which strips either.

## What each check needs

Most checks need only the file. Two get sharper with what ictdesign wrote:

* **The part map.** A sheet set ictdesign draws carries a map of every part's box
  ([`draw.partmap`](../reference/draw/partmap.md)). With it, `check_integrity` finds lines
  pasted into the page itself where no part should be, and parts whose box is now blank or
  solid. Pass `part_map=False` to leave it out.
* **The clean copy.** With `clean=`, the set as drawn, it finds text and lines that are gone,
  and then looks for that text everywhere else in the file.

A redaction applied properly removes the content, so the file alone shows only the box, drawn
in a form of its own as Revu draws one. The clean copy says what went, and where it is still:

```pycon
>>> # A sheet with its title removed properly
>>> r = tamper(4, kinds=("redaction-title",))
>>> [f.kind for f in check_integrity(r.pdf, part_map=False)]
['redaction-applied', 'redaction-applied']
>>> # Beside the clean copy, you can tell what is gone
>>> for f in check_integrity(r.pdf, part_map=False, clean=r.clean)[2:]:
...     print(f.kind, "|", f.detail)
removed-content | 1 object in the clean copy is gone: TELECOM ROOM PLAN.
removed-content | 1 object in the clean copy is gone: Synthetic telecom room 4.
redaction-residue | Text removed from the page is still in the file: 'TELECOM ROOM PLAN', in bookmarks.
redaction-residue | Text removed from the page is still in the file: 'Synthetic telecom room 4', in document Title.
```

The project name was redacted from the title block, but the document's Title still carries it,
and the sheet title is still in the bookmarks. A redacted part's label can also still be in the
part map ictdesign embeds (`attachment ictdesign-parts.json`): redact a copy that has none, or
remove the attachment, before you share it.

The file-only checks: unapplied redactions, opaque boxes over content still in the file (dark,
white or gray), opaque filled markups, applied redactions (a black or white box in a form of its own with
nothing under it), layers that are off, copies in a form of their own (as a flattened snapshot
is) or in a markup (as a Snapshot stamp is), pictures on a sheet drawn in lines, signatures that cover less than
the file, saved revisions and the pages each changed, and dates that contradict each other or
the markups. Drawings with filled shapes of their own (poché, hatches, filled title blocks)
will give more false leads than these synthetic sheets do.
