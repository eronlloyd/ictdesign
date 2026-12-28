---
index: 180
group: "Drawings and sheets"
summary: "the markups reviewers leave in Revu or Acrobat, read back with their sheet, place, replies and status, and written out as CSV and a PDF report with crops, in Python or with `ictutils markups`, flattened markups included; and the markups on one set cloned onto others like it."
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

## Write the punch list

`to_csv` gives one row a markup for a spreadsheet or a tracker's import, and `to_json` gives
every markup in full. [`report_pdf`](../reference/markups/report.md) writes the report: a
cover with the counts by sheet and status, then each sheet's key plan with a numbered bubble
on each markup (red while open, green once closed), and a table with the crop, the comment
and its replies:

```pycon
>>> from ictdesign.markups import page_png, report_pdf, summary, to_csv
>>> print(to_csv(markups).splitlines()[2])
T-101,1,2,2EA97146B82D7987,callout,Callout,A. Checker,2026-12-14T09:00:00+00:00,Open,True,,#ff0000,Label the tray every 3 m.,,150.0,120.0,50.0,15.0,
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
colored ink on a black-and-gray drawing as markup.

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

Each region is a `Markup` of kind `flattened`, so the CSV and the report take it as they take
any other. Its text is the text inside it that isn't in the clean copy (by color, the text set
in color). On the command line, `--clean set-as-issued.pdf` or `--flattened` adds them to the
list after the markups that are still annotations:

```console
$ ictutils markups returned.pdf --clean issued.pdf --pdf report.pdf
```

Tying a markup to the part it's about, and reading what it asks for, come next in
[#444](https://github.com/eronlloyd/ictdesign/issues/444).
