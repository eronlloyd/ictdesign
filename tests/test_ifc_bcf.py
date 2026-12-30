"""BCF files: written in 2.1 and 3.0, and read from any program (``ifc.bcf``)."""

import io
import zipfile
from dataclasses import replace

import pytest

from ictdesign.ifc.bcf import (
    Bcf,
    BcfError,
    Bitmap,
    Camera,
    ClippingPlane,
    Comment,
    Component,
    Document,
    ModelFile,
    Snippet,
    Topic,
    Viewpoint,
    dumps_bcf,
    loads_bcf,  # fmt: skip
    read_bcf,
    write_bcf,
)

WALL = Component("18mL$dM2nJQvNRlvTSmj8S", "Revit", "31415")
DOOR = Component("2O2Fr$t4X7Zf8NOew3FNr2")
WHEN = "2027-01-04T09:00:00+00:00"
PNG, JPG = b"\x89PNG picture", b"\xff\xd8 picture"
AT, DOWN, NORTH = (1.0, 2.0, 3.25), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0)


def _id(n):
    return f"0b9ec1a5-0000-4000-8000-{n:012d}"


LOOK = Viewpoint(
    Camera(AT, DOWN, NORTH, height_m=6.5),
    selection=(WALL,),
    shown=False,
    exceptions=(WALL, DOOR),
    spaces_shown=True,
    openings_shown=True,
    coloring=(("FF8800", (WALL,)), ("80FF8800", (DOOR,))),
    lines=((AT, NORTH),),
    planes=(ClippingPlane(AT, DOWN),),
    bitmaps=(Bitmap(PNG, AT, DOWN, NORTH, 2.0),),
    snapshot=PNG,
    index=1,
    guid=_id(1),
)
FULL = Topic(
    "No busbar", "ana@example.com", WHEN, "Add one", priority="High", labels=("Bonding", "TR"),
    assigned_to="lee@example.com", due_date="2027-02-01T00:00:00+00:00", stage="Design", index=3,
    modified_author="kim@example.com", modified_date="2027-01-05T09:00:00+00:00",
    links=("https://example.com/1", "https://example.com/2"),
    files=(ModelFile("a.ifc", WHEN, "https://example.com/a.ifc", WALL.ifc_guid, DOOR.ifc_guid),),
    documents=(Document("Standard", "https://example.com/s.pdf", guid=_id(5)),
               Document("Plan", "", "plan 1.pdf", b"%PDF", _id(6))),
    snippet=Snippet(".ifc", "https://example.com/ifc.xsd", "", "part.ifc", b"ISO-10303-21"),
    related=(_id(7),),
    comments=(Comment("lee@example.com", WHEN, "Where?", _id(1), "lee@example.com", WHEN, _id(2)),),
    viewpoints=(LOOK, Viewpoint(Camera(AT, DOWN, NORTH, field_of_view_deg=60.0), snapshot=JPG,
                                guid=_id(3))),
    guid=_id(0),
)  # fmt: skip


def _names(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return z.namelist()


def _zip(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    return out.getvalue()


@pytest.mark.parametrize("version", ["2.1", "3.0"])
def test_everything_comes_back(version):
    data = dumps_bcf(Bcf((FULL,), "Office", _id(9)), version)
    assert data == dumps_bcf(Bcf((FULL,), "Office", _id(9)), version)
    back = loads_bcf(data)
    assert (back.version, back.project_name, back.project_id) == (version, "Office", _id(9))
    assert back.topics == (FULL,)


def test_a_file_on_disk(tmp_path):
    write_bcf(Bcf((FULL,)), tmp_path / "a.bcf")
    assert read_bcf(tmp_path / "a.bcf").topics == (FULL,)
    light = read_bcf(tmp_path / "a.bcf", pictures=False).topics[0]
    assert (light.viewpoints[0].snapshot, light.documents[1].data) == (b"", b"")
    with pytest.raises(BcfError, match="Cannot read"):
        read_bcf(tmp_path / "b.bcf")


def test_what_only_version_3_holds():
    look = replace(LOOK, camera=replace(LOOK.camera, aspect_ratio=1.5))
    whole = Bcf((replace(FULL, server_id="7", viewpoints=(look,)),), choices=(("Users", ("bo",)),))
    back = loads_bcf(dumps_bcf(whole, "3.0"))
    assert back.topics == whole.topics
    assert dict(back.choices)["Users"][:2] == ("bo", "ana@example.com")
    assert dict(back.choices)["TopicLabels"] == ("Bonding", "TR")
    old = loads_bcf(dumps_bcf(whole, "2.1"))
    assert (old.topics[0].server_id, old.topics[0].viewpoints[0].camera.aspect_ratio) == ("", 1.0)
    assert old.choices == ()


def test_the_names_in_the_zip():
    assert _names(dumps_bcf(Bcf((FULL,)))) == [
        "bcf.version", f"{_id(0)}/", *(f"{_id(0)}/{n}" for n in (
            "part.ifc", "plan 1.pdf", "bitmap-1.png", "viewpoint.bcfv", "snapshot.png",
            "viewpoint-2.bcfv", "snapshot-2.jpg", "markup.bcf"))]  # fmt: skip
    assert f"{_id(0)}/" not in _names(dumps_bcf(Bcf((FULL,)), folders=False))
    new = _names(dumps_bcf(Bcf((FULL,)), "3.0"))
    assert {"extensions.xml", "documents.xml"} < set(new)
    assert sum(n.startswith("documents/") for n in new) == 1


def test_a_topic_keeps_the_id_it_is_given_by_its_words():
    plain = Topic("No busbar", "ana", WHEN)
    first, again = (loads_bcf(dumps_bcf(Bcf((plain,)))).topics[0].guid for _ in range(2))
    other = loads_bcf(dumps_bcf(Bcf((replace(plain, title="No light"),)))).topics[0].guid
    assert first == again != other


def test_a_document_cannot_leave_its_folder_and_two_can_have_one_name():
    papers = tuple(Document(name="../../x/plan.pdf", data=d) for d in (b"one", b"two"))
    data = dumps_bcf(Bcf((Topic("T", "ana", WHEN, documents=papers, guid=_id(0)),)))
    assert {f"{_id(0)}/plan.pdf", f"{_id(0)}/plan-2.pdf"} < set(_names(data))
    assert [d.data for d in loads_bcf(data).topics[0].documents] == [b"one", b"two"]


@pytest.mark.parametrize(
    ("topic", "why"),
    [
        (Topic("", "ana", WHEN), "no title"),
        (Topic("T", "", WHEN), "no author"),
        (Topic("T", "ana", ""), "no date"),
        (Topic("T", "ana", WHEN, comments=(Comment("", WHEN, "Hi"),)), "author and a date"),
        (Topic("T", "ana", WHEN, related=("T-1",)), "guid of a topic"),
        (Topic("T", "ana", WHEN, viewpoints=(Viewpoint(selection=(Component("W1"),)),)), "'W1'"),
        (Topic("T", "ana", WHEN, viewpoints=(Viewpoint(coloring=(("red", ()),)),)), "'red'"),
        (Topic("T", "ana", WHEN, viewpoints=(Viewpoint(Camera(AT, DOWN)),)), "one of the two"),
        (Topic("T", "ana", WHEN, viewpoints=(
            Viewpoint(Camera((float("nan"), 0, 0), DOWN, height_m=1)),)), "isn't a number"),
        (Topic("T", "ana", WHEN, files=(ModelFile("a", project_guid="x"),)), "GlobalId"),
    ],
)  # fmt: skip
def test_what_cannot_be_written_says_why(topic, why):
    with pytest.raises(BcfError, match=why):
        dumps_bcf(Bcf((topic,)))


def test_other_refusals():
    with pytest.raises(BcfError, match="Two topics"):
        dumps_bcf(Bcf((FULL, FULL)))
    with pytest.raises(BcfError, match="needs a camera"):
        dumps_bcf(Bcf((Topic("T", "ana", WHEN, viewpoints=(Viewpoint(),)),)), "3.0")
    with pytest.raises(BcfError, match="no list Colors"):
        dumps_bcf(Bcf((FULL,), choices=(("Colors", ("red",)),)), "3.0")
    with pytest.raises(BcfError, match=r"2\.0 can't be written"):
        dumps_bcf(Bcf((FULL,)), "2.0")


# How version 2.0 said it: lists without an element around each, and one list of components.
OLD = f"""<Markup><Topic Guid="{_id(0)}"><Title>Old</Title>
<DocumentReferences isExternal="true"><ReferencedDocument>https://example.com</ReferencedDocument>
</DocumentReferences><RelatedTopics Guid="{_id(7)}"/></Topic>
<Comment Guid="{_id(2)}"><VerbalStatus>Open</VerbalStatus><Date>{WHEN}</Date><Author>ana</Author>
<Comment>Hi</Comment></Comment></Markup>"""


def _old_view(components):
    return (f"<VisualizationInfo><Components>{components}</Components><Bitmaps><Bitmap>PNG</Bitmap>"
            "<Reference>b.png</Reference>"
            + "".join(f"<{t}><X>0</X><Y>0</Y><Z>1</Z></{t}>" for t in ("Location", "Normal", "Up"))
            + "<Height>2</Height></Bitmaps></VisualizationInfo>")  # fmt: skip


@pytest.mark.parametrize(
    ("said", "shown", "exceptions", "selected"),
    [
        ('Visible="false"', True, 1, 0),  # this one is hidden, and the rest shows
        ('Visible="true"', False, 1, 0),  # only this one shows
        ('Selected="true"', True, 0, 1),
        ('Selected="true" Visible="true"', False, 1, 1),
    ],
)
def test_version_2_0_is_read(said, shown, exceptions, selected):
    part = f'<Component IfcGuid="{DOOR.ifc_guid}" Color="FF00FF00" {said}/>'
    (t,) = loads_bcf(_zip({"a/markup.bcf": OLD, "a/viewpoint.bcfv": _old_view(part),
                           "a/snapshot.png": PNG, "a/b.png": PNG})).topics  # fmt: skip
    assert (t.documents[0].url, t.related) == ("https://example.com", (_id(7),))
    assert t.comments == (Comment("ana", WHEN, "Hi", guid=_id(2)),)
    (v,) = t.viewpoints
    assert (v.shown, len(v.exceptions), len(v.selection)) == (shown, exceptions, selected)
    assert v.coloring == (("FF00FF00", (DOOR,)),)
    assert (v.snapshot, v.bitmaps[0].data, v.bitmaps[0].height_m) == (PNG, PNG, 2.0)


def test_a_file_with_the_wrong_things_in_it_is_still_read():
    text = f"""<Markup><Topic Guid="none"><Title>T</Title><Index>many</Index>
<Labels/><RelatedTopics/></Topic><Viewpoints Guid="{_id(1)}"><Viewpoint>gone.bcfv</Viewpoint>
<Snapshot>../../../etc/passwd</Snapshot></Viewpoints></Markup>"""
    (t,) = loads_bcf(_zip({"a\\markup.bcf": text})).topics
    assert (t.title, t.index, t.labels, t.related) == ("T", None, (), ())
    assert t.viewpoints == (Viewpoint(guid=_id(1)),)
    assert t.guid


@pytest.mark.parametrize(
    ("data", "why"),
    [
        (b"no", "isn't a BCF file"),
        (_zip({"bcf.version": "<Version/>"}), "no topics"),
        (_zip({"a/markup.bcf": "<Markup>"}), "isn't XML"),
        (_zip({"a/markup.bcf": "<!DOCTYPE a><Markup/>"}), "document type"),
    ],
)
def test_a_bad_file_says_so(data, why):
    with pytest.raises(BcfError, match=why):
        loads_bcf(data)


def test_a_file_that_is_too_big_is_refused():
    data = dumps_bcf(Bcf((FULL,)))
    with pytest.raises(BcfError, match="unpacks to over"):
        loads_bcf(data, max_bytes=100)
    with pytest.raises(BcfError, match="too many"):
        loads_bcf(data, max_topics=0)
