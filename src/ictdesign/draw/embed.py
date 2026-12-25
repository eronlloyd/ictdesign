"""Smart drawings: a PDF or an SVG that carries the design it was drawn from, so the file can be
opened as a design again, edited and redrawn (#964).

``pdf_pages``, ``pdf_file``, ``svg_file`` and ``SheetSet.pdf`` take ``design=``: any model that
``ictdesign.serialize`` writes (a ``Design``, a rack, a topology, a splice plan…), or several.
The models go into the file as one JSON document, which viewers ignore:

* a **PDF** carries it as an attachment named ``ictdesign-design.json``, compressed as the
  page content is (Flate). A viewer lists it with the file's attachments and saves it out as
  plain JSON. Each page points to the same data (its ``PieceInfo``), at no cost in size, so a
  page taken out into another file, which leaves attachments behind, still carries it;
* an **SVG** carries it in a ``<metadata>`` element, as JSON that can be read and searched, or
  packed (gzip, then base64) with ``packed=True``.

``read_design`` gives the models back from either, and ``matches`` says whether the drawing is
still the one they were embedded with. The document records a fingerprint of what is drawn
(``markups.seal`` for a PDF's pages, the drawn elements for an SVG), so a file saved again by a
viewer still matches and an edited drawing doesn't. It is a fingerprint, not a signature:
anyone who can write the file can write a new one. A file put together from several can carry
several designs: ``read_designs`` gives them all.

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
import zlib
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from ..errors import ICTDesignError

__all__ = ["FILE_NAME", "FORMAT", "SCHEMA", "EmbedError", "Embedded", "mask", "read_design",
           "read_designs", "strip_design"]  # fmt: skip

FORMAT = "ictdesign.embedded"
SCHEMA = 1
FILE_NAME = "ictdesign-design.json"  # the PDF attachment's name
PIECE = "ictdesign-design"  # the page's PieceInfo key
SVG_ID = "ictdesign-design"  # the id of the SVG's <metadata>
PACKED = "gzip+base64"  # its data-encoding when packed
SVG_METHOD = "ictdesign-svg-1"  # changes whenever the same SVG would give another fingerprint
MAX_BYTES = 256 * 1024 * 1024  # unpacked; a file that unpacks to more is refused
_SVG = "{http://www.w3.org/2000/svg}"


class EmbedError(ICTDesignError):
    """A file whose embedded design can't be read or taken out: damaged, changed by hand, or
    written by a newer version of the library."""


@dataclass(frozen=True, slots=True)
class Embedded:
    """What a file carries: its ``records`` (the models, in the order given), the ``library``
    version that wrote them, whether the drawing still ``matches`` them, and the design's
    ``id``, which a design stamp prints (``draw.stamp``). ``matches`` is None when that can't be
    told: the PDF was written without ``ictdesign[markups]``."""

    records: tuple[Any, ...]
    matches: bool | None = None
    library: str = ""
    id: str = ""

    @property
    def design(self) -> Any:
        """The first model, for a file that carries one."""
        return self.records[0]


# --- the document --------------------------------------------------------------------------------


def _digest(records: list[dict]) -> str:
    text = json.dumps(records, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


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
        There is no model, or one is not a model the library can write as JSON.
    """
    from .. import __version__
    from ..serialize import to_dict

    models = list(design) if isinstance(design, list | tuple) else [design]
    if not models:
        raise EmbedError("Give at least one model to embed.")
    try:
        records = [to_dict(m) for m in models]
    except TypeError as e:
        raise EmbedError(f"Can't embed this design: {e} See ictdesign.serialize.MODELS for the "
                         "models that can be saved.") from e  # fmt: skip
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
                    doc["hash"].removeprefix("sha256:")[:12])  # fmt: skip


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


def _from_pdf(data: bytes) -> list[Embedded]:
    reader = _reader(data)
    # Each document found, and the pages that carry it: none when only the attachment does.
    carried: dict[bytes, list[int]] = {}
    try:
        for text in reader.attachments.get(FILE_NAME) or []:
            carried.setdefault(text, [])
        for i, page in enumerate(reader.pages):
            private = _get(_get(_get(page, "/PieceInfo"), "/" + PIECE), "/Private")
            if hasattr(private, "get_data"):
                carried.setdefault(private.get_data(), []).append(i)
    except Exception as e:  # pypdf raises several types for a broken file
        raise EmbedError(f"The PDF's embedded files can't be read: {e}") from e
    if not carried:
        return []
    now = pdf_fingerprint(data)
    out = []
    for text, pages in carried.items():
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
        gz = zlib.compressobj(9, zlib.DEFLATED, 31)  # 31: gzip, with no time in its header
        body = base64.b64encode(gz.compress(text.encode("utf-8")) + gz.flush()).decode("ascii")
        kind = PACKED
    else:
        # JSON's own escapes for the characters XML reserves: still JSON, and no name in the
        # design can end the element early.
        body = text.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
        kind = "json"
    at = svg.index(">", svg.index("<svg")) + 1
    return (f'{svg[:at]}<metadata id="{SVG_ID}" data-encoding="{kind}">{body}</metadata>'
            f"{svg[at:]}")  # fmt: skip


def _unpack(text: str) -> bytes:
    try:
        un = zlib.decompressobj(31)
        out = un.decompress(base64.b64decode("".join(text.split()), validate=True), MAX_BYTES)
    except (binascii.Error, zlib.error, ValueError) as e:
        raise EmbedError(f"The embedded design is damaged: {e}") from e
    if un.unconsumed_tail:
        raise EmbedError(f"The embedded design unpacks to more than {MAX_BYTES} bytes.")
    if not un.eof:
        raise EmbedError("The embedded design is damaged: it is cut short.")
    return out


def _from_svg(svg: str) -> list[Embedded]:
    out = []
    for e in _tree(svg).iter(_SVG + "metadata"):
        if e.get("id") == SVG_ID:
            text = e.text or ""
            doc = _parse(_unpack(text) if e.get("data-encoding") == PACKED else text)
            was = _drawn(doc, SVG_METHOD)
            out.append(_embedded(doc, was == svg_fingerprint(svg) if was else None))
    return out


# The element with either id the library writes: the design here, a stored drawing in draw.store.
_ELEMENT = re.compile(
    r"""<metadata\b[^>]*?\sid=["']ictdesign(?:tools)?-(?:design|model)["'][^>]*>"""
    r"(?:<!\[CDATA\[.*?\]\]>|[^<])*</metadata\s*>",
    re.S,
)


def _strip_svg(svg: str) -> str:
    out = _ELEMENT.sub("", svg)
    ids = {SVG_ID, "ictdesign-model", "ictdesigntools-model"}
    if any(e.get("id") in ids for e in _tree(out).iter()):
        raise EmbedError("Couldn't take the design out of this SVG: another program has "
                         "rewritten the element that holds it.")  # fmt: skip
    return out


# --- either --------------------------------------------------------------------------------------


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
        raise EmbedError("Not a PDF or an SVG.")
    return text


def read_designs(source: bytes | str | Path) -> list[Embedded]:
    """Every design a PDF or an SVG carries, for a file put together from several. A PDF needs
    ``ictdesign[markups]``.

    Parameters
    ----------
    source
        The file's bytes or path, or an SVG's text.

    Returns
    -------
    list[Embedded]
        The designs, each once; empty when it carries none. For a PDF, ``matches`` says
        whether each page that carries the design is one it was written with, so a page taken
        out of a set still matches.

    Raises
    ------
    EmbedError
        The file is neither, or a design in it is damaged, was changed by hand or was written in
        a newer schema than this version reads.
    """
    data = _source(source)
    return _from_pdf(data) if _is_pdf(data) else _from_svg(_svg_text(data))


def read_design(source: bytes | str | Path) -> Embedded | None:
    """The design a PDF or an SVG carries, or None when it carries none. A PDF needs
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

    The drawing itself is left as it is: what it shows, its title and bookmarks, and, in an
    SVG, the ``data-`` attributes that name its parts.

    Parameters
    ----------
    source
        The file's bytes or path, or an SVG's text.
    parts
        Whether to take out a PDF's part map as well (``draw.partmap``), which names every
        part and its title.

    Returns
    -------
    bytes
        The new file's bytes.

    Raises
    ------
    EmbedError
        The file is neither a PDF nor an SVG, or the design couldn't be taken out.
    """
    data = _source(source)
    if _is_pdf(data):
        return _strip_pdf(data, parts)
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
