"""PNG and JPEG files as a drawing holds them: their kind and size in pixels, read without an
imaging library, and a copy with only the picture in it.

A ``draw.Picture`` takes the bytes of such a file. ``cleaned`` leaves out what a camera or an
editor wrote beside the picture, such as where a photo was taken, so it isn't issued with a
sheet. ``draw.graphics.read_graphic`` does this for the files it reads.

>>> import base64
>>> dot = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAIAAAABCAAAAADRSSBWAAAAC0lEQVR4nGNg"
...                        "+A8AAQIBAEK+vGgAAAAASUVORK5CYII=")
>>> media_type(dot), size_px(dot)
('image/png', (2, 1))
"""

from __future__ import annotations

import io
import struct
import zlib
from collections.abc import Iterator

from ..errors import ICTDesignError

__all__ = ["MAX_PIXELS", "PictureError", "cleaned", "media_type", "size_px"]

MAX_PIXELS = 100_000_000  # more is a mistake, or a file made to fill a computer's memory
_PNG = b"\x89PNG\r\n\x1a\n"
_JPEG = b"\xff\xd8\xff"
# A PNG's chunks that say how the picture looks. Others hold words, dates and more frames.
_LOOK = frozenset((b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"iCCP",
                   b"sBIT", b"pHYs"))  # fmt: skip
_FRAME = frozenset(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}  # JPEG markers that give the size
_ORIENTATION = 0x0112  # the Exif tag for which way up a camera was held


class PictureError(ICTDesignError):
    """A file that isn't a whole PNG or JPEG picture, or is too large."""


def media_type(data: bytes) -> str:
    """The kind of picture a file is: ``image/png`` or ``image/jpeg``.

    Parameters
    ----------
    data
        The file.

    Returns
    -------
    str
        Its media type.

    Raises
    ------
    PictureError
        For any other kind of file.
    """
    if data.startswith(_PNG):
        return "image/png"
    if data.startswith(_JPEG):
        return "image/jpeg"
    raise PictureError("not a PNG or JPEG picture: save it as one of those first")


def size_px(data: bytes) -> tuple[int, int]:
    """A picture's width and height in pixels.

    Parameters
    ----------
    data
        The file, a PNG or a JPEG.

    Returns
    -------
    tuple[int, int]
        Its width and height.

    Raises
    ------
    PictureError
        When it isn't a whole picture, or has over ``MAX_PIXELS`` pixels.
    """
    found = (0, 0)
    if media_type(data) == "image/png":
        if data[12:16] == b"IHDR" and len(data) >= 24:
            found = struct.unpack(">II", data[16:24])
    else:
        for marker, body in _segments(data):
            if marker in _FRAME and len(body) >= 5:
                high, wide = struct.unpack(">HH", body[1:5])
                found = wide, high
                break
    if min(found) < 1:
        raise PictureError("the picture is damaged: it doesn't say how large it is")
    if found[0] * found[1] > MAX_PIXELS:
        raise PictureError(f"the picture is {found[0]} × {found[1]} pixels, over "
                           f"{MAX_PIXELS // 1_000_000} million: make it smaller")  # fmt: skip
    return found


def cleaned(data: bytes) -> bytes:
    """The picture alone: without the place, date, camera, words and thumbnail that a file holds
    beside it, and the right way up.

    Parameters
    ----------
    data
        The file, a PNG or a JPEG.

    Returns
    -------
    bytes
        The same picture, as a file of the same kind. Its pixels are untouched, unless a camera
        held on its side only noted so: that photo is turned and saved again, which needs
        ``ictdesign[png]``.

    Raises
    ------
    PictureError
        When it isn't a whole picture.
    """
    if media_type(data) == "image/png":
        return _clean_png(data)
    if _turned(data):
        data = _upright(data)
    return _clean_jpeg(data)


def _clean_png(data: bytes) -> bytes:
    out, at, kind = [_PNG], len(_PNG), b""
    while kind != b"IEND":
        if at + 12 > len(data):
            raise PictureError("the PNG picture is damaged: it ends too soon")
        size = struct.unpack(">I", data[at : at + 4])[0]
        end = at + 12 + size
        kind, chunk = data[at + 4 : at + 8], data[at:end]
        if len(chunk) < 12 + size or zlib.crc32(chunk[4:-4]) != int.from_bytes(chunk[-4:]):
            raise PictureError("the PNG picture is damaged")
        if kind in _LOOK:
            out.append(chunk)
        at = end
    return b"".join(out)


def _segments(data: bytes) -> Iterator[tuple[int, bytes]]:
    """A JPEG's segments before its pixels: each marker and what follows it."""
    at = 2
    while at + 4 <= len(data) and data[at] == 0xFF:
        marker = data[at + 1]
        if marker == 0xFF:  # fill
            at += 1
            continue
        size = struct.unpack(">H", data[at + 2 : at + 4])[0]
        if marker == 0xDA:  # the pixels, to the end
            yield marker, data[at + 2 :]
            return
        yield marker, data[at + 4 : at + 2 + size]
        at += 2 + size
    raise PictureError("the JPEG picture is damaged: it ends before its pixels")


def _clean_jpeg(data: bytes) -> bytes:
    """The JPEG with its JFIF header, color profile and Adobe color mark as its only notes."""
    out = [data[:2]]
    for marker, body in _segments(data):
        if marker == 0xDA:
            end = body.rfind(b"\xff\xd9")
            if end < 0:
                raise PictureError("the JPEG picture is damaged: it ends too soon")
            out += [b"\xff\xda", body[: end + 2]]
            continue
        note = 0xE0 <= marker <= 0xEF or marker == 0xFE
        keep = ((marker == 0xE0 and body.startswith(b"JFIF\0"))
                or (marker == 0xE2 and body.startswith(b"ICC_PROFILE\0"))
                or (marker == 0xEE and body.startswith(b"Adobe")))  # fmt: skip
        if keep or not note:
            out.append(struct.pack(">BBH", 0xFF, marker, len(body) + 2) + body)
    return b"".join(out)


def _turned(data: bytes) -> bool:
    """Whether a JPEG's Exif note says to turn or mirror it to see it the right way up."""
    for marker, body in _segments(data):
        if marker != 0xE1 or not body.startswith(b"Exif\0\0"):
            continue
        tiff = body[6:]
        order = "<" if tiff[:2] == b"II" else ">"
        try:
            at = struct.unpack_from(order + "I", tiff, 4)[0]
            for i in range(struct.unpack_from(order + "H", tiff, at)[0]):
                tag, _, _, value = struct.unpack_from(order + "HHIH", tiff, at + 2 + 12 * i)
                if tag == _ORIENTATION:
                    return value not in (0, 1)
        except struct.error:  # a damaged note says nothing
            return False
    return False


def _upright(data: bytes) -> bytes:
    try:
        from PIL import Image, ImageOps
    except ImportError:
        raise PictureError("the photo was taken with the camera turned: install ictdesign[png] to "
                           "turn it, or save it the right way up") from None  # fmt: skip
    with Image.open(io.BytesIO(data)) as img:
        out = io.BytesIO()
        ImageOps.exif_transpose(img).save(out, "JPEG", quality=95,
                                          icc_profile=img.info.get("icc_profile"))  # fmt: skip
    return out.getvalue()
