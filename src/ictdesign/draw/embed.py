"""Smart drawings: a PDF, SVG, DXF or PNG that carries the design it was drawn from, so the file
can be opened as a design again, edited and redrawn (#964).

``pdf_pages``, ``pdf_file``, ``SheetSet.pdf``, ``svg_file``, ``to_dxf`` and ``png_file`` take
``design=``: any model that ``ictdesign.serialize`` writes (a ``Design``, a rack, a topology, a
splice plan…), or several. The models go into the file as one JSON document, which viewers
ignore:

* a **PDF** carries it as an attachment named ``ictdesign-design.json``, compressed as the
  page content is (Flate). A viewer lists it with the file's attachments and saves it out as
  plain JSON. Each page points to the same data (its ``PieceInfo``), at no cost in size, so a
  page taken out into another file, which leaves attachments behind, still carries it;
* an **SVG** carries it in a ``<metadata>`` element, as JSON that can be read and searched, or
  packed (gzip, then base64) with ``packed=True``;
* a **DXF** carries it packed in an XRECORD, CAD's own place for an application's data, and
  each entity names the part it draws (``draw.dxf.read_parts``);
* a **PNG** carries it in a compressed text field.

``read_design`` gives the models back from any of them, and ``matches`` says whether the drawing
is still the one they were embedded with. The document records a fingerprint of what is drawn
(``markups.seal`` for a PDF's pages, the drawn elements for an SVG, the entities for a DXF, the
pixels for a PNG), so a file saved again by a viewer still matches and an edited drawing
doesn't. It is a fingerprint, not a signature: anyone who can write the file can write a new
one. A file put together from several can carry several designs: ``read_designs`` gives them all.

A design kept with its versions (``ictdesign.versions``) can go in as one of them:
``design=versions.for_drawing(p, "C01")`` adds the version's record, so the sheet says which
issue it shows. ``Embedded.version`` reads it, and the drawing's id is then the version's.

Printing to a new file keeps only what is drawn, so no embedded data survives it; a design
stamp on the sheet (``draw.stamp``) still says which design it was.

**The design says more than the drawing shows.** Nothing is embedded unless you ask, and a
redaction in a viewer doesn't touch it. Before a file leaves the project, ``strip_design`` takes
the design out, or ``mask`` replaces chosen names throughout a model, so you draw and embed the
masked one.

>>> from ictdesign.design import Design, add_rack, place
>>> from ictdesign.draw import Drawing, Rect
>>> d = place(add_rack(Design("Level 1"), "A", "generic-4-post-42u"), "A",
...           "fiber-enclosure-1u", 40, name="FP-A1")
>>> from ictdesign.draw.svg import svg_file
>>> svg = svg_file(Drawing().add(Rect(0, 0, 60, 20)), design=d)
>>> back = read_design(svg)
>>> back.design == d, back.matches
(True, True)
>>> read_design(svg.replace(b'width="60"', b'width="61"')).matches
False
>>> read_design(strip_design(svg)) is None
True
>>> mask(d, ["FP-A1"]).racks[0].devices[0].name
'MASKED-1'
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
import json
import re
import struct
import zlib
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any
from xml.etree import ElementTree as ET

from ..errors import ICTDesignError

if TYPE_CHECKING:
    from ..versions import Version

__all__ = ["FILE_NAME", "FORMAT", "SCHEMA", "EmbedError", "Embedded", "mask", "read_design",
           "read_designs", "strip_design"]  # fmt: skip

FORMAT = "ictdesign.embedded"
SCHEMA = 1
FILE_NAME = "ictdesign-design.json"  # the PDF attachment's name
PIECE = "ictdesign-design"  # the page's PieceInfo key
SVG_ID = "ictdesign-design"  # the id of the SVG's <metadata>
PACKED = "gzip+base64"  # its data-encoding when packed
SVG_METHOD = "ictdesign-svg-1"  # changes whenever the same SVG would give another fingerprint
DXF_KEY = "ICTDESIGN_DESIGN"  # the DXF's entry in its root dictionary
DXF_METHOD = "ictdesign-dxf-1"
PNG_KEY = "ictdesign-design"  # the keyword of the PNG's text field
PNG_METHOD = "ictdesign-png-1"
_CHUNK = 252  # characters in one string of an XRECORD; older CAD programs take 255
_PNG = b"\x89PNG\r\n\x1a\n"
MAX_BYTES = 256 * 1024 * 1024  # unpacked; a file that unpacks to more is refused
_VERSION = "ictdesign.version"
_SVG = "{http://www.w3.org/2000/svg}"


class EmbedError(ICTDesignError):
    """A file whose embedded design can't be read or taken out: damaged, changed by hand, or
    written by a newer version of the library."""


@dataclass(frozen=True, slots=True)
class Embedded:
    """What a file carries: its ``records`` (the models, in the order given), the ``library``
    version that wrote them, whether the drawing still ``matches`` them, and the design's
    ``id``, which a design stamp prints (``draw.stamp``). ``matches`` is None when that can't be
    told: a PDF written or read without ``ictdesign[markups]``, a DXF read without
    ``ictdesign[dxf]`` or a PNG read without ``ictdesign[png]``."""

    records: tuple[Any, ...]
    matches: bool | None = None
    library: str = ""
    id: str = ""

    @property
    def design(self) -> Any:
        """The first model, for a file that carries one."""
        return self.records[0]

    @property
    def version(self) -> Version | None:
        """The saved version or issue the drawing shows, or None when it names none."""
        from ..versions import Version

        return next((r for r in self.records if isinstance(r, Version)), None)


# --- the document --------------------------------------------------------------------------------


def _digest(records: list[dict]) -> str:
    text = json.dumps(records, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _id(records: list[dict], digest: str = "") -> str:
    """The id of a drawing's records: the version's own when one of them is a version, so that
    every sheet of an issue has the same id whichever records it carries."""
    from ..serialize import content_hash

    saved = [r for r in records if r.get("format") == _VERSION]
    whole = content_hash(saved[0]) if len(saved) == 1 else digest or _digest(records)
    return whole.removeprefix("sha256:")[:12]


def _check_version(records: list[dict]) -> None:
    """Refuse a version beside records it doesn't hold: the sheet would name the wrong issue."""
    from ..serialize import content_hash

    saved = [r for r in records if r.get("format") == _VERSION]
    if not saved:
        return
    others = [r for r in records if r.get("format") != _VERSION]
    if len(saved) > 1 or not others:
        raise EmbedError("Embed one version, with the design it holds: see "
                         "versions.for_drawing.")  # fmt: skip
    held = set(saved[0].get("files", {}).values())
    for r in others:
        if content_hash(r) not in held:
            kind, name = r["format"].removeprefix("ictdesign."), saved[0]["name"]
            raise EmbedError(f"The {kind} is not as version {name} has it. Embed what "
                             "versions.for_drawing gives, or leave the version out.")  # fmt: skip


def _records(design: Any) -> list[dict]:
    from ..serialize import to_dict

    models = list(design) if isinstance(design, list | tuple) else [design]
    if not models:
        raise EmbedError("Give at least one model to embed.")
    try:
        return [to_dict(m) for m in models]
    except TypeError as e:
        raise EmbedError(f"Can't embed this design: {e} See ictdesign.serialize.MODELS for the "
                         "models that can be saved.") from e  # fmt: skip


def record_id(design: Any) -> str:
    """The id a file that carries ``design`` gives it (``Embedded.id``): the first 12 digits of
    its records' hash, or of the version's id when one of them is a version.

    Parameters
    ----------
    design
        A model, or several.

    Returns
    -------
    str
        The id.
    """
    return _id(_records(design))


def document(design: Any, drawing: dict | None = None) -> str:
    """The JSON document a file carries for ``design``, on one line.

    Parameters
    ----------
    design
        A model ``ictdesign.serialize`` writes, or a list or tuple of them.
    drawing
        The drawing's fingerprint, as ``pdf_fingerprint`` or ``svg_fingerprint`` gives it.

    Returns
    -------
    str
        The JSON text.

    Raises
    ------
    EmbedError
        There is no model, one is not a model the library can write as JSON, or a version
        doesn't hold the others.
    """
    from .. import __version__

    records = _records(design)
    _check_version(records)
    doc: dict[str, Any] = {"format": FORMAT, "schema": SCHEMA, "library": __version__,
                           "producer": "ictdesign.dev", "hash": _digest(records)}  # fmt: skip
    if drawing:
        doc["drawing"] = drawing
    doc["records"] = records
    return json.dumps(doc, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _parse(text: str | bytes) -> dict:
    try:
        doc = json.loads(text)
    except ValueError as e:
        raise EmbedError(f"The embedded design is damaged: {e}") from e
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        raise EmbedError(f"The embedded design's format is not {FORMAT!r}.")
    schema = doc.get("schema")
    if isinstance(schema, bool) or not isinstance(schema, int) or schema < 1:
        raise EmbedError("The embedded design has no schema version.")
    if schema > SCHEMA:
        raise EmbedError(f"The embedded design is in schema {schema}, written by ictdesign "
                         f"{doc.get('library', '?')}; this version reads up to {SCHEMA}. "
                         "Upgrade ictdesign to read it.")  # fmt: skip
    records = doc.get("records")
    if not isinstance(records, list) or not records:
        raise EmbedError("The embedded design holds no records.")
    if doc.get("hash") != _digest(records):
        raise EmbedError("The embedded design doesn't match its hash: it was changed after it "
                         "was written, or damaged.")  # fmt: skip
    return doc


def _embedded(doc: dict, matches: bool | None) -> Embedded:
    from ..serialize import from_dict

    return Embedded(tuple(from_dict(r) for r in doc["records"]), matches,
                    str(doc.get("library", "")),
                    _id(doc["records"], doc["hash"]))  # fmt: skip


def _drawn(doc: dict, method: str) -> dict | None:
    """The fingerprint the document records, when it was taken by ``method``."""
    was = doc.get("drawing")
    return was if isinstance(was, dict) and was.get("method") == method else None


# --- PDF -----------------------------------------------------------------------------------------


def pdf_fingerprint(pdf: bytes) -> dict | None:
    """The fingerprint of what each page of a PDF draws (``markups.seal``), or None without
    ``ictdesign[markups]``.

    Parameters
    ----------
    pdf
        The PDF's bytes.

    Returns
    -------
    dict | None
        The method and each page's fingerprint, in order.
    """
    try:
        import pypdf
        import pypdfium2  # noqa: F401 (the fingerprint needs it)
    except ImportError:
        return None
    from ..markups.seal import METHOD, fingerprint
    from .partmap import Page, PartMap

    n = len(pypdf.PdfReader(io.BytesIO(pdf)).pages)
    prints = fingerprint(pdf, PartMap(tuple(Page(i) for i in range(n))))
    return {"method": METHOD, "pages": [prints[i][0] for i in range(n)]}


def _reader(data: bytes):
    try:
        import pypdf
    except ImportError as e:  # pragma: no cover - depends on the environment
        raise ImportError("Reading a PDF needs pypdf: pip install ictdesign[markups]") from e
    try:
        return pypdf.PdfReader(io.BytesIO(data))
    except Exception as e:  # pypdf raises several types for a broken file
        raise EmbedError(f"Not a PDF that can be read: {e}") from e


def _get(node, key: str):
    """What a dictionary holds at ``key``, any reference followed, or None."""
    value = node.get(key) if hasattr(node, "get") else None
    return value.get_object() if value is not None else None


def pdf_carriers(data: bytes) -> tuple[bool, list[int], int]:
    """Where a PDF holds a design: whether as an attachment, the pages that point to one (from
    0), and how many pages there are.

    Parameters
    ----------
    data
        The PDF's bytes.

    Returns
    -------
    tuple[bool, list[int], int]
        Attached or not, the pages, and the number of pages.

    Raises
    ------
    EmbedError
        The PDF can't be read.
    """
    attached, carried, total = _pdf_documents(data)
    return bool(attached), sorted(i for pages in carried.values() for i in pages), total


def _pdf_documents(data: bytes) -> tuple[list[bytes], dict[bytes, list[int]], int]:
    """The documents attached, those the pages point to with their pages, and the page count."""
    reader = _reader(data)
    carried: dict[bytes, list[int]] = {}
    try:
        attached = list(reader.attachments.get(FILE_NAME) or [])
        for i, page in enumerate(reader.pages):
            private = _get(_get(_get(page, "/PieceInfo"), "/" + PIECE), "/Private")
            if hasattr(private, "get_data"):
                carried.setdefault(private.get_data(), []).append(i)
    except Exception as e:  # pypdf raises several types for a broken file
        raise EmbedError(f"The PDF's embedded files can't be read: {e}") from e
    return attached, carried, len(reader.pages)


def _from_pdf(data: bytes, cap: int) -> list[Embedded]:
    attached, on, _ = _pdf_documents(data)
    # Each document found, and the pages that carry it: none when only the attachment does.
    carried = {text: on.get(text, []) for text in [*attached, *on]}
    if not carried:
        return []
    now = pdf_fingerprint(data)
    out = []
    for text, pages in carried.items():
        if len(text) > cap:
            raise EmbedError(f"The embedded design unpacks to more than {cap} bytes.")
        doc = _parse(text)
        matches = None
        if now is not None and (was := _drawn(doc, now["method"])) is not None:
            here = [now["pages"][i] for i in pages] or now["pages"]
            matches = set(here) <= set(was.get("pages", ()))
        out.append(_embedded(doc, matches))
    return out


def _strip_pdf(data: bytes, parts: bool) -> bytes:
    import pypdf
    from pypdf.generic import ArrayObject, NameObject

    from .partmap import FILE_NAME as PARTS
    from .partmap import PIECE as PARTS_PIECE

    drop = {FILE_NAME, PARTS} if parts else {FILE_NAME}
    reader = _reader(data)
    writer = pypdf.PdfWriter(clone_from=reader)

    def prune(node) -> None:
        """Take the entries out of a name tree's node and those under it."""
        node = node.get_object()
        names = node.get("/Names")
        if names is not None:
            pairs = list(names.get_object())
            kept = ArrayObject()
            for key, spec in zip(pairs[::2], pairs[1::2], strict=False):
                s = spec.get_object()
                called = {str(key), str(s.get("/UF", "")), str(s.get("/F", ""))}
                if not called & drop:
                    kept.extend((key, spec))
            node[NameObject("/Names")] = kept
        for kid in node.get("/Kids", ()):
            prune(kid)

    names = writer.root_object.get("/Names")
    files = names.get_object().get("/EmbeddedFiles") if names is not None else None
    if files is not None:
        prune(files)
    for page in writer.pages:
        info = _get(page, "/PieceInfo")
        for key in (PIECE, PARTS_PIECE) if parts else (PIECE,):
            if info is not None:
                info.pop("/" + key, None)
    # The entries are gone; now the streams they pointed to, which a writer keeps otherwise.
    writer.compress_identical_objects()  # its defaults: the options' names vary by version
    out = io.BytesIO()
    writer.write(out)
    stripped = out.getvalue()
    left = drop & set(pypdf.PdfReader(io.BytesIO(stripped)).attachments)
    if left:
        raise EmbedError(f"Couldn't take {', '.join(sorted(left))} out of this PDF.")
    return stripped


# --- SVG -----------------------------------------------------------------------------------------


def _tree(svg: str) -> ET.Element:
    if "<!DOCTYPE" in svg or "<!ENTITY" in svg:
        raise EmbedError("This SVG declares a document type, which ictdesign never writes; "
                         "it is not read.")  # fmt: skip
    try:
        return ET.fromstring(svg)
    except ET.ParseError as e:
        raise EmbedError(f"Not an SVG that can be read: {e}") from e


def svg_fingerprint(svg: str) -> dict:
    """The fingerprint of what an SVG draws: its elements in order with their attributes and
    text, without ids, metadata, editors' own elements and attributes, comments or spacing, so
    Inkscape opening the file and saving it again keeps it.

    Parameters
    ----------
    svg
        The SVG text.

    Returns
    -------
    dict
        The method and the fingerprint.
    """
    h = hashlib.sha256(SVG_METHOD.encode())

    def walk(e: ET.Element) -> None:
        if not isinstance(e.tag, str) or not e.tag.startswith(_SVG) or e.tag == _SVG + "metadata":
            return
        if e.tag == _SVG + "defs" and not len(e):  # Inkscape adds an empty one
            return
        drop = ("id", "version") if e.tag == _SVG + "svg" else ("id",)
        attrs = sorted((k, v) for k, v in e.attrib.items() if k not in drop and k[0] != "{")
        h.update(json.dumps([e.tag[len(_SVG) :], attrs, (e.text or "").strip()]).encode())
        for child in e:
            walk(child)
            h.update((child.tail or "").strip().encode("utf-8"))
        h.update(b"/")

    walk(_tree(svg))
    return {"method": SVG_METHOD, "sha256": h.hexdigest()}


def into_svg(svg: str, design: Any, *, packed: bool = False) -> str:
    """The SVG text with ``design`` in a ``<metadata>`` element, first in the root.

    Parameters
    ----------
    svg
        A standalone SVG's text.
    design
        A model, or several.
    packed
        Whether to pack the JSON (gzip, then base64).

    Returns
    -------
    str
        The SVG text.
    """
    text = document(design, svg_fingerprint(svg))
    if packed:
        body, kind = _pack(text), PACKED
    else:
        # JSON's own escapes for the characters XML reserves: still JSON, and no name in the
        # design can end the element early.
        body = text.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
        kind = "json"
    at = svg.index(">", svg.index("<svg")) + 1
    return (f'{svg[:at]}<metadata id="{SVG_ID}" data-encoding="{kind}">{body}</metadata>'
            f"{svg[at:]}")  # fmt: skip


def _pack(text: str) -> str:
    gz = zlib.compressobj(9, zlib.DEFLATED, 31)  # 31: gzip, with no time in its header
    return base64.b64encode(gz.compress(text.encode("utf-8")) + gz.flush()).decode("ascii")


def _unpack(text: str, cap: int) -> bytes:
    try:
        data = base64.b64decode("".join(text.split()), validate=True)
    except (binascii.Error, ValueError) as e:
        raise EmbedError(f"The embedded design is damaged: {e}") from e
    return _inflate(data, 31, cap)


def _inflate(data: bytes, wbits: int, cap: int) -> bytes:
    un = zlib.decompressobj(wbits)
    try:
        out = un.decompress(data, cap)
    except zlib.error as e:
        raise EmbedError(f"The embedded design is damaged: {e}") from e
    if un.unconsumed_tail:
        raise EmbedError(f"The embedded design unpacks to more than {cap} bytes.")
    if not un.eof:
        raise EmbedError("The embedded design is damaged: it is cut short.")
    return out


def _from_svg(svg: str, cap: int) -> list[Embedded]:
    out = []
    for e in _tree(svg).iter(_SVG + "metadata"):
        if e.get("id") == SVG_ID:
            # A program that signs the file (C2PA content credentials) adds its own element in here.
            text = (e.text or "") + "".join(child.tail or "" for child in e)
            doc = _parse(_unpack(text, cap) if e.get("data-encoding") == PACKED else text)
            was = _drawn(doc, SVG_METHOD)
            out.append(_embedded(doc, was == svg_fingerprint(svg) if was else None))
    return out


# The element with either id the library writes: the design here, a stored drawing in draw.store.
_ELEMENT = re.compile(
    r"""<metadata\b[^>]*?\sid=["']ictdesign(?:tools)?-(?:design|model)["'][^>]*>"""
    r"(?:<!\[CDATA\[.*?\]\]>|.)*?</metadata\s*>",
    re.S,
)


def _strip_svg(svg: str) -> str:
    out = _ELEMENT.sub("", svg)
    ids = {SVG_ID, "ictdesign-model", "ictdesigntools-model"}
    if any(e.get("id") in ids for e in _tree(out).iter()):
        raise EmbedError("Couldn't take the design out of this SVG: another program has "
                         "rewritten the element that holds it.")  # fmt: skip
    return out


# --- DXF -----------------------------------------------------------------------------------------


def load_dxf(data: bytes) -> Any:
    """The DXF as an ezdxf document, whatever its version and encoding. Needs
    ``ictdesign[dxf]``.

    Parameters
    ----------
    data
        The file's bytes.

    Returns
    -------
    ezdxf.document.Drawing
        The document.

    Raises
    ------
    EmbedError
        It is not a DXF that can be read.
    """
    try:
        from ezdxf import recover
    except ImportError as e:  # pragma: no cover - depends on the environment
        raise ImportError("Reading a DXF needs ezdxf: pip install ictdesign[dxf]") from e
    if not _is_dxf(data):
        raise EmbedError("Not a DXF.")
    try:
        return recover.read(io.BytesIO(data))[0]
    except Exception as e:  # ezdxf raises several types for a broken file
        raise EmbedError(f"Not a DXF that can be read: {e}") from e


def _numbers(*values: Any) -> list:
    """Points and lengths to a millionth of a unit, so a program's own rounding doesn't show."""
    return [round(float(v), 6) + 0.0 for v in values]  # + 0.0: -0.0 is 0.0


def _plain(text: str) -> str:
    """A text as it reads: CAD's codes for a line break and a character are other spellings."""
    text = re.sub(r"\\U\+([0-9A-Fa-f]{4})", lambda m: chr(int(m[1], 16)), text)
    return text.replace("\\P", "\n")


def _entity(e) -> list:
    """What an entity draws, as plain values."""
    d, kind = e.dxf, e.dxftype()
    out: list[Any] = [kind, d.layer]
    if kind == "LINE":
        out += _numbers(*d.start, *d.end)
    elif kind == "CIRCLE":
        out += _numbers(*d.center, d.radius)
    elif kind == "LWPOLYLINE":
        out += [bool(e.closed), *(_numbers(*p) for p in e.get_points("xyb"))]
    elif kind == "SPLINE":
        out += [_numbers(*p) for p in e.control_points]
    elif kind == "TEXT":
        out += [_plain(d.text), *_numbers(*d.insert, d.height, d.get_default("rotation"))]
    elif kind == "MTEXT":
        out += [_plain(e.text), *_numbers(*d.insert, d.get_default("char_height"))]
    elif kind == "INSERT":
        out += [d.name, *_numbers(*d.insert, d.get_default("xscale"), d.get_default("yscale"),
                                  d.get_default("rotation"))]  # fmt: skip
    elif kind == "DIMENSION":
        out += [_plain(d.get_default("text")), *_numbers(*d.defpoint, *d.get("defpoint2", ()),
                                                 *d.get("defpoint3", ()))]  # fmt: skip
    elif kind == "HATCH":
        out.append(d.get_default("pattern_name"))
        for path in e.paths:
            if hasattr(path, "vertices"):
                out.append([_numbers(*v) for v in path.vertices])
            else:
                out.append([[type(g).__name__, *_numbers(*getattr(g, "center", ()),
                                                         getattr(g, "radius", 0))]
                            for g in path.edges])  # fmt: skip
    return out


def dxf_fingerprint(doc: Any) -> dict:
    """The fingerprint of what a DXF draws: the model's entities and those of the blocks it
    places, each with its layer, geometry and text. Their order, handles and colors, the
    layers' settings and the paper layouts are left out, so a CAD program saving the file
    again keeps it.

    Parameters
    ----------
    doc
        The ezdxf document.

    Returns
    -------
    dict
        The method and the fingerprint.
    """
    seen: set[str] = set()
    todo = [("", doc.modelspace())]
    parts = []
    while todo:
        name, space = todo.pop()
        drawn = []
        for e in space:
            drawn.append(json.dumps(_entity(e)))
            if e.dxftype() == "INSERT" and e.dxf.name not in seen and e.dxf.name in doc.blocks:
                seen.add(e.dxf.name)
                todo.append((e.dxf.name, doc.blocks.get(e.dxf.name)))
        parts.append(json.dumps([name, sorted(drawn)]))
    text = "\n".join([DXF_METHOD, *sorted(parts)])
    return {"method": DXF_METHOD, "sha256": hashlib.sha256(text.encode()).hexdigest()}


def into_dxf(doc: Any, design: Any) -> None:
    """Put ``design`` in an ezdxf document: packed (gzip, then base64, which no CAD program
    reads as one of its own codes) in an XRECORD of the root dictionary.

    Parameters
    ----------
    doc
        The ezdxf document, drawn in full.
    design
        A model, or several.
    """
    body = _pack(document(design, dxf_fingerprint(doc)))
    record = doc.rootdict.add_xrecord(DXF_KEY)
    record.reset([(1, body[i : i + _CHUNK]) for i in range(0, len(body), _CHUNK)])


def _is_dxf(data: bytes) -> bool:
    if data.startswith(b"AutoCAD Binary DXF"):
        raise EmbedError("This is a binary DXF; save it as an ASCII DXF to read it.")
    if re.match(rb"AC10\d\d", data):
        raise EmbedError("This is a DWG, which ictdesign can't read; save it as a DXF.")
    head = data[:4096].removeprefix(b"\xef\xbb\xbf")
    return re.match(rb"\s*(?:999\r?\n[^\n]*\n\s*)*0[ \t]*\r?\nSECTION", head) is not None


def _dxf_objects(lines: list[bytes]) -> list[tuple[int, int]]:
    """Where each object, entity or table of a DXF starts and ends, in lines: it starts at its
    group code 0. The lines come in pairs, a code and its value."""
    starts = [i for i in range(0, len(lines) - 1, 2) if lines[i].strip() == b"0"]
    return list(zip(starts, [*starts[1:], len(lines)], strict=True))


def _dxf_records(lines: list[bytes]) -> tuple[list[tuple[int, int]], list[int]]:
    """The XRECORDs that hold a design, and the lines of the dictionary entries for them."""
    objects = _dxf_objects(lines)
    entries, wanted = [], set()
    for a, b in objects:
        if lines[a + 1].strip() != b"DICTIONARY":
            continue
        for i in range(a, b - 3, 2):
            if lines[i].strip() == b"3" and lines[i + 1].strip().upper() == DXF_KEY.encode():
                entries.append(i)
                wanted.add(lines[i + 3].strip().upper())
    found = []
    for a, b in objects:
        if wanted and lines[a + 1].strip() == b"XRECORD":
            handle = next((lines[i + 1] for i in range(a, b - 1, 2) if lines[i].strip() == b"5"),
                          b"")  # fmt: skip
            if handle.strip().upper() in wanted:
                found.append((a, b))
    return found, entries


def _from_dxf(data: bytes, cap: int) -> list[Embedded]:
    lines = data.split(b"\n")
    docs = []
    for a, b in _dxf_records(lines)[0]:
        body = b"".join(lines[i + 1].strip() for i in range(a, b - 1, 2)
                        if lines[i].strip() == b"1")  # fmt: skip
        docs.append(_parse(_unpack(body.decode("ascii", "replace"), cap)))
    if not docs:
        return []
    try:
        now = dxf_fingerprint(load_dxf(data))
    except ImportError:
        now = None
    out = []
    for doc in docs:
        was = _drawn(doc, DXF_METHOD)
        out.append(_embedded(doc, was == now if was and now else None))
    return out


def _strip_dxf(data: bytes, parts: bool) -> bytes:
    """Takes out the lines that hold the design and leaves every other byte as it is."""
    from .dxf import APPID

    lines = data.split(b"\n")
    found, entries = _dxf_records(lines)
    drop: set[int] = set()
    for a, b in found:
        drop.update(range(a, b))
    for i in entries:  # the name, and the handle after it
        drop.update(range(i, i + 4))
    if parts:
        inside = False
        for i in range(0, len(lines) - 1, 2):
            code = lines[i].strip()
            if code == b"1001":
                inside = lines[i + 1].strip().upper() == APPID.encode()
            elif len(code) != 4 or not code.startswith(b"10"):
                inside = False
            if inside:
                drop.update((i, i + 1))
    return b"\n".join(line for i, line in enumerate(lines) if i not in drop)


# --- PNG -----------------------------------------------------------------------------------------


def _chunks(data: bytes) -> list[tuple[bytes, int, int]]:
    """A PNG's chunks: the type of each, and where it starts and ends in the file."""
    out, at = [], len(_PNG)
    while at + 12 <= len(data):
        (size,), kind = struct.unpack(">I", data[at : at + 4]), data[at + 4 : at + 8]
        end = at + 12 + size
        if end > len(data):
            break
        out.append((kind, at, end))
        at = end
        if kind == b"IEND":
            return out
    raise EmbedError("Not a PNG that can be read: it is cut short.")


def _is_design(data: bytes, chunk: tuple[bytes, int, int]) -> bool:
    return chunk[0] == b"iTXt" and data.startswith(PNG_KEY.encode() + b"\0", chunk[1] + 8)


def png_fingerprint(png: bytes) -> dict | None:
    """The fingerprint of a PNG's pixels, or None without ``ictdesign[png]``. A program that
    makes the file smaller without changing the picture keeps it.

    Parameters
    ----------
    png
        The PNG's bytes.

    Returns
    -------
    dict | None
        The method and the fingerprint.
    """
    try:
        from PIL import Image
    except ImportError:
        return None
    rows = 256  # converted a band at a time: a big sheet as RGBA takes hundreds of megabytes
    try:
        with Image.open(io.BytesIO(png), formats=["PNG"]) as img:
            h = hashlib.sha256(f"{PNG_METHOD} {img.width}x{img.height}".encode())
            for y in range(0, img.height, rows):
                band = img.crop((0, y, img.width, min(y + rows, img.height)))
                h.update(band.convert("RGBA").tobytes())
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as e:
        raise EmbedError(f"Not a PNG that can be read: {e}") from e
    return {"method": PNG_METHOD, "sha256": h.hexdigest()}


def into_png(png: bytes, design: Any) -> bytes:
    """The PNG with ``design`` in a compressed text field (``iTXt``), ahead of the picture.

    Parameters
    ----------
    png
        The PNG's bytes.
    design
        A model, or several.

    Returns
    -------
    bytes
        The PNG's bytes.
    """
    text = document(design, png_fingerprint(png)).encode("utf-8")
    # keyword, 0, compressed, by zlib, no language, no translated keyword, the text
    body = PNG_KEY.encode() + b"\0\1\0\0\0" + zlib.compress(text, 9)
    chunk = b"iTXt" + body
    chunk = struct.pack(">I", len(body)) + chunk + struct.pack(">I", zlib.crc32(chunk))
    at = next(start for kind, start, _ in _chunks(png) if kind == b"IDAT")
    return png[:at] + chunk + png[at:]


def _from_png(data: bytes, cap: int) -> list[Embedded]:
    docs = []
    for chunk in _chunks(data):
        if not _is_design(data, chunk):
            continue
        body = data[chunk[1] + 8 + len(PNG_KEY) + 1 : chunk[2] - 4]
        packed, rest = body[:1] == b"\1", body[2:].split(b"\0", 2)
        if len(rest) != 3:
            raise EmbedError("The embedded design is damaged: its text field is cut short.")
        docs.append(_parse(_inflate(rest[2], 15, cap) if packed else rest[2]))
    if not docs:
        return []
    now = png_fingerprint(data)
    out = []
    for doc in docs:
        was = _drawn(doc, PNG_METHOD)
        out.append(_embedded(doc, was == now if was and now else None))
    return out


def _strip_png(data: bytes) -> bytes:
    kept = [data[a:b] for kind, a, b in _chunks(data) if not _is_design(data, (kind, a, b))]
    return _PNG + b"".join(kept)


# --- any -----------------------------------------------------------------------------------------


def _source(source: bytes | str | Path) -> bytes:
    if isinstance(source, str) and source.lstrip("\ufeff \t\r\n").startswith("<"):
        return source.encode("utf-8")
    if isinstance(source, str | Path):
        try:
            return Path(source).read_bytes()
        except OSError as e:
            raise EmbedError(f"Can't read {source}: {e.strerror}.") from e
    return bytes(source)


def _is_pdf(data: bytes) -> bool:
    return b"%PDF-" in data[:1024]


def _svg_text(data: bytes) -> str:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = ""
    if "<svg" not in text:
        raise EmbedError("Not a PDF, an SVG, a DXF or a PNG.")
    return text


def read_designs(source: bytes | str | Path, *, max_bytes: int = MAX_BYTES) -> list[Embedded]:
    """Every design a PDF, SVG, DXF or PNG carries, for a file put together from several. A PDF
    needs ``ictdesign[markups]``.

    Parameters
    ----------
    source
        The file's bytes or path, or an SVG's text.
    max_bytes
        The most a packed design may unpack to; one that is larger is refused.

    Returns
    -------
    list[Embedded]
        The designs, each once; empty when it carries none. For a PDF, ``matches`` says
        whether each page that carries the design is one it was written with, so a page taken
        out of a set still matches.

    Raises
    ------
    EmbedError
        The file is none of these, or a design in it is damaged, was changed by hand or was
        written in a newer schema than this version reads.
    """
    data = _source(source)
    if _is_pdf(data):
        return _from_pdf(data, max_bytes)
    if data.startswith(_PNG):
        return _from_png(data, max_bytes)
    if _is_dxf(data):
        return _from_dxf(data, max_bytes)
    return _from_svg(_svg_text(data), max_bytes)


def read_design(source: bytes | str | Path) -> Embedded | None:
    """The design a PDF, SVG, DXF or PNG carries, or None when it carries none. A PDF needs
    ``ictdesign[markups]``.

    Parameters
    ----------
    source
        The file's bytes or path, or an SVG's text.

    Returns
    -------
    Embedded | None
        The models, and whether the drawing still matches them.

    Raises
    ------
    EmbedError
        As ``read_designs``, or the file carries more than one design.
    """
    found = read_designs(source)
    if len(found) > 1:
        raise EmbedError(f"This file carries {len(found)} designs; read them with read_designs.")
    return found[0] if found else None


def strip_design(source: bytes | str | Path, *, parts: bool = False) -> bytes:
    """The file without the design it carries, to share outside the project. The data is taken
    out of the file, not only unlisted. A PDF is written again, so a signature on it no longer
    holds, and needs ``ictdesign[markups]``.

    The drawing itself is left as it is: what it shows, its title and bookmarks, in an SVG the
    ``data-`` attributes that name its parts and, unless ``parts`` is given, the part each
    entity of a DXF names.

    Parameters
    ----------
    source
        The file's bytes or path, or an SVG's text.
    parts
        Whether to take out a PDF's part map as well (``draw.partmap``), which names every
        part and its title, or the parts a DXF's entities name (``draw.dxf.read_parts``).

    Returns
    -------
    bytes
        The new file's bytes.

    Raises
    ------
    EmbedError
        The file is none of these, or the design couldn't be taken out.
    """
    data = _source(source)
    if _is_pdf(data):
        return _strip_pdf(data, parts)
    if data.startswith(_PNG):
        return _strip_png(data)
    if _is_dxf(data):
        return _strip_dxf(data, parts)
    return _strip_svg(_svg_text(data)).encode("utf-8")


def mask(model: Any, names: Iterable[str]) -> Any:
    """The model with each of ``names`` replaced throughout by ``MASKED-1``, ``MASKED-2``…, in
    the order given. The same name gets the same stand-in everywhere, so cables still land on
    their devices; draw and embed the masked model and neither shows the names.

    A name is replaced wherever it stands on its own or as a piece of a longer name: masking
    ``A1`` turns ``FP-A1`` into ``FP-MASKED-1`` and leaves ``A10``. Case counts, so ``fp-a1``
    is another name.

    Parameters
    ----------
    model
        A model ``ictdesign.serialize`` writes.
    names
        The names to mask: a device, a room, a client.

    Returns
    -------
    object
        A masked model of the same type.

    Raises
    ------
    EmbedError
        A name is empty, or masking it leaves data that doesn't make a model.
    """
    from ..serialize import SerializationError, from_dict, to_dict

    stand_in: dict[str, str] = {}
    for name in [names] if isinstance(names, str) else names:
        if not isinstance(name, str) or not name.strip():
            raise EmbedError("A name to mask can't be empty.")
        stand_in.setdefault(name, f"MASKED-{len(stand_in) + 1}")
    data = to_dict(model)
    if not stand_in:
        return from_dict(data)
    longest = sorted(stand_in, key=len, reverse=True)
    find = re.compile(rf"(?<![^\W_])(?:{'|'.join(map(re.escape, longest))})(?![^\W_])")

    def walk(v: Any) -> Any:
        if isinstance(v, str):
            return find.sub(lambda m: stand_in[m.group()], v)
        if isinstance(v, list):
            return [walk(x) for x in v]
        if isinstance(v, dict):
            return {k: walk(x) for k, x in v.items()}
        return v

    header = {k: data.pop(k) for k in ("format", "schema")}
    try:
        return from_dict({**header, **walk(data)})
    except SerializationError as e:
        raise EmbedError(f"Masking these names doesn't leave a valid model: {e}") from e
