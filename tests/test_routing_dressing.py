"""Tray dressing (#605, R21): rows W1 to W6, proposed in #605 and awaiting approval."""

from ictdesign.cabling.cables import CableLine
from ictdesign.draw.svg import to_svg
from ictdesign.routing import build
from ictdesign.routing.assign import Request, assign
from ictdesign.routing.catalog import _cab, _room, _tray
from ictdesign.routing.dressing import dress, kind_of, section_view
from ictdesign.routing.verify import verify_assignment

CAT6A = CableLine.of("cat6a", 1)
FIBER = CableLine.custom(3.0, 1, label="MPO-12 jumper", min_bend_radius_mm=30)


def _row(per_rack: int = 8, line=CAT6A):
    """A tray over a source cabinet and six cabinets along it, those on the tray's left
    (north) and right (south) taking turns, with ``per_rack`` cables from the source to each."""
    lay = _room(12000, 6000)
    _cab(lay, "S", 1000, 2300)
    for k in range(6):
        _cab(lay, f"A{k}", 2500 + k * 1400, 2300 if k % 2 == 0 else 2630,
             facing="south" if k % 2 == 0 else "north")  # fmt: skip
    lay.pathways.append(_tray("Main", ((500, 3000), (11000, 3000)), 2400))
    reqs = [Request(f"C{k}{j}", "rack:S", f"rack:A{k}", line)
            for k in range(6) for j in range(per_rack)]  # fmt: skip
    a = assign(build(lay), lay, reqs)
    assert all(p.route for p in a.placed) and verify_assignment(a, lay) == []
    return lay, a


def test_w1_each_cable_lies_on_the_side_it_drops_from_and_crosses_none():
    lay, a = _row()
    (main,) = dress(a, lay)
    assert main.crossings == () and main.moves == ()
    lies = {x.name: x for x in main.lies}
    for x in lies.values():
        assert x.leaves == ("left" if x.name[1] in "024" else "right")
    names = main.order[0][1]
    lefts = [n for n in names if lies[n].leaves == "left"]
    rights = [n for n in names if lies[n].leaves == "right"]
    assert names == (*lefts, *rights)  # the left side's cables, then the right side's
    # outermost on each side: the cables that leave first
    assert [lies[n].end_mm for n in lefts] == sorted(lies[n].end_mm for n in lefts)
    assert [lies[n].end_mm for n in rights] == sorted((lies[n].end_mm for n in rights),
                                                       reverse=True)  # fmt: skip
    assert len(main.lies) == 48


def test_w2_fill_by_section_between_drop_offs_and_the_densest_named():
    lay, a = _row()
    (main,) = dress(a, lay)
    counts = [len(s.cables) for s in main.sections]
    assert counts == [48, 40, 32, 24, 16, 8]  # a section ends at every drop-off
    assert [s.fill_pct for s in main.sections] == sorted((s.fill_pct for s in main.sections),
                                                         reverse=True)  # fmt: skip
    assert main.densest is main.sections[0]
    assert main.densest.fill_pct <= main.densest.limit_pct
    for s in main.sections:
        assert all(main.on((s.start_mm + s.end_mm) / 2)[k].name in s.cables
                   for k in range(len(s.cables)))  # fmt: skip


def test_w3_fiber_and_copper_keep_to_lanes_sized_by_their_share():
    lay = _room(12000, 6000)
    _cab(lay, "S", 1000, 2300)
    _cab(lay, "T", 6000, 2300)
    lay.pathways.append(_tray("Main", ((500, 3000), (11000, 3000)), 2400))
    reqs = [Request(f"F{k}", "rack:S", "rack:T", FIBER) for k in range(20)]
    reqs += [Request(f"K{k}", "rack:S", "rack:T", CAT6A) for k in range(10)]
    a = assign(build(lay), lay, reqs)
    (main,) = dress(a, lay)
    lanes = dict(main.lanes)
    assert set(lanes) == {"copper", "fiber"} and sum(lanes.values()) == main.width_mm
    area = {k: sum(r.cable.area_total_mm2 for r in reqs if kind_of(r) == k) for k in lanes}
    assert abs(lanes["copper"] / lanes["fiber"] - area["copper"] / area["fiber"]) < 0.01
    by_lane = dict(main.order)
    assert all(n.startswith("K") for n in by_lane["copper"])
    assert all(n.startswith("F") for n in by_lane["fiber"])


def test_w4_cables_leaving_by_a_branch_lie_on_its_side_before_the_tee():
    lay = _room(12000, 8000)
    _cab(lay, "S", 1000, 2300)
    _cab(lay, "E", 9500, 2300)
    _cab(lay, "N", 5700, 5500)
    lay.pathways += [_tray("Main", ((500, 3000), (11000, 3000)), 2400),
                     _tray("Branch", ((6000, 3000), (6000, 6500)), 2400)]  # fmt: skip
    reqs = [Request(f"B{k}", "rack:S", "rack:N", CAT6A) for k in range(6)]
    reqs += [Request(f"M{k}", "rack:S", "rack:E", CAT6A) for k in range(6)]
    a = assign(build(lay), lay, reqs)
    assert all(p.route for p in a.placed)
    main = next(t for t in dress(a, lay) if t.pathway == "Main")
    lies = {x.name: x for x in main.lies}
    assert {lies[f"B{k}"].leaves for k in range(6)} == {"left"}  # the branch goes north
    names = main.order[0][1]
    assert names[:6] == tuple(sorted(names[:6])) and {n[0] for n in names[:6]} == {"B"}
    assert main.crossings == () and main.moves == ()


def test_w4_a_cable_that_changes_side_is_a_move_and_its_crossings_named():
    lay = _room(12000, 6000)
    _cab(lay, "S", 1000, 2300)  # drops in by the left (north) edge
    _cab(lay, "R", 4000, 2630, facing="north")  # by the right (south) edge
    _cab(lay, "Z", 8000, 2300)  # by the left
    _cab(lay, "W", 10000, 2300)  # by the left, past Z
    lay.pathways.append(_tray("Main", ((500, 3000), (11000, 3000)), 2400))
    reqs = [Request(f"Z{k}", "rack:S", "rack:Z", CAT6A) for k in range(3)]
    reqs += [Request(f"W{k}", "rack:S", "rack:W", CAT6A) for k in range(3)]
    reqs.append(Request("X0", "rack:R", "rack:Z", CAT6A))  # joins right, leaves left
    a = assign(build(lay), lay, reqs)
    (t,) = dress(a, lay)
    lies = {x.name: x for x in t.lies}
    assert (lies["X0"].joins, lies["X0"].leaves) == ("right", "left")
    assert t.moves == ("X0",)
    assert t.crossings and {who for who, _, _ in t.crossings} == {"X0"}
    for _, crossed, at in t.crossings:
        assert lies[crossed].start_mm < at < lies[crossed].end_mm
    assert {c for _, c, _ in t.crossings} <= {f"W{k}" for k in range(3)} | {
        f"Z{k}" for k in range(3)
    }


def test_w5_layers_within_the_stacking_depth_and_the_first_to_drop_on_top():
    lay, a = _row(per_rack=10)  # 60 cables: more than the 300 mm tray lays side by side
    (main,) = dress(a, lay)
    assert main.layers == 2
    first = main.sections[0]
    stack = main.stack((first.start_mm + first.end_mm) / 2)["copper"]
    assert len(stack) == 2 and sum(len(r) for r in stack) == 60
    lies = {x.name: x for x in main.lies}
    bottom, top = stack
    assert max(lies[n].end_mm for n in top) <= min(lies[n].end_mm for n in bottom)
    depth = len(stack) * CAT6A.od_mm
    assert depth <= 152.4  # within the 6 in stacking depth


def test_w6_a_section_view_at_each_drop_off():
    lay, a = _row()
    (main,) = dress(a, lay)
    for s in main.sections:
        d = section_view(main, s.start_mm + 1)
        svg = to_svg(d)
        assert svg.count("<circle") == len(main.on(s.start_mm + 1))
        assert "Main at" in svg


def test_dressing_is_deterministic():
    lay, a = _row()
    assert dress(a, lay) == dress(a, lay)
