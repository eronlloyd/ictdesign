"""Tests for ictdesign.spaces.project_parts: a project's own copy of its catalog parts."""

from dataclasses import replace

import pytest

from ictdesign.serialize import dumps, loads
from ictdesign.spaces.project_parts import KeptPart, ProjectParts, catalog_parts
from ictdesign.spaces.rack_equipment import equipment, equipment_items
from ictdesign.spaces.racks import DeviceType, RackError, device_type, device_types

SERVER = device_type("server-2u")


@pytest.fixture
def ours():
    return ProjectParts("P").take(SERVER, equipment("mgx-compute-tray"))


def _kinds(parts, *args, **kw):
    return [p.kind for p in parts.check(*args, **kw) if p.kind not in ("weight", "power")]


def test_no_slug_is_in_both_halves_of_the_catalog():
    assert not set(device_types()) & set(equipment_items())


def test_every_catalog_part_saves_and_loads_the_same():
    parts = ProjectParts("All").take(*catalog_parts().values())
    parts = parts.override("server-2u", "weighed", weight_kg=30)
    assert loads(dumps(parts)) == parts
    assert parts.catalog_changes() == []


def test_a_part_is_taken_once_and_kept(ours):
    assert ours.take(replace(SERVER, weight_kg=99)) == ours
    assert _kinds(ours) == []
    with pytest.raises(RackError, match="it has server-2u, mgx-compute-tray"):
        ours["nothing"]
    with pytest.raises(RackError, match="more than once"):
        ProjectParts("P", (KeptPart(SERVER), KeptPart(SERVER)))
    with pytest.raises(RackError, match="no slug"):
        ours.take(DeviceType("Box"))
    with pytest.raises(RackError, match="another part"):
        KeptPart(SERVER, device_type("server-1u"))


def test_an_override_needs_a_source_and_a_field_the_part_has(ours):
    changed = ours.override("server-2u", "Data sheet, rev. B", weight_kg=30, depth_mm=800)
    assert changed["server-2u"].source.endswith("weight_kg, depth_mm: Data sheet, rev. B")
    assert changed["server-2u"].source.startswith(SERVER.source.rstrip("."))
    assert {(c.field, c.new) for c in changed.own_changes()} == {
        ("weight_kg", 30), ("depth_mm", 800)}  # fmt: skip
    assert ours["server-2u"] == SERVER == device_type("server-2u")
    assert _kinds(changed) == []
    for source, values in ((" ", {"weight_kg": 30}), ("Data sheet", {})):
        with pytest.raises(RackError, match="where they come from"):
            ours.override("server-2u", source, **values)
    for field in ("height_mm", "source", "slug"):
        with pytest.raises(RackError, match=f"no {field} to change"):
            ours.override("server-2u", "Data sheet", **{field: 1})


def test_a_value_changed_by_hand_with_no_source_is_an_error():
    sly = ProjectParts("P").take(replace(SERVER, weight_kg=30))
    found = [p for p in sly.check() if p.kind == "source"]
    assert [p.severity for p in found] == ["error"]
    assert "its own weight_kg" in found[0].message


def test_a_later_catalog_is_reported_and_taken_in_when_asked(ours):
    ours = ours.override("server-2u", "weighed", weight_kg=30)
    later = {**catalog_parts(), "server-2u": replace(
        SERVER, weight_kg=29, maximum_draw=1500, source="Next edition.")}  # fmt: skip
    found = [p for p in ours.check(later) if p.kind == "catalog"]
    assert {p.severity for p in found} == {"warning"}
    assert [str(c).split(": ")[1] for c in ours.catalog_changes(later)] == [
        "the catalog now gives weight_kg as 29, and gave 27",
        "the catalog now gives maximum_draw as 1500, and gave 1400"]  # fmt: skip
    new = ours.update("server-2u", later)
    assert (new["server-2u"].weight_kg, new["server-2u"].maximum_draw) == (30, 1500)
    assert new["server-2u"].source == "Next edition. weight_kg: weighed"
    assert new.catalog_changes(later) == []
    assert [(c.old, c.new) for c in new.own_changes()] == [(29, 30)]
    # A part with no value of its own becomes the catalog's row.
    plain = ProjectParts("P").take(SERVER).update("server-2u", later)
    assert plain["server-2u"] == later["server-2u"]


def test_a_row_the_catalog_dropped_stays_in_the_project(ours):
    later = {s: p for s, p in catalog_parts().items() if s != "server-2u"}
    assert ["no longer" in p.message for p in ours.check(later) if p.kind == "catalog"] == [True]
    with pytest.raises(RackError, match="no row to take"):
        ours.update("server-2u", later)


def test_a_part_of_the_projects_own_needs_a_source_like_any_other():
    own = DeviceType("KVM drawer", 1, weight_kg=9, maximum_draw=20, slug="kvm-drawer")
    assert _kinds(ProjectParts("P").take(own)) == ["source"]
    assert _kinds(ProjectParts("P").take(replace(own, source="Data sheet"))) == []


def test_racks_are_compared_with_the_projects_parts(ours):
    ours = ours.override("server-2u", "weighed", weight_kg=30)
    racks = [ours["server-2u"], SERVER, SERVER, device_type("pdu-1u")]
    found = [p.message for p in ours.check(used=racks) if p.kind == "used"]
    assert found == [
        "Server, 2U is not as the project has it.",
        "PDU, horizontal, 1U is in a rack and not among the project's parts.",
    ]


def test_ports_changed_by_a_project_are_named_without_their_contents():
    switch = device_type("nvidia-sn2201")
    parts = ProjectParts("P").take(switch).override(switch.slug, "our build", interfaces=())
    assert [str(c) for c in parts.own_changes()] == [
        f"{switch.model}: interfaces is the project's own"]  # fmt: skip
