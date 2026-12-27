"""Text sizes from the fonts every output draws with, which come with the package: IBM Plex Sans
for text (``FONT_FILE``) and IBM Plex Math for equations (``MATH_FILE``, ``Text.face`` of
``"math"``). A character one lacks is drawn from the other, and then from DejaVu Sans
(``SYMBOL_FILE``), which has many more symbols and scripts (``font_of``). SVG names and embeds
them, PDF embeds them and PNG draws with them, so a label fitted here fits in each of them.
Widths are read from the fonts' own tables (``draw.truetype``), so no font engine is needed;
outputs don't kern, so these widths are the drawn widths.

>>> round(text_width("Panel", 10), 2)
25.29
>>> lines("Rack A\\nRow 1")
['Rack A', 'Row 1']
"""

import functools
import unicodedata
from itertools import groupby
from pathlib import Path

from .._compat import keywords
from ..errors import ICTDesignError
from .truetype import font

FONT_NAME = "IBM Plex Sans"
MATH_NAME = "IBM Plex Math"
# The height of the capitals and the line spacing, in multiples of the em: text is centered
# on its capitals, and lines of a ``Text`` are LINE_SPACING apart by default.
CAP_HEIGHT = 0.698
DESCENT = 0.275  # below the baseline
LINE_SPACING = 1.2
VALIGNS = ("top", "middle", "bottom", "baseline")


# The fonts that come with the package: a file and the short name SVGs give it. Each face is
# the font its text is set in, then those that draw the characters it lacks.
_DIR = Path(__file__).parent / "fonts"
FONT_FILE = str(_DIR / "IBMPlexSans-Regular.ttf")
MATH_FILE = str(_DIR / "IBMPlexMath-Regular.ttf")
SYMBOL_FILE = str(_DIR / "DejaVuSans.ttf")
FACES = {"": (FONT_FILE, MATH_FILE, SYMBOL_FILE), "math": (MATH_FILE, FONT_FILE, SYMBOL_FILE)}


class _Widths(dict[str, float]):
    """Each character's advance width in a face, in ems, worked out the first time it is asked
    for, so a drawing with no unusual character never reads the fonts behind the first."""

    def __init__(self, face: str):
        super().__init__()
        self.face = face

    def __missing__(self, ch: str) -> float:
        f = font(font_of(ch, self.face))
        width: float = f.advance(ch) / f.em
        self[ch] = width
        return width


_WIDTHS = {face: _Widths(face) for face in FACES}


@functools.cache
def font_of(ch: str, face: str = "") -> str:
    """The font file that draws a character: the face's own font if it has it, else the first
    behind it that does, else the face's own, which draws a box.

    Parameters
    ----------
    ch
        One character.
    face
        ``""`` for text, or ``"math"``.

    Returns
    -------
    str
        The font file.
    """
    if face not in FACES:
        raise ICTDesignError(f"face is one of {', '.join(map(repr, FACES))}, not {face!r}.")
    files = FACES[face]
    return next((f for f in files if ord(ch) in font(f).glyphs), files[0])


def runs(text: str, face: str = "") -> list[tuple[str, str]]:
    """A line of text in pieces that one font draws, for an output that places each itself.

    Parameters
    ----------
    text
        One line.
    face
        ``""`` for text, or ``"math"``.

    Returns
    -------
    list[tuple[str, str]]
        Each piece's font file and its text, in order.

    Examples
    --------
    >>> [(Path(f).stem, piece) for f, piece in runs("⌀ 25")]
    [('IBMPlexMath-Regular', '⌀'), ('IBMPlexSans-Regular', ' 25')]
    """
    return [(f, "".join(piece)) for f, piece in groupby(text, lambda ch: font_of(ch, face))]


def has_glyph(ch: str) -> bool:
    """Whether the bundled fonts draw ``ch``; outputs show a box for a character they lack.

    Parameters
    ----------
    ch
        One character.

    Returns
    -------
    bool
        Whether one of them has it.
    """
    return any(ord(ch) in font(f).glyphs for f in FACES[""])


def plain(text: str) -> str:
    """Text with an equation's italic letters as ordinary ones, for an output that is searched,
    copied or drawn in whatever font a program has.

    Parameters
    ----------
    text
        The text.

    Returns
    -------
    str
        The text in ordinary letters.

    Examples
    --------
    >>> plain("𝑃 = 30 m²")
    'P = 30 m²'
    """
    return "".join(unicodedata.normalize("NFKC", c) if c == "ℎ" or 0x1D400 <= ord(c) <= 0x1D7FF
                   else c for c in text)  # fmt: skip


def lines(text: str) -> list[str]:
    """The lines of a ``Text``: it breaks at each newline.

    Parameters
    ----------
    text
        The text.

    Returns
    -------
    list[str]
        The lines.
    """
    return text.split("\n")


@keywords("face")
def text_width(text: str, size: float, *, face: str = "") -> float:
    """The width of ``text`` set at ``size`` (the em height), in the same units: that of its
    longest line.

    Parameters
    ----------
    text
        The text.
    size
        The text size.
    face
        ``""`` for text, or ``"math"`` for an equation's.

    Returns
    -------
    float
        The width.
    """
    widths = _WIDTHS[face]
    return max(sum([widths[c] for c in line]) for line in text.split("\n")) * size


@keywords("line_spacing")
def text_height(text: str, size: float, *, line_spacing: float = LINE_SPACING) -> float:
    """The height of ``text`` set at ``size``, from the top of the capitals on its first line
    to the baseline of its last.

    Parameters
    ----------
    text
        The text.
    size
        The text size.
    line_spacing
        The distance between baselines, as a multiple of ``size``.

    Returns
    -------
    float
        The height.
    """
    return size * (CAP_HEIGHT + line_spacing * (len(lines(text)) - 1))


@keywords("valign", "line_spacing")
def baselines(text: str, size: float, *, valign: str = "middle",
              line_spacing: float = LINE_SPACING) -> list[tuple[str, float]]:  # fmt: skip
    """Each line of ``text`` and how far its baseline is below the point the text is placed
    at (y down), for the vertical anchor ``valign``: the one rule every output follows.

    Parameters
    ----------
    text
        The text, its lines split at newlines.
    size
        The text size (em height).
    valign
        ``top``, ``middle``, ``bottom`` or ``baseline``.
    line_spacing
        The distance between baselines, as a multiple of ``size``.

    Returns
    -------
    list[tuple[str, float]]
        Each line with its baseline's distance below the placement point.

    Examples
    --------
    >>> [(row, round(below, 2)) for row, below in baselines("A\\nB", 10, "top")]
    [('A', 6.98), ('B', 18.98)]
    """
    if valign not in VALIGNS:
        raise ICTDesignError(f"valign is one of {', '.join(VALIGNS)}, not {valign!r}.")
    rows = lines(text)
    step = size * line_spacing
    if valign == "baseline":
        first = 0.0
    else:
        share = {"top": 0.0, "middle": 0.5, "bottom": 1.0}[valign]
        first = size * CAP_HEIGHT - share * text_height(text, size, line_spacing=line_spacing)
    return [(row, first + i * step) for i, row in enumerate(rows)]


@keywords("smallest")
def fit_size(text: str, size: float, width: float, *, smallest: float = 0.0) -> float | None:
    """The largest size up to ``size`` at which ``text`` fits in ``width``, or None when it
    would have to be smaller than ``smallest``.

    Parameters
    ----------
    text
        The text.
    size
        The largest size to give.
    width
        The width it must fit.
    smallest
        The least size allowed.

    Returns
    -------
    float | None
        The size, or None.
    """
    natural = text_width(text, size)
    if natural <= width:
        return size
    fitted = size * width / natural
    return fitted if fitted >= smallest and fitted > 0 else None


@keywords("ellipsis")
def truncate(text: str, size: float, width: float, *, ellipsis: str = "…") -> str:
    """``text`` cut short with ``ellipsis`` to fit ``width`` at ``size``; "" if nothing fits.

    Parameters
    ----------
    text
        The text.
    size
        The text size.
    width
        The width it must fit.
    ellipsis
        What marks the cut.

    Returns
    -------
    str
        The text, cut to fit.
    """
    if text_width(text, size) <= width:
        return text
    room = width - text_width(ellipsis, size)
    out = ""
    for ch in text:
        if text_width(out + ch, size) > room:
            break
        out += ch
    return out.rstrip() + ellipsis if out.strip() else ""


def wrap(text: str, size: float, width: float) -> list[str]:
    """``text`` broken into lines at spaces to fit ``width``; a word longer than the width is
    left on a line of its own.

    Parameters
    ----------
    text
        The text.
    size
        The text size.
    width
        The width each line must fit.

    Returns
    -------
    list[str]
        The lines.
    """
    out: list[str] = []
    line = ""
    for word in text.split():
        trial = f"{line} {word}" if line else word
        if line and text_width(trial, size) > width:
            out.append(line)
            line = word
        else:
            line = trial
    if line:
        out.append(line)
    return out
