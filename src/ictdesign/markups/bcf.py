"""Markups on a building's floors as BCF, the open format for issues on a building model, to answer
in Revit, Archicad, Navisworks or any other program that reads it.

`BCF <https://github.com/buildingSMART/BCF-XML>`_ (BIM Collaboration Format, by buildingSMART) sends
the remarks and not the model. Each is a topic, with who said what, the elements of the model it is
about, by their IFC ids, and a camera to look at them with. ``to_bcf`` writes version 2.1, which
the most programs read. ``from_bcf`` reads what comes back, in 2.1 or 3.0: replies, topics settled
or opened again, and new topics, each on the plan of the floor its elements are on.

>>> from ictdesign.markups.design import DesignMarkup, DesignMarkups
>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> level = Layout(Floor("Level 3", rect(0, 0, 20000, 12000), elevation_mm=8400))
>>> level.spaces.append(Space("work-area", "301", rect(0, 0, 8000, 6000),
...                           source_id="ifc:18mL$dM2nJQvNRlvTSmj8S"))
>>> sent = DesignMarkups((DesignMarkup(
...     1, "cloud", ((0, 0), (8000, 6000)), "Move this wall", "Ana", floor="Level 3",
...     building="office.ifc", parts=({"kind": "room", "id": "ifc:18mL$dM2nJQvNRlvTSmj8S"},),
...     date="2027-01-04T09:00:00+00:00"),))
>>> data = to_bcf(sent.markups, [level])
>>> from_bcf(data, sent, [level])
Answers(replies=(), new=(), reworded=(), moved=(), missing=())

Whether an element is found again depends on the program it came from: it has to keep the ids of the
IFC file that both sides look at, as Revit does for a model it exported.

This module is provisional: names may change before it is released.
"""

import io
import re
import zipfile
import zlib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from typing import TYPE_CHECKING, Literal
from uuid import UUID, uuid5
from xml.etree import ElementTree as ET

from ..errors import ICTDesignError
from ..geometry.plan import bounding_box
from ..units import length_text
from .design import SYMBOLS, DesignMarkup, DesignMarkups, MarkupReply, Status
from .handoff import Answers, _same_time

if TYPE_CHECKING:
    from ..spaces.floor import Layout

__all__ = ["MAX_BYTES", "BcfError", "from_bcf", "to_bcf"]

Point = tuple[float, float]
MAX_BYTES = 64 * 1024 * 1024  # of a file once it is unpacked
MAX_TOPICS = 2000
_OURS = UUID("6f0f3f0c-4c0b-5d5e-9a56-2f3f5e0f7a11")  # what the ids made here are derived from
_TIME = (1980, 1, 1, 0, 0, 0)  # a zip's earliest, so that the same markups give the same file
_CUT_MM = 2300.0  # above the floor: where the model is cut to look down into the rooms
_AROUND_MM = 4000.0  # the least that a camera shows
_PAD_MM = 150.0  # of a cloud around the elements of a new topic
_TITLE = 100
_GUID = re.compile(r"(?:^|:)([0-3][0-9A-Za-z_$]{21})$")
_STATUS = {"open": "Open", "waiting": "Waiting", "done": "Resolved", "closed": "Closed",
           "declined": "Closed"}  # fmt: skip
_DONE = ("resolved", "closed", "done", "completed", "fixed")
_OPEN = ("open", "reopened", "re-opened", "active", "new")


class BcfError(ICTDesignError):
    """Markups that can't go in a BCF file, or a file that can't be read."""


def _known_id(ref: str) -> str:
    """An id from a file as it is compared, or "" when it isn't one."""
    try:
        return str(UUID(ref))
    except ValueError:
        return ""


def _topic_id(m: DesignMarkup) -> str:
    return _known_id(m.ref) or str(
        uuid5(_OURS, f"{m.building_id or m.building}|{m.number}|{m.date}")
    )


def _reply_id(topic: str, r: MarkupReply) -> str:
    return _known_id(r.ref) or str(uuid5(UUID(topic), f"{r.date}|{r.text}"))


def _guid(part_id: str) -> str:
    """The IFC id in the id of a part, or ""."""
    found = _GUID.search(part_id)
    return found[1] if found else ""


# --- writing ---


def _add(to: ET.Element, tag: str, text: object = None, **attributes: str) -> ET.Element:
    out = ET.SubElement(to, tag, attributes)
    if text is not None:
        # XML has no way to write most control characters.
        out.text = re.sub(r"[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", "", str(text))
    return out


def _file(root: ET.Element) -> bytes:
    ET.indent(root)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _spot(to: ET.Element, tag: str, x: float, y: float, z: float) -> None:
    out = _add(to, tag)
    for name, v in zip("XYZ", (x, y, z), strict=True):
        _add(out, name, f"{v:.4f}")


def _describe(m: DesignMarkup) -> str:
    size = ""
    if m.kind == "dimension":
        size = length_text(m.length_mm, words=True)
    elif m.kind == "angle":
        size = f"{m.angle_deg:.1f}°"
    elif m.kind == "count":
        size = f"{len(m.points_mm)} counted" + (f": {SYMBOLS[m.symbol]}" if m.symbol else "")
        size += f", {', '.join(m.labels)}" if m.labels else ""
    return "\n".join(filter(None, (size, m.comment)))


def _title(m: DesignMarkup) -> str:
    said = next((line.strip() for line in _describe(m).splitlines() if line.strip()), "")
    said = said or f"{m.kind.capitalize().replace('-', ' ')} on {m.floor}"
    return said if len(said) <= _TITLE else said[: _TITLE - 1] + "…"


def _dated(date: str, otherwise: str) -> str:
    try:
        when = datetime.fromisoformat(date or otherwise)
    except ValueError:
        when = datetime.fromisoformat(otherwise)
    return when.isoformat(timespec="seconds")


def _outline(m: DesignMarkup) -> list[Point]:
    """The markup as a line: around a shape with two corners, or through its points."""
    if m.kind in ("cloud", "cloud-callout", "rectangle", "highlight", "ellipse"):
        (x0, y0), (x1, y1) = m.points_mm[:2]
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    if m.kind in ("dot", "count", "text", "stamp"):
        return []
    closed = m.points_mm[:1] if m.kind == "polygon" else ()
    return [*m.points_mm, *closed]


def _viewpoint(m: DesignMarkup, floor: "Layout", view: str) -> bytes:
    """A camera over the markup, looking down with north up, and the elements it is about."""
    root = ET.Element("VisualizationInfo", Guid=view)
    shown = _add(root, "Components")
    ids = dict.fromkeys(g for p in (*m.parts[:1], *m.tail[:1]) if (g := _guid(p.get("id", ""))))
    if m.kind == "count":
        ids |= dict.fromkeys(_guid(":".join(a.part)) for a in m.anchors if a)
        ids.pop("", None)
    if ids:
        chosen = _add(shown, "Selection")
        for one in ids:
            _add(chosen, "Component", IfcGuid=one)
    _add(shown, "Visibility", DefaultVisibility="true")
    x0, y0, x1, y1 = bounding_box(m.points_mm)
    x, y = (x0 + x1) / 2000, -(y0 + y1) / 2000
    up = floor.floor.elevation_mm
    cut = (up + min(_CUT_MM, floor.floor.ceiling_mm * 0.9)) / 1000
    camera = _add(root, "OrthogonalCamera")
    _spot(camera, "CameraViewPoint", x, y, cut + 10)
    _spot(camera, "CameraDirection", 0, 0, -1)
    _spot(camera, "CameraUpVector", 0, 1, 0)
    _add(camera, "ViewToWorldScale", f"{max(1.5 * (y1 - y0), x1 - x0, _AROUND_MM) / 1000:.3f}")
    path = _outline(m)[:200]
    if len(path) > 1:
        lines = _add(root, "Lines")
        for (ax, ay), (bx, by) in pairwise(path):
            line = _add(lines, "Line")
            _spot(line, "StartPoint", ax / 1000, -ay / 1000, cut)
            _spot(line, "EndPoint", bx / 1000, -by / 1000, cut)
    plane = _add(_add(root, "ClippingPlanes"), "ClippingPlane")
    _spot(plane, "Location", x, y, cut)
    _spot(plane, "Direction", 0, 0, 1)  # it points to the side that is cut away
    return _file(root)


def to_bcf(
    markups: Iterable[DesignMarkup],
    floors: "Iterable[Layout]",
    *,
    date: str = "2000-01-01T00:00:00+00:00",
    snapshots: Mapping[int, bytes] | None = None,
) -> bytes:
    """Markups on the floors of a building as a BCF 2.1 file (``.bcf`` or ``.bcfzip``).

    Parameters
    ----------
    markups
        The markups to send, all on floors of one building.
    floors
        The building's floors, as ``ifc.building_from_ifc`` reads them: in the model's own
        coordinates, x to the right and y down.
    date
        The date for a markup or a reply that has none, which BCF asks for, as ISO 8601.
    snapshots
        A picture of each, as PNG, by the number of the markup.

    Returns
    -------
    bytes
        The file. The same markups give the same bytes.

    Raises
    ------
    BcfError
        A markup isn't on one of the floors, or they are on more than one building.
    """
    markups, pictures = list(markups), dict(snapshots or {})
    by_name = {f.floor.name: f for f in floors}
    if len({m.building_id or m.building for m in markups}) > 1:
        raise BcfError("These markups are on more than one building: send them one by one.")
    version = ET.Element("Version", VersionId="2.1")
    _add(version, "DetailedVersion", "2.1")
    files = {"bcf.version": _file(version)}
    for m in markups:
        if m.floor not in by_name:
            raise BcfError(f"Markup {m.number} isn't on a floor of this building.")
        topic, when = _topic_id(m), _dated(m.date, date)
        view = str(uuid5(UUID(topic), "view"))
        root = ET.Element("Markup")
        project = {"IfcProject": m.building_id} if _guid(m.building_id) else {}
        source = _add(_add(root, "Header"), "File", isExternal="true", **project)
        _add(source, "Filename", m.building)
        about = _add(root, "Topic", Guid=topic, TopicType="Request", TopicStatus=_STATUS[m.status])
        _add(about, "Title", _title(m))
        _add(about, "Index", m.number)
        _add(about, "Labels", m.floor)
        _add(about, "CreationDate", when)
        _add(about, "CreationAuthor", m.by or "ictdesign.dev")
        if said := _describe(m):
            _add(about, "Description", said)
        for r in m.replies:
            if not r.text:
                continue
            reply = _add(root, "Comment", Guid=_reply_id(topic, r))
            _add(reply, "Date", _dated(r.date, when))
            _add(reply, "Author", r.by or "ictdesign.dev")
            _add(reply, "Comment", r.text)
        seen = _add(root, "Viewpoints", Guid=view)
        _add(seen, "Viewpoint", "viewpoint.bcfv")
        files[f"{topic}/viewpoint.bcfv"] = _viewpoint(m, by_name[m.floor], view)
        if m.number in pictures:
            _add(seen, "Snapshot", "snapshot.png")
            files[f"{topic}/snapshot.png"] = pictures[m.number]
        files[f"{topic}/markup.bcf"] = _file(root)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(zipfile.ZipInfo(name, _TIME), data, zipfile.ZIP_DEFLATED)
    return out.getvalue()


# --- reading ---


class _Plain(ET.TreeBuilder):
    """Refuses a document type, which is where XML hides entities that grow or fetch a file."""

    def doctype(self, name, pubid, system):
        raise BcfError("This BCF file has a document type, which none needs.")


def _xml(data: bytes) -> ET.Element:
    try:
        return ET.fromstring(data, ET.XMLParser(target=_Plain()))
    except (ET.ParseError, LookupError, ValueError) as e:
        if isinstance(e, BcfError):
            raise
        raise BcfError(f"A part of this BCF file isn't XML: {e}.") from None


def _unpacked(data: bytes) -> dict[str, bytes]:
    """The XML files in a BCF file, by their names in it."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            wanted = [i for i in z.infolist()
                      if i.filename.lower().endswith((".bcf", ".bcfv", "bcf.version"))]  # fmt: skip
            if len(wanted) > 20 * MAX_TOPICS:
                raise BcfError("This BCF file has too many topics.")
            out, left = {}, MAX_BYTES
            for i in wanted:
                with z.open(i) as f:
                    out[i.filename.replace("\\", "/")] = got = f.read(left + 1)
                left -= len(got)
                if left < 0:
                    raise BcfError(f"This BCF file unpacks to over {MAX_BYTES:,} bytes.")
            return out
    except (zipfile.BadZipFile, zlib.error, EOFError, OSError, RuntimeError,
            NotImplementedError):  # fmt: skip
        raise BcfError("This isn't a BCF file, or it is damaged.") from None


def _text(of: ET.Element | None, tag: str) -> str:
    found = of.find(tag) if of is not None else None
    return "".join(found.itertext()).strip() if found is not None else ""


def _xyz(of: ET.Element, tag: str) -> tuple[float, float, float] | None:
    try:
        x, y, z = (float(_text(of.find(tag), v)) for v in "XYZ")
    except ValueError:
        return None
    # Beyond this there is no building, and a sum of them may not be a number.
    return (x, y, z) if all(abs(v) < 1e7 for v in (x, y, z)) else None


def _date(text: str) -> str:
    try:
        when = datetime.fromisoformat(text)
    except ValueError:
        return ""
    return (when if when.tzinfo else when.replace(tzinfo=UTC)).isoformat(timespec="seconds")


def _elements(floors: "Iterable[Layout]") -> dict[str, tuple[str, tuple[Point, ...]]]:
    """The floor and outline of each element of the model that is on a plan, by its IFC id."""
    out: dict[str, tuple[str, tuple[Point, ...]]] = {}
    for f in floors:
        found = [(s.source_id, tuple(s.outline)) for s in f.spaces]
        found += [(k.source_id, tuple(k.outline)) for k in f.floor.keepouts]
        for r in f.racks:
            x0, y0, x1, y1 = r.box_mm
            found.append((r.source_id, ((x0, y0), (x1, y0), (x1, y1), (x0, y1))))
        out |= {g: (f.floor.name, tuple(outline)) for i, outline in found if (g := _guid(i))}
    return out


def _seen_at(view: ET.Element, floors: "list[Layout]") -> tuple[str, Point] | None:
    """The floor a camera looks at, and where: a story is seen from less than its height above
    it, or from anywhere over it when the camera looks down."""
    camera = view.find("OrthogonalCamera")
    camera = camera if camera is not None else view.find("PerspectiveCamera")
    at = _xyz(camera, "CameraViewPoint") if camera is not None else None
    if camera is None or at is None:
        return None
    toward = _xyz(camera, "CameraDirection") or (0.0, 0.0, -1.0)
    x, y, z = (v * 1000 for v in at)
    # A section cut just above a floor says which one it is of, however high the camera is.
    planes = [(_xyz(c, "Location"), _xyz(c, "Direction")) for c in view.iter("ClippingPlane")]
    cuts = [p[2] * 1000 for p, d in planes if p and d and d[2] > 0.9]
    top = min([z, *cuts])
    under = [f for f in floors if f.floor.elevation_mm <= top]
    floor = under[-1] if under else floors[0]  # the lowest comes first
    if toward[2] < -0.1:
        far = (z - floor.floor.elevation_mm) / -toward[2]
        x, y = x + toward[0] * far, y + toward[1] * far
    x0, y0, x1, y1 = bounding_box(floor.floor.outline)
    return floor.floor.name, (min(max(x, x0), x1), min(max(-y, y0), y1))


def from_bcf(
    data: bytes | str | Path,
    sent: DesignMarkups,
    floors: "Iterable[Layout]",
    name: Callable[[str], str] = str,
    *,
    building: str = "",
    building_id: str = "",
    more: Mapping[str, tuple[str, tuple[Point, ...]]] | None = None,
) -> Answers:
    """What came back in a BCF file: what isn't in ``sent`` yet. Read into the design and asked
    again, the same file has nothing new. Topics that nobody here sent are new markups, so a file
    that starts from the other side is read too.

    Parameters
    ----------
    data
        The file's bytes or path, of version 2.1 or 3.0. What is in it is what somebody else wrote:
        show it, and don't act on it unasked.
    sent
        All the design's markups, whether they were in a file or not.
    floors
        The building's floors, as for ``to_bcf``.
    name
        What to call an author, from the name in the file: to tell somebody outside from a
        colleague of the same name.
    building
        The name of the building's file, for the new markups.
    building_id
        The id of the building's model, for the same.
    more
        Elements that the floors don't have, such as the furniture: the floor's name and the
        outline of each, by its IFC id.

    Returns
    -------
    Answers
        The replies and markups to add. A topic settled there gives a reply that says ``done``, and
        one opened again ``open``. A new markup is a cloud around the elements that its topic
        shows as chosen or, with none on a plan, a dot where its camera looks, or in the corner of
        the lowest floor when it has no camera either. Those whose title or description were
        changed are in ``reworded``. A topic that isn't in the file is not ``missing``: programs
        export those that somebody picks.

    Raises
    ------
    BcfError
        If the file can't be read, or there are no floors.
    """
    floors = sorted(floors, key=lambda f: f.floor.elevation_mm)
    if not floors:
        raise BcfError("There are no floors to put markups on.")
    data = Path(data).read_bytes() if isinstance(data, (str, Path)) else bytes(data)
    files = _unpacked(data)
    topics = [n for n in files if n.lower().endswith("/markup.bcf")]
    if not topics:
        raise BcfError("This BCF file has no topics.")
    if len(topics) > MAX_TOPICS:
        raise BcfError("This BCF file has too many topics.")
    known = {_topic_id(m): m for m in sent.markups if m.floor}
    places = _elements(floors) | dict(more or {})
    replies: list[tuple[int, MarkupReply]] = []
    new: list[DesignMarkup] = []
    reworded = []
    for path in sorted(topics):
        root = _xml(files[path])
        topic = root.find("Topic")
        if topic is None:
            continue
        guid = _known_id(topic.get("Guid", "")) or str(uuid5(_OURS, path))
        ours = known.get(guid)
        told = _comments(root, ours.replies if ours else (), guid, name)
        status = topic.get("TopicStatus", "").strip().lower()
        title, words = _text(topic, "Title"), _text(topic, "Description")
        begins = words.startswith(title.removesuffix("…"))
        comment = words if begins else "\n".join(filter(None, (title, words)))
        if ours:
            changed = _date(_text(topic, "ModifiedDate"))
            author = name(_text(topic, "ModifiedAuthor") or _text(topic, "CreationAuthor"))
            was = _STATUS[ours.status].lower()
            to: Status | None = None
            if status in _DONE and was not in _DONE:
                to = "done"
            elif status in _OPEN and was in _DONE and changed:
                to = "open"
            if to and _since(changed, ours):
                told.append(MarkupReply(author, topic.get("TopicStatus", ""), to, changed))
            replies += [(ours.number, r) for r in told]
            had = _describe(ours).split()
            if had not in (words.split(), comment.split()):
                reworded.append(ours.number)
            continue
        kind, floor, points = _place(root, path, files, floors, places)
        made = DesignMarkup(
            sent.last + len(new) + 1,
            kind,
            points,
            comment,
            name(_text(topic, "CreationAuthor")),
            replies=tuple(told),
            status="done" if status in _DONE else "open",
            date=_date(_text(topic, "CreationDate")),
            floor=floor,
            building=building,
            building_id=building_id,
            ref=guid,
        )
        known[guid] = made
        new.append(made)
    return Answers(tuple(replies), tuple(new), tuple(reworded))


def _since(changed: str, m: DesignMarkup) -> bool:
    """Whether a topic got its status after the markup here got its own, so that a file from
    before doesn't undo what was settled since."""
    had = [datetime.fromisoformat(d) for r in m.replies if r.status and (d := _date(r.date))]
    return not had or bool(changed and datetime.fromisoformat(changed) > max(had))


def _comments(
    root: ET.Element, had: Iterable[MarkupReply], topic: str, name: Callable[[str], str]
) -> list[MarkupReply]:
    """The comments of a topic that aren't among the replies there were."""
    had = tuple(had)
    ids = {_reply_id(topic, r) for r in had}
    out = []
    for c in root.iter("Comment"):
        text = _text(c, "Comment")
        if not text:
            continue  # the element of that name inside, or a viewpoint without words
        told = MarkupReply(name(_text(c, "Author")), text, "", _date(_text(c, "Date")))
        told = replace(told, ref=_known_id(c.get("Guid", "")) or _reply_id(topic, told))
        # Some programs give a comment another id when they save it.
        again = any((h.by, h.text) == (told.by, text) and _same_time(h.date, told.date)
                    for h in had)  # fmt: skip
        if told.ref not in ids and not again:
            out.append(told)
    return sorted(out, key=lambda r: r.date)


def _place(
    root: ET.Element,
    path: str,
    files: Mapping[str, bytes],
    floors: "list[Layout]",
    places: Mapping[str, tuple[str, tuple[Point, ...]]],
) -> tuple[Literal["cloud", "dot"], str, tuple[Point, ...]]:
    """Where a new topic goes: the kind of markup, its floor and its points."""
    folder = path.rsplit("/", 1)[0]
    named = [_text(v, "Viewpoint") for tag in ("Viewpoints", "ViewPoint") for v in root.iter(tag)]
    views = [_xml(files[f]) for n in named if n and (f := f"{folder}/{n}") in files]
    for view in views:
        chosen = view.find("Components/Selection")
        found = [places[g] for c in (chosen if chosen is not None else ())
                 if (g := c.get("IfcGuid", "")) in places]  # fmt: skip
        if found:
            floor = found[0][0]
            x0, y0, x1, y1 = bounding_box(p for f, o in found if f == floor for p in o)
            return "cloud", floor, ((x0 - _PAD_MM, y0 - _PAD_MM), (x1 + _PAD_MM, y1 + _PAD_MM))
    for view in views:
        if spot := _seen_at(view, floors):
            return "dot", spot[0], (spot[1],)
    x0, y0, *_ = bounding_box(floors[0].floor.outline)
    return "dot", floors[0].floor.name, ((x0, y0),)
