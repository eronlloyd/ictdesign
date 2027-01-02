"""The JSON Schema of a hall's file (Z5, #994)."""

import json
import re
import tomllib
from pathlib import Path

import pytest

from ictdesign.planning.floor.brief_blocks import BriefBlock
from ictdesign.planning.floor.hall_brief import BriefDoor, HallBrief
from ictdesign.planning.floor.hall_file import example_texts, loads
from ictdesign.planning.floor.hall_schema import hall_schema
from ictdesign.planning.floor.rules import RuleError

from .test_serialize import validate

ROOT = Path(__file__).parents[1]
HEAD = {"format": "ictdesign.hall-layout", "schema": 1}
HALL = example_texts()[0]
SCHEMA = hall_schema()
# Their TOML is of a loss budget, a case and a hall template.
OTHER = ("command-line.md", "planning.md", "study-a-hall-template.md")


def in_the_guides():
    """Every TOML block of a hall's file in the guides, a part of one as a file that extends it."""
    for page in sorted((ROOT / "docs/howto").rglob("*.md")):
        if page.name in OTHER:
            continue
        for n, text in enumerate(re.findall(r"^```toml[^\n]*\n(.*?)^```", page.read_text(),
                                            re.S | re.M)):  # fmt: skip
            data = tomllib.loads(text)
            if data.get("format", HEAD["format"]) == HEAD["format"]:
                whole = data if "format" in data else {**HEAD, "extends": "hall.toml", **data}
                yield pytest.param(whole, id=f"{page.stem}-{n}")


@pytest.mark.parametrize("data", list(in_the_guides()))
def test_z5_the_examples_in_the_guides_pass(data):
    assert validate(data, SCHEMA) == []


def test_z5_the_example_with_all_its_comments_taken_out_passes():
    assert validate(tomllib.loads(HALL), SCHEMA) == []
    parts = [p for p in re.split(r"\n\s*\n", HALL) if re.search(r"^# \[", p, re.M)]
    assert len(parts) > 8
    for part in parts:
        marked = re.compile(r"# ([a-z_]+ = |\[+[\w.]+\]+\s*(#|$))")
        text = "\n".join(x[2:] for x in part.splitlines() if marked.match(x))
        data = tomllib.loads(text)
        assert validate({**HEAD, "extends": "hall.toml", **data}, SCHEMA) == [], text


def test_z5_a_brief_passes():
    blocks = (BriefBlock("GPU", "dgx-gb200", count=1), BriefBlock("New", "amd-helios"))
    brief = HallBrief(60_000, 40_000, doors=(BriefDoor("west", 800),), blocks=blocks)
    assert validate(tomllib.loads(brief.texts()["hall.toml"]), SCHEMA) == []


@pytest.mark.parametrize(("old", "new", "at"), [
    ("sus = 8 ", "suz = 8 ", ".pods.suz: not allowed"),
    ("sus = 8 ", 'sus = "8" ', ".pods.sus: not integer"),
    ("quantity = 144", "quantiti = 144", ".cable[1].quantiti: not allowed"),
    ("[search]", "[surch]", ".surch: not allowed"),
    ('name = "Hall 1"', 'given = ["x"]', ".given: not allowed"),
])  # fmt: skip
def test_z5_a_wrong_field_is_marked_where_the_loader_refuses_it(old, new, at):
    text = HALL.replace(old, new, 1)
    assert text != HALL
    assert any(e == at for e in validate(tomllib.loads(text), SCHEMA))
    with pytest.raises(RuleError):
        loads(text)


def test_z5_a_file_gives_its_room_or_extends_another():
    assert validate(HEAD, SCHEMA) == [": matches no option"]
    assert validate({**HEAD, "extends": "hall.toml", "leave_out": ["racking"]}, SCHEMA) == []


def test_z5_a_validator_takes_it():
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.Draft202012Validator.check_schema(SCHEMA)
    jsonschema.validate(tomllib.loads(HALL), SCHEMA)


def test_z5_the_published_schema_is_this_one():
    for folder in ("docs/schemas", "src/ictdesign/schemas"):
        assert json.loads((ROOT / folder / "hall-layout-1.schema.json").read_text()) == SCHEMA
