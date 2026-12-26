"""One part breakdown in every output (#1061): the same parts, under the same ids, each in the
same one, in the drawings, the IFC model, the IngeTrazo document and the NetBox records."""

from collections import Counter

import pytest

from ictdesign.draw import Drawing, Group, Meta, Rect, Style, Text, Use, to_svg
from ictdesign.draw.parts import Blocks, leaf_shapes, part_tree
from ictdesign.ifc.igz import igz_document
from ictdesign.ifc.racks import equipment_model, rack_model
from ictdesign.spaces.device_faces import face_drawing
from ictdesign.spaces.fitted_racks import RACK_VIEWS, fitted_rack, fitted_to_netbox, fitted_view
from ictdesign.spaces.module_bays import chassis_type, chassis_types
from ictdesign.spaces.rack_equipment import equipment, equipment_items, equipment_view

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
