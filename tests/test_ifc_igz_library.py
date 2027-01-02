"""ifc.igz_library: the catalog as an IngeTrazo component library."""

import json
import re

import pytest

from ictdesign.ifc import igz_library as lib
from ictdesign.ifc.igz import igz_document
from ictdesign.ifc.racks import equipment_model
from ictdesign.ifc.view import _normal
from ictdesign.spaces.module_bays import module_standards
from ictdesign.spaces.rack_equipment import equipment, equipment_items
from ictdesign.units import MM_PER_IN


@pytest.fixture(scope="module")
def components():
    return list(lib.library_components())


def _dynamic(components):
    return [doc for where, doc in components if where == "Dynamic"]


def _kept(group):
    return group["ext"]["skp_dc_import"]["instance_attributes"]


def _groups(doc):
    return list(lib._walk(doc["scene"]["groups"]))


def test_every_component_is_one_whole_document(components):
    for _, doc in components:
        scene = doc["scene"]
        assert len(scene["groups"]) == 1
        groups = _groups(doc)
        assert len({g["uid"] for g in groups}) == len(groups)
        assert {g["proto"] for g in groups} <= set(range(len(scene["protos"])))
        named = {m["name"] for m in scene["materials"]}
        assert {f["mat"] for p in scene["protos"] for f in p["faces"] if "mat" in f} <= named


def test_every_sized_part_is_in_the_library(components):
    names = {doc["scene"]["groups"][0]["name"] for _, doc in components}
    sized = {e.name for e in equipment_items().values() if lib._has_size(e)}
    assert sized <= names
    assert "OCP NIC 3.0, small form factor" in names
    unsized = {m.name for m in module_standards().values() if m.height_mm is None}
    assert not unsized & names


def test_writing_twice_gives_the_same_files(tmp_path):
    first = {p: p.read_bytes() for p in lib.write_igz_library(tmp_path)}
    kept = tmp_path / "Dynamic" / "mine.igz"
    kept.write_text("mine")
    assert {p: p.read_bytes() for p in lib.write_igz_library(tmp_path)} == first
    assert kept.read_text() == "mine"
    assert len(first) == len(list(tmp_path.rglob("*.igz"))) - 1
    for data in first.values():
        assert json.loads(data)["scene"]["groups"][0]["component"] is True


def test_a_front_is_drawn_once_for_each_shape_and_leaves_fitted_bays_open():
    scene = igz_document(equipment_model(equipment("power-shelf-72kw")))["scene"]
    handles = [g for g in lib._walk(scene["groups"])
               if g["ext"]["ictdesign"].get("kind") == "handle"]  # fmt: skip
    assert len(handles) == 7
    assert len({g["proto"] for g in handles}) == 2  # the power supplies' and the monitor's
    assert not any(m["name"] == "front bay" for m in scene["materials"])


def test_a_box_is_closed_and_faces_outward():
    box = lib._box((100, 0, 0), (1000, 2000, 3000), {})
    assert len(box["edges"]) == 12
    middle = (0.6, 1.0, 1.5)
    for face in box["faces"]:
        a, b, c, d = face["vertices"]
        n = _normal([a, b, c, d])
        out = [sum(p[i] for p in (a, b, c, d)) / 4 - middle[i] for i in range(3)]
        assert sum(x * y for x, y in zip(n, out, strict=True)) > 0
    assert len({tuple(sum(p[i] for p in f["vertices"]) for i in range(3))
                for f in box["faces"]}) == 6  # fmt: skip


def test_an_attribute_is_kept_in_inches_with_how_it_is_changed():
    a = lib.Attribute("lenx", 254, "Parent!LenX", label="Length", access="LIST",
                      unit="MILLIMETERS", choices=(("1 & 2", 25.4),))  # fmt: skip
    group = lib.make_dynamic({}, "Bar", [a, lib.Attribute("rotz", 90, unit="DEGREES")],
                             click='ANIMATE("RotZ",0,90)')  # fmt: skip
    kept = _kept(group)
    assert kept["lenx"] == kept["_lenx_nominal"] == pytest.approx(10)
    assert kept["_lenx_formula"] == "Parent!LenX"
    assert kept["_lenx_options"] == "&1%20%26%202=1.0&"
    assert kept["rotz"] == 90
    assert kept["onclick"] == 'ANIMATE("RotZ",0,90)'
    assert "summary" not in kept


def test_every_value_agrees_with_its_shape_and_its_formula_names_what_is_there(components):
    for doc in _dynamic(components):
        top = doc["scene"]["groups"][0]
        known = {k.lower() for k in _kept(top) if not k.startswith("_")}
        for g in top["children"]:
            if "skp_dc_import" not in g.get("ext", {}):
                continue
            kept = _kept(g)
            for axis, at in zip("xyz", g["xform"][12:15], strict=True):
                if axis in kept:
                    assert kept[axis] * MM_PER_IN / 1000 == pytest.approx(at, abs=2e-6)
                if f"len{axis}" in kept:
                    size = max(v["xyz".index(axis)] for f in doc["scene"]["protos"][g["proto"]]
                               ["faces"] for v in f["vertices"])  # fmt: skip
                    assert kept[f"len{axis}"] * MM_PER_IN / 1000 == pytest.approx(size, abs=2e-6)
            for name, formula in kept.items():
                if name.endswith("_formula"):
                    for wanted in re.findall(r"Parent!(\w+)", formula):
                        assert wanted.lower() in known


def test_copies_are_what_their_formula_gives():
    tray = lib.ladder_tray()["scene"]["groups"][0]
    rungs = [g for g in tray["children"] if g["name"] == "Rung"]
    assert len(rungs) == _kept(tray)["b_rungs"] == _kept(rungs[0])["copies"] + 1
    assert [_kept(g).get("copy", 0) for g in rungs] == list(range(len(rungs)))
    # the last rung ends inside the tray, with less than one more spacing left
    left = 3.048 - rungs[-1]["xform"][12] - 0.0254
    assert 0.0127 - 1e-6 <= left < 0.0127 + 0.2286


def test_a_cabinet_is_as_high_as_its_rack_units():
    kept = _kept(lib.cabinet()["scene"]["groups"][0])
    assert kept["lenz"] * MM_PER_IN == pytest.approx(42 * 44.45 + 3 * 44.45)
    assert kept["_lenz_formula"] == "a_units*44.45+133.35"


@pytest.mark.parametrize(("slug", "power"), [("bay-server-1ru", 2), ("bay-server-2ru", 0)])
def test_modules_go_in_from_the_first_bay_and_power_stays(slug, power):
    top = lib.server(slug)["scene"]["groups"][0]
    kept = [_kept(g) for g in lib._walk([top]) if lib._KEY in g["ext"]]
    chosen = [k["_hidden_formula"] for k in kept if "_hidden_formula" in k]
    assert chosen == [f"IF(Parent!a_modules<{k},1,0)" for k in range(1, len(chosen) + 1)]
    modules = sum("/module:" in g["ext"]["ictdesign"]["key"].rpartition("/bay:")[2]
                  and "kind" not in g["ext"]["ictdesign"] for g in lib._walk([top]))  # fmt: skip
    assert _kept(top)["a_modules"] == len(chosen) == modules - power


def test_a_row_adds_up_its_racks():
    top = lib.rack_row(racks=3)["scene"]["groups"][0]
    kept = _kept(top)
    assert [g["xform"][12] for g in top["children"]] == pytest.approx([0, 0.6, 1.2])
    assert kept["c_length"] * MM_PER_IN == pytest.approx(1800)
    assert kept["d_load"] == pytest.approx(3 * 490.7, abs=0.2)
