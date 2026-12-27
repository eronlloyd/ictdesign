"""Reading network items from lines of text: the pieces every text form shares.

``cabling.build`` (assemblies), ``cabling.chain`` (channels) and ``spaces.rackbuild`` (racks)
read their lines with these, so they split, quote and report errors the same way: a
``Word`` is some text with where it sits in its line, ``fields`` splits a line at the commas
outside quotes, and ``LineError`` points at the words a problem is about and says how to fix
them.

>>> [w.text for w in fields('U40 SW-A01-1, "Web, 1", switch-48-1u')]
['U40 SW-A01-1', '"Web, 1"', 'switch-48-1u']
>>> print(LineError("“LX” is not a plug.", "2 × LX → 2 × LC", (4, 6), "Did you mean LC?"))
“LX” is not a plug. Did you mean LC?
  2 × LX → 2 × LC
      ^^
"""

import difflib
from collections.abc import Iterable
from dataclasses import dataclass

from .errors import ICTDesignError


class LineError(ICTDesignError):
    """A line the library can't use. ``text`` is the line, ``span`` the (start, end) of the
    words it is about (None for the whole line), ``hint`` the fix.

    ``str()`` gives the message and hint, then the line with a caret under the span."""

    def __init__(self, message: str, text: str = "", span: tuple[int, int] | None = None,
                 hint: str = ""):  # fmt: skip
        self.message, self.text, self.span, self.hint = message, text, span, hint
        lines = [f"{message} {hint}".strip()]
        if text:
            start, end = span or (0, len(text))
            lines += [f"  {text}", "  " + " " * start + "^" * max(end - start, 1)]
        super().__init__("\n".join(lines))


@dataclass(frozen=True, slots=True)
class Word:
    """Some text of a line, and where it starts and ends in it."""

    text: str
    start: int
    end: int


def strip(text: str, start: int, end: int) -> Word:
    """The words of text[start:end] without the spaces around them.

    Parameters
    ----------
    text
        The line.
    start
        Where the words start.
    end
        Where they end.

    Returns
    -------
    Word
        The words and where they are.
    """
    s = text[start:end]
    lead = len(s) - len(s.lstrip())
    return Word(s.strip(), start + lead, start + lead + len(s.strip()))


def fields(text: str) -> list[Word]:
    """The comma-separated fields of a line; a comma inside quotes is kept.

    Parameters
    ----------
    text
        The line.

    Returns
    -------
    list[Word]
        The fields.
    """
    out, start, quoted = [], 0, False
    for i, ch in enumerate(text):
        if ch == '"':
            quoted = not quoted
        elif ch == "," and not quoted:
            out.append(strip(text, start, i))
            start = i + 1
    if quoted:
        raise LineError("A quote is not closed.", text, (text.rfind('"'), len(text)),
                        'Close it with another ".')  # fmt: skip
    out.append(strip(text, start, len(text)))
    return out


def unquote(value: str) -> str:
    """A value without the double quotes around it.

    Parameters
    ----------
    value
        The value.

    Returns
    -------
    str
        The value, unquoted.
    """
    return value[1:-1] if len(value) >= 2 and value[0] == value[-1] == '"' else value


def suggest(word: str, choices: Iterable[str]) -> str:
    """``Did you mean …?`` with the closest of the choices, case ignored, or "" for none.

    Parameters
    ----------
    word
        The word.
    choices
        The words it may mean.

    Returns
    -------
    str
        The suggestion, or ``""``.
    """
    choices = list(choices)
    found = difflib.get_close_matches(word.upper(), [c.upper() for c in choices], n=1, cutoff=0.5)
    if not found:
        return ""
    return "Did you mean " + next(c for c in choices if c.upper() == found[0]) + "?"


__all__ = ["LineError", "Word", "fields", "strip", "suggest", "unquote"]
