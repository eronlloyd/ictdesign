---
index: 180
group: "Drawings and sheets"
summary: "the markups reviewers leave in Revu or Acrobat, read back with their sheet, place, replies and status, and written out as CSV and a PDF report with crops, in Python or with `ictutils markups`, flattened markups included; the comments as XFDF; the markups cloned onto other sets; what changed between two issues of a set; and a design's own markups sent out on a PDF and read back."
---

# Turn a marked-up PDF into a punch list

A reviewer marks up a drawing set in Bluebeam Revu, Acrobat or a browser: clouds, callouts,
notes, each with a status. [`markups`](../reference/markups.md) reads them back from the PDF,
with the sheet each is on, where it is on that sheet, who left it, its replies and its status.
It then writes them out as a punch list: a table, CSV, JSON, and a PDF report with a key plan
of each sheet and a picture of each marked region. `ictutils markups` does the same from the
command line.

You need the `markups` extra (pypdf, pypdfium2 and pillow) and, for the PDF report, `pdf`:

```console
$ pip install "ictdesign[markups,pdf]"
```

## Read the markups

This guide marks up a sample sheet itself, so the examples run as written. With your own set,
pass the file's path to `read_markups` instead. [`sample_pdf`](../reference/markups/write.md)
is sheet T-101 with a reviewer's cloud over rack A01, already accepted;
[`add_markup`](../reference/markups/write.md) adds a callout and a question that was rejected:

```pycon
>>> from ictdesign.markups import add_markup, punch_list, read_markups, sample_pdf
>>> pdf = add_markup(
...     sample_pdf(),
...     0,
...     kind="callout",
...     box_mm=(150, 120, 50, 15),
...     text="Label the tray every 3 m.",
...     author="A. Checker",
...     subject="Callout",
... )
>>> pdf = add_markup(
...     pdf,
...     0,
...     kind="rectangle",
...     box_mm=(200, 30, 40, 30),
...     text="Is this wall rated?",
...     author="A. Checker",
...     subject="Question",
...     status="Rejected",
...     status_by="E. Designer",
... )
>>> markups = read_markups(pdf)
>>> print(punch_list(markups))
Sheet  No.  Kind       Author       Status    Comment
-----  ---  ---------  -----------  --------  ---------------------------------------------
T-101  1    cloud      J. Reviewer  Accepted  Move rack A01 600 mm east, clear of the tray.
T-101  2    callout    A. Checker   Open      Label the tray every 3 m.
T-101  3    rectangle  A. Checker   Rejected  Is this wall rated?
```

The sheet number comes from the file: a named destination on the page, the page label (Revu
labels pages by sheet number), or a bookmark that starts with one, as
[drawing sets](drawing-sets.md) write them. Failing all three it is the page number. A markup
with no status reply counts as open. `Accepted`, `Rejected`, `Cancelled`, `Completed` and a
few others close it (`CLOSED`).

## See what each markup holds

Each [`Markup`](../reference/markups/read.md) keeps what Revu shows in its markups list: the
subject, author, dates, color, layer and the values of its custom columns. `box_mm` is where
it is on the sheet, in millimeters from the top left as the page is shown, whatever the page's
rotation or crop. Replies come in order, and the latest review state is its `status`:

```pycon
>>> cloud = markups[0]
>>> cloud.sheet, cloud.number, cloud.kind, cloud.subject, cloud.columns
('T-101', 1, 'cloud', 'Cloud', ('Open', 'Telecom'))
>>> [round(v, 1) for v in cloud.box_mm]
[30.0, 40.0, 60.0, 30.0]
>>> [(r.author, r.state) for r in cloud.replies]
[('E. Designer', 'Accepted')]
>>> cloud.open
False
```

Every other entry the annotation carries is in `raw`, as text, so nothing in the file is lost.

## Look at the marked region

[`crop_png`](../reference/markups/read.md) renders the region a markup covers, with a margin,
as the sheet shows it, markups and all. It's the picture for a report, or for an image model
to read:

```pycon
>>> from ictdesign.markups import crop_png
>>> crop = crop_png(pdf, cloud, dpi=150)
```

<!-- output: crop as markup-crop.png -->
![The rack under the reviewer's cloud](images/markup-crop.png)

## Tie each markup to its part

A PDF made by ictdesign carries a part map: where every part with a `Meta` id landed on each
sheet, and, for a [drawing set](drawing-sets.md), each view's box, scale and the transform
back to its plan. [`read_part_map`](../reference/markups/partmap.md) reads it, and
[`locate`](../reference/markups/partmap.md) ranks the parts a markup covers, points at with
an arrow or callout, or names in its text:

```pycon
>>> from ictdesign.markups import locate, read_part_map
>>> parts = read_part_map(pdf)
>>> for m in markups:
...     print(m.number, locate(m, parts).parts)
1 (('rack-A01', 1.0),)
2 ()
3 ()
```

The cloud covers the whole of rack A01. The callout and the question cover, point at and name
no part, so they are tied to none. On a sheet set, `locate(...).view` is the view a markup
falls in and `.at` the point it marks in that view's plan, in the plan's own units. The map
is written twice, as an embedded file and in each page's own data, so a viewer that keeps
either keeps it.

## Write the punch list

`to_csv` gives one row a markup for a spreadsheet or a tracker's import, and `to_json` gives
every markup in full. [`report_pdf`](../reference/markups/report.md) writes the report: a
cover with the counts by sheet and status, then each sheet's key plan with a numbered bubble
on each markup (red while open, green once closed), and a table with the crop, the comment
and its replies:

```pycon
>>> from ictdesign.markups import page_png, report_pdf, summary, to_csv
>>> print(to_csv(markups).splitlines()[2])
T-101,1,2,2EA97146B82D7987,callout,Callout,A. Checker,2026-12-14T09:00:00+00:00,Open,True,False,,#ff0000,Label the tray every 3 m.,,150.0,120.0,50.0,15.0,
>>> summary(markups)["by_status"]
{'Accepted': 1, 'Open': 1, 'Rejected': 1}
>>> report = report_pdf(pdf, markups, title="Telecom room review")
>>> preview = page_png(report, 1, dpi=60)
```

<!-- output: preview as markup-report.png -->
![The report's page for sheet T-101: the key plan with three numbered markups, and the first two rows of the punch list](images/markup-report.png)

The report credits ictdesign.dev as its producer. Its content is your reviewers', so it
carries no license notice.

## From the command line

`ictutils markups` lists a set's markups and writes any of the outputs. `--open`,
`--sheet` and `--author` narrow the list. A markup keeps its number from the file, so its
crop and its row match the full report:

```console
$ ictutils markups set.pdf --pdf report.pdf --csv punch.csv --crops crops
Sheet  No.  Kind       Author       Status    Comment
-----  ---  ---------  -----------  --------  ---------------------------------------------
T-101  1    cloud      J. Reviewer  Accepted  Move rack A01 600 mm east, clear of the tray.
T-101  2    callout    A. Checker   Open      Label the tray every 3 m.
T-101  3    rectangle  A. Checker   Rejected  Is this wall rated?

3 markups, 1 open, on 1 sheet; wrote 5 files
$ ictutils markups set.pdf --open --fail-on-open
Sheet  No.  Kind     Author      Status  Comment
-----  ---  -------  ----------  ------  -------------------------
T-101  2    callout  A. Checker  Open    Label the tray every 3 m.

1 markup, 1 open, on 1 sheet
```

With `--fail-on-open` it exits 1 while any markup is open, so a job can hold an issue for
construction until the review is closed out. `--json` prints every markup for the next step of
a pipeline. The [command-line guide](command-line.md) covers the rest of `ictutils`.

## Read a whole folder of sets

For hundreds or thousands of marked-up PDFs, [`scan`](../reference/markups/batch.md) reads
every PDF under folders (and their subfolders) or glob patterns into one SQLite database, a
[`Store`](../reference/markups/store.md). It remembers each file by its path and SHA-256, so
running it again reads only new or changed files, and a run that stops part way picks up
where it left off. A file it can't read (encrypted, broken, too large, too slow) is recorded
with the reason, and the run goes on:

```pycon
>>> import tempfile
>>> from pathlib import Path
>>> from ictdesign.markups import Store, scan
>>> sets = Path(tempfile.mkdtemp())
>>> for n in (1, 2, 3):
...     _ = (sets / f"issue-{n}.pdf").write_bytes(pdf)
>>> _ = (sets / "scan-of-fax.pdf").write_bytes(b"%PDF-1.4 torn")
>>> run = scan([sets], sets / "markups.sqlite")
>>> run.seen, run.read, run.failed, run.markups
(4, 4, 1, 9)
>>> scan([sets], sets / "markups.sqlite").cached
3
>>> store = Store(sets / "markups.sqlite")
>>> len(store.markups(open=True)), store.to_csv().splitlines()[0][:40]
(3, 'file,sheet,page,number,id,kind,subject,a')
>>> store.close()
```

The database is a plain SQLite file, so any SQLite tool, a spreadsheet's import or a
notebook can query it. From the command line, `ictutils markups scan` reads the folders, in
parallel with `--jobs`, stopping any one file after `--timeout` seconds, and
`ictutils markups export` writes the punch list across every file, a `file` column first:

```console
$ ictutils markups scan projects/ --db markups.sqlite --jobs 8 --exclude "*superseded*"
1,284 PDFs found: 1,279 read, 0 unchanged, 5 failed; 18,402 markups read into markups.sqlite in 412.6 s
$ ictutils markups export --db markups.sqlite --csv open.csv --open
```

`--flattened` also looks in each file for flattened markups, by color, as
`find_flattened` does below; a file read before without looking is read again. Every row says
whether its markup is `flattened` or still a live annotation, and `--state flattened` or
`--state live` (`store.markups(flattened=True)` in Python) exports only one or the other.

Nothing leaves the machine: the files are read where they are and the database stays beside
them. Configuring a run from a file, reading projects and revisions from paths, and the
analysis and reports across a store come next in
[#725](https://github.com/eronlloyd/ictdesign/issues/725).

## Trade comments as XFDF

Many editors, Acrobat and Open PDF Studio among them, can export a PDF's comments by themselves as XFDF, an
XML file, and import them again. It is a small file to send, and it leaves the drawing where it is.
[`read_xfdf`](../reference/markups/xfdf.md) reads one into the same `Markup` records. Give it the PDF as well:
the file says only which page a comment is on, so the sheet's name and the place on the sheet come from the PDF.
To answer, add a `Reply` to a markup and write it with `to_xfdf`:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.markups import Reply, read_xfdf, to_xfdf
>>> comments = to_xfdf(read_markups(pdf), pdf)
>>> [(m.sheet, m.kind, m.status) for m in read_xfdf(comments, pdf)]
[('T-101', 'cloud', 'Accepted'), ('T-101', 'callout', ''), ('T-101', 'rectangle', 'Rejected')]
>>> callout = read_xfdf(comments, pdf)[1]
>>> done = Reply("E. Designer", "Labels added.", state="Completed", state_model="Review")
>>> answer = to_xfdf([replace(callout, replies=(done,))], pdf, name="set.pdf")
```

[`compare_xfdf`](../reference/markups/xfdf.md) says what an XFDF file has that the PDF's own comments don't, what
it lacks, and what differs in both:

```pycon
>>> from ictdesign.markups import compare_xfdf
>>> found = compare_xfdf(answer, pdf)
>>> [(before.status, after.status) for before, after in found.changed], len(found.missing)
([('', 'Completed')], 2)
```

`ictutils markups` takes an `.xfdf` file as it takes a PDF, with `--on` for the PDF it belongs to. `--xfdf` writes one,
and `--compare` lists the differences:

```console
$ ictutils markups comments.xfdf --on set.pdf --csv punch.csv
$ ictutils markups comments.xfdf --on set.pdf --compare
$ ictutils markups set.pdf --open --xfdf open-comments.xfdf
```

Revu's custom columns, a markup's layer and its exact look have no place in XFDF, so send the PDF itself when
they matter.

## Compare two issues of a set

When a new issue of a set arrives, [`diff_sets`](../reference/markups/setdiff.md) says what changed since the last
one. It takes any two PDFs, whatever program drew them, and compares how the sheets look. Here the second issue has
another rack count, a new cooling unit and one more sheet:

```pycon
>>> from ictdesign.draw import Drawing, Rect, Text
>>> from ictdesign.draw.pdf import pdf_pages
>>> from ictdesign.markups import diff_sets, page_png
>>> def sheet(number, *items):
...     drawing = Drawing(view=(0, 0, 279.4, 215.9), units="mm")
...     border = Rect(10, 10, 259.4, 195.9, stroke="#000000", width=0.5)
...     return drawing.add(border, Text(245, 195, number, 8), *items)
>>> room = Rect(40, 40, 120, 90, stroke="#000000", width=0.7)
>>> unit = Rect(180, 60, 40, 30, stroke="#000000", width=0.35)
>>> first = pdf_pages([sheet("T-101", room, Text(100, 80, "2 RACKS", 6))])
>>> second = pdf_pages(
...     [
...         sheet("T-101", room, Text(100, 80, "3 RACKS", 6), unit, Text(200, 75, "CRAC-1", 5)),
...         sheet("T-102", Text(120, 100, "DETAILS", 6)),
...     ]
... )
>>> found = diff_sets(first, second)
>>> print(found.summary())
Sheets: 1 changed, 1 added, 0 removed, 0 the same
T-101: changed
  1. Added: "CRAC-1"
  2. Changed: "2 RACKS" to "3 RACKS"
T-102: added
>>> what_changed = page_png(found.pdf(), 0, dpi=80)
```

<!-- output: what_changed as markup-set-diff.png -->
![Sheet T-101 with what both issues have in gray, the old rack count in blue, the new count and cooling unit in red, and a cloud around each change](images/markup-set-diff.png)

`found.pdf()` has the sheets that differ. `found.marked()` is the new set itself with a cloud and a comment on each
change, to work through in Revu, Acrobat or Open PDF Studio.

Pages are paired by sheet number, so an inserted sheet doesn't throw off the rest. Where the PDF doesn't name its
pages, the number is read from the title block, and pages with none are paired by their words. If sheets were
renumbered, say so with `sheets={"T-101": "T-201"}`. A date that changes in every title block would mark every
sheet as changed, so leave that place out with `ignore_mm`, measured from the top left corner, or from the right
and bottom edges with a negative number:

```pycon
>>> diff_sets(first, second, ignore_mm=[(-60, -40, 60, 40)]).sheets[0].status
'changed'
```

That list is for every sheet. To mask different places on different sheets, as many on each as you like, give them by
sheet, with those for every sheet under an empty name:

```pycon
>>> masks = {"": [(-60, -40, 60, 40)], "T-101": [(80, 65, 40, 25), (175, 55, 50, 40)]}
>>> diff_sets(first, second, ignore_mm=masks).sheets[0].status
'same'
```

From the command line, `--ignore` can be repeated, with the sheet's name first for one sheet only:

```console
$ ictutils markups diff issue-1.pdf issue-2.pdf --pdf changes.pdf --marked issue-2-clouded.pdf
$ ictutils markups diff issue-1.pdf issue-2.pdf --ignore=-60,-40,60,40 --ignore T-101:80,65,40,25 --csv changes.csv
```

It sees ink, not objects: a cabinet that moved shows as removed in one place and added in another. A plan that
shifted on its sheet, or a scan, differs everywhere. For drawings made with this library,
[`draw.diff`](../reference/draw/diff.md) compares the shapes themselves and can say what moved.

## Clone markups to other sets

When one building design is repeated, a comment on the first building's set applies to all the others.
[`clone_markups`](../reference/markups/clone.md) copies the markups on one PDF onto another, so they are
drawn once. Pages are paired by sheet number, and each markup lands at the same place on its sheet, with its
look, author, dates, status and replies. Here buildings 2 and 3 have the sheet T-101 marked up above:

```pycon
>>> from ictdesign.markups import clone_markups
>>> buildings = {n: sample_pdf(marked=False) for n in (2, 3)}
>>> cloned = {n: clone_markups(pdf, clean) for n, clean in buildings.items()}
>>> [(n, len(c.copied), len(c.left)) for n, c in cloned.items()]
[(2, 3, 0), (3, 3, 0)]
>>> read_markups(cloned[3].pdf) == read_markups(pdf)
True
>>> building_3 = page_png(cloned[3].pdf, 0, dpi=80)
```

<!-- output: building_3 as markup-cloned.png -->
![Sheet T-101 of building 3, with the cloud, the callout and the rectangle cloned from the first set](images/markup-cloned.png)

`markups=` copies only some of them, and `replies=False` leaves the replies and statuses behind, so that each
building's review starts open. If a building numbers its sheets another way, say which is which with
`sheets={"T-101": "T-201"}`, or pair the pages by their order with `by="page"`.

The sets don't have to match page for page. A half-size set gets the markups scaled with the sheet. A
markup whose sheet isn't in the other set, or has another shape there, is left out and listed in `left` with
the reason. So is one that the set already has: when the first set gets more comments, clone it again onto
the marked copies and only the new ones are added. What was edited since on the first set is not updated on
the others.

From the command line, name the marked file, then the other sets or a folder of them. The marked copies go in
the `--out` folder under their own names, and the files you started with are not changed:

```console
$ ictutils markups clone building-1.pdf building-2.pdf building-3.pdf --out marked
marked/building-2.pdf: 3 markups copied
marked/building-3.pdf: 3 markups copied
```

`--sheet`, `--author` and `--open` choose which to copy. `--rename T-101=T-201`, `--by page` and
`--no-replies` do as above, and with `--fail-on-left` it exits 1 if any markup was not copied. The place is
that on the sheet, not in the design: where a building differs from the first, check what the markup points
at. Flattened markups can't be cloned, since they are part of the drawing.

## Find flattened markups

Revu's *Flatten* burns markups into the page, and so does printing and scanning. What's left
is lines and text in the drawing, with no author, dates or status, so `read_markups` finds
nothing. [`find_flattened`](../reference/markups/flat.md) finds them from the page itself.
Given a clean copy of the set (the PDF ictdesign wrote, which it writes the same every time),
it compares each page with it, and what differs is markup, in any color. Without one it takes
colored ink on a black-and-gray drawing as markup, and patches of highlighter yellow.

[`flatten`](../reference/markups/flat.md) burns the markups in, so this example has a
flattened set to read. The callout is drawn in black here, so only the clean copy finds it:

```pycon
>>> from ictdesign.markups import find_flattened, flatten
>>> pdf = add_markup(
...     sample_pdf(),
...     0,
...     kind="callout",
...     box_mm=(150, 120, 50, 15),
...     text="Label the tray every 3 m.",
...     color="black",
... )
>>> flat = flatten(pdf)
>>> read_markups(flat)
[]
>>> found = find_flattened(flat, clean=sample_pdf(marked=False))
>>> print(punch_list(found))
Sheet  No.  Kind       Author  Status  Comment
-----  ---  ---------  ------  ------  -------------------------
T-101  1    flattened          Open
T-101  2    flattened          Open    Label the tray every 3 m.
>>> len(find_flattened(flat))
1
>>> burned_in = crop_png(flat, found[1], dpi=150)
```

<!-- output: burned_in as markup-flattened.png -->
![The flattened callout, found against the clean copy](images/markup-flattened.png)

Each region is a `Markup` of kind `flattened`, with `flattened` set to True (a markup read
from an annotation has it False), so the CSV, which has a `flattened` column, and the report
take it as they take any other:

```pycon
>>> found[1].flattened, read_markups(pdf)[0].flattened
(True, False)
```

Its text is the text inside it that isn't in the clean copy (by color, the text set in color).
On the command line, `--clean set-as-issued.pdf` or `--flattened` adds them to the list after
the markups that are still annotations, and `--state flattened` or `--state live` keeps only
one or the other:

```console
$ ictutils markups returned.pdf --clean issued.pdf --pdf report.pdf
```

## Send a design's markups to somebody else

Markups can also be left on a design itself, as `DesignMarkup` records in its file
([versions of a design](design-versions.md#save-a-round-of-markups)). For a reviewer who has Revu and not
the design, [`mark_up`](../reference/markups/handoff.md) puts them on a PDF of the drawings as real
annotations. `view_ref` tells it which drawing each view of the sheets is:

```pycon
>>> from ictdesign.draw.sheets import Project, Sheet, SheetSet, View
>>> from ictdesign.markups.design import DesignMarkup, DesignMarkups
>>> from ictdesign.markups.handoff import answers, mark_up, view_ref
>>> from ictdesign.spaces import placing
>>> room = placing.from_text("""
... room TR-1, 12 ft x 10 ft
... rack R1, generic-4-post-42u, facing south, clearance front 36 in, rear 36 in
...   left 40 in from west wall
...   rear 36 in from north wall
... """)
>>> project = Project("TR-1", issue="For comment", stamps=())
>>> sheets = SheetSet(project, [], "ANSI B", cover=False, index_number="")
>>> plan = View(placing.drawing(room), sheets.area, title="Room plan", ref=view_ref())
>>> sheets.sheets.append(Sheet("T-401", "Telecom room", [plan]))
>>> ask = DesignMarkup(
...     1, "callout", ((1300, 450), (2900, 450)), comment="Is 36 in enough behind R1?", by="Sam"
... )
>>> sent = mark_up(sheets.pdf(), [ask])
>>> seen = page_png(sent, 0, dpi=100)
```

<!-- output: seen as markup-handoff.png -->
![A sheet with the room plan and a callout that asks whether 36 in is enough behind the rack](images/markup-handoff.png)

Everything a markup says is in that file, so give `mark_up` only those the reviewer should see. The
design itself isn't in it.

When the file comes back, `answers` reads what is new: the replies, each with the number of the markup it
is on, and the markups they added, with their points in the design's own drawing. Here Lee draws an arrow on
the same sheet:

```pycon
>>> returned = add_markup(
...     sent, kind="arrow", points_mm=[(150, 100), (180, 100)], text="Move R1 this way", author="Lee"
... )
>>> found = answers(returned, DesignMarkups((ask,)))
>>> [(m.number, m.kind, m.comment, m.by) for m in found.new]
[(2, 'arrow', 'Move R1 this way', 'Lee')]
>>> [[round(v) for v in p] for p in found.new[0].points_mm]
[[1174, 862], [1894, 862]]
```

It also says which of yours were reworded, moved or deleted. Nothing is applied to the design: keep the new
markups with yours, and the same file read again has nothing new. A PDF that was printed or flattened on
the way has no annotations left to read, so ask for the file itself.

### Send them to somebody in Revit

A reviewer who works in the building model can answer on the model instead.
[`to_bcf`](../reference/markups/bcf.md) writes the markups on a building's floors as
[BCF](https://github.com/buildingSMART/BCF-XML), the open format for issues on a model, which Revit reads with
an add-in and most coordination programs read by themselves. Each markup opens as an issue that selects the
elements it is about, by their IFC ids, with a camera over its place on the floor:

```pycon
>>> from ictdesign.markups.bcf import from_bcf, to_bcf
>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> level = Layout(Floor("Level 3", rect(0, 0, 20000, 12000), elevation_mm=8400))
>>> level.spaces.append(
...     Space("work-area", "301", rect(0, 0, 8000, 6000), source_id="ifc:18mL$dM2nJQvNRlvTSmj8S")
... )
>>> wall = DesignMarkup(
...     1,
...     "cloud",
...     ((0, 0), (8000, 6000)),
...     "Is there room for a TR here?",
...     "Sam",
...     date="2027-01-04T09:00:00+00:00",
...     floor="Level 3",
...     building="office.ifc",
...     parts=({"kind": "room", "id": "ifc:18mL$dM2nJQvNRlvTSmj8S"},),
... )
>>> issues = to_bcf([wall], [level])
>>> import io, zipfile
>>> [name.split("/")[-1] for name in zipfile.ZipFile(io.BytesIO(issues)).namelist()]
['bcf.version', 'viewpoint.bcfv', 'markup.bcf']
```

`from_bcf` reads the file that comes back, in BCF 2.1 or 3.0, and gives the same answers as for a PDF. An
issue that somebody made on the model is a new markup: a cloud around the elements it selects or, when they
aren't on a floor plan, a dot where its camera looks. A design that never saw the issues reads them all as
new:

```pycon
>>> found = from_bcf(issues, DesignMarkups(()), [level])
>>> [(m.kind, m.floor, m.comment, m.by) for m in found.new]
[('cloud', 'Level 3', 'Is there room for a TR here?', 'Sam')]
>>> from_bcf(issues, DesignMarkups((wall,)), [level]).new
()
```

Both sides have to look at the same model: the elements are found by the ids in the IFC file it was exported
to.

## Make synthetic marked-up sheets

To test a pipeline, or train a model, on sets with known answers,
[`synth`](../reference/markups/synth.md) draws a made-up telecom room and marks it up as
reviewers do: clouds, rectangles, ellipses and highlights round racks, trays, the backboard,
the ground bar and the door; callouts, text boxes and notes beside them; some with nothing
written, some about no part, and a quarter flattened into the page. `drawn=0.2` makes a fifth of those on parts
arrows and pen strokes with nothing written. The same seed gives the
same file, with its answer key:

```pycon
>>> from ictdesign.markups import synth
>>> s = synth(7)
>>> m = s.labels[1]
>>> m.kind, m.text, m.intent, m.part, m.quantity_mm, m.flattened
('highlight', 'Make busbar TGB1 750 mm wide.', 'resize', 'busbar-TGB1', 750.0, True)
>>> flat = sum(m.flattened for m in s.labels)
>>> flat, len(read_markups(s.pdf)), len(find_flattened(s.pdf, s.clean))
(4, 11, 3)
>>> synthetic = page_png(s.pdf, 0, dpi=40)
```

<!-- output: synthetic as markup-synthetic.png -->
![A synthetic telecom room sheet with clouds, highlights, a callout and notes, four of them flattened](images/markup-synthetic.png)

`s.clean` is the sheet before markup, `s.part_map` every part's box, and `s.to_json()` the
whole answer key, so a reader, a detector or a comment model can be scored against it. Two of
the four flattened markups here overlap (a highlight inside an ellipse), so the clean copy
finds three regions. The sheets credit ictdesign.dev and carry its CC BY 4.0 notice. Reading
what a markup asks for comes next in [#444](https://github.com/eronlloyd/ictdesign/issues/444).

To check a returned set for redactions, white-outs, pasted copies and edits after signing, see
[Check a marked-up PDF for redactions and pasted copies](pdf-integrity.md).
