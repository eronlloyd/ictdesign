"""Edits to a layout as data, and the keys its problems name parts by (#622)."""

import pytest

from ictdesign import api, serialize
from ictdesign.pathways.systems import rename_pathways
from ictdesign.spaces.floor import Floor, Keepout, Layout, LayoutError, Pathway, Space, rect
from ictdesign.spaces.hall import CoordinationZone
from ictdesign.spaces.layout_edits import (
    EDITS,
    PARTS,
    _key,
    _kind,
    _places,
    add,
    change,
    edit,
    find,
    move,
    remove,
)
from ictdesign.spaces.racks import Rack, rack_type

from .test_layout_record import office

CABINET = "generic-cabinet-42u-600x1070"


def room() -> Layout:
    return edit(None, [
        {"op": "start", "name": "Level 2", "width_mm": 9000, "depth_mm": 6000},
        {"op": "add", "part": "space", "kind": "telecommunications-room", "name": "TR-2",
         "box_mm": [0, 0, 6000, 6000]},
        {"op": "add-row", "names": ["A01", "A02", "A03"], "rack_type": CABINET, "x_mm": 1200,
         "y_mm": 2400, "space": "TR-2", "group": "Row A"},
        {"op": "add", "part": "device", "rack": "A01", "device_type": "switch-48-1u",
         "position": 40, "name": "SW-1"},
        {"op": "add", "part": "pathway", "name": "Tray 1", "points": [(600, 2900), (8000, 2900)]},
        {"op": "add", "part": "pathway-system", "name": "Telecom", "pathways": ["Tray 1"]},
    ])  # fmt: skip


# --- problems by key ----------------------------------------------------------------------------


def test_a_problem_names_racks_by_key_wherever_they_stand_in_the_list():
    lay = Layout(Floor("L", rect(0, 0, 6000, 6000), keepouts=[
        Keepout("Column 1", rect(5000, 0, 300, 300), "column")]))  # fmt: skip
    for name, x in (("B", 0), ("C", 400), ("D", 4800)):
        lay.place(Rack(rack_type(CABINET), name=name), x, 0)
    found = {p.kind: p for p in lay.check()}
    assert found["overlap"].keys == ("rack:B", "rack:C") and found["overlap"].refs == (0, 1)
    assert found["keepout"].keys == ("rack:D", "keepout:Column 1")
    before = found["keepout"]
    del lay.racks[0]
    (after,) = [p for p in lay.check() if p.kind == "keepout"]
    assert after.refs != before.refs and after.keys == before.keys


def test_problems_of_spaces_trays_and_zones_have_keys():
    lay = Layout(Floor("L", rect(0, 0, 9000, 9000), ceiling_mm=2800), power_separation_mm=600)
    a = Space("telecommunications-room", "TR", rect(0, 0, 4000, 4000), min_area_m2=20)
    lay.spaces += [a, Space("other", "Store", rect(3000, 0, 4000, 4000))]
    lay.pathways += [Pathway("T", ((0, 1000), (8000, 1000))),
                     Pathway("P", ((0, 1200), (8000, 1200)), service="power")]  # fmt: skip
    lay.zones.append(CoordinationZone.over(a, 2500, 2800, kind="ict-pathway", name="Z"))
    keys = [(p.kind, p.keys) for p in lay.check()]
    assert ("space", ("space:TR", "space:Store")) in keys and ("space", ("space:TR",)) in keys
    assert ("separation", ("pathway:T", "pathway:P")) in keys
    assert ("zone", ("pathway:P", "zone:Z")) in keys
    known = {k for k, _ in _places(lay, serialize.to_dict(lay))}
    assert all(k in known for _, ks in keys for k in ks)


def test_every_problem_with_a_rack_index_has_its_key():
    lay = office()
    for p in lay.check():
        assert len(p.keys) >= len(p.refs)
        assert p.keys or p.kind == "airflow"  # a tile is at a place and has no key


# --- edits --------------------------------------------------------------------------------------


def test_a_room_is_built_from_edits():
    lay = room()
    assert [(p.rack.name, p.x_mm) for p in lay.racks] == [("A01", 1200), ("A02", 1800),
                                                          ("A03", 2400)]  # fmt: skip
    assert {p.group.slug for p in lay.racks} == {"row-a"}
    assert all(p.space is lay.spaces[0] for p in lay.racks)
    assert lay.pathways[0].points == ((600, 2900), (8000, 2900))
    assert serialize.from_dict(serialize.to_dict(lay)) == lay


def test_a_row_facing_east_runs_south():
    lay = edit(room(), [{"op": "add-row", "names": ["B1", "B2"], "rack_type": CABINET,
                         "x_mm": 7000, "y_mm": 0, "facing": "east", "gap_mm": 100}])  # fmt: skip
    assert [(p.x_mm, p.y_mm) for p in lay.racks[-2:]] == [(7000, 0), (7000, 700)]


def test_every_part_of_an_office_is_found_by_its_key():
    lay = office()
    data = serialize.to_dict(lay)
    places = _places(lay, data)
    assert len({k for k, _ in places}) == len(places)
    for key, place in places:
        got = find(lay, key)
        assert got.get("tag", got.get("name", "")) == place.name
        assert place.part in PARTS


def test_an_edit_leaves_the_layout_given_alone():
    lay = office()
    was = serialize.to_dict(lay)
    for key, place in _places(lay, was):
        change(lay, key, **({"tag": "ZZ"} if "tag" in place.entry else {"name": "ZZ"}))
    assert serialize.to_dict(lay) == was


def test_a_part_taken_out_and_put_back_is_the_same():
    lay = room()
    record = find(lay, "rack:A03")
    again = add(remove(lay, "rack:A03"), "rack", **record)
    assert again == lay
    sleeve = add(lay, "sleeve", tag="S-1", x_mm=6000, y_mm=2900, diameter_mm=100)
    assert remove(sleeve, "sleeve:S-1") == lay


def test_a_pathway_is_renamed_as_the_system_does_it():
    lay, want = office(), office()
    rename_pathways(want, {"RW-1": "Runway"})
    assert change(lay, "pathway:RW-1", name="Runway") == want


def test_a_new_name_is_written_where_the_part_is_named():
    lay = change(office(), "space:TR-2", name="TR-2X")
    assert lay.racks[0].space.name == lay.outlets[0].served_from == "TR-2X"
    assert lay.consolidation_points[0].served_from == lay.zones[0].parent.name == "TR-2X"
    lay = change(lay, "consolidation-point:CP-1", tag="CP-9")
    assert lay.outlets[0].jacks[0].cp == "CP-9"
    lay = change(lay, "outlet:2-100", tag="2-200")
    assert lay.devices[1].outlet == "2-200" and "2-200" in lay.pathway_items[0].outlets
    lay = change(lay, "rack:A01", name="A09")
    assert lay.switches[0].rack == "A09"


def test_a_part_others_name_is_not_removed():
    with pytest.raises(LayoutError, match=r"space:TR-2 is named by rack:A01, rack:A02, rack:A03"):
        remove(room(), "space:TR-2")
    with pytest.raises(LayoutError, match=r"named by pathway-system:Telecom"):
        remove(room(), "pathway:Tray 1")
    with pytest.raises(LayoutError, match=r"named by outlet:2-100"):
        remove(office(), "consolidation-point:CP-1")


def test_a_field_goes_back_to_its_default():
    lay = change(room(), "pathway:Tray 1", width_mm=450)
    assert lay.pathways[0].width_mm == 450
    assert change(lay, "pathway:Tray 1", width_mm=None) == room()


def test_a_device_moves_to_another_rack():
    lay = change(room(), "device:SW-1", rack="A02", position=20)
    assert not lay.racks[0].rack.devices
    assert lay.racks[1].rack.devices[0].position == 20


def test_moves():
    lay = room()
    assert move(lay, "rack:A02", to_mm=[3000, 0]).racks[1].box_mm[:2] == (3000, 0)
    there = move(lay, "pathway:Tray 1", by_mm=(0, 250))
    assert there.pathways[0].points == ((600, 3150), (8000, 3150))
    assert move(there, "pathway:Tray 1", by_mm=(0, -250)) == lay
    with pytest.raises(LayoutError, match="by_mm"):
        move(lay, "pathway:Tray 1", to_mm=(0, 0))
    with pytest.raises(LayoutError, match="no place of its own"):
        move(lay, "pathway-system:Telecom", by_mm=(0, 1))


def test_a_rack_type_of_your_own():
    own = {"model": "Wall box", "slug": "wall-box", "u_height": 12, "form_factor": "wall-cabinet"}
    lay = add(room(), "rack", name="W1", rack_type=own, x_mm=0, y_mm=0)
    lay = add(lay, "rack", name="W2", rack_type="wall-box", x_mm=0, y_mm=5000)
    assert lay.racks[-1].rack.rack_type is lay.racks[-2].rack.rack_type
    with pytest.raises(LayoutError, match="another rack type"):
        add(lay, "rack", name="W3", rack_type={**own, "u_height": 9}, x_mm=0, y_mm=0)


def test_the_floor_and_the_layout_change_too():
    lay = edit(room(), [
        {"op": "change", "key": "floor", "ceiling_mm": 2700, "box_mm": [0, 0, 9000, 9000]},
        {"op": "change", "key": "layout", "power_separation_mm": 300},
        {"op": "add", "part": "keepout", "name": "Column 1", "kind": "column",
         "box_mm": [8000, 8000, 8400, 8400]},
    ])  # fmt: skip
    assert (lay.floor.ceiling_mm, lay.floor.area_m2, lay.power_separation_mm) == (2700, 81, 300)
    assert not remove(lay, "keepout:Column 1").floor.keepouts


@pytest.mark.parametrize(("given", "message"), [
    ({"op": "paint"}, "edits[0]: An edit is an object with an op"),
    ({"op": ["add"]}, "with an op"),
    ("add", "with an op"),
    ({"op": "start", "name": "B", "width_mm": 1, "depth_mm": 1}, "a layout already"),
    ({"op": "add"}, "add needs part"),
    ({"op": "add", "part": "chair"}, "not a part of a layout"),
    ({"op": "add", "part": "rack", "name": "A01", "rack_type": CABINET, "x_mm": 0, "y_mm": 0},
     "the key “rack:A01” already"),
    ({"op": "add", "part": "rack", "name": "X", "rack_type": "nope", "x_mm": 0, "y_mm": 0},
     "no rack type “nope”"),
    ({"op": "add", "part": "rack", "name": "X", "rack_type": CABINET, "x_mm": float("nan"),
      "y_mm": 0}, "x_mm must be a finite number"),
    ({"op": "add", "part": "device", "rack": "Z", "device_type": "server-2u"}, "No rack is called"),
    ({"op": "add", "part": "pathway", "name": "T", "points": [[0, 0]], "size": 3},
     "unknown field(s) size"),
    ({"op": "add", "part": "space", "kind": "other", "name": "S", "box_mm": [5, 0, 1, 9]},
     "the right must be past the left"),
    ({"op": "add-row", "names": "AB", "rack_type": CABINET, "x_mm": 0, "y_mm": 0}, "a list"),
    ({"op": "add-row", "names": ["X", "X"], "rack_type": CABINET, "x_mm": 0, "y_mm": 0},
     "the key “rack:X” already"),
    ({"op": "change", "key": "rack:A1", "status": "active"}, "Did you mean rack:A01"),
    ({"op": "change", "key": 3}, "A key is text"),
    ({"op": "change", "key": "rack:A01", "facing": "up"}, "Facing must be one of"),
    ({"op": "change", "key": "rack:A01", "name": "A02"}, "the key “rack:A02” already"),
    ({"op": "change", "key": "layout", "racks": []}, "racks can't be changed there"),
    ({"op": "move", "key": "rack:A01"}, "Give by_mm or to_mm"),
    ({"op": "move", "key": "rack:A01", "by_mm": [1, "2"]}, "two numbers"),
    ({"op": "remove", "key": "rack:A01", "now": True}, "remove takes key, not now"),
    ({"op": "remove", "key": "rack:Z9"}, "Nothing in the layout has the key"),
])  # fmt: skip
def test_what_an_edit_refuses(given, message):
    with pytest.raises(LayoutError) as e:
        edit(room(), [given])
    assert message in str(e.value) and str(e.value).startswith("edits[0]: ")


# --- as the agent's tools -----------------------------------------------------------------------


def test_the_api_has_the_same_edits():
    assert api.LAYOUT_EDITS == tuple(EDITS)


def test_edits_through_the_api_apply_all_or_none():
    made = api.layout_edit(None, [{"op": "start", "name": "L", "width_mm": 6000,
                                   "depth_mm": 6000}])  # fmt: skip
    assert made["ok"] and made["applied"] == 1 and "floor" in made["checked"]
    rack = {"op": "add", "part": "rack", "name": "R1", "rack_type": CABINET, "x_mm": 5800,
            "y_mm": 0}  # fmt: skip
    bad = api.layout_edit(made["layout"], [rack, {"op": "remove", "key": "rack:R2"}])
    assert (bad["ok"], bad["applied"], bad["layout"]) == (False, 0, made["layout"])
    assert bad["problems"][0]["message"].startswith("edits[1]: Nothing")
    off = api.layout_edit(made["layout"], [rack])
    (p,) = [p for p in off["problems"] if p["severity"] == "error"]
    assert p["keys"] == ["rack:R1"]
    fixed = api.layout_edit(off["layout"], [{"op": "move", "key": p["keys"][0],
                                            "by_mm": [-1000, 0]}])  # fmt: skip
    assert fixed["ok"] and api.layout_check(fixed["layout"])["problems"] == fixed["problems"]


def test_what_the_api_cannot_read():
    assert not api.layout_edit(None, [{"op": "remove", "key": "rack:A"}])["ok"]
    assert "floor" in api.layout_check({})["problems"][0]["message"]
    with pytest.raises(api.ApiError, match="object"):
        api.layout_check([])
    with pytest.raises(api.ApiError, match="limit"):
        api.layout_check({"racks": [{}] * (api.MAX_ITEMS + 1)})


def test_a_kind_and_key_for_everything_in_an_office():
    lay = office()
    assert _kind("devices", lay.devices[0]) == "access-point"
    assert _key(lay, "access-point", lay.devices[0]) == "served-device:AP-1"
