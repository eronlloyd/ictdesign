"""Files written before the library was renamed from ictdesigntools (0.4 and earlier) still read."""

import json
from pathlib import Path

import pytest

from ictdesign import serialize
from ictdesign.draw import Drawing, Rect
from ictdesign.draw.store import FORMAT, OLD_FORMAT, dumps, loads, svg_with_model
from ictdesign.serialize import SerializationError, from_dict, json_schema, to_dict
from ictdesign.spaces.capacity import FORMAT as PLAN_FORMAT
from ictdesign.spaces.capacity import OLD_SCHEMAS, SCHEMA, CapacityPlan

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


@pytest.mark.parametrize("old_schema", OLD_SCHEMAS)
def test_a_capacity_plan_of_an_old_header_reads(old_schema):
    text = PLAN.read_text(encoding="utf-8")
    header = f'format = "{PLAN_FORMAT}"\nschema = {SCHEMA}\n'
    assert header in text
    old = text.replace(header, f'schema = "{old_schema}"\n')
    assert CapacityPlan.loads(old) == CapacityPlan.loads(text)


# --- files written by the real ictdesigntools 0.4.1 ------------------------------------------

OLD_FILES = Path(__file__).resolve().parent / "data" / "ictdesigntools-0.4.1"
RECORDS = sorted(p for p in OLD_FILES.glob("*.json") if p.name != "drawing.json")


def test_every_model_of_0_4_1_has_a_record_and_still_exists():
    assert len(RECORDS) == 9  # the models 0.4.1 had; a model added later has no 0.4.1 file
    assert {p.stem for p in RECORDS} <= set(serialize.MODELS)


@pytest.mark.parametrize("path", RECORDS, ids=lambda p: p.stem)
def test_a_record_written_by_0_4_1_reads_and_writes_the_same_fields(path):
    old = json.loads(path.read_text(encoding="utf-8"))
    assert old["format"] == f"ictdesigntools.{path.stem}"
    new = to_dict(serialize.load(path))
    assert new["format"] == f"ictdesign.{path.stem}"
    assert {**new, "format": old["format"]} == old


@pytest.mark.parametrize("name", ["drawing.json", "drawing.svg"])
def test_a_drawing_stored_by_0_4_1_reads(name):
    assert loads((OLD_FILES / name).read_text(encoding="utf-8")).drawing == a_drawing()


def test_a_capacity_plan_written_by_0_4_1_reads():
    old = (OLD_FILES / "plan.toml").read_text(encoding="utf-8")
    assert old.startswith(f'schema = "{OLD_SCHEMAS[1]}"')
    assert CapacityPlan.loads(old) == CapacityPlan.loads(PLAN.read_text(encoding="utf-8"))
