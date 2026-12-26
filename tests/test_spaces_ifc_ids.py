"""Floor-plan parts carry the IFC GlobalIds the IFC export gives the same parts (#354, step 16).

``spaces.floor.floor_plan`` gives each rack, space, keepout and pathway run a ``Meta`` id (its
``spaces.keys`` key) and an ``ifc_guid``: the ids ``ifc.ifc_model`` writes, so a drawing, its
revisions (``draw.store``, ``draw.diff``) and the IFC model name one part the same way.
"""

from __future__ import annotations

from dataclasses import replace

from ictdesign.draw import diff, store
from ictdesign.draw.parts import part_tree
from ictdesign.draw.svg import svg_file
from ictdesign.ifc import global_id, ifc_model
from ictdesign.spaces.floor import Floor, Layout, Pathway, floor_plan, rect

from .ifc_room import room


def _ids(d) -> dict[str, tuple[str, str]]:
    return {p.id: (p.kind, dict(p.data).get("ifc_guid", ""))
            for top in part_tree(d) for p in top.walk()
            if p.kind not in {"pathway-run", "contents"}}  # fmt: skip


def test_every_plan_part_names_the_ifc_element_it_becomes():
    layout, plant = room()
    ids = _ids(floor_plan(layout))
    model = ifc_model(layout, plant)
    ifc = {e.global_id: e for e in model.elements + model.spaces}
    assert {k for k in ids if not k.startswith("pathway:")} == {
        "space:TR-1", "keepout:Column C3", "rack:A01", "rack:A02", "rack:A03"}  # fmt: skip
    for key, (kind, guids) in ids.items():
        assert key.split(":", 1)[0] == kind
        found = [ifc[g] for g in guids.split()]
        assert found, key
        if kind == "pathway":  # a run, split where it meets the tee
            assert all(e.ifc_class == "IfcCableCarrierSegment" for e in found)
            assert all(e.key == key or e.key.startswith(f"{key}:") for e in found)
        else:
            assert [e.key for e in found] == [key]
            assert guids == global_id(key)
    assert len(ids["pathway:Runway A:1"][1].split()) == 2


def test_ids_reach_the_svg_and_survive_store_and_diff():
    layout, _ = room()
    d = floor_plan(layout)
    svg = svg_file(d).decode()
    assert f'data-id="rack:A01" data-kind="rack" data-ifc-guid="{global_id("rack:A01")}"' in svg
    back = store.loads(store.dumps(d)).drawing
    assert _ids(back) == _ids(d)
    moved = replace(
        layout, racks=[replace(layout.racks[0], x_mm=layout.racks[0].x_mm + 600), *layout.racks[1:]]
    )
    changes = diff.compare(d, floor_plan(moved), moves=True).changes
    assert any(p.owner == "id:rack:A01" for c in changes for p in c.old + c.new + c.moved_from)


def test_a_plan_with_a_pathway_ifc_cannot_build_still_draws():
    lay = Layout(
        Floor("TR", rect(0, 0, 3000, 3000)),
        pathways=[Pathway("Odd", ((0, 500), (2000, 500)), carrier="nothing")],
    )
    ids = _ids(floor_plan(lay))
    assert ids["pathway:Odd:1"] == ("pathway", "")


def test_a_rack_keyed_by_its_grid_location_is_found_moved_not_replaced():
    from ictdesign.spaces.floor import Grid
    from ictdesign.spaces.racks import Rack, rack_type

    def plan(x: float):
        lay = Layout(Floor("DH", rect(0, 0, 9000, 6000),
                           grids=[Grid()]))  # fmt: skip
        lay.place(Rack(rack_type("generic-cabinet-42u-600x1070")), x, 1200)
        return lay, floor_plan(lay)

    lay, d = plan(1200)
    key = "rack:" + lay.identifier(lay.racks[0])
    kind, guid = next((s.meta.kind, dict(s.meta.data)["ifc_guid"]) for s in d.items
                      if getattr(s, "meta", None) and s.meta.kind == "rack")  # fmt: skip
    assert (kind, guid) == ("rack", global_id(key))
    assert not any(k.startswith("rack:") for k in _ids(d))  # its key is where, not who
    (change,) = diff.compare(d, plan(4800)[1]).changes
    assert change.status == "moved"
