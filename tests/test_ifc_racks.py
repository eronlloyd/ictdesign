"""ifc.racks, ifc.igz and ifc.mesh: fitted racks as IFC, IngeTrazo documents and meshes."""

import json
import math
from itertools import pairwise

import pytest

from ictdesign.ifc.igz import igz_document, write_igz
from ictdesign.ifc.mesh import to_obj, write_obj
from ictdesign.ifc.model import IfcModelError, ifc_model
from ictdesign.ifc.racks import equipment_model, rack_model, write_rack_ifc
from ictdesign.spaces.fitted_racks import fitted_rack
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.spaces.rack_equipment import equipment, equipment_items

MGX = "mgx-1.2-example"
SIZED = [s for s, e in equipment_items().items() if "width_mm" not in e.missing()]


def _walk(groups, base=(0.0, 0.0, 0.0)):
    for g in groups:
        at = tuple(b + v for b, v in zip(base, g["xform"][12:15], strict=True))
        yield g, at
        yield from _walk(g.get("children", ()), at)


def _bounds(points):
    return [(min(p[i] for p in points), max(p[i] for p in points)) for i in range(3)]


@pytest.mark.parametrize("slug", SIZED)
def test_every_part_with_a_size_has_a_model_at_that_size(slug):
    e = equipment(slug)
    model = equipment_model(e)
    assert len(model.elements) == 1 + sum(n for _, n in e.holds)
    doc = igz_document(model)["scene"]
    points = [[a + b for a, b in zip(at, p, strict=True)] for g, at in _walk(doc["groups"])
              if "kind" not in g["ext"]["ictdesign"]  # not what stands out on its faces
              for f in doc["protos"][g["proto"]]["faces"] for p in f["vertices"]]  # fmt: skip
    w, h, d = e.size_mm()
    for (low, high), size in zip(_bounds(points), (w, d, h), strict=True):
        assert low == pytest.approx(0, abs=1e-6)
        assert high == pytest.approx(size / 1000, abs=2e-6)


def test_rack_model_has_unique_keys_and_known_parents():
    model = rack_model(fitted_rack(MGX))
    keys = [e.key for e in model.elements]
    assert len(set(keys)) == len(keys) == 49
    assert {e.parent for e in model.elements} == {"", keys[0]}
    assert {e.type_key for e in model.elements if e.type_key} == {t.key for t in model.types}


def test_unknown_schema_is_refused():
    with pytest.raises(IfcModelError, match="Schema"):
        rack_model(fitted_rack(MGX), schema="IFC2X3")


@pytest.mark.parametrize("schema", ["IFC4X3_ADD2", "IFC4"])
@pytest.mark.parametrize("what", [MGX, "power-shelf-72kw", "rear-door-hx", "blind-mate-manifold"])
def test_files_are_valid_ifc(tmp_path, schema, what):
    ifcopenshell = pytest.importorskip("ifcopenshell")
    validate = pytest.importorskip("ifcopenshell.validate")
    thing = fitted_rack(what) if what == MGX else equipment(what)
    path = tmp_path / "it.ifc"
    write_rack_ifc(thing, path, schema=schema)
    log = validate.json_logger()
    validate.validate(str(path), log)
    assert log.statements == []
    f = ifcopenshell.open(str(path))
    assert len({r.GlobalId for r in f.by_type("IfcRoot")}) == len(f.by_type("IfcRoot"))
    if what == "power-shelf-72kw":
        assert len(f.by_type("IfcTransformer")) == 7


def test_igz_shares_shapes_and_keeps_classes_and_ids():
    model = rack_model(fitted_rack(MGX))
    scene = igz_document(model)["scene"]
    every = [g for g, _ in _walk(scene["groups"])]
    groups = [g for g in every if "kind" not in g["ext"]["ictdesign"]]
    assert len(groups) == len(model.elements)
    used = {g["proto"] for g in groups}
    assert len(used) == 12  # the rack, its frame's four, four parts, the busbar, two manifolds
    assert [g["ifc"] for g in groups] == [
        {"class": e.ifc_class, "name": e.name} for e in model.elements
    ]
    groups = every
    assert len({g["uid"] for g in groups}) == len(groups)
    assert igz_document(rack_model(fitted_rack(MGX)))["scene"] == scene
    layers = {layer["name"] for layer in scene["layers"]}
    materials = {m["name"] for m in scene["materials"]}
    assert {g["layer"] for g in groups} <= layers
    assert {f["mat"] for p in scene["protos"] for f in p["faces"]} == materials


def test_igz_of_a_floor(tmp_path):
    lay = Layout(Floor("TR 1", rect(0, 0, 4000, 3000), ceiling_mm=3000))
    lay.pathways.append(
        Pathway("Runway", ((500, 1500), (3500, 1500), (3500, 500)), elevation_mm=2400,
                product="generic:runway-12")
    )  # fmt: skip
    write_igz(ifc_model(lay), tmp_path / "tr.igz")
    doc = json.loads((tmp_path / "tr.igz").read_text(encoding="utf-8"))
    assert doc["igz_format"] == 1
    assert {"name": "Spaces", "visible": False} in doc["scene"]["layers"]
    for g, _ in _walk(doc["scene"]["groups"]):
        ax, ay, bx, by = (g["xform"][i] for i in (0, 1, 4, 5))
        assert ax * by - ay * bx == pytest.approx(1)  # turned, never mirrored or scaled


def test_obj_is_closed_and_faces_out(tmp_path):
    e = equipment("cdu-2mw")
    obj, mtl = to_obj(equipment_model(e))
    points = [tuple(map(float, r.split()[1:])) for r in obj.splitlines() if r.startswith("v ")]
    faces = [[points[int(i) - 1] for i in r.split()[1:]]
             for r in obj.splitlines() if r.startswith("f ")]  # fmt: skip
    volume = 0.0
    for a, *rest in faces:
        for b, c in pairwise(rest):
            volume += (
                a[0] * (b[1] * c[2] - b[2] * c[1])
                - a[1] * (b[0] * c[2] - b[2] * c[0])
                + a[2] * (b[0] * c[1] - b[1] * c[0])
            ) / 6
    assert volume == pytest.approx(math.prod(e.size_mm()) / 1e9, rel=1e-4)
    assert mtl.count("newmtl") == 1


def test_obj_names_its_materials_and_parts(tmp_path):
    write_obj(rack_model(fitted_rack(MGX)), tmp_path / "my rack.obj")
    obj = (tmp_path / "my rack.obj").read_text(encoding="utf-8")
    assert "mtllib my_rack.mtl\n" in obj
    mtl = (tmp_path / "my_rack.mtl").read_text(encoding="utf-8")
    used = {r.split()[1] for r in obj.splitlines() if r.startswith("usemtl")}
    assert used == {r.split()[1] for r in mtl.splitlines() if r.startswith("newmtl")}
    names = [r for r in obj.splitlines() if r.startswith("o ")]
    assert (
        len(set(names)) == len(names) == 48
    )  # all but the rack, which is its frame and what is in it
