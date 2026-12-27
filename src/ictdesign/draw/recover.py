"""What is left of a design in a drawing that came back: a report on every place the file could
hold it, what other programs took out, and what can still be rebuilt (#964).

A drawing written with its design (``draw.embed``) holds it in several places, and a program that
saves the file again keeps some and drops others. ``recover`` looks in all of them, from the best
to the least: the whole design; the names of its parts (a PDF's part map, an SVG's ``data-``
attributes, a DXF's extended data); the design's id, on those parts or on a design stamp
(``draw.stamp``); the layers; and the words drawn on the sheet.

An id is enough when you still have the design: give ``recover`` the designs you keep as
``known`` (``designs_in`` reads them from a folder, every saved version included) and it says
which one the drawing was made from. A drawing with no id left is compared by the names on it,
which is a guess to check.

>>> from ictdesign.design import Design, add_rack, cross_connect, place
>>> from ictdesign.draw.embed import strip_design
>>> from ictdesign.draw.svg import svg_file
>>> d = place(add_rack(Design("Level 1"), "A", "generic-4-post-42u"), "A",
...           "fiber-enclosure-1u", 40, name="FP-A1")
>>> svg = svg_file(cross_connect(d).drawing(), design=d)
>>> recover(svg).level
'design'
>>> left = recover(strip_design(svg), known={"level-1.json": d})
>>> left.level, left.known[0].name, left.known[0].by
('parts', 'level-1.json', 'names')
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import embed
from .embed import Embedded, EmbedError
from .stamp import _PRINTED, DesignStamp, FoundStamp, StampError, read_stamps

__all__ = ["LEVELS", "Carrier", "KnownDesign", "RecoveredPart", "Recovery", "designs_in",
           "recover"]  # fmt: skip

LEVELS = ("design", "parts", "id", "drawing", "picture")
STATES = ("found", "lost", "damaged", "absent", "unread")
_SVG = "{http://www.w3.org/2000/svg}"
_LABEL = "{http://www.inkscape.org/namespaces/inkscape}label"
_MAX_KNOWN_BYTES = 64 * 1024 * 1024  # a file in a folder of designs; a larger one is passed over
_ENOUGH = 0.5  # of a design's names drawn on the sheet, to name it as a likely source


@dataclass(frozen=True, slots=True)
class Carrier:
    """One place a file can hold design data: its ``name``, its ``state`` and what was found.

    ``state`` is ``"found"``; ``"lost"``, when something else in the file shows it was there;
    ``"damaged"``; ``"absent"``, when nothing says whether it ever was; or ``"unread"``, when an
    optional package it needs isn't installed."""

    name: str
    state: str
    detail: str = ""


@dataclass(frozen=True, slots=True)
class RecoveredPart:
    """A part the file still names: its ``id``, ``kind``, ``title`` (a PDF's part map only),
    ``data`` (its name, a cable's ends) and the ``page`` it is on, from 0."""

    id: str
    kind: str = ""
    title: str = ""
    data: tuple[tuple[str, str], ...] = ()
    page: int = 0


@dataclass(frozen=True, slots=True)
class KnownDesign:
    """One of your own designs the drawing was, or may have been, made from: the ``name`` you gave
    it in ``known``, the ``model``, and what tied them: ``by`` its ``"id"``, which is certain, or
    ``"names"``, a guess from the ``share`` of the design's names drawn on the sheet."""

    name: str
    model: Any
    by: str
    share: float = 1.0


@dataclass(frozen=True, slots=True)
class Recovery:
    """What ``recover`` found: the file's ``kind``, its ``carriers``, the ``designs`` that open,
    the ``parts`` it names, the ``stamps`` on it, the design ``ids`` named anywhere in it, its
    ``layers`` and ``words``, and the ``known`` designs it matches, the surest first."""

    kind: str
    carriers: tuple[Carrier, ...] = ()
    designs: tuple[Embedded, ...] = ()
    parts: tuple[RecoveredPart, ...] = ()
    stamps: tuple[FoundStamp, ...] = ()
    ids: tuple[str, ...] = ()
    layers: tuple[str, ...] = ()
    words: tuple[str, ...] = ()
    known: tuple[KnownDesign, ...] = ()

    @property
    def level(self) -> str:
        """The best the file itself still holds, one of ``LEVELS``: the ``design``, its named
        ``parts``, only its ``id``, a ``drawing`` with lines and words, or a ``picture``."""
        if self.designs:
            return "design"
        if self.parts:
            return "parts"
        if self.ids:
            return "id"
        return "drawing" if self.kind in ("pdf", "svg", "dxf") else "picture"

    @property
    def source(self) -> KnownDesign | None:
        """The known design it was certainly made from: the one with an id the file names."""
        return next((k for k in self.known if k.by == "id"), None)

    @property
    def advice(self) -> str:
        """What can be rebuilt from here, and how."""
        if self.designs:
            shown = [e.version for e in self.designs if e.version is not None]
            if shown and all(e.matches is not False for e in self.designs):
                return (f"The whole design opens, as {_list(v.said for v in shown)}: read it "
                        "with read_design.")  # fmt: skip
            if any(e.matches is False for e in self.designs):
                return ("The whole design opens, but the drawing was changed after it went in. "
                        "Compare the two before you rely on either.")  # fmt: skip
            return "The whole design opens: read it with read_design."
        if self.source is not None:
            return f"The design is not in the file, but you have it: {self.source.name}."
        if self.known:
            best = self.known[0]
            return (f"The file no longer says which design it shows. {best.share:.0%} of the names "
                    f"in {best.name} are on it, so check that one first.")  # fmt: skip
        stamp = next((s for s in self.stamps if s.url), None)
        if stamp is not None:
            return f"The design is not in the file. Its stamp says to look at {stamp.url}"
        if self.ids:
            return (f"The design is not in the file. Look for {_label(self.ids[0])} among your "
                    "designs.")  # fmt: skip
        if self.parts:
            return ("The design is not in the file, but its parts are named. Their names and "
                    "details can be listed; types and settings have to be filled in.")  # fmt: skip
        if self.kind == "pdf":
            return ("Only the drawing is left. If its lines are vectors, ictdesign.takeoff can "
                    "find the racks and other objects from one example of each.")  # fmt: skip
        if self.kind in ("svg", "dxf"):
            return ("Only the drawing is left. Print it to a vector PDF and ictdesign.takeoff can "
                    "find the racks and other objects from one example of each.")  # fmt: skip
        return "Only a picture is left: the design has to be drawn again."

    def __str__(self) -> str:
        """The report as text."""
        width = max((len(c.name) for c in self.carriers), default=0)
        lines = [f"  {c.name.ljust(width)}  {c.state.ljust(7)}  {c.detail}".rstrip()
                 for c in self.carriers]  # fmt: skip
        return "\n".join([*lines, self.advice])


def _list(said) -> str:
    return " and ".join(dict.fromkeys(said))


def _label(id_: str) -> str:
    return DesignStamp(id_).label


def _count(n: int, one: str) -> str:
    return f"{n} {one}{'' if n == 1 else 's'}"


def _found(name: str, items, what: str) -> Carrier:
    n = len(items)
    return Carrier(name, "found" if n else "absent", _count(n, what) if n else "")


def _words(texts) -> tuple[str, ...]:
    return tuple(dict.fromkeys(t for t in (" ".join(x.split()) for x in texts) if t))


# --- each kind of file ---------------------------------------------------------------------------


def _designs(data: bytes) -> tuple[list[Embedded], str]:
    """The designs that open, and why not when one is damaged."""
    try:
        return embed.read_designs(data), ""
    except EmbedError as e:
        return [], str(e)


def _whole(name: str, held: bool, broken: str, lost: str, detail: str = "") -> Carrier:
    if held:
        return Carrier(name, "damaged" if broken else "found", broken or detail)
    return Carrier(name, "lost" if lost else "absent", lost)


def _stamps(data: bytes) -> tuple[list[FoundStamp], Carrier]:
    try:
        found = read_stamps(data)
    except ImportError as e:
        return [], Carrier("Design stamp", "unread", str(e))
    said = ", ".join(dict.fromkeys(_label(s.id) for s in found))
    return found, Carrier("Design stamp", "found" if found else "absent", said)


def _from_pdf(data: bytes) -> dict[str, Any]:
    import pypdfium2

    from ..markups import MarkupError, read_part_map

    attached, carrying, total = embed.pdf_carriers(data)
    designs, broken = _designs(data)
    try:
        pages = read_part_map(data)
    except (MarkupError, ValueError):
        pages = None
    mapped = pages.pages if pages is not None else ()
    parts = [RecoveredPart(p.id, p.kind, p.title, (), page.index)
             for page in mapped for p in page.parts]  # fmt: skip
    reader = embed._reader(data)
    groups = (embed._get(embed._get(reader.root_object, "/OCProperties"), "/OCGs")) or ()
    layers = tuple(str(g.get_object().get("/Name", "")) for g in groups)
    doc = pypdfium2.PdfDocument(data)
    try:
        words = _words(line for page in doc
                       for line in page.get_textpage().get_text_bounded().splitlines())  # fmt: skip
    finally:
        doc.close()
    stamps, stamp = _stamps(data)
    on = f"on {len(carrying)} of {_count(total, 'page')}"
    return {
        "designs": designs, "parts": parts, "stamps": stamps, "layers": layers, "words": words,
        "carriers": (
            _whole("Attachment", attached, broken,
                   "the pages still carry the design, so it was there" if carrying else ""),
            _whole("Page data", bool(carrying), broken,
                   "the attachment is still there, so it was too" if attached else "", on),
            _found("Part map", parts, "part"),
            stamp, _found("Layers", layers, "layer"), _found("Words", words, "text"),
        ),
    }  # fmt: skip


def _from_svg(data: bytes) -> dict[str, Any]:
    root = embed._tree(embed._svg_text(data))
    held = any(e.get("id") == embed.SVG_ID for e in root.iter(_SVG + "metadata"))
    designs, broken = _designs(data)
    parts, layers = [], []
    for e in root.iter():
        if e.get("data-layer"):
            layers.append(e.get(_LABEL) or e.get("data-layer", ""))
        if e.get("data-id"):
            said = tuple((k[5:], v) for k, v in e.attrib.items() if k.startswith("data-")
                         and k not in ("data-id", "data-kind"))  # fmt: skip
            parts.append(RecoveredPart(e.get("data-id", ""), e.get("data-kind", ""), "", said))
    words = _words("".join(e.itertext()) for e in root.iter(_SVG + "text"))
    stamps, stamp = _stamps(data)
    return {
        "designs": designs, "parts": parts, "stamps": stamps, "words": words,
        "layers": tuple(dict.fromkeys(layers)),
        "carriers": (
            _whole("Metadata", held, broken, ""), _found("Named parts", parts, "part"), stamp,
            _found("Layers", layers, "layer"), _found("Words", words, "text"),
        ),
    }  # fmt: skip


def _from_dxf(data: bytes) -> dict[str, Any]:
    from .dxf import part_tags

    held = bool(embed._dxf_records(data.split(b"\n"))[0])
    designs, broken = _designs(data)
    doc = embed.load_dxf(data)
    tags = part_tags(doc)
    parts = list(dict.fromkeys(RecoveredPart(t.id, t.kind, "", t.data) for t in tags))
    layers = tuple(lay.dxf.name for lay in doc.layers if lay.dxf.name not in ("0", "Defpoints"))
    spaces = [doc.modelspace(), *(b for b in doc.blocks if not b.is_any_layout)]
    words = _words(embed._plain(e.dxf.text if e.dxftype() == "TEXT" else e.text)
                   for space in spaces for e in space.query("TEXT MTEXT"))  # fmt: skip
    ids = dict.fromkeys("".join(m) for w in words for m in _PRINTED.findall(w))
    stamps = [FoundStamp(i) for i in ids]
    return {
        "designs": designs, "parts": parts, "stamps": stamps, "layers": layers, "words": words,
        "named": tuple(t.design for t in tags if t.design),
        "carriers": (
            _whole("Design record", held, broken,
                   "the parts still name the design, so it was there" if tags else ""),
            Carrier("Named parts", "found", _count(len(parts), "part")) if parts else
            Carrier("Named parts", "lost" if designs else "absent"),
            Carrier("Design stamp", "found" if stamps else "absent", ", ".join(map(_label, ids))),
            _found("Layers", layers, "layer"), _found("Words", words, "text"),
        ),
    }  # fmt: skip


def _from_picture(data: bytes) -> dict[str, Any]:
    designs: list[Embedded] = []
    carriers = []
    if data.startswith(embed._PNG):
        held = any(embed._is_design(data, c) for c in embed._chunks(data))
        designs, broken = _designs(data)
        carriers.append(_whole("Text field", held, broken, ""))
    stamps, stamp = _stamps(data)
    return {"designs": designs, "stamps": stamps, "carriers": (*carriers, stamp)}


# --- the designs you keep ------------------------------------------------------------------------


def designs_in(path: str | Path) -> dict[str, Any]:
    """The designs kept in a file or anywhere in a folder, by name, for ``recover``'s ``known``:
    every record in the ``.json`` files and ``.ict`` packages, and every version a package holds
    (``ictdesign.versions``), so a sheet is tied to the issue it was printed from. A file that is
    no design is passed over.

    Parameters
    ----------
    path
        The file or folder.

    Returns
    -------
    dict[str, object]
        The models, by file name. A version is there whole, by its name, as
        ``versions.for_drawing`` gives it, and each of its records by its file.

    Raises
    ------
    EmbedError
        There is no such file or folder.
    """
    from .. import package, serialize, versions

    root = Path(path)
    if not root.exists():
        raise EmbedError(f"There is no {path}.")
    files = [root] if root.is_file() else sorted(
        f for f in root.rglob("*") if f.suffix in (".json", ".ict") and f.is_file())  # fmt: skip
    out: dict[str, Any] = {}

    def keep(name: str, records: Mapping[str, Any]) -> None:
        kept = {p: r for p, r in records.items() if serialize.model_name(r) != "version"}
        for file, record in kept.items():
            out[name if len(kept) == 1 else f"{name} ({file})"] = record

    for f in files:
        name = str(f.relative_to(root)) if root.is_dir() else f.name
        try:
            if f.stat().st_size > _MAX_KNOWN_BYTES:
                continue
            if f.suffix != ".ict":
                keep(name, {f.name: serialize.load(f)})
                continue
            p = package.load(f)
            keep(name, p.records)
            for v in versions.versions(p):
                called, held = f"{name}, version {v.name}", versions.at(p, v.name).records
                if held:
                    out[called] = versions.for_drawing(p, v.name)
                out |= {f"{called} ({file})": record for file, record in held.items()}
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return out


def _names(model: Any) -> set[str]:
    """The names a design's drawings show: its racks, devices and spaces, but for those too short
    to tell anything."""
    from ..design import Design
    from ..spaces.floor import Layout

    if not isinstance(model, Design | Layout):
        return set()
    names = {s.name for s in model.spaces}
    if isinstance(model, Layout):
        names |= {r.rack.name for r in model.racks}
    else:
        names |= {r.name for r in model.racks} | {d.name for r in model.racks for d in r.devices}
    return {n for n in names if n and len(n) >= 3}


def _match(known: Mapping[str, Any], ids: tuple[str, ...], text: str) -> tuple[KnownDesign, ...]:
    sure, likely = [], []
    for name, model in known.items():
        if embed.record_id(model) in ids:
            sure.append(KnownDesign(name, model, "id"))
        elif not ids and (names := _names(model)):
            hits = sum(re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", text) is not None
                       for n in names)  # fmt: skip
            if hits / len(names) >= _ENOUGH:
                likely.append(KnownDesign(name, model, "names", hits / len(names)))
    return (*sure, *sorted(likely, key=lambda k: -k.share))


# --- the report ----------------------------------------------------------------------------------


def recover(source: bytes | str | Path, *, known: Mapping[str, Any] | None = None) -> Recovery:
    """Everything a drawing still says about the design it was made from, whatever other programs
    did to it. A PDF needs ``ictdesign[markups]``, a DXF ``ictdesign[dxf]`` and a picture
    ``ictdesign[qr]``; without ``qr`` a PDF's stamp is read from its words only.

    Parameters
    ----------
    source
        The file's bytes or path, or an SVG's text: a PDF, SVG, DXF or PNG, or a scan or photo of
        a print.
    known
        Designs you keep, by a name of your choice, to look for among (``designs_in``).

    Returns
    -------
    Recovery
        The report; ``print`` it to read it.

    Raises
    ------
    EmbedError
        The file is none of these, or can't be read at all.
    """
    data = embed._source(source)
    if embed._is_pdf(data):
        kind, read = "pdf", _from_pdf
    elif embed._is_dxf(data):
        kind, read = "dxf", _from_dxf
    elif b"<svg" in data[:4096] or data.lstrip()[:1] == b"<":
        kind, read = "svg", _from_svg
    else:
        kind, read = "picture", _from_picture
    try:
        got = read(data)
    except StampError as e:
        raise EmbedError(f"Not a PDF, an SVG, a DXF or a picture that can be read: {e}") from e
    named = [e.id for e in got["designs"]] + [*got.pop("named", ())] + [s.id for s in got["stamps"]]
    ids = tuple(dict.fromkeys(named))
    text = "\n".join([*got.get("words", ()), *(p.title for p in got.get("parts", ()))])
    return Recovery(
        kind=kind,
        carriers=got["carriers"],
        designs=tuple(got["designs"]),
        parts=tuple(got.get("parts", ())),
        stamps=tuple(got["stamps"]),
        ids=ids,
        layers=got.get("layers", ()),
        words=got.get("words", ()),
        known=_match(known or {}, ids, text),
    )
