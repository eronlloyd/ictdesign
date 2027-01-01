"""Work that a design of many racks would repeat is done once. Counted, not timed, so that a busy
machine can't fail it."""

import importlib
import math
import random
from pathlib import Path
from xml.sax.saxutils import quoteattr

import pytest

from ictdesign import design, lines
from ictdesign.cabling import patching
from ictdesign.draw.svg import _quoted
from ictdesign.geometry import plan
from ictdesign.planning.floor import hall_file
from ictdesign.planning.floor.pod_fit import _holds, fit_pods
from ictdesign.planning.floor.pods import PodRacks
from ictdesign.planning.floor.rows import Room, Spacing
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.search import search
from ictdesign.planning.floor.walks import walks
from ictdesign.spaces import floor, racks, routes
from ictdesign.spaces.floor import Floor, Layout, Pathway, PlacedRack

search_module = importlib.import_module("ictdesign.planning.floor.search")
BUILDING = Path(__file__).parents[1] / "docs/blog/files/mixed-use-building.ifc"
TEXT = """rack A, generic-2-post-45u
U45 PP-1, patch-panel-24-1u
U44 SW-1, switch-48-poe-1u
rack B, generic-2-post-45u
U45 PP-2, patch-panel-24-1u
PP-1 1 to SW-1 interface 1, cat6a, 2 m
PP-2 1 to SW-1 interface 2, cat6a, 2 m
"""


@pytest.mark.parametrize("read", [design.check, design.cross_connect])
def test_a_design_is_read_once(monkeypatch, read):
    d = design.from_text(TEXT)
    cables, devices = [], []
    cable, device = patching._cable, patching.rackbuild._device
    monkeypatch.setattr(patching, "_cable", lambda *a: cables.append(a) or cable(*a))
    monkeypatch.setattr(
        patching.rackbuild, "_device", lambda *a, **k: devices.append(a) or device(*a, **k)
    )
    read(d)
    assert len(cables) == 2
    assert len(devices) == 3


def test_port_names_are_the_callers_own():
    """They are kept, so a caller that changes its list must not change the next one's."""
    ports = racks.PortTemplate("lc", 2, "LC {n}")
    ports.names().append("LC 3")
    assert ports.names() == ["LC 1", "LC 2"]


def test_words_and_cuts_are_where_they_were():
    """Against the plain way to find them, one character at a time."""
    rng = random.Random(1)
    for _ in range(2000):
        text = "".join(rng.choices(' ,\t"a1é', k=rng.randint(0, 12)))
        start = rng.randint(0, len(text))
        end = rng.randint(start, len(text))
        s = text[start:end]
        lead = len(s) - len(s.lstrip())
        want = lines.Word(s.strip(), start + lead, start + lead + len(s.strip()))
        assert lines.strip(text, start, end) == want, (text, start, end)
        plain = text.replace('"', "")
        at, pieces = 0, []
        for i, ch in enumerate([*plain, ","]):
            if ch == ",":
                pieces.append(lines.strip(plain, at, i))
                at = i + 1
        assert lines.cut(plain, ",") == pieces


@pytest.mark.parametrize("text", ["", "PP-1", "a & b", "3' 6\"", '"', "<a>", "a\nb\tc\rd", "é·"])
def test_attributes_are_escaped_as_before(text):
    assert _quoted(text) == quoteattr(text)


def test_a_point_is_looked_at_along_one_ray(monkeypatch):
    """Not along a full turn of them, for each point of a floor."""
    walls = [((2000.0, 1000.0), (2000.0, 4000.0)), ((3000.0, 0.0), (3000.0, 2000.0))]
    rng, rays, hit = random.Random(2), [], plan._hit
    monkeypatch.setattr(plan, "_hit", lambda *a: rays.append(a) or hit(*a))
    for _ in range(300):
        at = (0.0, 2500.0)
        x, y = rng.uniform(1, 6000), rng.uniform(0, 5000)
        d, angle = math.hypot(x, y - 2500), math.degrees(math.atan2(2500 - y, x))
        fan = plan.visibility(at, walls, radius_mm=d + 1, start_deg=angle, end_deg=angle)
        rays.clear()
        assert plan.ray_length(at, angle, walls, d + 1) == fan[0][1]
        assert len(rays) == len(walls)


def test_asking_whether_a_room_holds_so_many_pods_agrees_with_the_best_plan():
    sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(6, 16))
    racks = PodRacks(su=("NET", "R1", "R2"), sus=4, network=(("SPINE", 4),), mda=4, mdas=1)
    found = set()
    for length_mm in range(9_000, 42_000, 4_700):
        columns = tuple((x, 7_000, x + 400, 7_400) for x in range(8_000, length_mm, 9_000))
        room = Room(length_mm, 16_000, columns)
        try:
            best = len(fit_pods(room, sizes, racks).best.pods)
        except RuleError:
            best = 0
        found.add(best)
        assert [_holds(room, sizes, racks, None, n) for n in range(best + 3)] == [
            n <= best for n in range(best + 3)
        ]
    assert len(found) > 2


def test_a_rack_is_cut_off_when_no_place_before_it_is_reached():
    hall = hall_file.example()
    made = search(**hall.request(hall.ruleset())).designs[0].layout
    far = walks(made)
    labels = far._found.labels
    some = {k: v for k, v in labels.items() if k[0] % 3}  # leaves racks with nothing before them
    for reached in (labels, some, {}):
        for r in made.racks[::25]:
            assert far._floor.reached(r, reached) == (far._floor.front(r, reached) is not None)


def test_what_holds_a_part_of_a_building_is_looked_up_once_for_all_its_floors(monkeypatch):
    pytest.importorskip("ifcopenshell")
    from ictdesign.ifc import read
    from ictdesign.ifc.site import floors_from_ifc

    looked, holder = [], read._Reader._holder
    monkeypatch.setattr(
        read._Reader, "_holder", lambda self, obj: looked.append(obj.id()) or holder(self, obj)
    )
    floors = floors_from_ifc(BUILDING)
    assert len(floors) == 5
    assert len(looked) == len(set(looked))
    monkeypatch.undo()
    for _, model in floors:  # each floor is what reading it alone gives
        alone = read.read_ifc(BUILDING, story=model.story_key.removeprefix("ifc:"), kernel=True)
        assert alone == model


def test_racks_and_pathways_are_sized_once_to_find_where_they_meet(monkeypatch):
    kind = racks.rack_type("generic-cabinet-42u-600x1070")
    placed = [PlacedRack(racks.Rack(kind, name=f"R{n}"), 600 * n, 1000) for n in range(12)]
    ways = [Pathway(f"W{n}", ((0, 300 * n), (6900, 300 * n))) for n in range(9)]
    ways.append(Pathway("Short", ((-3000, 1500), (-100, 1500))))  # its end drops into the first
    room = Layout(floor=Floor(9000, 4000), racks=placed, pathways=ways)
    sized, frame = [], floor.frame
    monkeypatch.setattr(floor, "frame", lambda t: sized.append(t) or frame(t))
    met = routes.drops(room)
    assert len(sized) == len(placed)
    monkeypatch.undo()
    alone = [
        (n, d.pathway, d.point, d.vertical_mm)
        for n, p in enumerate(placed)
        for w in ways
        for d in routes.drops(Layout(floor=Floor(9000, 4000), racks=[p], pathways=[w]))
    ]
    assert [(d.rack, d.pathway, d.point, d.vertical_mm) for d in met] == alone
    assert (0, "Short", (-100, 1500)) in [x[:3] for x in alone]
    assert len({d.pathway for d in met}) > 2


def test_a_pathway_with_no_length_meets_no_rack():
    assert routes.drops(Layout(floor=Floor(9000, 4000), pathways=[Pathway("W", ((1, 1),))])) == []


def test_a_plan_that_waits_in_a_search_keeps_its_cables(monkeypatch):
    """Fewer are laid again than when none are kept, and the layouts are the same."""
    hall = hall_file.example()
    laid, cabling = [], search_module.cabling
    monkeypatch.setattr(
        search_module, "cabling", lambda *a, **k: laid.append(a) or cabling(*a, **k)
    )

    def first_start():
        laid.clear()
        told = []
        found = search(
            **hall.request(hall.ruleset()), progress=told.append, stop=lambda: bool(told)
        )
        return len(laid), [(d.goals, d.limits, d.cabling.plan) for d in found.designs]

    kept, layouts = first_start()
    monkeypatch.setattr(search_module, "_HELD", 0)
    again, same = first_start()
    assert layouts and layouts == same
    assert kept < again
