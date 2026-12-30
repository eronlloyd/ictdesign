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

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from typing import TYPE_CHECKING, Literal
from uuid import UUID, uuid5

from ..geometry.plan import bounding_box
from ..ifc.bcf import (
    Bcf,
    BcfError,
    Camera,
    ClippingPlane,
    Comment,
    Component,
    ModelFile,
    Point3,
    Topic,  # fmt: skip
    Viewpoint,
    dumps_bcf,
    known_guid,
    loads_bcf,
)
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
_CUT_MM = 2300.0  # above the floor: where the model is cut to look down into the rooms
_AROUND_MM = 4000.0  # the least that a camera shows
_PAD_MM = 150.0  # of a cloud around the elements of a new topic
_TITLE = 100
_GUID = re.compile(r"(?:^|:)([0-3][0-9A-Za-z_$]{21})$")
_STATUS = {"open": "Open", "waiting": "Waiting", "done": "Resolved", "closed": "Closed",
           "declined": "Closed"}  # fmt: skip
_DONE = ("resolved", "closed", "done", "completed", "fixed")
_OPEN = ("open", "reopened", "re-opened", "active", "new")


def _topic_id(m: DesignMarkup) -> str:
    return known_guid(m.ref) or str(
        uuid5(_OURS, f"{m.building_id or m.building}|{m.number}|{m.date}")
    )


def _reply_id(topic: str, r: MarkupReply) -> str:
    return known_guid(r.ref) or str(uuid5(UUID(topic), f"{r.date}|{r.text}"))


def _guid(part_id: str) -> str:
    """The IFC id in the id of a part, or ""."""
    found = _GUID.search(part_id)
    return found[1] if found else ""


# --- writing ---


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


def _spot(x: float, y: float, z: float) -> Point3:
    """A point as it is written: to a tenth of a millimeter."""
    return round(x, 4), round(y, 4), round(z, 4)


def _viewpoint(m: DesignMarkup, floor: "Layout", guid: str, picture: bytes) -> Viewpoint:
    """A camera over the markup, looking down with north up, and the elements it is about."""
    ids = dict.fromkeys(g for p in (*m.parts[:1], *m.tail[:1]) if (g := _guid(p.get("id", ""))))
    if m.kind == "count":
        ids |= dict.fromkeys(_guid(":".join(a.part)) for a in m.anchors if a)
        ids.pop("", None)
    x0, y0, x1, y1 = bounding_box(m.points_mm)
    x, y = (x0 + x1) / 2000, -(y0 + y1) / 2000
    up = floor.floor.elevation_mm
    cut = (up + min(_CUT_MM, floor.floor.ceiling_mm * 0.9)) / 1000
    path = [_spot(px / 1000, -py / 1000, cut) for px, py in _outline(m)[:200]]
    high = round(max(1.5 * (y1 - y0), x1 - x0, _AROUND_MM) / 1000, 3)
    return Viewpoint(
        Camera(_spot(x, y, cut + 10), (0, 0, -1), (0, 1, 0), height_m=high),
        tuple(map(Component, ids)),
        lines=tuple(pairwise(path)),
        planes=(ClippingPlane(_spot(x, y, cut), (0, 0, 1)),),  # to the side that is cut away
        snapshot=picture,
        guid=guid,
    )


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
    topics = []
    for m in markups:
        if m.floor not in by_name:
            raise BcfError(f"Markup {m.number} isn't on a floor of this building.")
        topic, when = _topic_id(m), _dated(m.date, date)
        view = str(uuid5(UUID(topic), "view"))
        seen = _viewpoint(m, by_name[m.floor], view, pictures.get(m.number, b""))
        told = (
            Comment(r.by or "ictdesign.dev", _dated(r.date, when), r.text, guid=_reply_id(topic, r))
            for r in m.replies
            if r.text
        )
        topics.append(
            Topic(
                _title(m),
                m.by or "ictdesign.dev",
                when,
                _describe(m),
                kind="Request",
                status=_STATUS[m.status],
                index=m.number,
                labels=(m.floor,),
                files=(ModelFile(m.building, project_guid=_guid(m.building_id)),),
                comments=tuple(told),
                viewpoints=(seen,),
                guid=topic,
            )
        )
    return dumps_bcf(Bcf(tuple(topics)), folders=False)


# --- reading ---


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


def _near(p: Point3) -> bool:
    """Whether a building can be there: a sum of what is beyond it may not be a number."""
    return all(abs(v) < 1e7 for v in p)


def _seen_at(view: Viewpoint, floors: "list[Layout]") -> tuple[str, Point] | None:
    """The floor a camera looks at, and where: a story is seen from less than its height above
    it, or from anywhere over it when the camera looks down."""
    camera = view.camera
    if camera is None or not _near(camera.at_m):
        return None
    toward = camera.direction if _near(camera.direction) else (0.0, 0.0, -1.0)
    x, y, z = (v * 1000 for v in camera.at_m)
    # A section cut just above a floor says which one it is of, however high the camera is.
    cuts = [p.at_m[2] * 1000 for p in view.planes
            if p.direction[2] > 0.9 and _near(p.at_m)]  # fmt: skip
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
    read = loads_bcf(data, pictures=False, max_bytes=MAX_BYTES, max_topics=MAX_TOPICS)
    known = {_topic_id(m): m for m in sent.markups if m.floor}
    places = _elements(floors) | dict(more or {})
    replies: list[tuple[int, MarkupReply]] = []
    new: list[DesignMarkup] = []
    reworded = []
    for topic in sorted(read.topics, key=lambda t: t.guid):
        guid = topic.guid
        ours = known.get(guid)
        told = _comments(topic, ours.replies if ours else (), name)
        status = topic.status.strip().lower()
        title, words = topic.title, topic.description
        begins = words.startswith(title.removesuffix("…"))
        comment = words if begins else "\n".join(filter(None, (title, words)))
        if ours:
            changed = _date(topic.modified_date)
            author = name(topic.modified_author or topic.author)
            was = _STATUS[ours.status].lower()
            to: Status | None = None
            if status in _DONE and was not in _DONE:
                to = "done"
            elif status in _OPEN and was in _DONE and changed:
                to = "open"
            if to and _since(changed, ours):
                told.append(MarkupReply(author, topic.status, to, changed))
            replies += [(ours.number, r) for r in told]
            had = _describe(ours).split()
            if had not in (words.split(), comment.split()):
                reworded.append(ours.number)
            continue
        kind, floor, points = _place(topic, floors, places)
        made = DesignMarkup(
            sent.last + len(new) + 1,
            kind,
            points,
            comment,
            name(topic.author),
            replies=tuple(told),
            status="done" if status in _DONE else "open",
            date=_date(topic.date),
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
    topic: Topic, had: Iterable[MarkupReply], name: Callable[[str], str]
) -> list[MarkupReply]:
    """The comments of a topic that aren't among the replies there were."""
    had = tuple(had)
    ids = {_reply_id(topic.guid, r) for r in had}
    out = []
    for c in topic.comments:
        if not c.text:
            continue  # a viewpoint without words
        told = MarkupReply(name(c.author), c.text, "", _date(c.date))
        told = replace(told, ref=c.guid or _reply_id(topic.guid, told))
        # Some programs give a comment another id when they save it.
        again = any((h.by, h.text) == (told.by, c.text) and _same_time(h.date, told.date)
                    for h in had)  # fmt: skip
        if told.ref not in ids and not again:
            out.append(told)
    return sorted(out, key=lambda r: r.date)


def _place(
    topic: Topic, floors: "list[Layout]", places: Mapping[str, tuple[str, tuple[Point, ...]]]
) -> tuple[Literal["cloud", "dot"], str, tuple[Point, ...]]:
    """Where a new topic goes: the kind of markup, its floor and its points."""
    for view in topic.viewpoints:
        found = [places[c.ifc_guid] for c in view.selection if c.ifc_guid in places]
        if found:
            floor = found[0][0]
            x0, y0, x1, y1 = bounding_box(p for f, o in found if f == floor for p in o)
            return "cloud", floor, ((x0 - _PAD_MM, y0 - _PAD_MM), (x1 + _PAD_MM, y1 + _PAD_MM))
    for view in topic.viewpoints:
        if spot := _seen_at(view, floors):
            return "dot", spot[0], (spot[1],)
    x0, y0, *_ = bounding_box(floors[0].floor.outline)
    return "dot", floors[0].floor.name, ((x0, y0),)
