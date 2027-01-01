"""A planned hall's devices as parts and as IFC (#1155)."""

import collections
import csv
import re

import pytest

from ictdesign.cli import main
from ictdesign.ifc.write import model_to_ifc
from ictdesign.pathways.assemblies import bom
from ictdesign.pathways.trapezes import fit_trapezes
from ictdesign.planning.floor.cameras import CameraNeeds
from ictdesign.planning.floor.hall_file import example_texts, load, write_example
from ictdesign.planning.floor.hall_parts import Hung, elements, hung, materials, model, parts
from ictdesign.planning.floor.hall_results import device_plans, finish, plan
from ictdesign.planning.floor.hang import Body, Spot, check_drops
from ictdesign.planning.floor.part_list import check_ids, ids_in
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.search import search

DOME = Body("camera", 150, 150, 150, 2.0)


def with_devices(text: str) -> str:
    """The example hall's file with its device tables on."""
    for name in ("cameras", "wireless", "lights"):
        text = re.sub(rf"^# \[{name}\]\n(?:# .*\n)+",
                      lambda m: re.sub("^# ", "", m[0], flags=re.M), text, flags=re.M)  # fmt: skip
    return text


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    out = tmp_path_factory.mktemp("hall")
    write_example(out)
    (out / "hall.toml").write_text(with_devices((out / "hall.toml").read_text()))
    return out


@pytest.fixture(scope="module")
def made(folder):
    hall = load(folder / "hall.toml")
    how = hall.request()
    return finish(hall, search(**how, folder=folder / "out" / "searched").designs, how["rules"])


def test_the_example_text_has_the_tables_to_switch_on():
    assert any("# [cameras]" in t for t in example_texts())


def test_each_device_is_one_part_with_its_support_and_cable():
    a = Hung("CAM-01", "camera", DOME, Spot((0, 0), 2600, rod_mm=700), cable_m=20)
    b = Hung("CAM-02", "camera", DOME, Spot((0, 0), 2600, "roof", under="Aisle 1"), cable_m=5.5)
    got = {row[2]: row[0] for row in parts([a, b])}
    assert got["generic:camera"] == 2 and got["generic:cat6a-device-cable"] == 25.5
    assert got["generic:beam-clamp-3-8"] == 2  # the one on the roof has no rods
    assert b.frame is None and len(elements([b])) == 1


def test_a_devices_support_starts_on_it_and_ends_at_the_structure():
    device = Hung("CAM-01", "camera", DOME, Spot((3000, 2000), 2600, rod_mm=700), rack="MDA-1")
    camera, held, strut, *rods = elements([device])
    assert (
        camera.origin == (3000, -2000, 2600) and dict(camera.psets[0][1])["CableTo"][1] == "MDA-1"
    )
    assert held.key == strut.parent and len(rods) == 2
    low = strut.origin[2] + strut.geometry[0].box[2]
    assert low == pytest.approx(2600 + 150)  # the strut rests on the camera
    for r in rods:
        x, y, z, w, d, h = r.geometry[0].box
        assert r.origin[2] + z + h == pytest.approx(2600 + 150 + 700)
        assert y == pytest.approx(-d / 2) and abs(x + w / 2) > 75


def test_a_strut_runs_along_a_long_device_both_ways():
    for size in ((1200, 100), (100, 1200)):
        light = Hung("L-1", "light", Body("light", *size, 80, 3.0), Spot((0, 0), 2600, rod_mm=700))
        _, held, strut, *_ = elements([light])
        assert strut.x_axis == held.x_axis == ((1, 0) if size[0] > size[1] else (0, 1))
        assert strut.geometry[0].box[3] > 1200
        assert light.frame.hangers[1].x_mm - light.frame.hangers[0].x_mm > 1200


def test_a_camera_is_on_a_pole_and_never_on_rods(made):
    body = CameraNeeds().body()
    assert body.hold == "pole"
    camera = Hung("CAM-01", "camera", body, Spot((3000, 2000), 2600, rod_mm=1250))
    assert camera.frame is None and camera.pole.slug == "pole-telescopic"
    got = {row[2]: row[0] for row in parts([camera])}
    assert got["generic:pole-telescopic"] == 1 and got["generic:pole-anchor"] == 4
    assert not any("rod" in part or "strut" in part for part in got)
    _, held, pole, plate = elements([camera])
    assert pole.parent == plate.parent == held.key and held.origin == (3000, -2000, 2750)
    low, high = (at[2] for at in pole.geometry[0].path)
    assert (low, high + plate.geometry[0].box[5]) == (0, 1250)
    on_poles = [h for h in hung(made[0]) if h.on_pole]
    assert {h.kind for h in on_poles} == {"camera"} and all(h.pole for h in on_poles)


def test_a_pole_too_long_or_too_weak_is_an_error():
    needs, heavy = CameraNeeds(), CameraNeeds(weight_kg=12)
    say = [check_drops([("CAM-01", n.body(), Spot((0, 0), 2600, rod_mm=long))])
           for n, long in ((needs, 1250), (needs, 5100), (heavy, 1250), (heavy, 2000))]  # fmt: skip
    assert [[p.kind for p in found] for found in say] == [[], ["pole-length"], ["pole-load"], []]
    assert say[1][0].severity == "error"
    assert Hung("CAM-01", "camera", heavy.body(), Spot((0, 0), 2600, rod_mm=1250)).pole is None
    with pytest.raises(RuleError, match="a strut or a pole"):
        Body("camera", 150, 150, 150, 2.0, "rope")


def test_the_hall_has_every_device_in_both(made):
    best, other = made[0], made[1]
    names = collections.Counter(h.kind for h in hung(best))
    assert names["camera"] == len(best.cameras.cameras) > 0
    assert names["access-point"] == len(best.wireless.points) > 0
    assert names["light"] == len(best.lights.lights) > 0
    assert hung(other) == []
    got = {row[2]: row for row in materials(best)}
    assert {k: got[f"generic:{k}"][0] for k in names} == names
    trays = {row[2]: row[0] for row in bom(best.layout)}
    drops = sum(2 for h in hung(best) if h.frame)
    assert got["generic:beam-clamp-3-8"][0] == trays["generic:beam-clamp-3-8"] + drops
    straight = sum(n for part, n in trays.items() if part.endswith("-straight"))
    assert sum(row[0] for part, row in got.items() if part.endswith("-straight")) == straight
    assert not any(part.startswith("pathway:") for part in got)


def test_a_device_has_one_id_on_the_plans_and_in_the_model(made, folder):
    devices = {h.key for h in hung(made[0])}
    there = ids_in(model(made[0]))
    assert devices <= set(there) and len(there) == len(set(there))
    whole = plan(load(folder / "hall.toml"), made[0].design, made[0])
    assert devices <= set(ids_in(whole))
    for d in (whole, *device_plans(made[0]).values()):
        assert check_ids(ids_in(d), there) == []


@pytest.mark.parametrize("schema", ["IFC4X3_ADD2", "IFC4"])
def test_the_model_writes_to_ifc(made, schema):
    pytest.importorskip("ifcopenshell")
    f = model_to_ifc(model(made[0], schema=schema))
    kinds = collections.Counter(h.kind for h in hung(made[0]))
    assert [e.Name for e in f.by_type("IfcSpatialZone") if e.Name.startswith("L-")] == []
    assert len(f.by_type("IfcLightFixture")) == kinds["light"]
    cameras = [e for e in f.by_type("IfcAudioVisualAppliance") if e.PredefinedType == "CAMERA"]
    assert len(cameras) == kinds["camera"]
    aps = [e for e in f.by_type("IfcCommunicationsAppliance") if e.Name.startswith("AP-")]
    assert len(aps) == kinds["access-point"]


def test_the_command_writes_both(folder, made, capsys):
    pytest.importorskip("ifcopenshell")
    out = folder / "out"
    args = ["hall-plan", str(folder / "hall.toml"), "-o", str(out), "--quiet", "--model"]
    assert main(args) == 0
    capsys.readouterr()
    rows = list(csv.reader((out / "layout-1-parts.csv").open()))
    assert rows[0] == ["Quantity", "Unit", "Part", "Name", "Level"]
    assert any(row[2] == "generic:camera" for row in rows)
    assert (out / "layout-1.ifc").read_text().startswith("ISO-10303-21")


def test_the_command_needs_a_folder_for_them(folder, capsys):
    assert main(["hall-plan", str(folder / "hall.toml"), "--model"]) == 2
    assert "--model needs --out" in capsys.readouterr().err


def test_the_model_draws_the_shared_trapezes_that_the_list_counts(made):
    m = model(made[0], share=True)
    drawn = collections.Counter()
    for e in m.elements:
        hardware = dict(dict(e.psets).get("ICT_Hardware", ()))
        for part, (_, n) in hardware.items():
            drawn[part] += n
    listed = {row[2]: row[0] for row in materials(made[0], share=True)}
    on_rods = sum(2 for h in hung(made[0]) if h.frame)  # a device's rods have no hardware counted
    assert drawn["generic:beam-clamp-3-8"] + on_rods == listed["generic:beam-clamp-3-8"]
    fitted = {t.key for t, _ in fit_trapezes(made[0].layout, share=True)}
    assert fitted and fitted <= {e.key for e in m.elements}  # each is drawn under its own id
