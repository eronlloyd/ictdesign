---
index: 360
group: "Drawings and sheets"
summary: "web, email and sheet-to-sheet links in SVG and PDF, a sheet index that jumps to its sheets, and bubbles that jump to their views."
---

# Put links in drawings and drawing sets

A drawing read on a screen can do what paper can't: a section bubble on a plan can take you to
the section, a row of the sheet index to its sheet, and a footer to the library's site. Any
part of a drawing can carry a link, in its `Meta`, and the SVG and PDF outputs turn it into a
real one. This recipe uses [`draw.links`](../reference/draw/links.md) and the construction
sets of [`draw.sheets`](../reference/draw/sheets.md), which link their own pages.

## A link on a part

Give a shape, a group or a placed component a `Meta` with an `href`. A link goes to a web page,
an email address, or another page of the same document by its anchor (`#T-101`); a drawing's
`anchor` names it as a page:

```python
from ictdesign.draw import Drawing, Group, Meta, Rect, Text

# A box that opens the site when you click it
d = Drawing(view=(0, 0, 120, 40), anchor="T-001", title="Links")
d.add(
    Group(
        (Rect(5, 5, 50, 14, fill="#e9f1fb", stroke="#257de0"), Text(30, 12, "ictdesign.dev", 4)),
        title="The ictdesign site",
        meta=Meta(href="https://www.ictdesign.dev/"),
    ),
    Group(
        (Rect(65, 5, 50, 14, fill="#f2f1ec", stroke="#52514e"), Text(90, 12, "Sheet T-101", 4)),
        title="Go to sheet T-101",
        meta=Meta(href="#T-101"),
    ),
    Text(5, 30, "Each box is a link: in the SVG, and in a PDF of the set.", 3, anchor="start"),
)
```

<!-- output: d as links-parts.svg -->
![Two boxes side by side: a blue one reading ictdesign.dev, linked to the site, and a gray one reading Sheet T-101, linked to that sheet, over a line that says each box is a link](images/links-parts.svg)

The SVG wraps each linked part in an `<a>` element and takes the anchor as its `id`:

```pycon
>>> from ictdesign.draw import Drawing, Meta, Rect, to_svg
>>> # Any item can have a link
>>> d = Drawing(view=(0, 0, 10, 10), anchor="T-001")
>>> d = d.add(Rect(0, 0, 10, 10, fill="#257de0", meta=Meta(href="https://www.ictdesign.dev/")))
>>> svg = to_svg(d)
>>> svg[:51]
'<svg viewBox="0 0 10 10" role="img" id="T-001" font'
>>> # It is an ordinary link in the SVG
>>> svg[svg.index("<a") : svg.index("<rect")]
'<a href="https://www.ictdesign.dev/">'
```

<!-- output: d as links-svg.svg -->
![A blue square, the whole of it a link to the ictdesign site](images/links-svg.svg)

## What a link may be

A link is an `http`, `https` or `mailto` URL, or `#anchor` for a page of the document. Anything
else, a script, a local file or a relative path, is refused when the `Meta` is made, so a
drawing can't carry one into a viewer:

```pycon
>>> from ictdesign.draw import Meta
>>> # A link that could run a script is refused
>>> Meta(href="javascript:alert(1)")
Traceback (most recent call last):
...
ictdesign.draw.links.LinkError: Link 'javascript:alert(1)' isn't allowed: use an http, https or mailto URL, or '#anchor' for a page of the document.
>>> Meta.of("p1", "port", href="mailto:noc@example.com").href
'mailto:noc@example.com'
```

## Links in a PDF

[`draw.pdf`](../reference/draw/pdf.md) puts a link annotation over each linked part, with the
part's title as its text for screen readers. `pdf_pages` makes each page's anchor a named
destination, so a part linked to `#T-101` on any page jumps to the page named `T-101`;
`outline=True` adds bookmarks of the pages. A link to an anchor the document doesn't have is
left out, so a plan drawn on its own still writes. With `invariant=True` the same drawings
give the same bytes:

```python
from ictdesign.draw import Drawing, Group, Meta, Rect, Text
from ictdesign.draw.pdf import pdf_pages

# Two pages that link to each other
index = Drawing(view=(0, 0, 120, 40), anchor="T-001", title="T-001 Index")
index.add(
    Group(
        (Rect(5, 5, 60, 12, fill="#f2f1ec"), Text(35, 11, "T-101 Plan", 4)),
        title="Go to T-101",
        meta=Meta(href="#T-101"),
    )
)
plan = Drawing(view=(0, 0, 120, 40), anchor="T-101", title="T-101 Plan")
plan.add(
    Group(
        (Rect(5, 5, 60, 12, fill="#f2f1ec"), Text(35, 11, "Back to the index", 4)),
        title="Back to the index",
        meta=Meta(href="#T-001"),
    )
)
# One PDF, with working links and a table of contents
pdf = pdf_pages([index, plan], invariant=True, outline=True)
assert pdf == pdf_pages([index, plan], invariant=True, outline=True)
```

<!-- output: index as links-pdf-index.svg -->
<!-- output: plan as links-pdf-plan.svg -->
![A gray box reading T-101 Plan, the first page's link to the second](images/links-pdf-index.svg)
![A gray box reading Back to the index, the second page's link back to the first](images/links-pdf-plan.svg)

PNG and DXF draw the parts and leave the links out.

## Links in a construction set

A `SheetSet` names each page by its sheet number, links every row of the sheet index (on the
index sheet and the cover) to its sheet, and opens its PDF with an outline of the sheets. A
`Project` with a `url` links the designer's name in every title block. Section and elevation
bubbles that [`spaces.floor`](../reference/spaces/floor.md) draws on a plan link to the sheet
they name, and keep the link when the plan is placed on a sheet:

```python
from ictdesign.draw import Drawing, Rect
from ictdesign.draw.logos import ictdesign_logo
from ictdesign.draw.sheets import Project, Sheet, SheetSet, View

# A sheet set links its index for you
plan = Drawing(view=(0, 0, 12000, 8000)).add(Rect(0, 0, 12000, 8000, stroke="#0b0b0b"))
sheets = [
    Sheet("T-101", "Plan", [View(plan, (40, 40, 400, 260), "1:50", "Plan", "1")]),
    Sheet("T-501", "Details"),
]
project = Project(
    "Demo hall",
    firm="Example Engineering",
    url="https://www.ictdesign.dev/",
    logo=ictdesign_logo(),
)
ss = SheetSet(project, sheets, paper="A3")
pages = ss.pages()
# Each page's name, and where the index leads
assert [p.anchor for p in pages] == ["T-000", "T-001", "T-101", "T-501"]
assert ss.index_table().links == ["#T-000", "#T-001", "#T-101", "#T-501"]
pdf = ss.pdf()
```

<!-- output: pages[1] as links-sheet-index.svg -->
![The sheet index sheet of a four-sheet A3 set, its index table listing T-000, T-001, T-101 and T-501, each row a link to its sheet](images/links-sheet-index.svg)

[Reference sheets](reference-sheets.md) link their footer credit to
[ictdesign.dev](https://www.ictdesign.dev/) in the SVG and the PDF.

## Learn more

- [Put drawings on sheets as a construction set](drawing-sets.md): the sets these links run
  through.
- [Lay out a data hall](floor-plan.md): the plans whose bubbles link to their sections.
- [Draw equipment for a live page](live-equipment.md): parts a page can select by their
  `Meta` id.
