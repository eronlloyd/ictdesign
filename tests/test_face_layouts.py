"""spaces.device_faces: where the ports, bays and inlets of a device sit, and what reads it."""

from dataclasses import replace

import pytest

from ictdesign.data import rows
from ictdesign.draw import to_svg
from ictdesign.ifc.racks import equipment_model
from ictdesign.spaces.device_faces import (
    FaceError,
    FaceLayout,
    Slot,
    arrange,
    face_drawing,
    face_layout,
    slot_size,
)
from ictdesign.spaces.fitted_racks import fitted_rack, fitted_to_netbox
from ictdesign.spaces.rack_cabling import link_path
from ictdesign.spaces.rack_equipment import equipment, equipment_items, port_places
from ictdesign.spaces.racks import Device, Rack, device_type, device_types, elevation, rack_type

SIZED = [s for s, e in equipment_items().items() if e.width_mm and e.height_mm]
RACKED = [s for s, t in device_types().items() if t.u_height]


def _shown(groups):
    """The jacks and cages a device's interfaces show on its front."""
    return [n for t in groups for n in (t.cages() or t.names())]


def test_rows_name_real_devices():
    for r in rows("device_faces", "slot"):
        assert r["source"]
        assert r["device"] in equipment_items() or r["device"] in device_types()


@pytest.mark.parametrize("slug", SIZED)
def test_every_part_has_a_sound_face(slug):
    e = equipment(slug)
    assert face_layout(e).check(_shown(e.ports)) == []
    assert face_layout(e, "rear").check() == []


@pytest.mark.parametrize("slug", RACKED)
def test_every_device_type_has_a_sound_face(slug):
    t = device_type(slug)
    assert face_layout(t).check(_shown(t.interfaces)) == []


def test_the_compute_tray_bays_are_as_published():
    f = face_layout(equipment("mgx-compute-tray"))
    a, b, c = (f.places("bay")[n] for n in ("Bay 1.B", "Bay 2.3.C", "Bay 4.B"))
    assert (a.width_mm, b.width_mm, c.width_mm) == (129.5, 163.5, 129.5)
    # A type D bay is two of type B and what is between them: 263.2 mm.
    assert b.box_mm[0] - a.box_mm[2] == pytest.approx(263.2 - 2 * 129.5)
    assert a.box_mm[0] == pytest.approx(f.width_mm - c.box_mm[2])


def test_numbers_go_down_or_across():
    down = Slot("port", 0, 0, count=6, width_mm=1, height_mm=1, rows=2, pitch_x_mm=10,
                pitch_y_mm=5)  # fmt: skip
    at = {n: (p.x_mm, p.z_mm) for n, p in down.places().items()}
    assert at == {"1": (0, 0), "2": (0, -5), "3": (10, 0), "4": (10, -5), "5": (20, 0),
                  "6": (20, -5)}  # fmt: skip
    across = replace(down, order="across", first=7).places()
    assert (across["8"].x_mm, across["10"].z_mm) == (10, -5)


def test_check_finds_each_mistake():
    def of(*slots, ports=()):
        return [p.kind for p in FaceLayout(100, 40, slots).check(ports)]

    jack = Slot("port", 20, 20, "a", shape="8p8c-jack")
    assert of(jack, ports=["a"]) == []
    assert of(jack, replace(jack, x_mm=50)) == ["name"]
    assert of(replace(jack, x_mm=2)) == ["outside"]
    assert of(jack, replace(jack, name="b", x_mm=25)) == ["overlap"]
    assert of(jack, ports=["a", "b"]) == ["port"]
    assert of(jack, ports=["b"]) == ["port", "port"]
    bay = Slot("bay", 20, 20, "bay", width_mm=30, height_mm=30)
    assert of(bay, jack) == []
    assert of(replace(bay, x_mm=30), jack) == ["overlap"]


@pytest.mark.parametrize(("change", "words"), [
    ({"kind": "door"}, "A slot is one of"),
    ({"order": "up"}, "down or across"),
    ({"count": 0}, "1 or more"),
    ({"count": 2}, "needs"),
    ({"width_mm": 3, "height_mm": 3}, "a shape, or a width"),
])  # fmt: skip
def test_a_bad_slot_is_refused(change, words):
    with pytest.raises(FaceError, match=words):
        replace(Slot("port", 20, 20, "a", shape="8p8c-jack"), **change)


def test_bad_names_are_refused():
    with pytest.raises(FaceError, match="No form factor"):
        slot_size("teapot")
    with pytest.raises(FaceError, match="front or rear"):
        face_layout(equipment("mgx-compute-tray"), "top")
    loose = replace(device_type("switch-48-1u"), u_height=0)
    with pytest.raises(FaceError, match="no rack units"):
        face_layout(loose)


def test_a_device_with_no_layout_is_arranged():
    switch = device_type("nvidia-sn5600")  # 64 cages on 2U: more rows than two
    f = arrange(482.6, 88.9, switch.interfaces)
    assert f.schematic
    assert f.slots[0].rows > 2
    assert "Places are assumed" in to_svg(face_drawing(switch))


def test_your_own_slots_move_the_ports_cables_and_model():
    tray = equipment("mgx-switch-tray")
    moved = replace(tray, slots=(Slot("port", 30, 22, "mgmt{n}", 3, shape="8p8c-jack",
                                      pitch_x_mm=15),))  # fmt: skip
    assert port_places(moved)["mgmt2"][:2] == (45, 22)
    ports = {p.name: p for p in equipment_model(moved).elements[0].ports}
    assert ports["mgmt3"].at == (60, 0.0, 22)
    rack = fitted_rack("mgx-1.2-cabled")
    n = next(i for i, k in enumerate(rack.links) if k.a.startswith("18/"))
    before = link_path(rack, n)[0]
    placed = tuple(replace(p, item=moved) if p.unit == 18 else p for p in rack.placed)
    after = link_path(replace(rack, placed=placed), n)[0]
    assert after[0] < before[0]


def test_an_elevation_uses_the_layout():
    sw = device_type("switch-48-1u")
    rack = Rack(rack_type=rack_type("generic-cabinet-42u-600x1070"), devices=(Device(sw, 20),))
    x = face_layout(sw).places()["1"].x_mm
    port = next(i for i in elevation(rack, faces=("front",), ports=True).items
                if getattr(i, "meta", None) and dict(i.meta.data).get("port") == "1")  # fmt: skip
    assert port.transform.e == pytest.approx(x)


def test_drive_bays_go_to_netbox():
    data = fitted_to_netbox(fitted_rack("mgx-1.2-example"), "R01", "hall-1")
    bays = [b["name"] for b in data["module_bay_templates"]
            if b["device_type"].startswith("mgx-compute-tray")]  # fmt: skip
    assert "E1.S 8" in bays
    assert "PCIe 2" in bays
    assert len(bays) == len(set(bays))


def test_drawing_names_everything():
    svg = to_svg(face_drawing(equipment("mgx-compute-tray"), seated=["osfp1"]))
    for words in ("PCIe 1", "E1.S 8", "osfp4", "Bay 2.3.C", "module in osfp1",
                  "Some places are assumed"):  # fmt: skip
        assert words in svg
