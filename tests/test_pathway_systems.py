"""Pathway systems (pathways.systems): grouping, selecting, editing and styling."""

import pytest

from ictdesign.draw import Style
from ictdesign.pathways import systems as ps
from ictdesign.pathways.components import components
from ictdesign.spaces.floor import Floor, Layout, Pathway, floor_plan, rect


def _hall() -> Layout:
    lay = Layout(Floor("TR-2", rect(0, 0, 12000, 8000), ceiling_mm=3600))
    lay.pathways += [
        Pathway("Main", ((1000, 1000), (9000, 1000), (9000, 6000)), elevation_mm=2700),
        Pathway("Row A", ((4000, 1000), (4000, 5000)), elevation_mm=2700),
        Pathway("Row B", ((9000, 3000), (11000, 3000)), elevation_mm=2700),
        Pathway("Power", ((1000, 7000), (11000, 7000)), elevation_mm=2700, service="power"),
    ]
    return lay


def test_create_from_connection_and_read_sections_in_order():
    lay = _hall()
    t = ps.create(lay, "T-1", connected_to="Main", description="Overhead telecom")
    assert t.pathway_names == ("Main", "Row A", "Row B")
    assert [s.key for s in t] == ["pathway:Main:1", "pathway:Main:2", "pathway:Row A:1",
                                  "pathway:Row B:1"]  # fmt: skip
    assert [s.index for s in t.sections] == [0, 1, 2, 3]
    assert t.length_mm == 8000 + 5000 + 4000 + 2000
    assert t.service == "telecom" and t.bounds() == (1000, 1000, 11000, 6000)


def test_pick_like_a_list_and_combine_like_sets():
    t = ps.create(_hall(), "T-1", connected_to="Main")
    assert t[1].key == "pathway:Main:2" and t[-1].key == "pathway:Row B:1"
    assert t[::2].keys == ("pathway:Main:1", "pathway:Row A:1")
    assert t["pathway:Row A:1"].pathway == "Row A"
    assert (t[0:2] | t[3]).keys == ("pathway:Main:1", "pathway:Main:2", "pathway:Row B:1")
    assert (t[0:3] & t[2:]).keys == ("pathway:Row A:1",)
    assert (t.all() - t.on("Main")).keys == ("pathway:Row A:1", "pathway:Row B:1")
    assert t.where("length_mm >= 5000 and pathway = 'Main'").keys == (
        "pathway:Main:1",
        "pathway:Main:2",
    )
    with pytest.raises(AttributeError, match="no 'pathway'"):
        _ = t[0:2].pathway
    with pytest.raises(ps.SystemError, match="No section"):
        t["pathway:Power:1"]


def test_move_stretches_neighbors_and_tees_follow():
    lay = _hall()
    t = ps.create(lay, "T-1", connected_to="Main")
    t[0].move(dy_mm=-500)  # Main's first run north: its end points move, run 2 stretches
    ways = {w.name: w for w in lay.pathways}
    assert ways["Main"].points == ((1000, 500), (9000, 500), (9000, 6000))
    assert ways["Row A"].points == ((4000, 500), (4000, 5000))  # the tee followed
    assert ways["Row B"].points == ((9000, 3000), (11000, 3000))  # on run 2, still on it


def test_move_up_splits_off_and_places_vertical_fittings():
    lay = _hall()
    t = ps.create(lay, "T-1", connected_to="Main")
    sel = t[1].move(dz_mm=-300)
    assert sel.keys == ("pathway:Main~2:1",)
    assert t.pathway_names == ("Main", "Main~2", "Row A", "Row B")
    ways = {w.name: w for w in lay.pathways}
    assert ways["Main"].points == ((1000, 1000), (9000, 1000))
    assert (ways["Main~2"].points, ways["Main~2"].elevation_mm) == (
        ((9000, 1000), (9000, 6000)),
        2400,
    )
    kinds = {c.kind for c in components(lay)}
    assert {"vertical-outside-bend", "vertical-inside-bend", "vertical-tee"} <= kinds


def test_rotate_mirror_and_offset():
    lay = _hall()
    t = ps.create(lay, "T-1", ["Row B"])
    t.all().rotate(90, about=(9000, 3000))
    assert lay.pathways[2].points == ((9000, 3000), (9000, 5000))
    t.all().mirror("y", at_mm=3000)
    assert lay.pathways[2].points == ((9000, 3000), (9000, 1000))
    u = ps.create(lay, "T-2", ["Row A"])
    u.all().offset(500)  # to the left of south: east
    assert lay.pathways[1].points == ((4500, 1000), (4500, 5000))


def test_resize_part_of_a_pathway_and_set_fields():
    lay = _hall()
    t = ps.create(lay, "T-1", ["Main"])
    t[0].resize(width_mm=600, product="generic:ladder-24x4")
    ways = {w.name: w for w in lay.pathways}
    assert (ways["Main"].width_mm, ways["Main"].product) == (600, "generic:ladder-24x4")
    assert ways["Main~2"].width_mm == 300.0 and ways["Main~2"].product == ""
    t.on("Main~2").set(bend_radius_mm=900, service="shared")
    assert {w.name: w.bend_radius_mm for w in lay.pathways}["Main~2"] == 900


def test_delete_copy_rename_discover():
    lay = _hall()
    t = ps.create(lay, "T-1", connected_to="Main")
    t["pathway:Row B:1"].delete()
    assert "Row B" not in {w.name for w in lay.pathways} and "Row B" not in t.pathway_names
    c = t.on("Row A").copy(dx_mm=2000)
    assert c.name == "T-1 copy" and c.pathway_names == ("Row A copy",)
    assert {w.name: w.points for w in lay.pathways}["Row A copy"] == ((6000, 1000), (6000, 5000))
    ps.rename(lay, "T-1 copy", "T-2")
    assert [s.name for s in ps.systems(lay)] == ["T-1", "T-2"]
    found = ps.discover(lay)
    assert [(s.name, s.pathway_names) for s in found] == [("S1", ("Power",))]
    ps.delete(lay, "S1", pathways=True)
    assert "Power" not in {w.name for w in lay.pathways}


def test_check_finds_system_problems():
    lay = _hall()
    ps.create(lay, "T-1", ["Main", "Power"], service="telecom")
    lay.systems.append(ps.PathwaySystem("T-2", ["Main", "Ghost"]))
    kinds = sorted(p.kind for p in ps.check(lay))
    assert kinds == ["connected", "member", "service", "shared"]


def test_errors():
    lay = _hall()
    ps.create(lay, "T-1", ["Main"])
    with pytest.raises(ps.SystemError, match="already"):
        ps.create(lay, "T-1", ["Row A"])
    with pytest.raises(ps.SystemError, match="No pathway"):
        ps.create(lay, "T-3", ["Nope"])
    with pytest.raises(ps.SystemError, match="No pathway system"):
        ps.get(lay, "T-9")
    with pytest.raises(ps.SystemError, match="two systems"):
        ps.create(lay, "T-2", ["Row A"])[0] | ps.get(lay, "T-1")[0]


def test_plan_carries_system_data_and_styles_pick_it():
    from ictdesign.draw.parts import leaf_shapes, part_tree
    from ictdesign.draw.styles import apply_style

    lay = _hall()
    plain = floor_plan(lay)
    t = ps.create(lay, "T-1", connected_to="Main", style=Style(stroke="#1971c2"))
    d = floor_plan(lay)
    data = {p.id: dict(p.data) for top in part_tree(d) for p in top.walk() if p.kind == "pathway"}
    assert data["pathway:Main:1"]["system"] == "T-1"
    assert "system" not in data["pathway:Power:1"]
    styled = apply_style(d, ps.style_sheet(lay, highlight={"pick": (t[1:3], Style(stroke="red"))}))
    names = {getattr(it, "style", "") for it, _ in leaf_shapes(styled.items)}
    assert {"systems.T-1", "systems.pick"} <= names
    # A style with no layer stays on the pathways' layer, so the floor's fill can't hide it.
    assert styled.styles["systems.T-1"].layer == ps.PLAN_LAYER
    # A layout with no systems draws as before.
    assert [getattr(it, "meta", None) for it in plain.items] == [
        getattr(it, "meta", None) for it in floor_plan(_hall()).items
    ]


def test_record_round_trips():
    rec = ps.PathwaySystem("T-1", ["Main"], "telecom", "Overhead", Style(stroke="#1971c2"))
    assert ps.PathwaySystem.from_dict(rec.to_dict()) == rec


def test_systems_export_as_ifc_distribution_systems():
    from ictdesign.ifc.model import ifc_model

    lay = _hall()
    ps.create(lay, "T-1", ["Main", "Row A"], description="Overhead telecom")
    ps.create(lay, "P-1", ["Power"])
    ps.create(lay, "S-9", ["Row B"], service="security")
    m = ifc_model(lay)
    named = {s.name: s for s in m.systems if s.key.startswith("system:pathways:")}
    assert {n: s.predefined for n, s in named.items()} == {
        "T-1": "COMMUNICATION", "P-1": "ELECTRICAL", "S-9": "SECURITY"}  # fmt: skip
    members = {e.name for e in m.elements if "system:pathways:T-1" in e.systems}
    assert members and all("Main" in x or "Row A" in x for x in members)
    assert not any(x.startswith(("Power", "Row B")) for x in members)
    # The service systems stay: a piece is in both.
    piece = next(e for e in m.elements if "system:pathways:P-1" in e.systems)
    assert "system:electrical" in piece.systems


def test_systems_written_to_ifc():
    pytest.importorskip("ifcopenshell")
    from ictdesign.ifc import to_ifc

    lay = _hall()
    ps.create(lay, "T-1", ["Main", "Row A"])
    for schema in ("IFC4", "IFC4X3_ADD2"):
        f = to_ifc(lay, schema=schema)
        (t1,) = [s for s in f.by_type("IfcDistributionSystem") if s.Name == "T-1"]
        names = {o.Name for r in t1.IsGroupedBy for o in r.RelatedObjects}
        assert t1.PredefinedType == "COMMUNICATION"
        assert names and not any(n.startswith(("Power", "Row B")) for n in names)
