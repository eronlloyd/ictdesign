"""A raised floor and its bonding grid in IFC, and back (``ifc.raised``)."""

import doctest
from collections import Counter
from dataclasses import replace

import pytest

from ictdesign.geometry.plan import polygon_area
from ictdesign.ifc import raised
from ictdesign.ifc.model import IfcModelError, ifc_model
from ictdesign.ifc.raised import read_bonding_grid, read_raised_floor
from ictdesign.ifc.read import to_layout
from ictdesign.ifc.write import _mesh
from ictdesign.pathways.racking import put_up
from ictdesign.pathways.underfloor import cutout, with_cutouts
from ictdesign.spaces.floor import Floor, Grid, Layout, Structure, rect
from ictdesign.spaces.raised_floor import RaisedFloor, RowTiles
from ictdesign.spaces.raised_floor_bonding import bonding_grid
from ictdesign.supports.racking import Racking

COLUMN = (2800.0, 1700.0, 3100.0, 2000.0)  # over a corner of four tiles


def cage(outline=None, **floor) -> tuple[Layout, RaisedFloor]:
    outline = outline or rect(0, 0, 4800, 3400)
    room = Layout(Floor("Cage", outline, structure=Structure(raised_floor_mm=600, tile_mm=600)))
    grid = Grid(pitch_mm=600)
    plain = RaisedFloor(outline, grid, 600, changed={"AB03": "grate-1000"}, columns=(COLUMN,),
                        **floor)  # fmt: skip
    return room, with_cutouts(plain, [cutout(plain, "AC02"), cutout(plain, "AD02", "west")])


def volume_mm3(g) -> float:
    if g.kind == "box":
        return g.box[3] * g.box[4] * g.box[5]
    if g.kind == "prism":
        return polygon_area(g.outline) * g.dz
    points, faces = g.points, g.faces  # an extrusion: its first face, less the holes in it
    outer, holes = faces[0]
    area = polygon_area([points[i][:2] for i in outer])
    high = max(p[2] for p in points) - min(p[2] for p in points)
    return (area - sum(polygon_area([points[i][:2] for i in h]) for h in holes)) * high


def test_doctest():
    assert doctest.testmod(raised).failed == 0


def test_one_element_for_each_piece():
    room, floor = cage()
    model = ifc_model(room, raised_floor=floor)
    kinds = Counter(e.key.split("/")[1].split(":")[0] for e in model.elements if "/" in e.key)
    assert kinds == {"panel": len(floor.tiles), "pedestal": len(floor.pedestals),
                     "stringer": len(floor.stringers)}  # fmt: skip
    assert len({e.key for e in model.elements}) == len(model.elements)


def test_a_cut_panel_is_what_the_walls_columns_and_cutouts_leave():
    room, floor = cage()
    model = ifc_model(room, raised_floor=floor)
    left = {e.tag: sum(volume_mm3(g) for g in e.geometry) / raised.PANEL_MM
            for e in model.elements if e.ifc_class == "IfcCovering" and e.geometry}  # fmt: skip
    assert set(left) == {t.name for t in floor.tiles if t.cut}
    hole = 235 * 171  # the grommet's, in the middle of a panel
    assert left["AC02"] == pytest.approx(600 * 600 - hole)
    assert left["AD02"] == pytest.approx(600 * 600 - 235 * 190)  # at its side
    assert left["AA06"] == pytest.approx(600 * 400)  # the last row, at the wall
    # by hand: the column takes 200 x 100 of AE03 and 100 x 200 of AF04
    assert left["AE03"] == pytest.approx(600 * 600 - 200 * 100)
    assert left["AF04"] == pytest.approx(600 * 600 - 100 * 200)


def test_a_panel_follows_a_wall_that_is_not_square():
    room, floor = cage(((0, 0), (4800, 0), (4800, 3600), (1200, 3600), (0, 2400)))
    model = ifc_model(room, raised_floor=floor)
    corner = next(e for e in model.elements if e.key == "raised-floor/panel:AB06")
    assert sum(map(volume_mm3, corner.geometry)) / raised.PANEL_MM == pytest.approx(600 * 600 / 2)


def test_pedestals_reach_from_the_slab_to_the_panels():
    room, floor = cage()
    model = ifc_model(room, raised_floor=floor)
    stand = next(t for t in model.types if "pedestal" in t.key)
    heights = [z for g in stand.geometry for z in (g.box[2], g.box[2] + g.box[5])]
    assert (min(heights), max(heights)) == (-600, -raised.PANEL_MM)


@pytest.mark.parametrize("grid", [Grid(pitch_mm=600), Grid("Tiles", (-200, 100), 600, first=3),
                                  Grid(pitch_mm=600, pitch_y_mm=500),
                                  RowTiles("Floor tiles", (0, 0), 600)])  # fmt: skip
def test_the_floor_and_its_grid_come_back(grid):
    room, _ = cage()
    floor = RaisedFloor(room.floor.outline, grid, 600, "concrete-1500", columns=(COLUMN,))
    floor = RaisedFloor(room.floor.outline, grid, 600, "concrete-1500",
                        {floor.tiles[9].name: "concrete-2500"}, (COLUMN,))  # fmt: skip
    ground = bonding_grid(floor)
    model = ifc_model(room, bonding_grid=ground)  # its floor comes with it
    back = read_raised_floor(model)
    assert back == floor and type(back.grid) is type(grid)
    assert [t.name for t in back.tiles] == [t.name for t in floor.tiles]
    assert read_bonding_grid(model) == ground


def test_no_floor_no_change():
    room, _ = cage()
    model = ifc_model(room)
    assert read_raised_floor(model) is None and read_bonding_grid(model) is None
    assert not any("floor" in e.key for e in model.elements if e.key != "space:Cage")


def test_the_bonding_grid_is_as_long_as_it_says():
    room, floor = cage()
    ground = bonding_grid(floor)
    model = ifc_model(room, bonding_grid=ground)
    runs = [e.geometry[0].path for e in model.elements if e.ifc_class == "IfcCableSegment"]
    long = sum(abs(b[0] - a[0]) + abs(b[1] - a[1]) for a, b in runs)
    assert long / 1000 == pytest.approx(ground.length_m, abs=0.06)
    clamps = [e for e in model.elements if e.object_type == "GROUNDINGCLAMP"]
    assert len(clamps) == len(ground.clamps)


def test_racking_posts_go_through_to_the_slab():
    room, floor = cage()
    steel = Racking("R", (900, 3900), (900, 2700), (2600,), "hss-4x4x1/4", "hss-4x4x1/4")
    room = put_up(room, steel)
    for model in (ifc_model(room), ifc_model(room, raised_floor=floor)):
        post = next(e for e in model.elements if e.ifc_class == "IfcColumn")
        assert post.geometry[0].box[2] == -600
        assert post.geometry[0].box[5] == 3200
    room.racking[:] = [replace(steel, footing="panels")]
    post = next(
        e for e in ifc_model(room, raised_floor=floor).elements if e.ifc_class == "IfcColumn"
    )
    assert post.geometry[0].box[2] == 0 and post.geometry[0].box[5] == 2600


def test_a_floor_of_another_height_is_refused():
    room, floor = cage()
    room.floor.structure = Structure(raised_floor_mm=450)
    with pytest.raises(IfcModelError, match="600 mm high, and the layout's structure says 450"):
        ifc_model(room, raised_floor=floor)


@pytest.mark.parametrize("schema", ["IFC4X3_ADD2", "IFC4"])
def test_through_a_file(tmp_path, schema):
    pytest.importorskip("ifcopenshell")
    import ifcopenshell.validate

    from ictdesign.ifc.read import read_ifc
    from ictdesign.ifc.write import write_ifc

    room, floor = cage()
    ground = bonding_grid(floor)
    path = tmp_path / "cage.ifc"
    write_ifc(room, path, schema=schema, raised_floor=floor, bonding_grid=ground,
              issued="2026-12-27")  # fmt: skip
    f = ifcopenshell.open(str(path))
    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(f, log, express_rules=True)
    assert log.statements == []
    assert len(f.by_type("IfcCovering")) == len(floor.tiles)
    model = read_ifc(path)
    assert read_raised_floor(model) == floor
    assert read_bonding_grid(model) == ground
    layout, _ = to_layout(model)
    assert layout.floor.structure == Structure(raised_floor_mm=600, tile_mm=600)


def test_every_solid_is_closed():
    room, floor = cage()
    for e in ifc_model(room, raised_floor=floor).elements:
        for g in e.geometry:
            if e.parent == "raised-floor":
                assert _mesh(g)[1]
