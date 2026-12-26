"""Read what drawings need from a TrueType font file, with no font engine: the width and ink of
each character, a glyph's outline, and a small font of only the characters a drawing uses, which
``draw.svg.svg_file`` embeds so a drawing looks the same where the font isn't installed.

It reads fonts with TrueType outlines (a ``glyf`` table), as the bundled fonts of ``draw.text``
have; it doesn't read PostScript outlines (``CFF``), hinting or kerning.

>>> from ictdesign.draw.text import FONT_FILE
>>> f = font(FONT_FILE)
>>> f.em, f.advance("A"), f.ink("H")
(1000, 641, (93, 0, 614, 698))
>>> small = f.subset("Rack 12", "Sans")
>>> len(small) < 6000
True
"""

import functools
import struct
from collections.abc import Iterable
from pathlib import Path

from ..errors import ICTDesignError

# Flags of a simple glyph's points and of a composite glyph's parts.
_ON_CURVE, _X_SHORT, _Y_SHORT, _REPEAT, _X_SAME, _Y_SAME = 1, 2, 4, 8, 16, 32
_WORDS, _SCALE, _MORE, _XY_SCALE, _TWO_BY_TWO, _INSTRUCTIONS = 1, 8, 32, 64, 128, 256
_CHECKSUM = 0xB1B0AFBA  # what a whole font file's checksum comes to
_EPOCH = b"\0" * 16  # no dates, so the same characters give the same bytes


class FontError(ICTDesignError, ValueError):
    """A font file this module can't read, or a glyph it can't give."""


class Font:
    """A TrueType font file: ``em`` units to the em, and ``glyphs``, each character's code
    point to its glyph number. Open one with ``font``, which keeps it."""

    def __init__(self, path: str | Path):
        self.data = data = Path(path).read_bytes()
        (count,) = struct.unpack_from(">H", data, 4)
        self.tables: dict[str, tuple[int, int]] = {}
        for i in range(count):
            tag, _, offset, length = struct.unpack_from(">4sIII", data, 12 + 16 * i)
            self.tables[tag.decode("latin-1")] = offset, length
        if "glyf" not in self.tables:
            raise FontError(f"{Path(path).name} has no TrueType outlines.")
        (self.em,) = struct.unpack_from(">H", data, self._at("head") + 18)
        (self._long,) = struct.unpack_from(">h", data, self._at("head") + 50)
        (metrics,) = struct.unpack_from(">H", data, self._at("hhea") + 34)
        (self._count,) = struct.unpack_from(">H", data, self._at("maxp") + 4)
        self._advances = struct.unpack_from(f">{metrics * 2}H", data, self._at("hmtx"))[::2]
        self.glyphs = _cmap(data, self._at("cmap"))

    def _at(self, tag: str) -> int:
        return self.tables[tag][0]

    def glyph_advance(self, glyph: int) -> int:
        """The advance width of a glyph, by its number, in units of the em."""
        return int(self._advances[min(glyph, len(self._advances) - 1)])

    def advance(self, ch: str) -> int:
        """The advance width of a character, in units of the em; that of the box drawn for a
        missing one when the font lacks it."""
        return self.glyph_advance(self.glyphs.get(ord(ch), 0))

    def _glyph(self, glyph: int) -> bytes:
        """A glyph's record in the ``glyf`` table: empty for a space."""
        if not 0 <= glyph < self._count:
            raise FontError(f"The font has no glyph {glyph}.")
        loca, glyf = self._at("loca"), self._at("glyf")
        if self._long:
            a, b = struct.unpack_from(">II", self.data, loca + 4 * glyph)
        else:
            a, b = (2 * v for v in struct.unpack_from(">HH", self.data, loca + 2 * glyph))
        return self.data[glyf + a : glyf + b]

    def glyph_ink(self, glyph: int) -> tuple[int, int, int, int]:
        """The box a glyph's ink takes, by its number: left, bottom, right and top, in units of
        the em, up from the baseline. A space has none: all zeros."""
        record = self._glyph(glyph)
        return struct.unpack_from(">4h", record, 2) if record else (0, 0, 0, 0)

    def ink(self, ch: str) -> tuple[int, int, int, int]:
        """The box a character's ink takes, as ``glyph_ink``."""
        return self.glyph_ink(self.glyphs.get(ord(ch), 0))

    def outline(self, glyph: int, steps: int = 8) -> list[list[tuple[float, float]]]:
        """A glyph's outline, by its number: the points of each closed contour, in units of the
        em, up from the baseline, each curve flattened to ``steps`` lines.

        Parameters
        ----------
        glyph
            The glyph's number.
        steps
            How many lines stand for each curve.

        Returns
        -------
        list[list[tuple[float, float]]]
            Each contour's points.

        Raises
        ------
        FontError
            If the font has no such glyph, or it is made of other glyphs.
        """
        record = self._glyph(glyph)
        if not record:
            return []
        (contours,) = struct.unpack_from(">h", record)
        if contours < 0:
            raise FontError(f"Glyph {glyph} is made of other glyphs; only a simple one is read.")
        ends = struct.unpack_from(f">{contours}H", record, 10)
        at = 10 + 2 * contours
        (skip,) = struct.unpack_from(">H", record, at)
        at += 2 + skip
        flags: list[int] = []
        while len(flags) <= ends[-1]:
            flag, at = record[at], at + 1
            times = 1
            if flag & _REPEAT:
                times, at = 1 + record[at], at + 1
            flags += [flag] * times
        xs, at = _coordinates(record, at, flags, _X_SHORT, _X_SAME)
        ys, at = _coordinates(record, at, flags, _Y_SHORT, _Y_SAME)
        out, first = [], 0
        for end in ends:
            points = [(xs[i], ys[i], bool(flags[i] & _ON_CURVE)) for i in range(first, end + 1)]
            out.append(_flattened(points, steps))
            first = end + 1
        return out

    def subset(self, chars: Iterable[str], name: str, notice: str = "") -> bytes:
        """A TrueType font file of only ``chars``, unhinted and unkerned, for embedding in a
        document. The same characters give the same bytes, on every machine.

        Parameters
        ----------
        chars
            The characters; any the font lacks are left out.
        name
            The small font's name. A font whose license reserves its name needs another here.
        notice
            The font's copyright and license, to keep in the file.

        Returns
        -------
        bytes
            The font file.
        """
        codes = sorted({ord(c) for c in chars} & self.glyphs.keys())
        order = [0, *(self.glyphs[c] for c in codes)]  # each character's own glyph, in order
        parts: dict[int, int] = {}  # glyphs that others are made of, after them
        records: list[bytes] = []
        i = 0
        while i < len(order):
            records.append(_unhinted(self._glyph(order[i]), order, parts))
            i += 1
        glyf, loca = b"", [0]
        for r in records:
            glyf += r + b"\0" * (-len(r) % 4)
            loca.append(len(glyf))
        hmtx = b"".join(struct.pack(">Hh", self.glyph_advance(g), self.glyph_ink(g)[0])
                        for g in order)  # fmt: skip
        head = bytearray(self._table("head"))
        head[8:12] = b"\0" * 4
        head[20:36] = _EPOCH
        head[50:52] = b"\0\1"
        hhea = bytearray(self._table("hhea"))
        hhea[34:36] = struct.pack(">H", len(order))
        maxp = bytearray(self._table("maxp"))
        maxp[4:6] = struct.pack(">H", len(order))
        tables = {
            "OS/2": self._table("OS/2"),
            "cmap": _cmap_table({c: i for i, c in enumerate(codes, 1)}),
            "glyf": glyf,
            "head": bytes(head),
            "hhea": bytes(hhea),
            "hmtx": hmtx,
            "loca": struct.pack(f">{len(loca)}I", *loca),
            "maxp": bytes(maxp),
            "name": _name_table(name, notice),
            "post": struct.pack(">IIhhIIIII", 0x30000, 0, 0, 0, 0, 0, 0, 0, 0),
        }
        return _file(tables)

    def _table(self, tag: str) -> bytes:
        offset, length = self.tables[tag]
        return self.data[offset : offset + length]


@functools.cache
def font(path: str) -> Font:
    """The font in a file, read once and kept.

    Parameters
    ----------
    path
        The font file.

    Returns
    -------
    Font
        The font.
    """
    return Font(path)


def _cmap(data: bytes, start: int) -> dict[int, int]:
    """Characters to glyph numbers from the font's Unicode map (format 12, else format 4)."""
    (count,) = struct.unpack_from(">H", data, start + 2)
    found: dict[int, int] = {}
    for i in range(count):
        platform, encoding, offset = struct.unpack_from(">HHI", data, start + 4 + 8 * i)
        if (platform, encoding) in ((3, 10), (3, 1), (0, 3), (0, 4)):
            (form,) = struct.unpack_from(">H", data, start + offset)
            found.setdefault(form, start + offset)
    out: dict[int, int] = {}
    if 12 in found:
        at = found[12]
        (groups,) = struct.unpack_from(">I", data, at + 12)
        for j in range(groups):
            first, last, glyph = struct.unpack_from(">III", data, at + 16 + 12 * j)
            for ch in range(first, last + 1):
                out[ch] = glyph + ch - first
        return out
    at = found[4]
    (segments,) = struct.unpack_from(">H", data, at + 6)
    segments //= 2
    ends = struct.unpack_from(f">{segments}H", data, at + 14)
    starts = struct.unpack_from(f">{segments}H", data, at + 16 + 2 * segments)
    deltas = struct.unpack_from(f">{segments}h", data, at + 16 + 4 * segments)
    ranges_at = at + 16 + 6 * segments
    ranges = struct.unpack_from(f">{segments}H", data, ranges_at)
    for k in range(segments):
        for ch in range(starts[k], ends[k] + 1):
            if ch == 0xFFFF:
                continue
            if ranges[k] == 0:
                glyph = (ch + deltas[k]) & 0xFFFF
            else:
                (glyph,) = struct.unpack_from(
                    ">H", data, ranges_at + 2 * k + ranges[k] + 2 * (ch - starts[k])
                )
                glyph = (glyph + deltas[k]) & 0xFFFF if glyph else 0
            if glyph:
                out[ch] = glyph
    return out


def _coordinates(record: bytes, at: int, flags: list[int], short: int,
                 same: int) -> tuple[list[int], int]:  # fmt: skip
    """The points' x or y, summed from the steps the glyph keeps, and where the steps end."""
    out, v = [], 0
    for flag in flags:
        if flag & short:
            v += record[at] if flag & same else -record[at]
            at += 1
        elif not flag & same:
            v += struct.unpack_from(">h", record, at)[0]
            at += 2
        out.append(v)
    return out, at


def _flattened(points: list[tuple[int, int, bool]], steps: int) -> list[tuple[float, float]]:
    """A contour's points with its quadratic curves as lines; two control points in a row have
    a point of the curve midway between them."""
    full: list[tuple[float, float, bool]] = []
    for i, p in enumerate(points):
        before = points[i - 1]
        if not p[2] and not before[2]:
            full.append(((before[0] + p[0]) / 2, (before[1] + p[1]) / 2, True))
        full.append(p)
    start = next(i for i, p in enumerate(full) if p[2])
    full = full[start:] + full[: start + 1]
    out = [full[0][:2]]
    for i in range(1, len(full)):
        x, y, on = full[i]
        if on and full[i - 1][2]:
            out.append((x, y))
        elif not on:
            (ax, ay), (bx, by) = full[i - 1][:2], full[i + 1][:2]
            for k in range(1, steps + 1):
                t = k / steps
                a, b, c = (1 - t) ** 2, 2 * t * (1 - t), t * t
                out.append((a * ax + b * x + c * bx, a * ay + b * y + c * by))
    return out[:-1]


def _unhinted(record: bytes, order: list[int], parts: dict[int, int]) -> bytes:
    """A glyph's record without its instructions; the glyphs it is made of are added to
    ``order`` and named by their new numbers."""
    if not record:
        return b""
    (contours,) = struct.unpack_from(">h", record)
    if contours >= 0:
        at = 10 + 2 * contours
        (skip,) = struct.unpack_from(">H", record, at)
        return record[:at] + b"\0\0" + record[at + 2 + skip :]
    out, at = bytearray(record), 10
    while True:
        flags, glyph = struct.unpack_from(">HH", record, at)
        if glyph not in parts:
            parts[glyph] = len(order)
            order.append(glyph)
        struct.pack_into(">HH", out, at, flags & ~_INSTRUCTIONS, parts[glyph])
        at += 4 + (4 if flags & _WORDS else 2)
        at += 2 if flags & _SCALE else 4 if flags & _XY_SCALE else 8 if flags & _TWO_BY_TWO else 0
        if not flags & _MORE:
            return bytes(out[:at])


def _cmap_table(glyphs: dict[int, int]) -> bytes:
    """A font's character map, in the two forms readers look for: format 4 for characters up to
    U+FFFF, and format 12 for all of them when some are past it. ``glyphs`` is in order, so
    characters in a row have glyphs in a row."""
    runs: list[list[int]] = []  # first, last, first's glyph
    for ch, glyph in glyphs.items():
        if runs and ch == runs[-1][1] + 1 and (ch > 0xFFFF) == (runs[-1][1] > 0xFFFF):
            runs[-1][1] = ch
        else:
            runs.append([ch, ch, glyph])
    low = [r for r in runs if r[1] < 0xFFFF] + [[0xFFFF, 0xFFFF, 0]]
    n = len(low)
    power = n.bit_length() - 1
    search = 2 << power
    deltas = [(g - a) & 0xFFFF for a, _, g in low[:-1]] + [1]
    form4 = struct.pack(">HHHHHHH", 4, 16 + 8 * n, 0, 2 * n, search, power, 2 * n - search)
    form4 += struct.pack(f">{n}H", *(b for _, b, _ in low)) + b"\0\0"
    form4 += struct.pack(f">{3 * n}H", *(a for a, _, _ in low), *deltas, *([0] * n))
    if low[:-1] == runs:
        return struct.pack(">HHHHI", 0, 1, 3, 1, 12) + form4
    form12 = struct.pack(">HHIII", 12, 0, 16 + 12 * len(runs), 0, len(runs))
    form12 += b"".join(struct.pack(">III", *r) for r in runs)
    return (struct.pack(">HHHHIHHI", 0, 2, 3, 1, 20, 3, 10, 20 + len(form4))
            + form4 + form12)  # fmt: skip


def _name_table(name: str, notice: str) -> bytes:
    """The font's names: its notice, family, style, full and PostScript names."""
    post = "".join(c for c in name if c.isalnum())
    texts = {0: notice, 1: name, 2: "Regular", 4: name, 6: post}
    rows, body = b"", b""
    for key, text in texts.items():
        if text:
            raw = text.encode("utf-16-be")
            rows += struct.pack(">HHHHHH", 3, 1, 0x409, key, len(raw), len(body))
            body += raw
    count = len(rows) // 12
    return struct.pack(">HHH", 0, count, 6 + len(rows)) + rows + body


def _sum(data: bytes) -> int:
    data += b"\0" * (-len(data) % 4)
    total: int = sum(struct.unpack(f">{len(data) // 4}I", data))
    return total & 0xFFFFFFFF


def _file(tables: dict[str, bytes]) -> bytes:
    """A font file of ``tables``, with the checksums a reader checks."""
    n = len(tables)
    power = n.bit_length() - 1
    search = 16 << power
    out = struct.pack(">IHHHH", 0x10000, n, search, power, 16 * n - search)
    at = 12 + 16 * n
    body, head_at = b"", 0
    for tag, data in sorted(tables.items()):
        if tag == "head":
            head_at = at + len(body)
        out += struct.pack(">4sIII", tag.encode(), _sum(data), at + len(body), len(data))
        body += data + b"\0" * (-len(data) % 4)
    whole = bytearray(out + body)
    struct.pack_into(">I", whole, head_at + 8, (_CHECKSUM - _sum(bytes(whole))) & 0xFFFFFFFF)
    return bytes(whole)


__all__ = ["Font", "FontError", "font"]
