"""A design as a short view of a layout: written from it, edited and put back (#1452)."""

import pytest

from ictdesign import design as D
from ictdesign import serialize
from ictdesign.spaces.floor import Floor, Layout, LayoutError, Pathway, Space, rect
from ictdesign.spaces.layout_changes import compare
from ictdesign.spaces.layout_edits import change, remove
from ictdesign.spaces.racks import (
    Device,
    InstalledModule,
    Rack,
    device_type,
    module_type,
    rack_type,
)

CORD = "FP-A 1-2 to FP-B 1-2, lc-lc-duplex-om4-2m"


def room() -> Layout:
    tr = Space("telecommunications-room", "TR-1", rect(0, 0, 4800, 3600))
    lay = Layout(Floor("Level 1", rect(0, 0, 9000, 6000)), [tr], name="Level 1")
    cassette = InstalledModule("Slot 2", module_type("cassette-mpo12-lc12"))
    lay.place(
        Rack(rack_type("generic-4-post-42u"), [
            Device(device_type("fiber-enclosure-1u"), 40, name="FP-A"),
            Device(device_type("fiber-enclosure-1u"), 38, name="FP-B"),
            Device(device_type("fiber-enclosure-1u-4-slot"), 36, name="FE-1", modules=(cassette,)),
            Device(device_type("patch-panel-24-1u"), 30),
            Device(device_type("patch-panel-24-1u"), 28),
        ], name="A"), 1200, 900, space=tr)  # fmt: skip
    lay.place(Rack(rack_type("generic-4-post-42u"), name="B"), 1900, 900, space=tr)
    lay.pathways.append(Pathway("Ladder A", ((300, 1400), (4500, 1400))))
    lay.patch_cables.append(CORD)
    return lay


def test_written_and_put_back_changes_nothing():
    lay = room()
    d = D.from_layout(lay)
    assert [s.name for s in d.spaces] == ["TR-1"] and [r.name for r in d.racks] == ["A", "B"]
    assert d.cables == (CORD,)
    assert D.into_layout(d, lay) == lay


def test_a_layout_with_patch_cables_is_saved_and_read_back():
    lay = room()
    lay.basis = D.add_basis(D.Design(), "nfpa-70", edition="2023").basis
    assert serialize.from_dict(serialize.to_dict(lay)) == lay
    bare = serialize.to_dict(Layout(Floor("L", rect(0, 0, 9000, 6000))))
    assert "patch_cables" not in bare and "basis" not in bare


def test_a_device_that_moves_keeps_its_modules_and_the_layout_given_is_unchanged():
    lay = room()
    d = D.move(D.from_layout(lay), "FE-1", 20, rack="B")
    d = D.place(d, "B", "switch-48-1u", 40, name="SW-1")
    after = D.into_layout(D.remove_device(d, "FP-B"), lay)
    assert lay == room()
    a, b = (p.rack.devices for p in after.racks)
    assert "FP-B" not in [x.name for x in a]
    assert [(x.name, x.position, len(x.modules)) for x in b] == [("FE-1", 20, 1), ("SW-1", 40, 0)]
    assert after.pathways == lay.pathways and after.racks[0].space is after.spaces[0]
    assert [p.path for p in D.check_patching(after)] == ["patch_cables[0]"]


def test_devices_without_a_name_are_matched_by_type_and_place():
    lay = room()
    own = device_type("patch-panel-24-1u")
    lay.racks[0].rack.devices[3:] = [Device(own, None), Device(own, None), Device(own, 28)]
    assert D.into_layout(D.from_layout(lay), lay) == lay


def test_a_type_of_the_designers_own_is_kept():
    from dataclasses import replace

    lay = room()
    own = replace(device_type("switch-48-1u"), slug="our-switch", model="Ours")
    lay.racks[1].rack.devices.append(Device(own, 10, name="SW-9"))
    d = D.place(D.move(D.from_layout(lay), "SW-9", 12), "A", "our-switch", 10, name="SW-8")
    after = D.into_layout(d, lay)
    assert after.racks[1].rack.devices[0] == Device(own, 12, name="SW-9")
    assert after.racks[0].rack.devices[-1].device_type == own


def test_types_budgets_and_rooms_change():
    from dataclasses import replace

    lay = room()
    d = D.from_layout(lay)
    b = replace(d.racks[1], rack_type="generic-2-post-45u", power_budget_w=5000)
    d = replace(d, name="New", racks=(d.racks[0], b), spaces=(D.Space("TR-1", "equipment-room"),))
    after = D.into_layout(d, lay)
    rack = after.racks[1].rack
    assert (after.name, rack.rack_type.slug, rack.power_budget_w) == (
        "New", "generic-2-post-45u", 5000)  # fmt: skip
    assert after.spaces[0].kind == "equipment-room"


def test_a_rack_taken_out_goes_from_the_floor():
    lay = room()
    after = D.into_layout(D.remove_rack(D.from_layout(lay), "B"), lay)
    assert [p.rack.name for p in after.racks] == ["A"] and after.patch_cables == [CORD]
    # without the rack its cables name, they stay for the check to report
    after = D.into_layout(D.remove_rack(D.from_layout(lay), "A"), lay)
    assert "No device" in D.check_patching(after)[0].message


@pytest.mark.parametrize(
    ("edit", "says"),
    [
        (lambda d: D.add_rack(d, "C", "generic-4-post-42u"), "no place on the floor"),
        (lambda d: D.add_space(d, "ER-1", kind="equipment-room"), "no place on the floor"),
        (lambda d: D.place(d, "B", "no-such-thing", 3), "not a device type"),
        (lambda d: D.add_rack(D.remove_rack(d, "B"), "B", "generic-4-post-42u"), "stands in TR-1"),
    ],
)
def test_what_a_design_cannot_place_is_refused(edit, says):
    lay = room()
    with pytest.raises(D.DesignError, match=says):
        D.into_layout(edit(D.from_layout(lay)), lay)


def test_patch_cables_are_checked_with_the_installed_modules():
    lay = room()
    lay.patch_cables.append("FE-1 2/1-2/2 to FP-B 3-4, lc-lc-duplex-om4-2m")
    lay.patch_cables[1] = "FE-1 2/1 + 2/2 to FP-B 3-4, lc-lc-duplex-om4-2m"
    assert D.check_patching(lay) == []
    assert "patching" in [r.name for r in lay.review().ran]
    lay.patch_cables.append("FP-A 1-2 to FP-B 5-6, lc-lc-duplex-om4-2m")
    (p,) = D.check_patching(lay)
    assert p.path == "patch_cables[2]" and "cabled twice" in p.message


def test_a_name_two_devices_have_is_told():
    lay = room()
    lay.racks[1].rack.devices.append(Device(device_type("fiber-enclosure-1u"), 5, name="FP-A"))
    (p,) = D.check_patching(lay)
    assert "name them apart" in p.hint


def test_layout_edits_keep_patch_cables_in_step():
    lay = change(room(), _key(room(), "FP-A"), name="Panel 1")
    assert lay.patch_cables == [CORD.replace("FP-A", '"Panel 1"')]
    assert D.check_patching(lay) == []
    for key in (_key(room(), "FP-B"), "rack:A"):
        with pytest.raises(LayoutError, match="patch cable"):
            remove(room(), key)
    assert change(room(), "layout", patch_cables=None).patch_cables == []


def _key(lay: Layout, name: str) -> str:
    from ictdesign.spaces.keys import device_key, rack_key

    p = lay.racks[0]
    return device_key(rack_key(lay, p), next(d for d in p.rack.devices if d.name == name))


def test_changes_say_which_cables_came_and_went():
    lay = room()
    after = D.into_layout(D.disconnect(D.from_layout(lay), 0), lay)
    assert [c.message for c in compare(lay, after)] == [f"Patch cable {CORD} is removed."]
