"""BCF files: issues about a building model, each with who said what, the elements it is about and
where to look from.

`BCF <https://github.com/buildingSMART/BCF-XML>`_ (BIM Collaboration Format, by buildingSMART) sends
the remarks and not the model: the elements are named by their IFC GlobalIds, so everybody looks at
them in their own program.

* ``read_bcf`` and ``loads_bcf`` read versions 2.0, 2.1 and 3.0 into the same records.
* ``write_bcf`` and ``dumps_bcf`` write 2.1, which the most programs read, or 3.0.

A file is a ``Bcf`` with ``Topic`` records, and a topic has ``Comment`` and ``Viewpoint`` records.
Points are in meters in the model's own coordinates, x east, y north and z up.

>>> look = Viewpoint(
...     camera=Camera((4.0, 3.0, 12.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0), height_m=6.0),
...     selection=(Component("18mL$dM2nJQvNRlvTSmj8S"),),
... )
>>> topic = Topic("TR-1 has no busbar", "ana@example.com", "2027-01-04T09:00:00+00:00",
...               priority="High", assigned_to="lee@example.com", viewpoints=(look,))
>>> back = loads_bcf(dumps_bcf(Bcf((topic,))))
>>> back.topics[0].title, back.topics[0].viewpoints[0].selection[0].ifc_guid
('TR-1 has no busbar', '18mL$dM2nJQvNRlvTSmj8S')

``markups.bcf`` puts the markups on a building's floors in such a file, and takes the answers back.
What is in a file is what somebody else wrote: show it, and don't act on it unasked.

This module is provisional: names may change before it is released.
"""

import io
import math
import re
import zipfile
import zlib
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from typing import Literal, cast
from uuid import UUID, uuid5
from xml.etree import ElementTree as ET

from ..errors import ICTDesignError

__all__ = ["MAX_BYTES", "MAX_TOPICS", "Bcf", "BcfError", "Bitmap", "Camera", "ClippingPlane",
           "Comment", "Component", "Document", "ModelFile", "Snippet", "Topic", "Version",
           "Viewpoint", "dumps_bcf", "loads_bcf", "read_bcf", "write_bcf"]  # fmt: skip

Point3 = tuple[float, float, float]
Version = Literal["2.1", "3.0"]
MAX_BYTES = 512 * 1024 * 1024  # of a file once it is unpacked
MAX_TOPICS = 20_000
_SPACE = UUID("6f0f3f0c-4c0b-5d5e-9a56-2f3f5e0f7a11")  # what the ids made here are derived from
_TIME = (1980, 1, 1, 0, 0, 0)  # a zip's earliest, so that the same topics give the same file
_XML = (".bcf", ".bcfv", ".bcfp", ".version", ".xml")


class BcfError(ICTDesignError):
    """Something that can't go in a BCF file, or a file that can't be read."""


# --- what a file holds ---


@dataclass(frozen=True, slots=True)
class Component:
    """An element of the model, by its IFC GlobalId, or by the id it has in the program it was
    made in (``tool_id`` in ``system``)."""

    ifc_guid: str = ""
    system: str = ""
    tool_id: str = ""


@dataclass(frozen=True, slots=True)
class Camera:
    """Where to look from (``at_m``), in which ``direction``, and what is ``up``. A camera has a
    ``height_m``, the height of what it shows, when it draws without perspective, or a
    ``field_of_view_deg``, its height as an angle, when it draws with it. ``aspect_ratio`` is the
    width of the view over its height; BCF 2.1 has no place for it. The schema of 2.1 only takes an
    angle of 45 to 60 degrees, and its guide tells programs to expect others, so any is written."""

    at_m: Point3
    direction: Point3
    up: Point3 = (0.0, 0.0, 1.0)
    height_m: float | None = None
    field_of_view_deg: float | None = None
    aspect_ratio: float = 1.0


@dataclass(frozen=True, slots=True)
class ClippingPlane:
    """A plane that cuts the model at ``at_m``; ``direction`` points to the side that is cut
    away."""

    at_m: Point3
    direction: Point3


@dataclass(frozen=True, slots=True)
class Bitmap:
    """A picture that stands in the model: its center, the way it faces, its up and its height."""

    data: bytes
    at_m: Point3
    normal: Point3
    up: Point3
    height_m: float


@dataclass(frozen=True, slots=True)
class Viewpoint:
    """A way to look at the model.

    ``selection`` holds the elements it is about. Elements are shown, or with ``shown`` False
    hidden, but for the ``exceptions``. ``coloring`` gives a color (``"FF8800"``, or with the
    opacity first ``"80FF8800"``) and the elements that have it. ``lines`` are drawn in the model,
    from point to point. ``snapshot`` is a picture of it, as PNG or JPEG.
    """

    camera: Camera | None = None
    selection: tuple[Component, ...] = ()
    shown: bool = True
    exceptions: tuple[Component, ...] = ()
    spaces_shown: bool = False
    space_boundaries_shown: bool = False
    openings_shown: bool = False
    coloring: tuple[tuple[str, tuple[Component, ...]], ...] = ()
    lines: tuple[tuple[Point3, Point3], ...] = ()
    planes: tuple[ClippingPlane, ...] = ()
    bitmaps: tuple[Bitmap, ...] = ()
    snapshot: bytes = field(default=b"", repr=False)
    index: int | None = None
    guid: str = ""


@dataclass(frozen=True, slots=True)
class Comment:
    """What somebody said on a topic, and the ``viewpoint`` it is about, by its guid."""

    author: str
    date: str
    text: str = ""
    viewpoint: str = ""
    modified_author: str = ""
    modified_date: str = ""
    guid: str = ""


@dataclass(frozen=True, slots=True)
class ModelFile:
    """A model that a topic is about: its file's ``name`` and ``date``, where it is
    (``reference``), and the GlobalIds of its project and of a part of it such as a story."""

    name: str = ""
    date: str = ""
    reference: str = ""
    project_guid: str = ""
    part_guid: str = ""
    external: bool = True


@dataclass(frozen=True, slots=True)
class Document:
    """A document with a topic: a ``url``, or a file's ``name`` and ``data``."""

    description: str = ""
    url: str = ""
    name: str = ""
    data: bytes = field(default=b"", repr=False)
    guid: str = ""


@dataclass(frozen=True, slots=True)
class Snippet:
    """A piece of data with a topic, such as a part of a model: its ``kind``, its ``schema`` and
    a ``url``, or a file's ``name`` and ``data``."""

    kind: str
    schema: str
    url: str = ""
    name: str = ""
    data: bytes = field(default=b"", repr=False)


@dataclass(frozen=True, slots=True)
class Topic:
    """An issue. Dates are ISO 8601. A ``guid`` that isn't given is made from the title, the
    author and the date, so the same topic keeps its id; give one of your own for a topic whose
    title may change. ``related`` holds the guids of other topics."""

    title: str
    author: str
    date: str
    description: str = ""
    kind: str = "Issue"
    status: str = "Open"
    priority: str = ""
    labels: tuple[str, ...] = ()
    assigned_to: str = ""
    due_date: str = ""
    stage: str = ""
    index: int | None = None
    modified_author: str = ""
    modified_date: str = ""
    links: tuple[str, ...] = ()
    files: tuple[ModelFile, ...] = ()
    documents: tuple[Document, ...] = ()
    snippet: Snippet | None = None
    related: tuple[str, ...] = ()
    comments: tuple[Comment, ...] = ()
    viewpoints: tuple[Viewpoint, ...] = ()
    server_id: str = ""
    guid: str = ""


@dataclass(frozen=True, slots=True)
class Bcf:
    """A BCF file: its topics, and the project they are of. ``choices`` holds the values the
    project allows, by the name BCF 3.0 has for each list (``"TopicTypes"``, ``"Users"``)."""

    topics: tuple[Topic, ...] = ()
    project_name: str = ""
    project_id: str = ""
    choices: tuple[tuple[str, tuple[str, ...]], ...] = ()
    version: str = "2.1"


# --- writing ---

_UNWRITABLE = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")
_IFC_GUID = re.compile(r"[0-3][0-9A-Za-z_$]{21}")
_CHOICES = {"TopicTypes": "TopicType", "TopicStatuses": "TopicStatus", "Priorities": "Priority",
            "TopicLabels": "TopicLabel", "Users": "User", "SnippetTypes": "SnippetType",
            "Stages": "Stage"}  # fmt: skip


def known_guid(text: str) -> str:
    """A guid as BCF writes it, or "" for what isn't one.

    Parameters
    ----------
    text
        What may be a guid.

    Returns
    -------
    str
        It, in small letters with its hyphens.
    """
    try:
        return str(UUID(text))
    except ValueError:
        return ""


def _add(to: ET.Element, tag: str, text: object = None, **attributes: str) -> ET.Element:
    out = ET.SubElement(to, tag, {k: _UNWRITABLE.sub("", v) for k, v in attributes.items() if v})
    if text is not None:
        out.text = _UNWRITABLE.sub("", str(text))  # XML can't hold most control characters
    return out


def _put(to: ET.Element, tag: str, text: object) -> None:
    """An element that is left out when it has nothing to say."""
    if text is not None and str(text).strip():
        _add(to, tag, text)


def _file(root: ET.Element) -> bytes:
    ET.indent(root)
    return cast("bytes", ET.tostring(root, encoding="utf-8", xml_declaration=True))


def _yes(v: bool) -> str:
    return "true" if v else "false"


def _number(v: float) -> str:
    """A number to a tenth of a millimeter, or in full when it says more."""
    short = f"{v:.4f}"
    return short if float(short) == v else repr(float(v))


def _spot(to: ET.Element, tag: str, p: Point3) -> None:
    out = _add(to, tag)
    for name, v in zip("XYZ", p, strict=True):
        if not math.isfinite(v):
            raise BcfError(f"{tag} has a coordinate that isn't a number: {v}.")
        _add(out, name, _number(v))


def _picture(data: bytes) -> str:
    """The ending for a picture, from how it starts."""
    return "jpg" if data.startswith(b"\xff\xd8") else "png"


def _safe(name: str) -> str:
    """A file's own name, without a folder."""
    return re.sub(r"[^\w. ()-]", "_", name.replace("\\", "/").rpartition("/")[2]).strip(". ")


class _Writer:
    def __init__(self, version: Version) -> None:
        self.new = version == "3.0"
        self.files: dict[str, bytes] = {}
        self.shared: dict[str, Document] = {}  # the documents of 3.0, by their guid

    def listed(self, to: ET.Element, group: str) -> ET.Element:
        """Where the members of a list go: 3.0 has an element around them."""
        return _add(to, group) if self.new else to

    def attributes(self, external: bool) -> dict[str, str]:
        return {"IsExternal" if self.new else "isExternal": _yes(external)}

    def components(self, to: ET.Element, these: Iterable[Component]) -> None:
        for c in these:
            if c.ifc_guid and not _IFC_GUID.fullmatch(c.ifc_guid):
                raise BcfError(f"{c.ifc_guid!r} isn't an IFC GlobalId.")
            out = _add(to, "Component", IfcGuid=c.ifc_guid)
            _put(out, "OriginatingSystem", c.system)
            _put(out, "AuthoringToolId", c.tool_id)

    def seen(self, to: ET.Element, v: Viewpoint) -> None:
        """The elements of a viewpoint: chosen, hidden and colored."""
        said = {"SpacesVisible": v.spaces_shown, "SpaceBoundariesVisible": v.space_boundaries_shown,
                "OpeningsVisible": v.openings_shown}  # fmt: skip
        hints = {k: "true" for k, on in said.items() if on}
        if hints and not self.new:
            _add(to, "ViewSetupHints", **hints)
        if v.selection:
            self.components(_add(to, "Selection"), v.selection)
        shown = _add(to, "Visibility", DefaultVisibility=_yes(v.shown))
        if hints and self.new:
            _add(shown, "ViewSetupHints", **hints)
        if v.exceptions:
            self.components(_add(shown, "Exceptions"), v.exceptions)
        if v.coloring:
            colors = _add(to, "Coloring")
            for color, those in v.coloring:
                if not re.fullmatch(r"[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?", color):
                    raise BcfError(f"{color!r} isn't a color: write it as FF8800.")
                if those:
                    one = _add(colors, "Color", Color=color)
                    self.components(self.listed(one, "Components"), those)

    def camera(self, to: ET.Element, c: Camera) -> None:
        if (c.height_m is None) == (c.field_of_view_deg is None):
            raise BcfError("A camera has a height_m or a field_of_view_deg: one of the two.")
        flat = c.height_m is not None
        out = _add(to, "OrthogonalCamera" if flat else "PerspectiveCamera")
        _spot(out, "CameraViewPoint", c.at_m)
        _spot(out, "CameraDirection", c.direction)
        _spot(out, "CameraUpVector", c.up)
        size = c.height_m if c.height_m is not None else c.field_of_view_deg
        _add(out, "ViewToWorldScale" if flat else "FieldOfView", _number(size or 0.0))
        if self.new:
            _add(out, "AspectRatio", _number(c.aspect_ratio))

    def viewpoint(self, folder: str, v: Viewpoint, guid: str, after: str) -> bytes:
        root = ET.Element("VisualizationInfo", Guid=guid)
        self.seen(_add(root, "Components"), v)
        if v.camera is not None:
            self.camera(root, v.camera)
        elif self.new:
            raise BcfError("BCF 3.0 needs a camera in every viewpoint; 2.1 doesn't.")
        if v.lines:
            lines = _add(root, "Lines")
            for a, b in v.lines:
                line = _add(lines, "Line")
                _spot(line, "StartPoint", a)
                _spot(line, "EndPoint", b)
        if v.planes:
            planes = _add(root, "ClippingPlanes")
            for p in v.planes:
                plane = _add(planes, "ClippingPlane")
                _spot(plane, "Location", p.at_m)
                _spot(plane, "Direction", p.direction)
        pictures = self.listed(root, "Bitmaps") if v.bitmaps else root
        for n, image in enumerate(v.bitmaps, 1):
            kind = _picture(image.data)
            name = f"bitmap{after}-{n}.{kind}"
            self.files[f"{folder}/{name}"] = image.data
            out = _add(pictures, "Bitmap")
            _add(out, "Format" if self.new else "Bitmap", kind if self.new else kind.upper())
            _add(out, "Reference", name)
            _spot(out, "Location", image.at_m)
            _spot(out, "Normal", image.normal)
            _spot(out, "Up", image.up)
            _add(out, "Height", _number(image.height_m))
        return _file(root)

    def document(self, to: ET.Element, d: Document, folder: str, guid: str) -> None:
        out = _add(to, "DocumentReference", Guid=known_guid(d.guid) or guid,
                   **({} if self.new else {"isExternal": _yes(bool(d.url))}))  # fmt: skip
        if d.url:
            _add(out, "Url" if self.new else "ReferencedDocument", d.url)
        elif self.new:
            one = str(uuid5(_SPACE, f"{d.name}|{zlib.crc32(d.data)}|{len(d.data)}"))
            self.shared[one] = d
            self.files[f"documents/{one}"] = d.data
            _add(out, "DocumentGuid", one)
        else:
            _add(out, "ReferencedDocument", self.beside(folder, d.name or "document", d.data))
        _put(out, "Description", d.description)

    def beside(self, folder: str, name: str, data: bytes) -> str:
        """Put a file in a topic's folder, and say what it is called there."""
        stem, dot, end = (_safe(name) or "file").rpartition(".")
        stem, end = (stem, dot + end) if stem else (end, "")
        for n in range(1, 10_000):
            called = f"{stem}{f'-{n}' if n > 1 else ''}{end}"
            if self.files.setdefault(f"{folder}/{called}", data) is data:
                break
        return called

    def header(self, root: ET.Element, files: Iterable[ModelFile]) -> None:
        if not (files := tuple(files)):
            return
        to = self.listed(_add(root, "Header"), "Files")
        for f in files:
            for one in (f.project_guid, f.part_guid):
                if one and not _IFC_GUID.fullmatch(one):
                    raise BcfError(f"{one!r} isn't an IFC GlobalId.")
            about = {"IfcProject": f.project_guid, "IfcSpatialStructureElement": f.part_guid}
            out = _add(to, "File", **about, **self.attributes(f.external))
            _put(out, "Filename", f.name)
            _put(out, "Date", f.date)
            _put(out, "Reference", f.reference)

    def topic(self, t: Topic) -> str:
        """Write a topic's folder, and give its guid."""
        for what in ("title", "author", "date"):
            if not getattr(t, what).strip():
                raise BcfError(f"The topic {t.title or t.guid!r} has no {what}, which BCF needs.")
        guid = known_guid(t.guid) or str(uuid5(_SPACE, f"{t.title}|{t.author}|{t.date}"))
        folder = guid
        if f"{folder}/" in self.files:
            raise BcfError(f"Two topics have the guid {guid}.")
        self.files[f"{folder}/"] = b""  # the format asks for the folders themselves
        root = ET.Element("Markup")
        self.header(root, t.files)
        kind, status = (t.kind or "Issue", t.status or "Open") if self.new else (t.kind, t.status)
        about = _add(root, "Topic", Guid=guid, TopicType=kind, TopicStatus=status,
                     **({"ServerAssignedId": t.server_id} if self.new else {}))  # fmt: skip
        self.many(about, "ReferenceLinks", "ReferenceLink", t.links)
        _add(about, "Title", t.title)
        _put(about, "Priority", t.priority)
        _put(about, "Index", t.index)
        self.many(about, "Labels", "Label" if self.new else "Labels", t.labels)
        for tag, text in (("CreationDate", t.date), ("CreationAuthor", t.author),
                          ("ModifiedDate", t.modified_date), ("ModifiedAuthor", t.modified_author),
                          ("DueDate", t.due_date), ("AssignedTo", t.assigned_to),
                          ("Stage", t.stage), ("Description", t.description)):  # fmt: skip
            _put(about, tag, text)
        if (s := t.snippet) is not None:
            out = _add(about, "BimSnippet", SnippetType=s.kind, **self.attributes(bool(s.url)))
            _add(out, "Reference", s.url or self.beside(folder, s.name or "snippet", s.data))
            _add(out, "ReferenceSchema", s.schema)
        if t.documents:
            to = self.listed(about, "DocumentReferences")
            for n, d in enumerate(t.documents):
                self.document(to, d, folder, str(uuid5(UUID(guid), f"document {n}")))
        if t.related:
            to = self.listed(about, "RelatedTopics")
            for one in t.related:
                if not known_guid(one):
                    raise BcfError(f"{one!r} isn't the guid of a topic.")
                _add(to, "RelatedTopic", Guid=known_guid(one))
        inside = about if self.new else root  # 3.0 moved what is said into the topic
        if t.comments:
            to = self.listed(inside, "Comments")
            for n, c in enumerate(t.comments):
                self.comment(to, c, str(uuid5(UUID(guid), f"comment {n}|{c.date}|{c.text}")))
        if t.viewpoints:
            to = self.listed(inside, "Viewpoints")
            for n, v in enumerate(t.viewpoints, 1):
                one = known_guid(v.guid) or str(uuid5(UUID(guid), f"viewpoint {n}"))
                after = f"-{n}" if n > 1 else ""
                out = _add(to, "ViewPoint" if self.new else "Viewpoints", Guid=one)
                _add(out, "Viewpoint", f"viewpoint{after}.bcfv")
                self.files[f"{folder}/viewpoint{after}.bcfv"] = self.viewpoint(
                    folder, v, one, after
                )
                if v.snapshot:
                    name = f"snapshot{after}.{_picture(v.snapshot)}"
                    _add(out, "Snapshot", name)
                    self.files[f"{folder}/{name}"] = v.snapshot
                _put(out, "Index", v.index)
        self.files[f"{folder}/markup.bcf"] = _file(root)
        return guid

    def many(self, to: ET.Element, group: str, tag: str, texts: Iterable[str]) -> None:
        if texts := [t for t in texts if t.strip()]:
            to = self.listed(to, group)
            for text in texts:
                _add(to, tag, text)

    def comment(self, to: ET.Element, c: Comment, guid: str) -> None:
        if not (c.author.strip() and c.date.strip()):
            raise BcfError(f"The comment {c.text[:40]!r} needs an author and a date.")
        out = _add(to, "Comment", Guid=known_guid(c.guid) or guid)
        _add(out, "Date", c.date)
        _add(out, "Author", c.author)
        if c.text.strip() or not self.new:
            _add(out, "Comment", c.text)
        if c.viewpoint:
            if not known_guid(c.viewpoint):
                raise BcfError(f"{c.viewpoint!r} isn't the guid of a viewpoint.")
            _add(out, "Viewpoint", Guid=known_guid(c.viewpoint))
        _put(out, "ModifiedDate", c.modified_date)
        _put(out, "ModifiedAuthor", c.modified_author)

    def project(self, bcf: Bcf) -> None:
        if not (bcf.project_id or bcf.project_name):
            return
        root = ET.Element("ProjectInfo" if self.new else "ProjectExtension")
        one = bcf.project_id or str(uuid5(_SPACE, bcf.project_name))
        _put(_add(root, "Project", ProjectId=one), "Name", bcf.project_name)
        if not self.new:
            _add(root, "ExtensionSchema", "")
        self.files["project.bcfp"] = _file(root)

    def choices(self, bcf: Bcf) -> None:
        """The values a project allows, which 3.0 keeps in a file: those given, and those in use."""
        used: dict[str, dict[str, None]] = {k: {} for k in _CHOICES}
        for name, given in bcf.choices:
            if name not in _CHOICES:
                raise BcfError(f"BCF has no list {name}: use one of {', '.join(_CHOICES)}.")
            used[name] |= dict.fromkeys(given)
        for t in bcf.topics:
            people = (t.author, t.modified_author, t.assigned_to, *(c.author for c in t.comments))
            for name, texts in (
                ("TopicTypes", (t.kind or "Issue",)),
                ("TopicStatuses", (t.status or "Open",)),
                ("Priorities", (t.priority,)),
                ("TopicLabels", t.labels),
                ("Users", people),
                ("SnippetTypes", (t.snippet.kind,) if t.snippet else ()),
                ("Stages", (t.stage,)),
            ):
                used[name] |= dict.fromkeys(texts)
        root = ET.Element("Extensions")
        for name, tag in _CHOICES.items():
            self.many(root, name, tag, used[name])
        self.files["extensions.xml"] = _file(root)

    def all(self, bcf: Bcf) -> dict[str, bytes]:
        version = ET.Element("Version", VersionId="3.0" if self.new else "2.1")
        if not self.new:
            _add(version, "DetailedVersion", "2.1")
        self.files["bcf.version"] = _file(version)
        self.project(bcf)
        if self.new:
            self.choices(bcf)
        for t in bcf.topics:
            self.topic(t)
        if self.shared:
            root = ET.Element("DocumentInfo")
            to = _add(root, "Documents")
            for guid, d in self.shared.items():
                out = _add(to, "Document", Guid=guid)
                _add(out, "Filename", _safe(d.name) or "document")
                _put(out, "Description", d.description)
            self.files["documents.xml"] = _file(root)
        return self.files


def dumps_bcf(bcf: Bcf, version: Version = "2.1", *, folders: bool = True) -> bytes:
    """A BCF file's bytes: the same for the same ``bcf``.

    Parameters
    ----------
    bcf
        What to write.
    version
        ``"2.1"``, which the most programs read, or ``"3.0"``. The version that ``bcf`` was read
        from doesn't matter. In 2.1 the ``aspect_ratio`` of a camera, the ``server_id`` of a topic
        and the project's ``choices`` have no place and are left out.
    folders
        Whether the zip lists its folders too, as the format's guide asks.

    Returns
    -------
    bytes
        The file, a zip.

    Raises
    ------
    BcfError
        Something is missing that the format asks for, or isn't written as it has it.
    """
    if version not in ("2.1", "3.0"):
        raise BcfError(f"BCF {version} can't be written: use 2.1 or 3.0.")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in _Writer(version).all(bcf).items():
            if name.endswith("/") and not folders:
                continue
            z.writestr(zipfile.ZipInfo(name, _TIME), data, zipfile.ZIP_DEFLATED)
    return out.getvalue()


def write_bcf(bcf: Bcf, path: str | Path, version: Version = "2.1") -> None:
    """Write a BCF file (``dumps_bcf``).

    Parameters
    ----------
    bcf
        What to write.
    path
        Where to: the name ends in ``.bcf``, or in ``.bcfzip`` for some older programs.
    version
        ``"2.1"`` or ``"3.0"``.
    """
    Path(path).write_bytes(dumps_bcf(bcf, version))


# --- reading ---


class _Plain(ET.TreeBuilder):
    """Refuses a document type, which is where XML hides entities that grow or fetch a file."""

    def doctype(self, name: str, pubid: str | None, system: str | None) -> None:
        raise BcfError("This BCF file has a document type, which none needs.")


def _xml(data: bytes) -> ET.Element:
    try:
        return ET.fromstring(data, ET.XMLParser(target=_Plain()))
    except BcfError:
        raise
    except (ET.ParseError, LookupError, ValueError) as e:
        raise BcfError(f"A part of this BCF file isn't XML: {e}.") from None


def _unpacked(data: bytes, pictures: bool, max_bytes: int, max_topics: int) -> dict[str, bytes]:
    """The files in a BCF file, by their names in it: all, or only the XML."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            wanted = [i for i in z.infolist() if not i.is_dir()
                      and (pictures or i.filename.lower().endswith(_XML))]  # fmt: skip
            if len(wanted) > 20 * max_topics:
                raise BcfError("This BCF file has too many topics.")
            out, left = {}, max_bytes
            for i in wanted:
                with z.open(i) as f:
                    out[i.filename.replace("\\", "/")] = got = f.read(left + 1)
                left -= len(got)
                if left < 0:
                    raise BcfError(f"This BCF file unpacks to over {max_bytes:,} bytes.")
            return out
    except (zipfile.BadZipFile, zlib.error, EOFError, OSError, RuntimeError,
            NotImplementedError):  # fmt: skip
        raise BcfError("This isn't a BCF file, or it is damaged.") from None


def _text(of: ET.Element | None, tag: str) -> str:
    found = of.find(tag) if of is not None else None
    return "".join(found.itertext()).strip() if found is not None else ""


def _whole(text: str) -> int | None:
    return int(text) if re.fullmatch(r"[-+]?[0-9]{1,9}", text) else None


def _float(text: str) -> float | None:
    try:
        v = float(text)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def _xyz(of: ET.Element | None, tag: str) -> Point3 | None:
    x, y, z = (_float(_text(of.find(tag) if of is not None else None, v)) for v in "XYZ")
    return None if x is None or y is None or z is None else (x, y, z)


def _flag(e: ET.Element | None, name: str, otherwise: bool = False) -> bool:
    """A yes or no, which 2.1 and 3.0 don't always spell with the same capitals."""
    for k, v in e.items() if e is not None else ():
        if k.lower() == name.lower():
            return v.strip().lower() in ("true", "1")
    return otherwise


def _members(of: ET.Element, group: str, tag: str) -> Iterator[ET.Element]:
    """The members of a list, whether it has an element around it, as in 3.0, or not."""
    for e in of.findall(group):
        yield from e.findall(tag)
    if group != tag:
        yield from of.findall(tag)


def _component(c: ET.Element) -> Component:
    return Component(
        c.get("IfcGuid", ""), _text(c, "OriginatingSystem"), _text(c, "AuthoringToolId")
    )


def _components(of: ET.Element | None) -> tuple[Component, ...]:
    if of is None:
        return ()
    return tuple(map(_component, of.findall("Component")))


class _Reader:
    def __init__(self, files: Mapping[str, bytes]) -> None:
        self.files = files
        self.lower = {n.lower(): n for n in files if n.lower().startswith("documents/")}
        self.documents: dict[str, tuple[str, str]] = {}
        if (data := files.get("documents.xml")) is not None:
            for d in _xml(data).iter("Document"):
                guid = d.get("Guid", "")
                self.documents[guid.lower()] = (f"documents/{guid}", _text(d, "Filename"))

    def beside(self, folder: str, name: str) -> bytes:
        """A file that a topic names, in its folder or, with ``../``, above it."""
        parts: list[str] = []
        for p in PurePosixPath(folder, name.replace("\\", "/")).parts:
            if p == "..":
                parts = parts[:-1]
            elif p != ".":
                parts.append(p)
        return self.files.get("/".join(parts), b"")

    def camera(self, view: ET.Element) -> Camera | None:
        for tag, size in (("OrthogonalCamera", "ViewToWorldScale"),
                          ("PerspectiveCamera", "FieldOfView")):  # fmt: skip
            c = view.find(tag)
            if c is None or (at := _xyz(c, "CameraViewPoint")) is None:
                continue
            how = _float(_text(c, size)) or (1.0 if size == "ViewToWorldScale" else 60.0)
            flat = tag == "OrthogonalCamera"
            return Camera(
                at,
                _xyz(c, "CameraDirection") or (0.0, 0.0, -1.0),
                _xyz(c, "CameraUpVector") or (0.0, 0.0, 1.0),
                how if flat else None,
                None if flat else how,
                _float(_text(c, "AspectRatio")) or 1.0,
            )
        return None

    def bitmaps(self, view: ET.Element, folder: str) -> Iterator[Bitmap]:
        # In 2.1 the kind of picture is in an element of the same name as the picture, and in 2.0
        # the picture has the name of the list.
        for b in (e for tag in ("Bitmaps", "Bitmap") for e in view.iter(tag)):
            spots = [_xyz(b, tag) for tag in ("Location", "Normal", "Up")]
            at, normal, up = spots
            if at is not None and normal is not None and up is not None:
                yield Bitmap(self.beside(folder, _text(b, "Reference")), at, normal, up,
                             _float(_text(b, "Height")) or 1.0)  # fmt: skip

    def viewpoint(self, folder: str, named: ET.Element) -> Viewpoint:
        guid, index = known_guid(named.get("Guid", "")), _whole(_text(named, "Index"))
        shot = _text(named, "Snapshot")
        picture = self.beside(folder, shot) if shot else b""
        name = _text(named, "Viewpoint")
        data = self.beside(folder, name) if name else b""
        if not data:
            return Viewpoint(snapshot=picture, index=index, guid=guid)
        view = _xml(data)
        parts = view.find("Components")
        chosen = _components(parts.find("Selection")) if parts is not None else ()
        shown = parts.find("Visibility") if parts is not None else None
        hints = next(view.iter("ViewSetupHints"), None)
        coloring = tuple(
            (c.get("Color", ""), _components(c) + _components(c.find("Components")))
            for c in (parts.findall("Coloring/Color") if parts is not None else ())
        )
        exceptions = _components(shown.find("Exceptions")) if shown is not None else ()
        visible = _flag(shown, "DefaultVisibility", shown is None)
        if parts is not None and (old := parts.findall("Component")):
            # 2.0 listed the elements once, each with what is true of it. Where it names some that
            # are hidden the others show, and where it only names some that show the others don't.
            hidden = [c for c in old if not _flag(c, "Visible", True)]
            showing = [c for c in old if _flag(c, "Visible")]
            chosen = tuple(_component(c) for c in old if _flag(c, "Selected"))
            visible = bool(hidden) or not showing
            exceptions = tuple(map(_component, hidden or showing))
            painted: dict[str, list[Component]] = {}
            for c in old:
                if color := c.get("Color", ""):
                    painted.setdefault(color, []).append(_component(c))
            coloring = tuple((color, tuple(those)) for color, those in painted.items())

        lines = [(_xyz(e, "StartPoint"), _xyz(e, "EndPoint")) for e in view.findall("Lines/Line")]
        planes = [(_xyz(e, "Location"), _xyz(e, "Direction"))
                  for e in view.findall("ClippingPlanes/ClippingPlane")]  # fmt: skip
        return Viewpoint(
            self.camera(view), chosen, visible, exceptions,
            _flag(hints, "SpacesVisible"), _flag(hints, "SpaceBoundariesVisible"),
            _flag(hints, "OpeningsVisible"), coloring,
            tuple((a, b) for a, b in lines if a is not None and b is not None),
            tuple(ClippingPlane(a, d) for a, d in planes if a is not None and d is not None),
            tuple(self.bitmaps(view, folder)), picture, index, guid,
        )  # fmt: skip

    def document(self, folder: str, d: ET.Element) -> Document:
        said, guid = _text(d, "Description"), known_guid(d.get("Guid", ""))
        if one := _text(d, "DocumentGuid"):
            path, name = self.documents.get(one.lower(), (f"documents/{one}", ""))
            there = self.lower.get(
                path.lower(), ""
            )  # the guide and the examples spell it differently
            return Document(said, "", name, self.files.get(there, b""), guid)
        ref = _text(d, "Url") or _text(d, "ReferencedDocument")
        if _flag(d, "isExternal", d.find("Url") is not None):
            return Document(said, ref, guid=guid)
        name = ref.replace("\\", "/").rpartition("/")[2]
        return Document(said, "", name, self.beside(folder, ref) if ref else b"", guid)

    def topic(self, path: str) -> Topic | None:
        folder = path.rpartition("/")[0]
        root = _xml(self.files[path])
        t = root.find("Topic")
        if t is None:
            return None
        header = root.find("Header")
        files = tuple(
            ModelFile(_text(f, "Filename"), _text(f, "Date"), _text(f, "Reference"),
                      f.get("IfcProject", ""), f.get("IfcSpatialStructureElement", ""),
                      _flag(f, "isExternal", True))
            for f in (_members(header, "Files", "File") if header is not None else ())
        )  # fmt: skip
        snippet = None
        if (s := t.find("BimSnippet")) is not None:
            ref, out = _text(s, "Reference"), _flag(s, "isExternal")
            snippet = Snippet(s.get("SnippetType", ""), _text(s, "ReferenceSchema"),
                              ref if out else "",
                              "" if out else ref.replace("\\", "/").rpartition("/")[2],
                              b"" if out or not ref else self.beside(folder, ref))  # fmt: skip
        comments = tuple(
            Comment(_text(c, "Author"), _text(c, "Date"), _text(c, "Comment"),
                    known_guid(at.get("Guid", "")) if (at := c.find("Viewpoint")) is not None
                    else "",
                    _text(c, "ModifiedAuthor"), _text(c, "ModifiedDate"),
                    known_guid(c.get("Guid", "")))
            for of in (root, t) for c in _members(of, "Comments", "Comment")
        )  # fmt: skip
        views = [
            v
            for of in (root, t)
            for tag in ("Viewpoints", "ViewPoint", "Viewpoints/ViewPoint")
            for v in of.findall(tag)
            if len(v) and v.find("ViewPoint") is None  # not the element around the list, in 3.0
        ]
        if not views and f"{folder}/viewpoint.bcfv" in self.files:  # 2.0 didn't have to name it
            views = [ET.fromstring("<V><Viewpoint>viewpoint.bcfv</Viewpoint>"
                                   "<Snapshot>snapshot.png</Snapshot></V>")]  # fmt: skip
        return Topic(
            title=_text(t, "Title"),
            author=_text(t, "CreationAuthor"),
            date=_text(t, "CreationDate"),
            description=_text(t, "Description"),
            kind=t.get("TopicType", ""),
            status=t.get("TopicStatus", ""),
            priority=_text(t, "Priority"),
            labels=tuple(filter(None, (
                *(_words(e) for e in t.findall("Labels/Label")),
                *(_words(e) for e in t.findall("Labels") if e.find("Label") is None)))),
            assigned_to=_text(t, "AssignedTo"),
            due_date=_text(t, "DueDate"),
            stage=_text(t, "Stage"),
            index=_whole(_text(t, "Index")),
            modified_author=_text(t, "ModifiedAuthor"),
            modified_date=_text(t, "ModifiedDate"),
            links=tuple(filter(None, map(_words, _members(t, "ReferenceLinks", "ReferenceLink")))),
            files=files,
            documents=tuple(self.document(folder, d) for d in (
                *_members(t, "DocumentReferences", "DocumentReference"),
                *t.findall("DocumentReferences"))  # which was the document itself in 2.0
                if d.find("DocumentReference") is None and len(d)),
            snippet=snippet,
            related=tuple(filter(None, (known_guid(r.get("Guid", "")) for r in (
                *_members(t, "RelatedTopics", "RelatedTopic"), *t.findall("RelatedTopics"))))),
            comments=comments,
            viewpoints=tuple(self.viewpoint(folder, v) for v in views),
            server_id=t.get("ServerAssignedId", ""),
            guid=known_guid(t.get("Guid", "")) or str(uuid5(_SPACE, path)),
        )  # fmt: skip


def _words(e: ET.Element) -> str:
    return "".join(e.itertext()).strip()


def loads_bcf(
    data: bytes,
    *,
    pictures: bool = True,
    max_bytes: int = MAX_BYTES,
    max_topics: int = MAX_TOPICS,
) -> Bcf:
    """What a BCF file says.

    Programs write files that aren't quite as the format asks, so this takes what it can: what is
    missing is empty, and a camera or a line whose numbers can't be read is left out. So is the
    status that version 2.0 had on every comment, and the name of a project's own schema.

    Parameters
    ----------
    data
        The file's bytes, of version 2.0, 2.1 or 3.0.
    pictures
        Whether to read the snapshots and documents too. Without them a file from somebody you
        don't know takes much less memory.
    max_bytes, max_topics
        The most to unpack, and the most topics: more is refused.

    Returns
    -------
    Bcf
        The file, with its topics in the order of their index, and then of their guid.

    Raises
    ------
    BcfError
        It isn't a BCF file, it has no topics or it is too big.
    """
    files = _unpacked(data, pictures, max_bytes, max_topics)
    paths = [n for n in files if n.lower().endswith("/markup.bcf")]
    if not paths:
        raise BcfError("This BCF file has no topics.")
    if len(paths) > max_topics:
        raise BcfError("This BCF file has too many topics.")
    read = _Reader(files)
    topics = [t for p in paths if (t := read.topic(p)) is not None]
    topics.sort(key=lambda t: (math.inf if t.index is None else t.index, t.guid))
    out = Bcf(tuple(topics))
    if (v := files.get("bcf.version")) is not None:
        out = replace(out, version=_xml(v).get("VersionId", ""))
    if (p := files.get("project.bcfp")) is not None and (
        one := _xml(p).find("Project")
    ) is not None:
        out = replace(out, project_name=_text(one, "Name"), project_id=one.get("ProjectId", ""))
    if (e := files.get("extensions.xml")) is not None:
        root = _xml(e)
        lists = ((name, tuple(filter(None, map(_words, root.findall(f"{name}/{tag}")))))
                 for name, tag in _CHOICES.items())  # fmt: skip
        out = replace(out, choices=tuple((name, those) for name, those in lists if those))
    return out


def read_bcf(path: str | Path, *, pictures: bool = True) -> Bcf:
    """What a BCF file on disk says (``loads_bcf``).

    Parameters
    ----------
    path
        The file.
    pictures
        Whether to read the snapshots and documents too.

    Returns
    -------
    Bcf
        The file.

    Raises
    ------
    BcfError
        It can't be opened, or isn't a BCF file.
    """
    try:
        data = Path(path).read_bytes()
    except OSError as e:
        raise BcfError(f"Cannot read {path}: {e.strerror}.") from None
    return loads_bcf(data, pictures=pictures)
