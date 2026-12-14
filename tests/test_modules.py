"""Modules stamped on a floor (#548, phase 1)."""

import warnings

import pytest

from ictdesign.modules import (
    Module,
    ModuleError,
    ModuleRack,
    SubModule,
    array,
    flatten,
    footprint,
    grid,
    name_of,
    row,
    stamp,
)
from ictdesign.parts.assembly import Placement, bom, explode
from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, Space, rect
from ictdesign.spaces.keys import rack_key
from ictdesign.spaces.racks import Device, Rack, device_type, rack_type

CAB = rack_type("generic-cabinet-42u-600x1070")  # 600 wide, 1070 deep as drawn


def pod(n: int = 3) -> Module:
    """Two rows of ``n`` cabinets around a 1200 mm hot aisle, a CDU, a tray over row A."""
    a = [
        Rack(CAB, [Device(device_type("server-2u"), 10)], name=f"A{i:02d}") for i in range(1, n + 1)
    ]
    b = [Rack(CAB, name=f"B{i:02d}") for i in range(1, n + 1)]
    return Module("pod", "Pod", (
        *row(a, (0, 0), facing="north", group="A"),
        *row(b, (0, 2270), facing="south", group="B"),
        Keepout("CDU", rect(600 * n, 2270, 600, 1070), "equipment"),
        Pathway("Tray A", ((0, 535), (600 * n, 535)), 300, 2700),
    ), kind="pod")  # fmt: skip


def hall(w: float = 20000, h: float = 12000) -> Layout:
    return Layout(Floor("Hall", rect(0, 0, w, h)))


def test_footprint_is_the_extent_of_the_members_by_hand():
    # 3 racks of 600 and a 600 CDU: 2400 wide; 1070 + 1200 + 1070 = 3340 deep.
    assert pod().size_mm == (2400, 3340)
    assert Module("m", "M", (), size_mm=(1000, 2000)).size_mm == (1000, 2000)


def test_a_stamp_puts_the_footprint_corner_where_asked_turned_or_mirrored():
    m = pod()
    for turn in (0, 90, 180, 270):
        for mirror in (False, True):
            copy = stamp(m, "P", (5000, 1000), rotation_deg=turn, mirror=mirror)
            (x0, y0), _, (x1, y1), _ = footprint(copy)
            w, h = (2400, 3340) if turn % 180 == 0 else (3340, 2400)
            assert (x0, y0, x1 - x0, y1 - y0) == (5000, 1000, w, h)


def test_flatten_places_racks_with_hand_checked_corners_and_facings():
    lay = hall()
    flatten(lay, [stamp(pod(), "P1", (1000, 2000))])
    a1 = next(p for p in lay.racks if p.rack.name == "P1/A01")
    b3 = next(p for p in lay.racks if p.rack.name == "P1/B03")
    assert (a1.x_mm, a1.y_mm, a1.facing) == (1000, 2000, "north")
    assert (b3.x_mm, b3.y_mm, b3.facing) == (1000 + 1200, 2000 + 2270, "south")


def test_a_mirrored_copy_swaps_its_rows_and_their_facings():
    lay = hall()
    flatten(lay, [stamp(pod(), "P", (0, 0), mirror=True)])
    a1 = next(p for p in lay.racks if p.rack.name == "P/A01")
    # Row A moves to the south side: 3340 - 1070 = 2270, now facing south.
    assert (a1.x_mm, a1.y_mm, a1.facing) == (0, 2270, "south")


def test_a_turned_copy_turns_racks_keepouts_and_pathways():
    lay = hall()
    placed = flatten(lay, [stamp(pod(), "P", (0, 0), rotation_deg=90)])
    a1 = placed["P/A01"]
    # Turned 90° counterclockwise, north-facing racks face west; the footprint is 3340 × 2400
    # and row A (y 0..1070 in the module) lies along its west side, its first rack at the south.
    assert a1.facing == "west" and (a1.x_mm, a1.y_mm) == (0, 1800)
    assert a1.size_mm == (1070, 600)
    assert placed["P/Tray A"].points == ((535, 2400), (535, 600))
    xs = [x for x, _ in placed["P/CDU"].outline]
    ys = [y for _, y in placed["P/CDU"].outline]
    assert (min(xs), min(ys), max(xs), max(ys)) == (2270, 0, 3340, 600)


def test_aisles_between_stamped_rows_are_found_as_hot_and_cold():
    lay = hall()
    flatten(lay, grid(pod(), 2, 1, start=(1000, 1000), names="POD-{n}", mirror_rows=True))
    kinds = sorted((kind, width) for _, _, kind, width, _ in lay.aisles())
    # Each pod's own hot aisle, and the two pods' row B fronts sharing a cold aisle (0 wide:
    # the footprints touch; a real pod puts half a cold aisle inside its footprint).
    assert ("hot", 1200) in kinds and kinds.count(("hot", 1200)) == 2


def test_names_keys_and_groups_are_under_each_copy():
    lay = hall()
    placed = flatten(lay, array(pod(), 3, start=(0, 0), names="POD-{n}"))
    assert len(lay.racks) == 18 and len(placed) == 24
    assert rack_key(lay, placed["POD-2/A01"]) == "rack:POD-2/A01"
    assert {p.group.name for p in lay.racks} == {f"POD-{i} {r}" for i in (1, 2, 3) for r in "AB"}
    assert [k.name for k in lay.floor.keepouts] == ["POD-1/CDU", "POD-2/CDU", "POD-3/CDU"]


def test_copies_never_share_rack_devices():
    lay = hall()
    flatten(lay, array(pod(), 2))
    lay.racks[0].rack.devices.clear()
    assert len(lay.racks[6].rack.devices) == 1


def test_array_and_grid_pitch_names_and_mirrors():
    copies = array(pod(), 3, start=(100, 200), axis="y", pitch_mm=4000, names="P{n}",
                   mirror_every=2)  # fmt: skip
    assert [name_of(c) for c in copies] == ["P1", "P2", "P3"]
    assert [footprint(c)[0] for c in copies] == [(100, 200), (100, 4200), (100, 8200)]
    assert [c.at.mirror for c in copies] == [False, True, False]
    g = grid(pod(), 2, 3, names="R{row}C{col}")
    assert [name_of(c) for c in g][:4] == ["R1C1", "R1C2", "R1C3", "R2C1"]
    assert footprint(g[4])[0] == (2400, 3340)


def test_sub_modules_nest_and_flatten_with_their_path():
    block = Module("block", "Hall block", (
        SubModule(pod(), "POD-1"),
        SubModule(pod(), "POD-2", 0, 3340, mirror=True),
        Keepout("UPS", rect(2400, 0, 1200, 2000), "electrical"),
    ), kind="block")  # fmt: skip
    assert block.size_mm == (3600, 6680)
    lay = hall()
    placed = flatten(lay, [stamp(block, "HB-1", (1000, 0))])
    assert "HB-1/POD-2/A01" in placed
    a1 = placed["HB-1/POD-2/A01"]
    assert (a1.x_mm, a1.y_mm, a1.facing) == (1000, 3340 + 2270, "south")


def test_a_mirrored_parent_flips_a_mirrored_child_back():
    inner = Placement(0, 3340, mirror=True)
    outer = Placement(0, 0, mirror=True)
    assert outer.then(inner).mirror is False


def test_bom_and_explode_count_every_copy():
    copies = array(pod(), 4)
    rows = {r[2]: r[0] for r in bom(copies)}
    assert rows == {"generic-cabinet-42u-600x1070": 24, "server-2u": 12}
    keys = [o.key for o in explode(copies[0])]
    assert keys[:3] == ["module:pod-1", "module:pod-1/rack:1", "module:pod-1/device:1"]


def test_flatten_puts_racks_in_a_space_and_spaces_under_the_copy():
    m = Module("m", "M", (Space("computer-room", "Room", rect(0, 0, 3000, 3000)),
                          *row([Rack(CAB, name="R1")], (0, 0))))  # fmt: skip
    lay = hall()
    room = Space("computer-room", "Hall", rect(0, 0, 20000, 12000))
    placed = flatten(lay, [stamp(m, "M1", (500, 500))], space=room)
    assert placed["M1/R1"].space is room
    assert lay.spaces[-1].name == "M1/Room" and lay.spaces[-1].outline[0] == (500, 500)


@pytest.mark.parametrize(("make", "message"), [
    (lambda: ModuleRack(Rack(CAB), 0, 0), "needs a name"),
    (lambda: ModuleRack(Rack(CAB, name="A"), 0, 0, facing="up"), "Facing"),
    (lambda: Module("m", "M", ()), "needs its size_mm"),
    (lambda: Module("m", "M", (), size_mm=(0, 1)), "more than 0"),
    (lambda: Module("m", "M", row([Rack(CAB, name="A"), Rack(CAB, name="A")], (0, 0))),
     "unique"),
    (lambda: stamp(pod(), "P", rotation_deg=45), "steps of 90"),
    (lambda: stamp(pod(), "P/1"), "without a slash"),
    (lambda: array(pod(), 0), "at least one"),
    (lambda: array(pod(), 2, axis="z"), "axis"),
    (lambda: grid(pod(), 0, 1), "at least one"),
])  # fmt: skip
def test_refusals(make, message):
    with pytest.raises(ModuleError, match=message):
        make()


def test_a_module_cannot_contain_itself():
    m = Module("m", "M", (), size_mm=(1, 1))
    with pytest.raises(ModuleError, match="contains itself"):
        Module("m", "M", (SubModule(m, "inner"),))


def test_flatten_refuses_a_copy_of_anything_else():
    from ictdesign.parts.assembly import Occurrence, PartType

    with pytest.raises(ModuleError, match="not a copy of a module"):
        flatten(hall(), [Occurrence("x", PartType("p", "P", "part"))])


def test_the_planning_step_keeps_its_old_name_with_a_warning():
    from ictdesign import planning
    from ictdesign.planning import modules

    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        assert modules.Module is modules.Step
        assert planning.Module is planning.Step
    assert all(issubclass(x.category, DeprecationWarning) for x in w) and len(w) == 2
