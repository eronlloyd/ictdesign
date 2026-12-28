"""Markups on PDFs: read the comments, clouds and callouts reviewers leave on a drawing set,
with the sheet each is on, where, who left it and its review status, and turn them into a
punch list (#444).

* ``read``: ``read_markups`` gives each ``Markup`` with its ``Reply``\\s; ``crop_png`` renders
  the region a markup covers, for a report or a vision model.
* ``report``: the punch list as rows, CSV, JSON, a text table and a PDF report with a key plan
  of each sheet and a crop of each markup; ``ictutils markups`` runs it from the command line.
* ``flat``: ``find_flattened`` finds markups burned into the page (Revu's *Flatten*, or a
  scan), against a clean copy of the set or by their color; ``flatten`` burns them in.
* ``partmap``: ``read_part_map`` reads the part map a PDF made by ictdesign carries
  (``draw.partmap``) and ``locate`` ties a markup to its sheet, view, point in the plan and
  the parts it covers, points at or names.
* ``batch`` and ``store``: ``scan`` reads every PDF under folders and globs into one SQLite
  ``Store``, several at a time, skipping files already read and unchanged; the store gives
  the markups back and the punch list across every file as CSV or JSON Lines.
* ``write``: ``add_markup`` puts markups on a PDF, for examples, tests and synthetic sets;
  ``sample_pdf`` is a marked-up sheet with known contents.
* ``xfdf``: ``read_xfdf`` and ``to_xfdf``, the comments of a PDF as a file of their own, and
  ``compare_xfdf`` with the PDF's.
* ``setdiff``: ``diff_sets`` says what changed between two issues of a set, sheet by sheet.
* ``clone``: ``clone_markups`` copies the markups on one set onto another, sheet by sheet.
* ``design``: markups on a design itself (``DesignMarkup``), before there is a PDF to mark.
* ``symbols``: the symbols, numbered labels and legend of what a count on a design counts.
* ``outlets``: a count laid out over a room, and made into the real outlets it stands for.
* ``handoff``: ``mark_up`` puts those on a PDF for somebody else to answer in Revu or Acrobat,
  and ``answers`` reads back what they said and added.
* ``bcf``: the same for the markups on a building's floors, as BCF for Revit and other BIM
  programs: ``to_bcf`` and ``from_bcf``.
* ``synth``: ``synth(seed)`` makes a synthetic marked-up sheet with its answer key (every
  part's box, each markup's kind, box, text, intent and part), for tests and training sets.
* ``integrity``: ``check_integrity`` finds signs a PDF was changed after it was drawn:
  redactions unapplied or with content left underneath, white-outs, covering markups, hidden
  layers, pasted copies, edits after a signature, contradictory dates.
* ``tamper``: ``tamper(seed)`` changes a synthetic sheet in known ways, with its answer key.

Needs ``pip install ictdesign[markups]`` (pypdf, pypdfium2 and pillow); the PDF report also
needs ``ictdesign[pdf]``.

>>> from ictdesign.markups import read_markups, sample_pdf
>>> [(m.sheet, m.kind, m.status, m.open) for m in read_markups(sample_pdf())]
[('T-101', 'cloud', 'Accepted', False)]
"""

from .batch import FileResult, Run, find_pdfs, read_file, scan
from .clone import Clone, clone_markups
from .flat import find_flattened, flatten
from .integrity import FINDINGS, Finding, check_integrity
from .partmap import Located, locate, read_part_map
from .read import (
    CLOSED,
    Markup,
    MarkupError,
    Reply,
    crop_png,
    markup_kind,
    page_png,
    pdf_date,
    read_markups,
)
from .report import COLUMNS, punch_list, report_pdf, rows, summary, to_csv, to_json
from .setdiff import Difference, SetDiff, SheetDiff, diff_sets
from .store import FileRecord, Store, markup_from_json
from .synth import Label, Synthetic, synth
from .tamper import EDITS, Edit, Tampered, tamper
from .write import KINDS, add_markup, label_pages, sample_pdf
from .xfdf import XfdfChanges, compare_xfdf, read_xfdf, to_xfdf

__all__ = [
    "CLOSED", "Markup", "MarkupError", "Reply", "crop_png", "markup_kind", "page_png",
    "pdf_date", "read_markups",
    "COLUMNS", "punch_list", "report_pdf", "rows", "summary", "to_csv", "to_json",
    "KINDS", "add_markup", "label_pages", "sample_pdf",
    "XfdfChanges", "compare_xfdf", "read_xfdf", "to_xfdf",
    "Clone", "clone_markups",
    "find_flattened", "flatten",
    "Difference", "SetDiff", "SheetDiff", "diff_sets",
    "Located", "locate", "read_part_map",
    "FileResult", "Run", "find_pdfs", "read_file", "scan",
    "FileRecord", "Store", "markup_from_json",
    "Label", "Synthetic", "synth",
    "FINDINGS", "Finding", "check_integrity",
    "EDITS", "Edit", "Tampered", "tamper",
]  # fmt: skip
