"""IFC GlobalIds: deterministic, from a key, in IFC's 22-character encoding.

An IFC ``GlobalId`` (``IfcGloballyUniqueId``) is a 128-bit UUID written in 22 characters of a
64-character alphabet, ``0-9``, ``A-Z``, ``a-z``, ``_`` and ``$``, most significant first: the
first character carries the top 2 bits and each of the other 21 carries 6. This module follows
that description as buildingSMART publishes it, with no dependency.

``global_id(key)`` derives the UUID from a key with UUID version 5 in the library's own
namespace, so the same element (``rack:1DC.AD02``) gets the same GlobalId on every export, and
a re-issued model shows what changed instead of deleting and adding everything.

>>> global_id("rack:1DC.AD02")
'1UDCtQ03jLNfxWLWWK5dJF'
>>> to_uuid(global_id("rack:1DC.AD02")) == uuid.uuid5(NAMESPACE, "rack:1DC.AD02")
True
"""

import uuid

from ..errors import ICTDesignError

ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"
NAMESPACE = uuid.UUID("97c8414b-4708-5979-b290-72838cc535d4")  # uuid5(URL, ictdesign.dev/ifc)
_INDEX = {c: i for i, c in enumerate(ALPHABET)}


class GlobalIdError(ICTDesignError):
    """A string that is not an IFC GlobalId."""


def from_uuid(u: uuid.UUID | str) -> str:
    """The 22-character IFC GlobalId of a UUID.

    Parameters
    ----------
    u
        The UUID, or its text.

    Returns
    -------
    str
        The GlobalId.

    Examples
    --------
    >>> from_uuid("00000000-0000-0000-0000-000000000000")
    '0000000000000000000000'
    >>> from_uuid("ffffffff-ffff-ffff-ffff-ffffffffffff")
    '3$$$$$$$$$$$$$$$$$$$$$'
    """
    n = (u if isinstance(u, uuid.UUID) else uuid.UUID(u)).int
    chars = []
    for _ in range(22):
        n, r = divmod(n, 64)
        chars.append(ALPHABET[r])
    return "".join(reversed(chars))


def to_uuid(global_id: str) -> uuid.UUID:
    """The UUID an IFC GlobalId encodes.

    Parameters
    ----------
    global_id
        The GlobalId.

    Returns
    -------
    UUID
        The UUID.

    Raises
    ------
    GlobalIdError
        The text is not an IFC GlobalId.

    Examples
    --------
    >>> to_uuid("3$$$$$$$$$$$$$$$$$$$$$")
    UUID('ffffffff-ffff-ffff-ffff-ffffffffffff')
    """
    if len(global_id) != 22 or any(c not in _INDEX for c in global_id) or global_id[0] > "3":
        raise GlobalIdError(f"not an IFC GlobalId: {global_id!r}")
    n = 0
    for c in global_id:
        n = n * 64 + _INDEX[c]
    return uuid.UUID(int=n)


def global_id(key: str) -> str:
    """The GlobalId for an element's stable key, the same on every run.

    Parameters
    ----------
    key
        The element's stable key.

    Returns
    -------
    str
        The GlobalId.

    Raises
    ------
    GlobalIdError
        The key is empty.

    Examples
    --------
    >>> global_id("space:HDA-1") == global_id("space:HDA-1") != global_id("space:HDA-2")
    True

    A key ``ifc:`` and a GlobalId, as ``ifc.read`` gives an object it read, keeps that GlobalId:

    >>> global_id("ifc:1UDCtQ03jLNfxWLWWK5dJF")
    '1UDCtQ03jLNfxWLWWK5dJF'

    A key made from one, such as a support of a segment read from a file, is a key like any
    other:

    >>> global_id("ifc:1UDCtQ03jLNfxWLWWK5dJF:support:1") != "1UDCtQ03jLNfxWLWWK5dJF"
    True
    """
    if not key:
        raise GlobalIdError("a GlobalId needs a non-empty key")
    if key.startswith("ifc:") and ":" not in key[4:]:  # a GlobalId as read: kept as it is
        to_uuid(key[4:])
        return key[4:]
    return from_uuid(uuid.uuid5(NAMESPACE, key))
