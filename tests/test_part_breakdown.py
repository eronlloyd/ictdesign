"""One part breakdown in every output (#1061): the same parts, under the same ids, each in the
same one, in the drawings, the IFC model, the IngeTrazo document and the NetBox records."""

import re
from collections import Counter
from dataclasses import replace

import pytest

from ictdesign.draw import Drawing, Group, Meta, Rect, Style, Text, Use, to_svg
from ictdesign.draw.diff import compare
from ictdesign.draw.parts import Blocks, leaf_shapes, part_tree
from ictdesign.draw.sheets import View
from ictdesign.ifc import global_id, ifc_model
from ictdesign.ifc.igz import igz_document
from ictdesign.ifc.racks import equipment_model, rack_model
from ictdesign.spaces.device_faces import face_drawing
from ictdesign.spaces.fitted_racks import RACK_VIEWS, fitted_rack, fitted_to_netbox, fitted_view
from ictdesign.spaces.floor import Floor, Layout, Pathway, RackGroup, Space, floor_plan, rect
from ictdesign.spaces.module_bays import chassis_type, chassis_types
from ictdesign.spaces.rack_equipment import equipment, equipment_items, equipment_view
from ictdesign.spaces.racks import Rack, rack_type

DRAWN_ONLY = {"units", "doors", "coil"}  # marks of a drawing, not things in the rack
PARTS = [e for e in (*equipment_items().values(), *(c.equipment() for c in
         chassis_types().values())) if "width_mm" not in e.missing()]  # fmt: skip


def _drawn(*drawings):
    """What each part in drawings is in, by id."""
    found = {}

    def walk(parts, inside):
        for p in parts:
            if p.kind not in DRAWN_ONLY:
                assert found.setdefault(p.id, inside) == inside, f"{p.id} is in two places"
                walk(p.parts, p.id)

    for d in drawings:
        walk(part_tree(d), "")
    return found


def _modeled(model):
    found = {}

    def walk(groups, inside):
        for g in groups:
            key = g["ext"]["ictdesign"]["key"]
            assert key not in found
            found[key] = inside
            walk(g.get("children", ()), key)

    walk(igz_document(model)["scene"]["groups"], "")
    return found


@pytest.mark.parametrize("e", PARTS, ids=lambda e: e.slug)
def test_a_part_has_the_same_breakdown_drawn_and_modeled(e):
    drawn = _drawn(equipment_view(e, "front"), equipment_view(e, "rear"))
    modeled = _modeled(equipment_model(e))
    unseen = {k for k in modeled if k not in drawn}
    assert not set(drawn) - set(modeled)
    assert all("/module:1/rear-" in k or "port:" in k for k in unseen)  # inside a shelf
    assert not unseen or e.holds
    assert {k: modeled[k] for k in drawn} == drawn


@pytest.mark.parametrize("slug", ["mgx-1.2-example", "mgx-1.2-cabled"])
def test_a_rack_has_the_same_breakdown_in_every_output(slug):
    rack = fitted_rack(slug)
    drawn = _drawn(fitted_view(rack, "front"), fitted_view(rack, "rear"))
    model = rack_model(rack)
    modeled = _modeled(model)
    # Behind the cartridges, a tray's interconnect connectors can't be seen.
    hidden = "/rear-connector:" if rack.cartridges_mm() else "\0"
    assert {k: v for k, v in modeled.items() if "/cable:" not in k and hidden not in k} == drawn
    elements = {e.key for e in model.elements}
    assert elements <= set(modeled)
    for p in rack.placed:  # every interface is on a jack or in a cage of the drawing
        jacks = {t.cage_of(n) or n for t in p.item.ports for n in t.names()}
        assert {f"port:{rack.key(p)}:{j}" for j in jacks} <= set(drawn)
    names = {d.data for p in part_tree(fitted_view(rack)) for d in p.parts if d.kind == "device"}
    netbox = fitted_to_netbox(rack, name="A1", site="DC 1")
    assert len(names) == len(rack.placed) == len(netbox["devices"])


@pytest.mark.parametrize("view", RACK_VIEWS)
def test_no_view_of_a_rack_has_loose_shapes(view):
    d = fitted_view(fitted_rack("mgx-1.2-example"), view)
    [rack] = part_tree(d)
    assert rack.kind == "rack"
    loose = Counter(type(i).__name__ for i in d.items if not isinstance(i, Group))
    assert set(loose) <= {"Text", "Dim", "Line"}  # the title, the sizes and the floor


def test_every_shape_on_a_server_is_in_a_named_part():
    [server] = part_tree(face_drawing(chassis_type("bay-server-2ru").equipment()))
    parts = list(server.walk())
    assert Counter(p.kind for p in parts) == {"device": 1, "bay": 27, "module": 22}
    assert len({p.id for p in parts}) == len(parts)
    bay = next(p for p in parts if p.id.endswith("/bay:R1 1.B-1"))
    assert [m.id for m in bay.parts] == [f"{bay.id}/module:1"]


def test_a_repeated_device_is_drawn_once():
    rack = fitted_rack("mgx-1.2-example")
    svg = to_svg(fitted_view(rack, "front"))
    assert svg.count('<g id="c-mgx-compute-tray-front"') == 1
    assert svg.count('href="#c-mgx-compute-tray-front"') == 18


def test_blocks_keep_layers_apart_and_names_unique():
    styles = {"body": Style(layer="equipment"), "name": Style(layer="equipment/labels")}

    def draw(text):
        return lambda key: (
            Rect(0, 0, 10, 5, style="body", meta=Meta.of(f"{key}/plate:1", "plate")),
            Text(5, 2, text, 2, style="name", meta=Meta.of(f"{key}/label:1", "label")),
        )

    blocks = Blocks(styles)
    placed = [blocks.place("box", draw(t), (0, y), Meta.of(f"d{y}", "device"), like=t)
              for y, t in ((0, "A"), (10, "A"), (20, "B"))]  # fmt: skip
    uses = [u for g in placed for u in g.items]
    assert all(isinstance(u, Use) for u in uses)
    assert [u.component.name for u in uses] == [
        "box", "box-equipment-labels", "box", "box-equipment-labels", "box-2",
        "box-2-equipment-labels"]  # fmt: skip
    d = Drawing(styles=styles).add(*placed)
    assert [(p.id, [i.id for i in p.parts]) for p in part_tree(d)] == [
        (f"d{y}", [f"d{y}/plate:1", f"d{y}/label:1"]) for y in (0, 10, 20)
    ]
    assert [t.apply(0, 0)[1] for s, t in leaf_shapes(d.items) if isinstance(s, Rect)] == [0, 10, 20]


def test_a_shelf_module_is_a_part_of_its_bay():
    [shelf] = part_tree(equipment_view(equipment("power-shelf-72kw")))
    bays = [p for p in shelf.parts if p.kind == "bay"]
    assert len(bays) == 7
    module = bays[0].parts[0]
    assert module.component.startswith("pmm-front")
    assert module.parts[0].id.startswith(module.id)


def _hall():
    """Two rooms: a row in each, a row across both, a rack in no row, and a tray that turns."""
    floor = Floor("Hall", rect(0, 0, 14_000, 9_000))
    west, east = (
        Space("computer-room", n, rect(x, 0, 7000, 9000), source_id=f"ifc:{global_id(n)}")
        for n, x in (("West", 0), ("East", 7000))
    )
    hall = Layout(floor, [west, east])

    def row(name, x, y, *rooms):
        group = RackGroup(name.lower(), name)
        for n, room in enumerate(rooms):
            hall.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name=f"{name}{n + 1}"),
                       x + 600 * n, y, group=group, space=room)  # fmt: skip

    row("A", 1000, 1500, west, west, west)
    row("B", 9000, 1500, east, east)
    row("C", 6400, 6000, west, east)
    hall.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name="D1"), 12_000, 6000, space=east)
    hall.pathways.append(
        Pathway("Tray", ((1000, 4000), (11_000, 4000), (11_000, 7000)), carrier="basket")
    )
    return hall


def test_a_floor_has_the_same_rooms_rows_racks_and_pathways_in_every_output():
    hall = _hall()
    drawn = _drawn(floor_plan(hall))
    model = ifc_model(hall)
    modeled = _modeled(model)
    assert drawn["rack:A1"] == "rack-group:A"
    assert drawn["rack-group:A"] == f"ifc:{global_id('West')}/contents:1"
    assert drawn["rack:D1"] == f"ifc:{global_id('East')}/contents:1"
    assert drawn["rack-group:C"] == ""  # in two rooms, so in neither
    assert drawn["pathway:Tray:2"] == "pathway:Tray"
    whole = {k: v for k, v in modeled.items()
             if k.endswith("/contents:1")
             or not re.search("/|:support:|^fitting:", k)}  # fmt: skip
    # A plan draws a run once; a model cuts it into the sections it is bought in.
    assert {_run(k): v for k, v in whole.items()} == drawn
    groups = {g.key: g.members for g in model.groups}
    assert groups["rack-group:C"] == ("rack:C1", "rack:C2")
    assert all(modeled[k] == "pathway:Tray" for k in groups["pathway:Tray"])
    assert {e.space for e in model.elements if e.key.startswith("rack:")} == {
        f"ifc:{global_id(n)}" for n in ("West", "East")}  # fmt: skip


def _run(key):
    return ":".join(key.split(":")[:3]) if key.startswith("pathway:") else key


def test_a_plan_without_groups_draws_the_same_shapes():
    grouped, loose = (floor_plan(_hall(), grouped=g) for g in (True, False))
    assert not any(isinstance(i, Group) for i in loose.items)

    def shapes(d):
        return Counter(repr(replace(s, meta=Meta(), title="")) for s, _ in leaf_shapes(d.items))

    assert shapes(grouped) == shapes(loose)


def test_a_change_in_a_row_or_a_pathway_is_named_for_the_part():
    hall, later = _hall(), _hall()
    later.racks[1].x_mm += 4000
    later.pathways.append(Pathway("New", ((1000, 5000), (5000, 5000)), carrier="basket"))
    changes = compare(floor_plan(hall), floor_plan(later)).changes
    assert Counter(c.status for c in changes) == {"added": 1, "moved": 1}


def test_a_sheet_keeps_text_in_a_part_large_enough_to_read():
    view = View(floor_plan(_hall()), (20, 20, 200, 160), scale="1:200", min_text_mm=1.8)
    items, _, _ = view.place("metric", {})
    racks = [i for i in items if isinstance(i, Group) and i.meta.id.startswith("rack:")]
    assert len(racks) == 8
    assert min(s.size for s, _ in leaf_shapes(items) if isinstance(s, Text)) >= 1.8


def test_a_failed_check_is_marked_over_the_rack_not_in_it():
    hall = _hall()
    hall.racks[1].x_mm -= 300  # over its neighbor
    d = floor_plan(hall)
    assert any(getattr(i, "style", "") == "problem" for i in d.items)
    grouped = [i for i in d.items if isinstance(i, Group)]
    assert not any(getattr(s, "style", "") == "problem" for s, _ in leaf_shapes(grouped))
