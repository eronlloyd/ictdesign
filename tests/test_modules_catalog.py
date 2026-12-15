"""Modules as data: the generic catalog and TOML round trips (#548, phase 7)."""

import pytest

from ictdesign.modules import (
    Interface,
    Module,
    ModuleError,
    SubModule,
    Supply,
    check_module,
    grid,
    rollup,
    row,
    stamp,
)
from ictdesign.modules.catalog import catalog, dumps, from_record, load, loads, module, to_record
from ictdesign.modules.ifc import module_ifc
from ictdesign.spaces.capacity import RackProfile
from ictdesign.spaces.floor import Floor, Keepout, Layout, Space, rect
from ictdesign.spaces.racks import Rack, rack_type


def test_catalog_has_each_kind_and_every_type_checks_clean():
    cat = catalog()
    assert list(cat) == ["row-ai-5x40", "pod-ai-10x40", "power-block-2mw", "cooling-block-1mw",
                         "network-room-4", "hall-block-4pod"]  # fmt: skip
    for m in cat.values():
        assert check_module(m) == [], m.slug
        assert "pending validation" in m.source
    assert [m.slug for m in cat.values() if m.prefab] == [
        "power-block-2mw",
        "cooling-block-1mw",
        "hall-block-4pod",
    ]


def test_lineups_expand_to_named_racks():
    pod = module("pod-ai-10x40")
    racks = [m for m in pod.members if not isinstance(m, Interface)]
    assert [r.name for r in racks] == [*(f"A{i}" for i in range(1, 6)),
                                       *(f"B{i}" for i in range(1, 6))]  # fmt: skip
    assert [(r.x_mm, r.y_mm) for r in racks[:2]] == [(0, 600), (600, 600)]
    assert racks[0].profile.it_kw.value == 40 and racks[0].facing == "north"


def test_blocks_supply_through_their_out_interfaces():
    """A 2 MW block's out interface is its supply; a hall block rolls up its four pods."""
    power = rollup(module("power-block-2mw")).copies[0].balances
    assert [(b.service, b.path, b.supply_value) for b in power] == [("power_kw", "A", 2000)]
    hall = rollup(module("hall-block-4pod")).copies[0]
    assert (hall.racks, hall.it_kw, hall.liquid_kw) == (40, 1600, 1200)


def test_round_trip_keeps_every_member_kind():
    ai = RackProfile("ai", it_kw=30, liquid_fraction=0.5, weight_kg=1200)
    cab = rack_type("generic-cabinet-42u-600x1070")
    inner = Module("inner", "Inner", row([Rack(cab, name=f"R{i}") for i in (1, 2)], (0, 0),
                                         profile=ai, group="X"), size_mm=(1200, 1070))  # fmt: skip
    outer = Module("outer", "Outer", (  # members in the order they are written back
        Keepout("COL", rect(1500, 0, 300, 300), kind="column"),
        Space("eda", "EDA", rect(0, 0, 2000, 3500)),
        SubModule(inner, "S1", 0, 0), SubModule(inner, "S2", 0, 2000, 180, True),
    ), size_mm=(2000, 3500), prefab=True, source="test",
        supplies=(Supply("air_cooling_kw", 50, name="CRAH"),),
        interfaces=(Interface("P", "power", (0, 100), power_kw=60, tolerance_pct=5,
                              required=False),))  # fmt: skip
    text = dumps([outer])
    assert text.index('slug = "inner"') < text.index('slug = "outer"')  # used before user
    back = loads(text)
    assert list(back) == ["inner", "outer"]
    assert back["outer"] == outer
    assert from_record(to_record(outer), back) == outer


def test_saved_modules_load_from_a_file_and_name_catalog_types(tmp_path):
    p = tmp_path / "modules.toml"
    p.write_text('[[module]]\nslug = "two"\nname = "Two pods"\nsize_mm = [6000, 4540]\n\n'
                 '[[module.submodule]]\nmodule = "pod-ai-10x40"\nname = "P1"\n\n'
                 '[[module.submodule]]\nmodule = "pod-ai-10x40"\nname = "P2"\n'
                 'at_mm = [3000, 0]\n', encoding="utf-8")  # fmt: skip
    two = load(p)["two"]
    assert rollup(two).copies[0].racks == 20


def test_catalog_types_stamp_and_export():
    hall = Layout(Floor("Hall", rect(0, 0, 14000, 10000), ceiling_mm=3500))
    m = module_ifc(hall, [stamp(module("hall-block-4pod"), "HB-1", (500, 500))])
    assert m.element("module:HB-1").ifc_class == "IfcElementAssembly"  # prefab hall block
    p3 = next(g for g in m.groups if g.key == "module:HB-1/P3")  # its pods are groups
    assert "rack:HB-1/P3/A1" in p3.members
    assert m.element("rack:HB-1/P3/A1").parent == "module:HB-1"
    assert len(grid(module("pod-ai-10x40"), 2, 2)) == 4


def test_bad_records_are_refused():
    with pytest.raises(ModuleError, match="slug and name"):
        from_record({"name": "x"})
    with pytest.raises(ModuleError, match="rack_type"):
        from_record({"slug": "x", "name": "X", "rack": [{"name": "R", "rack_type": "nope"}]})
    with pytest.raises(ModuleError, match="unknown module"):
        from_record({"slug": "x", "name": "X", "submodule": [{"module": "nope", "name": "S"}]})
    with pytest.raises(ModuleError, match="size_mm or outline"):
        from_record({"slug": "x", "name": "X", "space": [{"name": "S", "kind": "mda"}]})
    with pytest.raises(ModuleError, match="No module"):
        module("nope")
