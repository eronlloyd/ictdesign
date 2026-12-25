"""The part map: where every part landed on a sheet, embedded in the PDF and read back, and
markups tied to the parts and views they are about (#444 phase 2, #717 phase 1)."""

import io

import pytest

from ictdesign.draw import Drawing, Group, Meta, Rect, Text
from ictdesign.draw.partmap import (
    FILE_NAME,
    PIECE,
    Page,
    PartMap,
    PartMapError,
    View,
    page_map,
    part_map,
)
from ictdesign.draw.sheets import Project, Sheet, SheetSet
from ictdesign.draw.sheets import View as SheetView

pypdf = pytest.importorskip("pypdf")
pytest.importorskip("reportlab")

from ictdesign.draw.pdf import pdf_pages  # noqa: E402 (needs reportlab)
from ictdesign.markups import (  # noqa: E402 (needs pypdf)
    add_markup,
    locate,
    read_markups,
    read_part_map,
)


def _sheet(number: str = "T-101") -> Drawing:
    d = Drawing(view=(0, 0, 420, 297), anchor=number, title=f"{number} Plan")
    d.add(
        Rect(40, 45, 40, 20, meta=Meta(id="rack-A01", kind="rack")),
        Rect(100, 45, 40, 20, meta=Meta(id="rack-A02", kind="rack")),
        Group(
            (Rect(30, 80, 100, 8), Rect(130, 80, 100, 8)),
            title="Tray",
            meta=Meta(id="tray-1", kind="tray"),
        ),  # fmt: skip
        Text(300, 280, "T-101", 6),
    )
    return d


def test_parts_and_their_boxes_on_the_sheet():
    page = page_map(_sheet())
    assert page.sheet == "T-101" and page.size_mm == (420.0, 297.0)
    assert [(p.id, p.kind, p.box_mm) for p in page.parts] == [
        ("rack-A01", "rack", (40.0, 45.0, 40.0, 20.0)),
        ("rack-A02", "rack", (100.0, 45.0, 40.0, 20.0)),
        ("tray-1", "tray", (30.0, 80.0, 200.0, 8.0)),  # both pieces of the group, merged
    ]
    assert page.part("tray-1").title == "Tray"


def test_a_part_drawn_in_pieces_is_one_box_and_inches_become_mm():
    d = Drawing(view=(0, 0, 10, 10), units="in")
    d.add(Rect(1, 1, 1, 0.5, meta=Meta(id="c-1", kind="conduit")),
          Rect(2, 1, 0.5, 2, meta=Meta(id="c-1", kind="conduit")))  # fmt: skip
    [p] = page_map(d).parts
    assert p.box_mm == (25.4, 25.4, 38.1, 50.8)  # by hand: 1 to 2.5 in across, 1 to 3 in down


def test_parts_fall_in_the_view_their_middle_is_in():
    view = View("1", (30, 40, 120, 30), "1:50", 50.0, (0.02, 0, 0, 0.02, 30, 40))
    page = page_map(_sheet(), views=[view])
    assert {p.id: p.view for p in page.parts} == {"rack-A01": "1", "rack-A02": "1", "tray-1": ""}


def test_to_model_inverts_the_view_transform():
    # A 1:50 plan whose origin sits at (30, 40) on the sheet: 20 mm right and 10 mm down on
    # paper is 1000 mm and 500 mm in the plan.
    view = View("1", (30, 40, 120, 30), "1:50", 50.0, (0.02, 0, 0, 0.02, 30, 40))
    assert view.to_model(50, 50) == (1000.0, 500.0)


def test_json_round_trip_and_refusals():
    pm = part_map([_sheet()])
    assert PartMap.from_json(pm.to_json()) == pm
    assert pm.to_json() == part_map([_sheet()]).to_json()
    with pytest.raises(PartMapError):
        PartMap.from_json('{"format": "something-else"}')
    with pytest.raises(PartMapError):
        PartMap.from_json('{"format": "ictdesign-part-map", "version": 99}')


def test_pdf_embeds_the_map_twice_and_keeps_its_bytes_without_one():
    d = _sheet()
    plain = pdf_pages([d], invariant=True)
    assert plain == pdf_pages([d], invariant=True, part_map=False)
    mapped = pdf_pages([d], invariant=True, part_map=True)
    assert mapped == pdf_pages([d], invariant=True, part_map=True)  # same bytes every time
    reader = pypdf.PdfReader(io.BytesIO(mapped))
    assert list(reader.attachments) == [FILE_NAME]
    entry = reader.pages[0]["/PieceInfo"]["/" + PIECE]
    assert PartMap.from_json(entry["/Private"].get_object().get_data()).pages[0].sheet == "T-101"
    assert read_part_map(mapped) == part_map([d])
    assert read_part_map(plain) is None


def test_the_map_is_read_from_the_pages_when_the_embedded_file_is_gone():
    mapped = pdf_pages([_sheet(), _sheet("T-102")], invariant=True, part_map=True)
    writer = pypdf.PdfWriter(clone_from=pypdf.PdfReader(io.BytesIO(mapped)))
    del writer._root_object["/Names"]
    out = io.BytesIO()
    writer.write(out)
    pm = read_part_map(out.getvalue())
    assert [p.index for p in pm.pages] == [0, 1]
    assert pm.pages[1].part("rack-A02").box_mm == (100.0, 45.0, 40.0, 20.0)


def test_the_map_survives_adding_markups():
    mapped = pdf_pages([_sheet()], invariant=True, part_map=True)
    marked = add_markup(mapped, 0, kind="cloud", box_mm=(35, 40, 50, 30), text="Check A01")
    assert read_part_map(marked) == part_map([_sheet()])


def _marked(**kw) -> tuple:
    pdf = add_markup(pdf_pages([_sheet()], invariant=True, part_map=True), 0, **kw)
    return locate(read_markups(pdf)[0], read_part_map(pdf))


def test_locate_ranks_what_a_cloud_covers():
    spot = _marked(kind="cloud", box_mm=(35, 40, 50, 30), text="Needs clearance in front")
    assert spot.sheet == "T-101" and spot.part == "rack-A01"
    assert spot.parts == (("rack-A01", 1.0),)


def test_locate_finds_a_part_by_name_alone():
    spot = _marked(kind="text", box_mm=(300, 200, 40, 10), text="Rack A02 is mislabeled")
    assert spot.parts == (("rack-A02", 0.8),)


def test_locate_with_no_map_knows_only_the_sheet():
    pdf = add_markup(pdf_pages([_sheet()], invariant=True), 0, kind="cloud",
                     box_mm=(35, 40, 50, 30))  # fmt: skip
    spot = locate(read_markups(pdf)[0], read_part_map(pdf))
    assert spot.parts == () and spot.view is None


def _plan() -> Drawing:
    d = Drawing(stroke=10.0, font=150.0)
    d.add(Rect(0, 0, 20000, 12000, stroke="#000", width=50.0),
          Rect(4000, 3000, 600, 1070, meta=Meta(id="rack-A01", kind="rack")))  # fmt: skip
    return d


def test_sheet_set_map_has_views_and_a_markup_maps_back_to_the_plan():
    ss = SheetSet(Project("Example", stamps=()), [], "ARCH D", cover=False, index_number="")
    ss.sheets.append(Sheet("T-101", "Plan", [SheetView(_plan(), ss.split()[0], "1:50", "Plan",
                                                         "1")]))  # fmt: skip
    pm = ss.part_map()
    page = next(p for p in pm.pages if p.sheet == "T-101")
    [view] = page.views
    assert (view.number, view.scale, view.ratio) == ("1", "1:50", 50.0)
    rack = page.part("rack-A01")
    assert rack.view == "1"
    assert rack.box_mm[2:] == pytest.approx((12.0, 21.4))  # 600 x 1070 mm at 1:50
    assert view.to_model(rack.box_mm[0], rack.box_mm[1]) == pytest.approx((4000, 3000), abs=0.1)
    pdf = ss.pdf()
    assert read_part_map(pdf) == pm
    i = page.index
    marked = add_markup(
        pdf,
        i,
        kind="cloud",
        box_mm=(rack.box_mm[0] - 2, rack.box_mm[1] - 2, rack.box_mm[2] + 4, rack.box_mm[3] + 4),
    )
    spot = locate(read_markups(marked)[0], read_part_map(marked))
    assert spot.part == "rack-A01" and spot.view.number == "1"
    assert spot.at == pytest.approx((4300, 3535), abs=1)  # the rack's middle, in plan mm


def test_page_lookup():
    pm = PartMap((Page(0, "A"), Page(2, "B")))
    assert pm.page(2).sheet == "B" and pm.page(1) is None


def test_a_part_drawn_as_a_group_keeps_its_id_on_a_sheet():
    plan = Drawing(stroke=10.0)
    plan.add(
        Rect(0, 0, 20000, 12000),
        Group((Rect(4000, 3000, 600, 1070), Text(4300, 2700, "A01", 250.0)),
              title="Rack A01", meta=Meta(id="rack-A01", kind="rack")),
    )  # fmt: skip
    ss = SheetSet(Project("Example", stamps=()), [], "ARCH D", cover=False, index_number="")
    ss.sheets.append(Sheet("T-101", "Plan", [SheetView(plan, ss.split()[0], "1:50", "Plan",
                                                         "1")]))  # fmt: skip
    page = next(p for p in ss.part_map().pages if p.sheet == "T-101")
    rack = page.part("rack-A01")
    assert rack is not None and rack.kind == "rack" and rack.title == "Rack A01"
    assert rack.view == "1"
    x, _ = page.views[0].to_model(rack.box_mm[0], rack.box_mm[1] + rack.box_mm[3])
    assert x == pytest.approx(4000, abs=1)


def test_a_callout_points_with_the_start_of_its_leader():
    from dataclasses import replace

    pdf = pdf_pages([_sheet()], invariant=True, part_map=True)
    note = read_markups(add_markup(pdf, 0, kind="text", box_mm=(300, 200, 40, 10), text="Fix"))[0]
    # as Revu writes a callout: CL runs from what it points to (in rack A02) to the text box
    callout = replace(note, kind="callout", points_mm=((120, 55), (250, 190), (300, 205)))
    assert locate(callout, read_part_map(pdf)).parts == (("rack-A02", 0.9),)
    arrow = replace(note, kind="arrow", points_mm=((120, 55), (300, 205)),
                    raw=(("LE", "['/OpenArrow', '/None']"),))  # fmt: skip
    assert locate(arrow, read_part_map(pdf)).parts == (("rack-A02", 0.9),)
    plain = replace(arrow, raw=())  # no line endings recorded: the last point
    assert locate(plain, read_part_map(pdf)).parts == ()


@pytest.mark.parametrize("rotate", [90, 180, 270])
def test_locate_on_a_sheet_turned_in_a_viewer(rotate):
    pdf = pdf_pages([_sheet()], invariant=True, part_map=True)
    marked = add_markup(pdf, 0, kind="cloud", box_mm=(35, 40, 50, 30), text="Clearance")
    w = pypdf.PdfWriter(clone_from=io.BytesIO(marked))
    w.pages[0].rotate(rotate)  # as Revu does when a reviewer turns the sheet
    buf = io.BytesIO()
    w.write(buf)
    [m] = read_markups(buf.getvalue())
    assert m.box_mm != pytest.approx((35, 40, 50, 30), abs=1)  # shown turned
    spot = locate(m, read_part_map(buf.getvalue()))
    assert spot.markup == m and spot.parts == (("rack-A01", 1.0),)


def test_part_map_is_sealed_unless_asked_not_to():
    d = _sheet()
    sealed = read_part_map(pdf_pages([d], invariant=True, part_map=True))
    bare = read_part_map(pdf_pages([d], invariant=True, part_map=True, seal=False))
    assert len(sealed.pages[0].seal) == 64 and sealed.pages[0].objects > 0
    assert bare.pages[0].seal == "" and all(not q.seal for q in bare.pages[0].parts)
    assert '"seal"' not in bare.to_json()


def test_the_map_carries_the_shared_header_and_one_written_before_0_7_reads():
    pm = part_map([_sheet()])
    data = pm.to_dict()
    assert list(data)[:2] == ["format", "schema"]
    assert data["format"] == "ictdesign.part-map" and data["schema"] == 1
    old = {"format": "ictdesign-part-map", "version": 1,
           **{k: v for k, v in data.items() if k not in ("format", "schema")}}  # fmt: skip
    assert PartMap.from_dict(old) == pm
    with pytest.raises(PartMapError, match="whole number"):
        PartMap.from_dict({**data, "schema": "1"})
