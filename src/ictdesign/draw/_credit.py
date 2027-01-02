"""Who a generated drawing is by, and its license. ``refsheets.layout`` offers these names. They are
here so that a module can credit a drawing without loading every reference sheet, which the planner
in a browser does without."""

from __future__ import annotations

from dataclasses import replace

from .. import __release_date__
from .drawing import MUTED, Drawing
from .parts import leaf_shapes
from .shapes import Text

CREDIT = "ictdesign.dev"  # how the library is credited wherever a sheet goes
LICENSE = "CC BY 4.0"  # generated sheet content; the code is Apache-2.0 (LICENSE-sheets.md)
LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/"
YEAR = __release_date__[:4]  # the release's year, so a sheet doesn't change with the clock


def notice(year: str = YEAR, holder: str = CREDIT, *, license: str = LICENSE) -> str:
    """The copyright and license notice a sheet carries by default.

    Parameters
    ----------
    year
        The year.
    holder
        The copyright holder.
    license
        The license.

    Returns
    -------
    str
        The notice.

    Examples
    --------
    >>> notice("2026")
    '© 2026 ictdesign.dev · CC BY 4.0'
    """
    return f"© {year} {holder} · {license}"


def credited(drawing: Drawing) -> Drawing:
    """A drawing with the library's notice under it and in its metadata, for a file of its own.

    Parameters
    ----------
    drawing
        The drawing, which stays as it is. One that shows the notice already gets no second one.

    Returns
    -------
    Drawing
        A copy, a little taller, that says who made it and its license.

    Examples
    --------
    >>> from ictdesign.draw import Drawing, Rect
    >>> d = credited(Drawing(title="Hall 1").add(Rect(0, 0, 100, 50)).fit())
    >>> d.items[-1].text == d.about["rights"] == notice()
    True
    """
    said = notice()
    about = {"creator": CREDIT, "publisher": CREDIT, "rights": said, "license": LICENSE_URL}
    if drawing.title:
        about["title"] = drawing.title
    d = replace(drawing, items=list(drawing.items), about=about | drawing.about)
    if any(isinstance(s, Text) and said in s.text for s, _ in leaf_shapes(d.items)):
        return d
    x, y, wide, tall = d.view
    size = max(wide, tall) / 200
    d.add(Text(x + size, y + tall + size, said, size, color=MUTED, anchor="start", layer="notes"))
    d.view = (x, y, wide, tall + 2 * size)
    return d
