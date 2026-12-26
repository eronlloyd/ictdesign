"""Markups on a building's floors as BCF: out, and what comes back."""

import io
import zipfile
from dataclasses import replace

import pytest

from ictdesign.markups import bcf
from ictdesign.markups.bcf import BcfError, from_bcf, to_bcf
from ictdesign.markups.design import DesignMarkup, DesignMarkups, MarkupReply
from ictdesign.spaces.floor import Floor, Keepout, Layout, Space, rect

ROOM, WALL = "18mL$dM2nJQvNRlvTSmj8S", "2O2Fr$t4X7Zf8NOew3FNr2"
REF = "0b9ec1a5-0000-4000-8000-000000000001"  # an id that another program gave
WHEN = "2027-01-04T09:00:00+00:00"


def _floors():
    out = []
    for n, up in ((1, 0.0), (2, 4000.0)):
        f = Layout(Floor(f"Level {n}", rect(0, 0, 20000, 12000), elevation_mm=up))
        out.append(f)
    out[1].spaces.append(Space("work-area", "201", rect(0, 0, 8000, 6000), source_id=f"ifc:{ROOM}"))
    wall = Keepout("wall", rect(8000, 0, 200, 6000), "W1", source_id=f"ifc:{WALL}")
    out[1].floor.keepouts.append(wall)
    return out


FLOORS = _floors()


def _markup(number=1, kind="cloud", points=((0, 0), (8000, 6000)), **more):
    look = {"comment": "Move this wall", "by": "Ana", "floor": "Level 2", "building": "a.ifc",
            "date": WHEN, "parts": ({"kind": "room", "id": f"ifc:{ROOM}"},)}  # fmt: skip
    return DesignMarkup(number, kind, points, **look | more)


def test_an_angle_and_a_cloud_with_its_words_are_issues_too():
    angle = _markup(1, "angle", ((1000, 0), (0, 0), (1000, 1000)), comment="Square?")
    cloud = _markup(2, "cloud-callout", ((0, 0), (8000, 6000), (10000, 1000)))
    z = zipfile.ZipFile(io.BytesIO(to_bcf([angle, cloud], FLOORS)))
    text = b"".join(z.read(n) for n in z.namelist() if n.endswith("markup.bcf"))
    assert "<Title>45.0°</Title>".encode() in text and b"Move this wall" in text


def _edit(data, *changes, part="markup.bcf"):
    """The file with text in one kind of its parts replaced, as another program saves it."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as z, zipfile.ZipFile(out, "w") as to:
        for name in z.namelist():
            text = z.read(name)
            for was, now in changes if name.endswith(part) else ():
                assert was.encode() in text
                text = text.replace(was.encode(), now.encode())
            to.writestr(name, text)
    return out.getvalue()


def _zip(**files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, text in files.items():
            z.writestr(name.replace("__", "/").replace("_", "."), text)
    return out.getvalue()


def _read(data, *sent, **more):
    return from_bcf(data, DesignMarkups(sent), FLOORS, **more)


def test_a_markup_goes_out_with_its_words_place_and_elements():
    m = _markup(replies=(MarkupReply("Bo", "Why?", "waiting", WHEN), MarkupReply("Bo", "", "open")))
    data = to_bcf([m], FLOORS, snapshots={1: b"png", 9: b"other"})
    assert data == to_bcf([m], FLOORS, snapshots={1: b"png"})
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        parts = {n.rpartition("/")[2]: z.read(n).decode() for n in z.namelist()}
    assert set(parts) == {"bcf.version", "markup.bcf", "viewpoint.bcfv", "snapshot.png"}
    assert "<Title>Move this wall</Title>" in parts["markup.bcf"]
    assert parts["markup.bcf"].count("<Comment Guid") == 1  # a change of status has no words
    view = "".join(parts["viewpoint.bcfv"].split())
    assert f'IfcGuid="{ROOM}"' in view
    # The middle of the room, with y up as in the model, above a cut 2.3 m over the floor.
    assert "<CameraViewPoint><X>4.0000</X><Y>-3.0000</Y><Z>16.3000</Z>" in view.replace("\n", "")
    assert "<Location><X>4.0000</X><Y>-3.0000</Y><Z>6.3000</Z>" in view


@pytest.mark.parametrize(
    ("kind", "points", "title"),
    [
        ("dimension", ((0, 0), (3000, 0)), "118 1/8 in"),
        ("count", ((0, 0), (900, 0), (1800, 0)), "3 counted"),
        ("polygon", ((0, 0), (900, 0), (900, 900)), "Polygon on Level 2"),
        ("dot", ((5, 5),), "Dot on Level 2"),
    ],
)
def test_a_markup_without_words_has_a_title(kind, points, title):
    data = to_bcf([_markup(kind=kind, points=points, comment="")], FLOORS)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        text = next(z.read(n).decode() for n in z.namelist() if n.endswith("markup.bcf"))
    assert f"<Title>{title}" in text


def test_what_cannot_go_out_says_why():
    with pytest.raises(BcfError, match="isn't on a floor"):
        to_bcf([_markup(floor="")], FLOORS)
    with pytest.raises(BcfError, match="more than one building"):
        to_bcf([_markup(), _markup(2, building="b.ifc")], FLOORS)


def test_its_own_file_has_nothing_new():
    m = _markup(comment="Ünï <b>\x07 & a line\nand another", replies=(MarkupReply("Bo", "Why?"),))
    clean = replace(m, comment=m.comment.replace("\x07", ""))
    assert not any((f := _read(to_bcf([m], FLOORS), clean)).replies + f.new + f.reworded)


def test_a_reply_and_a_settled_issue_come_back_once():
    m = _markup()
    data = _edit(to_bcf([m], FLOORS), ('TopicStatus="Open"', 'TopicStatus="Closed"'),
                 ("</CreationAuthor>", "</CreationAuthor><ModifiedDate>2027-01-05T09:00:00Z"
                  "</ModifiedDate><ModifiedAuthor>Lee</ModifiedAuthor>"),
                 ("<Viewpoints", '<Comment Guid="' + REF.upper() + '"><Date>'
                  "2027-01-05T08:00:00Z</Date><Author>Lee</Author><Comment>Moved</Comment>"
                  "</Comment><Viewpoints"))  # fmt: skip
    found = _read(data, m, name=lambda n: f"{n} (BCF)")
    assert found.replies == (
        (1, MarkupReply("Lee (BCF)", "Moved", "", "2027-01-05T08:00:00+00:00", REF)),
        (1, MarkupReply("Lee (BCF)", "Closed", "done", "2027-01-05T09:00:00+00:00")),
    )
    heard = replace(m, status="done", replies=tuple(r for _, r in found.replies))
    assert _read(data, heard, name=lambda n: f"{n} (BCF)").replies == ()
    again = MarkupReply("Ana", "Not yet", "open", "2027-01-06T09:00:00+00:00")
    reopened = replace(heard, status="open", replies=(*heard.replies, again))
    assert _read(data, reopened, name=lambda n: f"{n} (BCF)").replies == ()


def test_an_old_file_does_not_open_what_was_settled_since():
    m = _markup()
    data = to_bcf([m], FLOORS)
    settled = replace(m, status="done", replies=(MarkupReply("claude", "", "done", WHEN),))
    assert _read(data, settled).replies == ()
    later = _edit(data, ("</CreationAuthor>", "</CreationAuthor><ModifiedDate>2027-02-01T09:00:00Z"
                         "</ModifiedDate>"))  # fmt: skip
    assert [r.status for _, r in _read(later, settled).replies] == ["open"]


def test_changed_words_are_told_and_not_taken():
    m = _markup()
    data = _edit(to_bcf([m], FLOORS), ("Move this wall</Desc", "Remove it</Desc"))
    assert (found := _read(data, m)).reworded == (1,)
    assert not found.replies
    assert not found.new


def test_an_issue_from_the_other_side_goes_around_its_elements():
    data = to_bcf([_markup()], FLOORS)
    (new,) = _read(data, building="b.ifc", building_id=ROOM).new
    assert (new.number, new.kind, new.floor, new.by) == (1, "cloud", "Level 2", "Ana")
    assert new.points_mm == ((-150, -150), (8150, 6150))
    assert (new.building, new.building_id, new.date) == ("b.ifc", ROOM, WHEN)
    assert _read(data, new).new == ()
    more = {ROOM: ("Level 1", rect(0, 0, 1000, 1000))}
    assert _read(data, more=more).new[0].floor == "Level 1"


V3 = """<Markup><Header><Files><File IsExternal="true"/></Files></Header>
<Topic Guid="0B9EC1A5-0000-4000-8000-000000000001" ServerAssignedId="7" TopicType="Clash"
 TopicStatus="Active"><Title>Duct here</Title><Labels><Label>MEP</Label></Labels>
<CreationDate>2027-01-04T09:00:00Z</CreationDate><CreationAuthor>lee@example.com</CreationAuthor>
<Description>Tray clashes</Description>
<Comments><Comment Guid="0b9ec1a5-0000-4000-8000-000000000002"><Date>2027-01-04T10:00:00Z</Date>
<Author>Kim</Author><Comment>Agreed</Comment><Viewpoint Guid="a"/></Comment>
<Comment Guid="0b9ec1a5-0000-4000-8000-000000000003"><Date>2027-01-04T10:00:00Z</Date>
<Author>Kim</Author><Viewpoint Guid="a"/></Comment></Comments>
<Viewpoints><ViewPoint Guid="a"><Viewpoint>v.bcfv</Viewpoint></ViewPoint></Viewpoints>
</Topic></Markup>"""


def _view(at, toward, chosen="", more=""):
    def xyz(tag, v):
        return f"<{tag}><X>{v[0]}</X><Y>{v[1]}</Y><Z>{v[2]}</Z></{tag}>"

    return (f'<VisualizationInfo Guid="a"><Components><Selection>{chosen}</Selection></Components>'
            f"<PerspectiveCamera>{xyz('CameraViewPoint', at)}{xyz('CameraDirection', toward)}"
            f"</PerspectiveCamera>{more}</VisualizationInfo>")  # fmt: skip


def test_version_3_is_read():
    view = _view((1, -1, 5), (1, 0, 0), f'<Component IfcGuid="{WALL}"/>')
    (new,) = _read(_zip(a__markup_bcf=V3, a__v_bcfv=view)).new
    assert (new.kind, new.floor, new.status) == ("cloud", "Level 2", "open")
    assert new.points_mm == ((7850, -150), (8350, 6150))
    assert new.comment == "Duct here\nTray clashes"
    assert [(r.by, r.text) for r in new.replies] == [("Kim", "Agreed")]


@pytest.mark.parametrize(
    ("at", "toward", "floor", "point"),
    [
        ((3, -2, 5.6), (1, 0, 0), "Level 2", (3000, 2000)),  # standing in it
        ((3, -2, 1.6), (1, 0, 0), "Level 1", (3000, 2000)),
        ((3, -2, 9), (1, 0, -1), "Level 2", (8000, 2000)),  # from above, to where it points
        ((3, -2, 9), (0, 0, -1), "Level 2", (3000, 2000)),
        ((90, 50, -3), (0, 1, 0), "Level 1", (20000, 0)),  # outside: at the edge
    ],
)
def test_an_issue_on_nothing_we_know_is_a_dot_where_its_camera_looks(at, toward, floor, point):
    view = _view(at, toward, '<Component IfcGuid="0000000000000000000000"/>')
    (new,) = _read(_zip(a__markup_bcf=V3, a__v_bcfv=view)).new
    assert (new.kind, new.floor, new.points_mm) == ("dot", floor, (point,))


def test_a_cut_says_which_floor_a_camera_over_the_building_looks_at():
    cut = ("<ClippingPlanes><ClippingPlane><Location><X>0</X><Y>0</Y><Z>2</Z></Location>"
           "<Direction><X>0</X><Y>0</Y><Z>1</Z></Direction></ClippingPlane>"
           "</ClippingPlanes>")  # fmt: skip
    view = _view((3, -2, 50), (0, 0, -1), "", cut)
    (new,) = _read(_zip(a__markup_bcf=V3, a__v_bcfv=view)).new
    assert new.floor == "Level 1"


@pytest.mark.parametrize("view", [None, _view(("x", 0, 0), (0, 0, 0)),
                                  _view(("nan", 0, 0), (0, 0, 0))])  # fmt: skip
def test_an_issue_with_no_place_goes_in_a_corner(view):
    files = {"a__markup_bcf": V3} | ({"a__v_bcfv": view} if view else {})
    (new,) = _read(_zip(**files)).new
    assert (new.kind, new.floor, new.points_mm) == ("dot", "Level 1", ((0, 0),))


def test_their_issue_keeps_its_id_when_it_goes_back_to_them():
    (new,) = _read(_zip(a__markup_bcf=V3)).new
    assert (new.ref, new.replies[0].ref[-1]) == (REF, "2")
    told = MarkupReply("Ana", "It moved", "done", WHEN)
    answered = replace(new, comment="Duct here", status="done", replies=(*new.replies, told))
    back = to_bcf([answered], FLOORS)
    names = zipfile.ZipFile(io.BytesIO(back)).namelist()
    assert f"{REF}/markup.bcf" in names
    assert _read(back, answered).replies == ()
    # Read again, their first file knows it, and tells that the words are no longer the same.
    first = _read(_zip(a__markup_bcf=V3), answered)
    assert (first.new, first.replies, first.reworded) == ((), (), (1,))
    assert _read(_zip(a__markup_bcf=V3), new).reworded == ()


BOMB = '<!DOCTYPE a [<!ENTITY b "bbbb"><!ENTITY c "&b;&b;">]><Markup>&c;</Markup>'


@pytest.mark.parametrize(
    ("data", "why"),
    [
        (b"no", "isn't a BCF file"),
        (_zip(bcf_version="<Version/>"), "no topics"),
        (_zip(a__markup_bcf="<Markup>"), "isn't XML"),
        (_zip(a__markup_bcf=BOMB), "document type"),
    ],
)
def test_a_bad_file_says_so(data, why):
    with pytest.raises(BcfError, match=why):
        _read(data)


def test_a_file_that_unpacks_to_too_much_is_refused(monkeypatch):
    monkeypatch.setattr(bcf, "MAX_BYTES", 100)
    with pytest.raises(BcfError, match="unpacks to over"):
        _read(_zip(a__markup_bcf=V3))
    monkeypatch.setattr(bcf, "MAX_TOPICS", 0)
    with pytest.raises(BcfError, match="too many"):
        _read(_zip(a__markup_bcf=V3))
