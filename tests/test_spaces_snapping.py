"""The page's own snapping stops a thing where the library does (#1283)."""

import json
import random
import shutil
import subprocess

import pytest

from ictdesign.spaces import placing
from ictdesign.spaces.placing import Target
from ictdesign.spaces.snapping import held, snapping_script

NODE = shutil.which("node")
RUN = """
const { held, asked, script } = JSON.parse(require("fs").readFileSync(0));
const restingPlace = new Function(script + "; return restingPlace;")();
console.log(JSON.stringify(asked.map(([x, y, reach]) => restingPlace(held, x, y, reach))));
"""
needs_node = pytest.mark.skipif(not NODE, reason="needs Node to run the page's script")

ROOM = """
room TR-1, 12 ft x 10 ft
guide G1, 50 in from north wall
rack R1, generic-2-post-45u
  rear 36 in from north wall
  left 24 in from west wall
rack R2, generic-2-post-45u
  front aligned with R1 front
  left 6 in from R1 right
panel LP-1, 20 in x 6 in, facing west
  rear 0 in from east wall
  left 24 in from north wall
box B1, 20 in x 30 in, facing east, clearance front 20 in
  rear 10 in from west wall
  right 5 in from south wall
"""


def rested(places, asked):
    given = json.dumps({"held": places, "asked": asked, "script": snapping_script()})
    ran = subprocess.run([NODE, "-e", RUN], input=given, capture_output=True, check=True, text=True)
    return json.loads(ran.stdout)


@needs_node
@pytest.mark.parametrize("name", ["R1", "R2", "LP-1", "B1"])
def test_the_script_stops_an_item_where_the_library_does(name):
    plan = placing.from_text(ROOM)
    rng = random.Random(7)
    asked = [(rng.uniform(-200, 3800), rng.uniform(-200, 3200), rng.choice((0, 40, 200)))
             for _ in range(400)]  # fmt: skip
    asked += [(round(x), round(y), reach) for x, y, reach in asked]
    places = held(placing.targets(plan, name), plan.item(name).extent_mm,
                  (plan.width_mm, plan.depth_mm))  # fmt: skip
    for (x, y, reach), said in zip(asked, rested(places, asked), strict=True):
        wanted = placing.snap(plan, name, x, y, reach_mm=reach)
        assert said["box"][:2] == pytest.approx([i.at_mm for i in wanted], abs=0.01), (x, y)
        for i, t in zip(wanted, said["caught"], strict=True):
            assert (t is not None) or i.off_mm > reach or i.why.endswith(" wall")
            assert t is None or t[3:5] == [i.statement, i.why]


@needs_node
def test_a_row_moves_along_one_axis_between_its_neighbors():
    """A row 1,200 mm deep with floor from 5,000 to 9,000 mm: it can stand at up to 7,800 mm."""
    stops = [Target("y", 6000, 0, "a", "where it stands"), Target("x", 100, 0, "b", "no")]
    places = held(stops, (4000, 1200), (20_000, 9000), low_mm=(0, 5000), step_mm=50, along="y")
    assert places["targets"] == [(1, 6000, 0, "a", "where it stands", None, None)]
    asked = [(120, 6030, 40), (120, 6030, 0), (120, 4000, 40), (120, 9999, 40)]
    near, free, before, past = rested(places, asked)
    assert near["box"] == [120, 6000, 4120, 7200]
    assert near["why"] == ["where it stands"] and near["caught"][0] is None
    assert [r["box"][1] for r in (free, before, past)] == [6050, 5000, 7800]
    assert free["caught"] == [None, None]


def test_what_it_moves_along_and_its_steps_are_checked():
    with pytest.raises(placing.PlanError, match="along is 'z'"):
        held([], (1, 1), (9, 9), along="z")
    with pytest.raises(placing.PlanError, match="step_mm"):
        held([], (1, 1), (9, 9), step_mm=0)


def test_the_script_writes_no_html_and_has_one_name():
    script = snapping_script()
    assert "innerHTML" not in script and "eval(" not in script
    assert script.count("\nfunction ") == 1
