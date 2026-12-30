"""Reading JSON and TOML that someone else wrote.

Python's own readers let some bad text out as other errors: text nested thousands deep raises
``RecursionError``, there or later in whatever walks the data, and a number of thousands of
digits a bare ``ValueError``. ``toml`` and ``json_data`` give every fault as the format's own
decode error, or as the module's own error.
"""

import json
import tomllib
from collections.abc import Callable
from typing import Any

from .errors import ICTDesignError

MAX_DEPTH = 64  # of the objects and lists in a file
_DEEP = f"it is nested more than {MAX_DEPTH} deep"

__all__ = ["MAX_DEPTH", "json_data", "toml"]


class _TomlError(ICTDesignError, tomllib.TOMLDecodeError):
    """A fault of ours, made the same way in every Python: 3.14 takes a place in the text too."""

    def __init__(self, message: str) -> None:
        Exception.__init__(self, message)


def _fault(data: Any) -> str:
    """What is wrong with data that was read, or "": found without recursion of our own."""
    level = [data]
    for _ in range(MAX_DEPTH):
        level = [v for d in level if isinstance(d, dict | list)
                 for v in (d.values() if isinstance(d, dict) else d)
                 if isinstance(v, dict | list)]  # fmt: skip
        if not level:
            return ""
    return _DEEP


def toml(
    text: str, what: str = "", error: Callable[[str], Exception] | None = None
) -> dict[str, Any]:
    """The data in TOML text.

    Parameters
    ----------
    text
        The TOML text.
    what
        What to say before the reason, such as ``"The case can't be read as TOML"``.
    error
        The error to raise with ``what``; ``tomllib.TOMLDecodeError`` when left out.

    Returns
    -------
    dict[str, Any]
        The data.
    """
    data: dict[str, Any] = {}
    try:
        data = tomllib.loads(text)
        why = _fault(data)
    except RecursionError:
        why = _DEEP
    except ValueError as e:
        why = str(e)
    if why:
        raise error(f"{what}: {why}") if error else _TomlError(why)
    return data


def json_data(
    text: str | bytes,
    what: str,
    error: Callable[[str], Exception],
    *,
    parse_constant: Callable[[str], Any] | None = None,
) -> Any:
    """The data in JSON text.

    Parameters
    ----------
    text
        The JSON text.
    what
        What to say before the reason.
    error
        The error to raise with ``what``.
    parse_constant
        What to make of ``NaN`` and the infinities, as ``json.loads`` takes it.

    Returns
    -------
    Any
        The data.
    """
    data = None
    try:
        data = json.loads(text, parse_constant=parse_constant)
        why = _fault(data)
    except ICTDesignError:  # from parse_constant
        raise
    except RecursionError:
        why = _DEEP
    except ValueError as e:
        why = str(e)
    if why:
        raise error(f"{what}: {why}")
    return data
