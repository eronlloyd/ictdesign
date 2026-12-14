"""Hyperlinks in drawings: what a link may be, and the names pages are linked to by.

A part links somewhere by its ``Meta.href``: a web page (``https://…``), an email address
(``mailto:…``) or a page of the same document (``#T-101``), named by that page's
``Drawing.anchor``. Only those are allowed, so a drawing can't carry a script or a local file
into a viewer: ``check_href`` refuses anything else when the meta is made.

Each output does what it can with them:

* SVG wraps a linked part in ``<a href="…">`` and writes a drawing's anchor as the root's
  ``id``.
* PDF puts a link annotation over a linked part (its title as the annotation's text, for
  screen readers), makes each page's anchor a named destination and can add an outline of
  the pages. A link to an anchor the document doesn't have is left out, so a plan drawn on
  its own still writes.
* DXF and PNG draw the part and leave the link out.

>>> check_href("https://www.ictdesign.dev/"), check_href("#T-101")
('https://www.ictdesign.dev/', '#T-101')
>>> try:
...     check_href("javascript:alert(1)")
... except LinkError as e:
...     print(e)  # doctest: +ELLIPSIS
Link 'javascript:alert(1)' isn't allowed: use an http, https or mailto URL, ...
"""

import re
from urllib.parse import urlsplit

from ..errors import ICTDesignError

SCHEMES = ("http", "https", "mailto")  # the only URL schemes a link may have
# A page's anchor: a letter or digit, then letters, digits, ".", "_" and "-" (a sheet number,
# "T-101", is one). These are safe as an SVG id, a URL fragment and a PDF name alike.
_ANCHOR = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_UNSAFE = re.compile(r"[\x00-\x20\x7f<>\"'`\\]")  # space, controls, quotes and brackets


class LinkError(ICTDesignError):
    """A link or an anchor that a drawing can't carry."""


def check_anchor(name: str) -> str:
    """``name`` if a page can be named by it (``Drawing.anchor``), else a ``LinkError``.

    Parameters
    ----------
    name
        A page's anchor.

    Returns
    -------
    str
        The name, unchanged.

    Raises
    ------
    LinkError
        If a page can't be named by it.

    Examples
    --------
    >>> check_anchor("T-101")
    'T-101'
    """
    if not _ANCHOR.fullmatch(name):
        raise LinkError(f"Anchor {name!r} isn't allowed: start with a letter or digit and use "
                        "only letters, digits, '.', '_' and '-' (128 at most).")  # fmt: skip
    return name


def check_href(href: str) -> str:
    """``href`` if a drawing may link to it, else a ``LinkError`` that says why: an http,
    https or mailto URL, or ``#anchor`` for a page of the same document.

    Parameters
    ----------
    href
        A link.

    Returns
    -------
    str
        The link, unchanged.

    Raises
    ------
    LinkError
        If a drawing may not link to it.
    """
    if href.startswith("#"):
        if not _ANCHOR.fullmatch(href[1:]):
            raise LinkError(f"Link {href!r} isn't allowed: an anchor starts with a letter or "
                            "digit and uses only letters, digits, '.', '_' and '-'.")  # fmt: skip
        return href
    scheme = href.split(":", 1)[0].lower() if ":" in href else ""
    parts = urlsplit(href) if scheme in SCHEMES and not _UNSAFE.search(href) else None
    if parts is None or (scheme != "mailto" and not parts.netloc) or (
            scheme == "mailto" and "@" not in parts.path):  # fmt: skip
        raise LinkError(f"Link {href!r} isn't allowed: use an http, https or mailto URL, or "
                        "'#anchor' for a page of the document.")  # fmt: skip
    return href


def anchor_of(href: str) -> str:
    """The anchor an internal link goes to, or ``""`` for a URL.

    Parameters
    ----------
    href
        A link.

    Returns
    -------
    str
        The anchor, or ``""`` for a URL.

    Examples
    --------
    >>> anchor_of("#T-101"), anchor_of("https://www.ictdesign.dev/")
    ('T-101', '')
    """
    return href[1:] if href.startswith("#") else ""


def sheet_link(number: str) -> str:
    """The link to the sheet numbered ``number`` in a set (``draw.sheets.SheetSet`` names each
    page by its number).

    Parameters
    ----------
    number
        The sheet's number, such as ``T-501``.

    Returns
    -------
    str
        The link.

    Examples
    --------
    >>> sheet_link("T-501")
    '#T-501'
    """
    return "#" + check_anchor(number)


__all__ = ["SCHEMES", "LinkError", "anchor_of", "check_anchor", "check_href", "sheet_link"]
