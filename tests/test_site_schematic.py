"""The outside plant pathway schematic and the OSP sheet set from a site model (#732)."""

import pytest

from ictdesign.cabling.osp import Closure, Placement, Slack
from ictdesign.draw.svg import to_svg
from ictdesign.pathways.aerial import Span
from ictdesign.pathways.structures import Attachment, Pole, Structure
from ictdesign.pathways.underground import DuctRoute
from ictdesign.spaces.floor import rect
from ictdesign.spaces.site import Site, SiteBuilding, SiteSpace
from ictdesign.spaces.site_schematic import SchematicError, layout, pathway_schematic, sheet_set


def _site() -> Site:
    site = Site("Campus")
    site.buildings += [
        SiteBuilding("HQ", rect(0, -10000, 30000, 20000)),
        SiteBuilding("Shop", rect(390000, -5000, 15000, 10000)),
        SiteBuilding("Lab", rect(185000, 60000, 30000, 20000)),
    ]
    site.spaces.append(SiteSpace("outdoor-cabinet", "FDH-1", rect(79000, -60000, 1200, 600)))
    site.structures += [
        Structure("MH-1", 80000, 0, "mh-4x6x7-h20", "roadway"),
        Structure("HH-1", 200000, 0, "handhole-30x48x36-t22"),
        Structure("HH-2", 200000, -40000, "handhole-30x48x36-t22"),
    ]
    site.poles += [
        Pole("P-1", 250000, 0, 12.2),
        Pole("P-2", 310000, 0, 12.2, attachments=(Attachment(9.5, "supply"),)),
    ]
    site.pathways += [
        DuctRoute("D-1", ((30000, 0), (80000, 0)), a="HQ", b="MH-1", ducts=4, rows=2),
        DuctRoute("D-2", ((80000, 0), (200000, 0)), a="MH-1", b="HH-1", ducts=2),
        DuctRoute("D-3", ((200000, 0), (250000, 0)), a="HH-1", b="P-1"),
        Span("S-1", ((250000, 0), (310000, 0)), a="P-1", b="P-2"),
        DuctRoute("D-4", ((310000, 0), (390000, 0)), a="P-2", b="Shop"),
        DuctRoute("D-5", ((80000, 0), (80000, -59400)), a="MH-1", b="FDH-1"),
        DuctRoute("D-6", ((200000, 0), (200000, 60000)), a="HH-1", b="Lab", ducts=2),
        DuctRoute("D-7", ((30000, -5000), (200000, -40000)), a="HQ", b="HH-2", ducts=2),
        DuctRoute("D-8", ((200000, -40000), (390000, -2000)), a="HH-2", b="Shop", ducts=2),
    ]
    site.cables += [
        Placement("F-1", "loose-tube-144", ("D-1", "D-2", "D-3", "S-1", "D-4"),
                  slack=(Slack("HH-1", 15),)),
        Placement("F-2", "loose-tube-72", ("D-1", "D-2", "D-6")),
    ]  # fmt: skip
    site.closures.append(Closure("SC-1", "HH-1"))
    return site


def _texts(d, style: str) -> list[str]:
    return [t.text for t in d.items if getattr(t, "style", "") == style]


def test_the_busiest_run_goes_straight_across_and_branches_step_down():
    lay = layout(_site())
    rows = {n.name: n.row for n in lay.nodes}
    # F-1's run, from HQ to the Shop, is row 0: the pathways with most cables make the tree
    assert [n for n in ("HQ", "MH-1", "HH-1", "P-1", "P-2", "Shop") if rows[n] == 0] == [
        "HQ", "MH-1", "HH-1", "P-1", "P-2", "Shop"]  # fmt: skip
    assert {rows["Lab"], rows["FDH-1"], rows["HH-2"]} == {1, 2, 3}
    # along the run, each place lies further right
    xs = [next(n.x_mm for n in lay.nodes if n.name == k) for k in ("HQ", "MH-1", "HH-1", "Shop")]
    assert xs == sorted(xs)


def test_a_loop_closes_on_a_lane_under_the_tree():
    lay = layout(_site())
    lane = [e for e in lay.edges if e.lane is not None]
    assert [e.name for e in lane] == ["D-8"]  # D-7 reaches HH-2; D-8 closes the loop
    _, (_, y1), (_, y2), _ = lane[0].points
    assert y1 == y2 > max(n.y_mm for n in lay.nodes)
    assert lay.bottom_mm >= y1


def test_branches_drop_from_under_their_node_and_run_level_into_the_next():
    lay = layout(_site())
    d6 = next(e for e in lay.edges if e.name == "D-6")
    hh1 = next(n for n in lay.nodes if n.name == "HH-1")
    lab = next(n for n in lay.nodes if n.name == "Lab")
    (x0, _), (x1, y1), (x2, y2) = d6.points
    assert x0 == x1 and abs(x0 - hh1.x_mm) <= hh1.half_w  # down from under HH-1
    assert y1 == y2 == lab.y_mm and x2 == pytest.approx(lab.x_mm - lab.half_w)


def test_labels_name_each_pathway_with_its_ducts_length_and_cables():
    d = pathway_schematic(_site())
    assert sorted(_texts(d, "psch-pathway")) == [f"D-{k}" for k in range(1, 9)] + ["S-1"]
    spec = _texts(d, "psch-spec")
    assert "4 × 103 mm · 50.0 m" in spec and "6M strand · 60.0 m" in spec
    assert "F-1, F-2" in _texts(d, "psch-cables")
    info = _texts(d, "psch-info")
    cable_info = _texts(d, "psch-cable-info")
    assert "SC-1 splice closure" in cable_info and "F-1: 15 m coil" in cable_info
    assert "12.2 m class 4 · joint use" in info and "Outdoor cabinet" in info


def test_labels_never_overlap():
    from ictdesign.draw.text import text_width

    d = pathway_schematic(_site())
    boxes = []
    for t in d.items:
        if type(t).__name__ == "Text" and t.layer != "checks" and t.style != "psch-note":
            w = text_width(t.text, t.size)
            x0 = t.x - w / 2 if t.anchor == "middle" else t.x
            boxes.append((t.text, x0, t.y - t.size / 2, x0 + w, t.y + t.size / 2))
    for i, a in enumerate(boxes):
        for b in boxes[i + 1 :]:
            apart = a[3] <= b[1] or b[3] <= a[1] or a[4] <= b[2] or b[4] <= a[2]
            assert apart, (a, b)


def test_problems_are_written_in_red_and_a_legend_lists_what_is_used():
    site = _site()
    site.structures.append(Structure("HH-9", 10000, 0, "handhole-30x48x36-t22"))  # in HQ
    site.pathways.append(DuctRoute("D-9", ((10000, 0), (30000, 0)), a="HH-9", b="HQ"))
    d = pathway_schematic(site)
    checks = _texts(d, "psch-check")
    assert checks[0].startswith("Checks:") and any("HH-9 is inside building HQ" in c
                                                   for c in checks)  # fmt: skip
    assert "Splice closure" in _texts(d, "psch-info")  # the legend's row
    assert 'inkscape:label="Checks"' in to_svg(d) or "checks" in to_svg(d)


def test_root_and_errors():
    lay = layout(_site(), root="Shop")
    assert lay.nodes[0].name == "Shop"
    with pytest.raises(SchematicError, match="no outside plant pathways"):
        layout(Site("Empty"))
    with pytest.raises(SchematicError, match="end of none"):
        layout(_site(), root="Nowhere")


def test_an_unnamed_end_takes_the_place_on_its_point():
    site = _site()
    site.pathways[0] = DuctRoute("D-1", ((30000, 0), (80000, 0)), ducts=4, rows=2)
    lay = layout(site)
    d1 = next(e for e in lay.edges if e.name == "D-1")
    assert (d1.a, d1.b) == ("HQ", "MH-1")


def test_sheet_set_has_every_drawing_with_the_notice():
    ss = sheet_set(_site(), year="2026")
    pages = ss.pages()
    assert [p.title for p in pages] == [
        "T-000 Cover sheet", "T-001 Sheet index", "T-101 Outside plant plan",
        "T-501 Outside plant details", "T-502 Outside plant details",
        "T-503 Outside plant details", "T-504 Outside plant details",
        "T-601 Outside plant pathway schematic", "T-602 Cable straight-line diagrams",
        "T-603 Outside plant schedules"]  # fmt: skip
    assert ss.project.notice == "© 2026 ictdesign.dev · CC BY 4.0"
    assert "© 2026 ictdesign.dev · CC BY 4.0" in to_svg(pages[7])
    assert ss.check(pages) == []


def test_sheet_set_pdf_records_the_notice():
    pytest.importorskip("reportlab")
    ss = sheet_set(_site(), year="2026", details=False, schedules=False)
    pdf = ss.pdf()
    assert pdf.startswith(b"%PDF")
    assert b"ictdesign.dev" in pdf and b"CC BY 4.0" in pdf


def test_a_part_has_one_id_on_the_plan_the_schematic_and_in_the_schedules():
    import csv
    import io
    import re

    from ictdesign.pathways import aerial, structures, underground
    from ictdesign.spaces.site_plan import site_plan, strand_map

    site = _site()

    def ids(drawing):
        return set(re.findall(r'data-id="([^"]+)"', to_svg(drawing)))

    listed = {row["Id"] for m in (aerial, structures, underground)
              for row in csv.DictReader(io.StringIO(m.schedule_csv(site)))}  # fmt: skip
    drawn = ids(site_plan(site))
    assert {"structure:MH-1", "pole:P-1", "pathway:D-1", "pathway:S-1"} <= listed <= drawn
    assert listed <= ids(pathway_schematic(site)) and ids(strand_map(site)) <= listed
    assert {"building:HQ", "space:FDH-1"} <= drawn & ids(pathway_schematic(site))
    assert {f"closure:{c.tag}" for c in site.closures} <= drawn
