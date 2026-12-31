"""The sheets of a hall's areas and of its walks, and the fill of each tray tier on a layer of its
own (#994, rows Z8 to Z10)."""

import doctest
import io

import pypdf
import pytest

from ictdesign.planning.floor import floor_sheets as module
from ictdesign.planning.floor.doors import pod_walks
from ictdesign.planning.floor.floor_sheets import floor_parts, legs
from ictdesign.planning.floor.hall_file import example, example_texts, load
from ictdesign.planning.floor.hall_results import finish, results
from ictdesign.planning.floor.hall_set import hall_sheets
from ictdesign.planning.floor.pod_cables import add_tray_tiers
from ictdesign.planning.floor.search import search
from ictdesign.planning.floor.walks import walks
from ictdesign.routing.density_report import OVER_COLOR
from ictdesign.spaces.floor import Floor, Keepout, Layout, Space, floor_plan, rect
from ictdesign.spaces.racks import Rack, RackType

DOORS = """
[doors]
[[doors.door]]
name = "Way in"
use = ["check-in", "equipment"]
[[doors.door]]
name = "*"
use = ["emergency"]
"""


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    folder = tmp_path_factory.mktemp("hall")
    text, rules = example_texts()[:2]
    (folder / "rules.toml").write_text(rules)
    (folder / "hall.toml").write_text(text + DOORS)
    hall = load(folder / "hall.toml")
    found = search(**hall.request(), target_value=4)
    best = finish(hall, found.designs[:1])[0]
    return hall, found, best, hall_sheets(hall, best)


def sheet(hall_set, title):
    return next(s for s in hall_set.sheets if s.title == title)


def test_the_docs_example():
    assert doctest.testmod(module).failed == 0


# --- Z8: a layer for each tray tier ---------------------------------------------------------------


def test_the_pdf_has_a_layer_for_each_tray_tier_hidden_at_first(made):
    pdf = pypdf.PdfReader(io.BytesIO(made[3].pdf()))
    layers = pdf.trailer["/Root"]["/OCProperties"]
    hidden = {x.idnum for x in layers["/D"]["/OFF"]}
    named = {x.get_object()["/Name"]: x.idnum in hidden for x in layers["/OCGs"]}
    assert {n: off for n, off in named.items() if n.startswith("Tray tier")} == {
        "Tray tiers": False,
        "Tray tier 1": True,
        "Tray tier 2": True,
    }


def test_each_layer_shows_the_fill_of_its_own_tray_tier(made):
    cabling = made[2].design.cabling
    d = add_tray_tiers(floor_plan(cabling.layout, clearances=False, problems=False), cabling)
    for tier in (1, 2):
        drawn = [i for i in d.items if i.layer == f"tray-tiers/{tier}"]
        strips = [i.title for i in drawn if getattr(i, "title", "")]
        assert len(strips) == sum(s.fill.tier == tier for s in cabling.stretches()) > 0
        assert all(f"tray tier {tier}: " in s for s in strips)
        assert f"Tray tier {tier}, share of the fill limit in use:" in {
            getattr(i, "text", "") for i in drawn
        }
        assert OVER_COLOR in {getattr(i, "fill", "") for i in drawn}  # the key is complete


def test_a_hall_with_one_tray_tier_has_no_such_layers(tmp_path):
    text, rules = example_texts()[:2]
    (tmp_path / "rules.toml").write_text(rules)
    (tmp_path / "hall.toml").write_text(text.replace("tray_tier = 2", "tray_tier = 1"))
    hall = load(tmp_path / "hall.toml")
    best = search(**hall.request(), target_value=2).best
    d = floor_plan(best.layout, clearances=False, problems=False)
    before = len(d.items)
    assert len(add_tray_tiers(d, best.cabling).items) == before
    assert "tray-tiers" not in d.layers


# --- Z9: areas and orientation --------------------------------------------------------------------


def small_hall():
    """A room of 10 by 6 m with a notch of 2 by 1 m, a pod of two rows, and a column half in it."""
    walls = [(0, 0), (8000, 0), (8000, 1000), (10_000, 1000), (10_000, 6000), (0, 6000)]
    column = Keepout("A1", rect(900, 2000, 200, 200), "column")
    room = Layout(Floor("Hall", walls, [column]))
    pod = Space("eda", "Pod 1", rect(1000, 1000, 1800, 4000))
    room.spaces.append(pod)
    kind = RackType("600", u_height=42, outer_width_mm=600, outer_depth_mm=1000)
    for n in range(3):
        for row, y, facing in (("Row 1", 1000, "south"), ("Row 2", 4000, "north")):
            rack = Rack(kind, name=f"R{n}-{row}")
            room.place(rack, 1000 + n * 600, y, facing=facing, space=pod)
    return room


def test_a_small_halls_areas_are_as_by_hand():
    parts = {p.name: p for p in floor_parts(small_hall())}
    pod = parts["Pod 1"]
    assert pod.area_m2 == pytest.approx(1.8 * 4)
    assert (pod.runs, pod.faces) == ("east to west", ("north", "south"))
    assert parts["Columns"].area_m2 == pytest.approx(0.1 * 0.2)  # half of it is in the pod
    assert parts["Corridors and open floor"].area_m2 == pytest.approx(60 - 2 - 7.2 - 0.02)


def test_the_areas_add_up_to_the_floor(made):
    layout = made[2].layout
    parts = floor_parts(layout)
    assert sum(p.area_m2 for p in parts) == pytest.approx(layout.floor.area_m2)
    assert min(p.area_m2 for p in parts) > 0
    assert [p.name for p in parts if p.kind == "area"] == [s.name for s in layout.spaces]
    for s, p in zip(layout.spaces, parts, strict=False):
        assert set(p.faces) == {r.facing for r in layout.racks if r.space is s}


def test_rows_that_run_north_to_south():
    room = small_hall()
    for r in room.racks:
        r.facing = "east" if r.facing == "south" else "west"
    assert floor_parts(room)[0].runs == "north to south"
    assert floor_parts(room)[0].faces == ("east", "west")


def test_the_sheet_lists_every_part_and_points_every_row(made):
    s = sheet(made[3], "Areas and orientation")
    layout = made[2].layout
    rows = [r for t in s.tables for r in t[0].rows]
    parts = floor_parts(layout)
    assert [r[1].replace("\n", " ") for r in rows] == [p.name for p in parts] + ["The whole floor"]
    assert float(rows[-1][3].replace(",", "")) == layout.floor.area_m2
    arrows = [i.title for i, _, _ in s.views[0].drawing.walk()
              if getattr(i, "title", "").startswith("faces ")]  # fmt: skip
    faces = {r.group.name: r.facing for r in layout.racks}
    assert sorted(arrows) == sorted(f"faces {f}" for f in faces.values())


# --- Z10: walking distances -----------------------------------------------------------------------


def test_the_legs_add_up_to_the_walk(made):
    layout = made[2].layout
    for walk in (walks(layout).longest, *pod_walks(layout).walks.values()):
        assert sum(leg.length_mm for leg in legs(walk)) == pytest.approx(walk.length_mm)
        for leg in legs(walk):
            (x0, y0), (x1, y1) = leg.start, leg.end
            assert ("east" in leg.way) == (x1 - x0 > abs(y1 - y0) / 2)
            assert ("north" in leg.way) == (y0 - y1 > abs(x1 - x0) / 2)


def test_the_sheet_says_what_the_results_say(made):
    hall, found, _, hall_set = made
    said = results(hall, hall.ruleset(), found)["walks"]
    out, inside, blocked, pods = (t[0] for t in sheet(hall_set, "Walking distances").tables)
    for table, total in ((out, said["out_m"]), (inside, said["longest_m"])):
        *each, last = [float(r[3]) for r in table.rows]
        assert last == pytest.approx(total, abs=0.006)
        assert sum(each) == pytest.approx(total, abs=0.006 * len(each))
    for table, there in ((blocked, said["blocked"]), (pods, said["to_pods"])):
        told = {r[0]: float(r[2]) for r in table.rows}
        assert told == {k: pytest.approx(v, abs=0.006) for k, v in there.items()}


def test_no_walks_without_doors_to_walk_to():
    hall = example()
    best = finish(hall, search(**hall.request(), target_value=4).designs[:1])[0]
    titles = [s.title for s in hall_sheets(hall, best).sheets]
    assert "Areas and orientation" in titles
    assert "Walking distances" not in titles
