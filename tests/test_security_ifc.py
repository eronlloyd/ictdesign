import doctest

import pytest

from ictdesign.ifc.model import IfcModel
from ictdesign.security import ifc
from ictdesign.security.doors import DoorError, Hardware, HardwareSet, Opening
from ictdesign.security.ifc import KINDS, barrier, device, door, fence, ifc_class
from ictdesign.security.perimeter import Barrier, Fence

try:
    import ifcopenshell  # noqa: F401 (only to skip the write tests without it)

    HAS_IFC = True
except ImportError:  # pragma: no cover
    HAS_IFC = False
needs_ifc = pytest.mark.skipif(not HAS_IFC, reason="needs ifcopenshell")

OPENING = Opening("101A", width_mm=915, height_mm=2134, fire_rating_min=90, handing="RHR",
                  hardware_set="03")  # fmt: skip
SET = HardwareSet("03", (Hardware("hinge", quantity=3),
                         Hardware("electric-strike", fail="secure"),
                         Hardware("door-position-switch")))  # fmt: skip


def test_module_doctests():
    assert doctest.testmod(ifc).failed == 0


@pytest.mark.parametrize("schema", ["IFC4X3_ADD2", "IFC4"])
def test_every_kind_resolves_in_both_schemas(schema):
    for kind in KINDS:
        cls, predefined, object_type = ifc_class(kind, schema=schema)
        assert cls.startswith("Ifc")
        if predefined == "USERDEFINED":
            assert object_type


def test_ifc4_lacks_turnstiles_and_recorders():
    assert ifc_class("turnstile", schema="IFC4") == ("IfcDoor", "USERDEFINED", "TURNSTILE")
    assert ifc_class("recorder", schema="IFC4")[1:] == ("USERDEFINED", "RECORDINGEQUIPMENT")


def test_unknown_kind():
    with pytest.raises(DoorError):
        ifc_class("moat")


def test_door_carries_its_schedule_entry():
    d, *parts = door(OPENING, SET, at=(0, 0, 0))
    props = dict(d.psets)
    assert dict(props["Pset_DoorCommon"])["FireRating"] == ("IfcLabel", "90 min")
    assert dict(props["ICTD_Door"])["HardwareSet"] == ("IfcLabel", "03")
    assert [p.parent for p in parts] == [d.key, d.key]
    assert dict(d.attributes)["OverallWidth"] == 915.0


def test_a_pair_is_a_double_door():
    pair = Opening("102", width_mm=1830, height_mm=2134, leaves=2, handing="LH")
    assert dict(door(pair, at=(0, 0, 0))[0].attributes)["OperationType"] == (
        "DOUBLE_DOOR_SINGLE_SWING"
    )


def test_keys_are_stable():
    assert door(OPENING, SET, at=(0, 0, 0))[1].key == door(OPENING, SET, at=(5, 5, 0))[1].key


@needs_ifc
@pytest.mark.parametrize("schema", ["IFC4X3_ADD2", "IFC4"])
def test_written_model_is_valid(schema):
    import ifcopenshell.validate

    from ictdesign.ifc.write import model_to_ifc

    m = IfcModel(schema, "P", "Site", "Building", "Level 1", "story:L1", 0.0)
    m.elements += door(OPENING, SET, at=(1000, 0, 0), schema=schema)
    kinds = [k for k in KINDS if k not in ("door", "fence", "vehicle-barrier")]
    for i, k in enumerate(kinds):
        m.elements.append(device(k, f"{k}-1", at=(i * 300.0, 2000, 2400), schema=schema))
    m.elements.append(fence(Fence("F", [(0, 0), (10, 0), (10, 8), (0, 8)]), schema=schema))
    m.elements.append(barrier(Barrier("B", [(2, -2), (8, -2)], "K12"), schema=schema))
    f = model_to_ifc(m, issued="2026-12-19")
    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(f, log, express_rules=True)
    assert log.statements == []
    (d,) = [d for d in f.by_type("IfcDoor") if d.Name == "101A"]
    assert (d.OperationType, d.OverallWidth) == ("SINGLE_SWING_RIGHT", 915.0)
    assert len(f.by_type("IfcRailing")) == 1
    assert {s.PredefinedType for s in f.by_type("IfcSensor")} >= {"CONTACTSENSOR",
                                                                  "IDENTIFIERSENSOR"}  # fmt: skip
