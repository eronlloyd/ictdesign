"""Files written before the library was renamed from ictdesigntools (0.4 and earlier) still read."""

import json
from pathlib import Path

import pytest

from ictdesign import serialize
from ictdesign.draw import Drawing, Rect
from ictdesign.draw.store import FORMAT, OLD_FORMAT, dumps, loads, svg_with_model
from ictdesign.serialize import SerializationError, from_dict, json_schema, to_dict
from ictdesign.spaces.capacity import OLD_SCHEMA, SCHEMA, CapacityPlan

from .test_serialize import a_rack

PLAN = Path(__file__).resolve().parent.parent / "examples" / "capacity" / "dc1-rev-a.toml"


def a_drawing() -> Drawing:
    return Drawing(view=(0, 0, 10, 10), title="Old").add(Rect(0, 0, 4, 4))


def test_records_now_carry_the_new_prefix():
    data = to_dict(a_rack())
    assert data["format"] == "ictdesign.rack"


def test_a_record_with_the_old_prefix_reads():
    rack = a_rack()
    old = {**to_dict(rack), "format": "ictdesigntools.rack"}
    assert from_dict(old) == rack
    assert from_dict(old, "rack") == rack
    assert from_dict(old, "ictdesigntools.rack") == rack


def test_a_record_of_another_model_is_still_refused():
    old = {**to_dict(a_rack()), "format": "ictdesigntools.cable"}
    with pytest.raises(SerializationError, match="format"):
        from_dict(old, "rack")


def test_the_schemas_accept_both_prefixes():
    assert json_schema("rack")["properties"]["format"] == {
        "enum": ["ictdesign.rack", "ictdesigntools.rack"]
    }
    assert serialize.OLD_PREFIX == "ictdesigntools."


def test_a_drawing_saved_by_ictdesigntools_reads():
    text = dumps(a_drawing())
    doc = json.loads(text)
    assert doc["format"] == FORMAT == "ictdesign.drawing"
    old = json.dumps({**doc, "format": OLD_FORMAT})
    assert loads(old).drawing == a_drawing()


def test_an_svg_saved_by_ictdesigntools_reads():
    svg = svg_with_model(a_drawing()).decode("utf-8")
    assert 'id="ictdesign-model"' in svg
    old = svg.replace('id="ictdesign-model"', 'id="ictdesigntools-model"').replace(
        f'"format": "{FORMAT}"', f'"format": "{OLD_FORMAT}"'
    )
    assert loads(old).drawing == a_drawing()


def test_a_capacity_plan_of_the_old_schema_reads():
    text = PLAN.read_text(encoding="utf-8")
    assert f'schema = "{SCHEMA}"' in text
    old = text.replace(f'schema = "{SCHEMA}"', f'schema = "{OLD_SCHEMA}"')
    assert CapacityPlan.loads(old) == CapacityPlan.loads(text)
