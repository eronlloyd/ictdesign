import pytest

from ictdesign.draw import to_svg
from ictdesign.spaces.floor import Floor, Grid, Layout, Pathway, floor_plan, rect
from ictdesign.spaces.racks import Rack, rack_type
from ictdesign.spaces.routes import drops, lengths, route

CAB = "generic-cabinet-42u-600x1070"


def hall():
    lay = Layout(Floor("Room", rect(0, 0, 12000, 9600), grids=(Grid(),)))
    cab = Rack(rack_type(CAB))  # 2000 mm tall: 700 mm up to a tray at 2700 mm
    a = lay.place(cab, 1200, 1330)
    b = lay.place(cab, 6000, 1330)
    c = lay.place(cab, 6000, 6130)
    lay.pathways += [
        Pathway("Row 1", ((600, 1865), (9000, 1865)), 300, 2700),
        Pathway("Spine", ((9000, 1865), (9000, 6665)), 450, 2900),
        Pathway("Row 2", ((3000, 6665), (9000, 6665)), 300, 2700),
        Pathway("Busway", ((600, 1865), (9000, 1865)), 200, 3300, service="power"),
    ]
    return lay, a, b, c


def test_drops():
    lay, _a, _b, _c = hall()
    found = drops(lay)
    assert {(d.rack, d.pathway) for d in found} == {(0, "Row 1"), (1, "Row 1"), (2, "Row 2")}
    assert all(d.vertical_mm == 700 for d in found)
    assert next(d.point for d in found if d.rack == 0) == (1500, 1865)


def test_route_along_one_pathway():
    lay, a, b, _ = hall()
    r = route(lay, a, b, slack_m=3)
    # 4.5 m of tray between the drops, and at each end a sweep across the tray (a quarter
    # turn of 150 mm), onto the waterfall and over its curve
    assert (r.horizontal_m, r.vertical_m, r.slack_m, r.length_m) == (5.088, 1.4, 6.0, 12.488)
    assert r.pathways == ("Row 1",)


def test_route_through_a_junction_with_a_rise():
    lay, a, _, c = hall()
    r = route(lay, a, c)
    assert r.pathways == ("Row 1", "Spine", "Row 2")
    # shorter than the centerlines' 15 m: the corners are swept, not square
    assert r.horizontal_m == 14.688
    assert r.vertical_m == pytest.approx(1.4 + 0.4)  # up 200 into the spine and down again
    assert (r.points[0], r.points[-1]) == ((1500, 1865), (6300, 6665))  # the racks' centers


def test_lengths_and_errors():
    lay, a, _b, c = hall()
    lay.place(Rack(rack_type(CAB)), 10200, 8400)  # no pathway over it
    found = lengths(lay, a)
    assert [r.a for r in found] == [1, 2]
    with pytest.raises(ValueError, match="no pathway"):
        route(lay, a, 3)
    lay.pathways = lay.pathways[:1] + lay.pathways[2:]  # take the spine away
    with pytest.raises(ValueError, match="No pathway route"):
        route(lay, a, c)


def test_drawn():
    lay, a, _, c = hall()
    svg = to_svg(floor_plan(lay, routes=[route(lay, a, c)], drops=True))
    assert "Drop-out" in svg and "m</text>" in svg


def two_racks():
    lay = Layout(Floor("F", rect(0, 0, 12000, 9600)))
    a = lay.place(Rack(rack_type(CAB), name="A"), 1200, 1330)
    b = lay.place(Rack(rack_type(CAB), name="B"), 6000, 1330)
    return lay, a, b


def test_the_end_drop_counts_when_choosing_the_route():
    lay, a, b = two_racks()
    lay.pathways.append(Pathway("T1", ((1500, 1865), (1500, 3600), (6300, 3600), (6300, 1865)),
                                300, 2700))  # fmt: skip
    alone = route(lay, a, b).length_m
    # a higher tray, shorter in plan, that ends over B with no waterfall: a longer drop off a
    # square end no cable takes
    lay.pathways.append(Pathway("T2", ((1500, 2700), (6100, 2700), (6100, 1865)), 300, 3300))
    assert route(lay, a, b).length_m == alone == 9.567


def test_no_riser_between_overhead_and_underfloor():
    lay, a, b = two_racks()
    lay.pathways += [
        Pathway("OH", ((1500, 1865), (4000, 1865)), 300, 2700),
        Pathway("UF", ((4000, 1865), (9000, 1865)), 300, -600, "underfloor"),
    ]
    with pytest.raises(ValueError, match="No pathway route"):
        route(lay, a, b)


def test_pathways_with_the_same_name():
    lay, a, b = two_racks()
    lay.pathways += [Pathway("Tray", ((600, 1865), (9000, 1865)), 300, 2700),
                     Pathway("Tray", ((600, 6000), (9000, 6000)), 300, 2700)]  # fmt: skip
    assert route(lay, a, b).pathways == ("Tray",)


def test_legs():
    from ictdesign.spaces.routes import Leg, legs, network

    lay, a, _b, c = hall()
    r, runs = legs(lay, a, c, slack_m=1, net=network(lay))
    assert r == route(lay, a, c, slack_m=1)
    assert [leg.pathway for leg in runs] == ["Row 1", "Spine", "Row 2"]
    assert runs[0] == Leg("Row 1", (1500, 1865), (8645, 1865))  # to the swept corner
    # the legs leave out the sweeps round the corners between them
    assert sum(abs(g.end[0] - g.start[0]) + abs(g.end[1] - g.start[1]) for g in runs) == 13580


def test_route_with_equal_costs_at_the_end():
    # two ways round a ring cost the same to the last drop: the search must not compare
    # its nodes to break the tie
    lay = Layout(Floor("Hall", rect(0, 0, 13000, 8000), ceiling_mm=4000))
    cab = rack_type("generic-cabinet-42u-600x1070")
    lay.place(Rack(cab, name="A09"), 7800, 2000)
    lay.place(Rack(cab, name="MDA"), 11000, 4000, facing="west")
    tray = "generic:ladder-12x4"
    lay.pathways += [
        Pathway("Ring north", ((2500, 6000), (2500, 3070), (9500, 3070)), 304.8, 2700,
                product=tray),
        Pathway("Ring south", ((9500, 3070), (9500, 6000), (2500, 6000)), 304.8, 2700,
                product=tray),
        Pathway("Spine", ((6000, 1000), (6000, 6000)), 304.8, 2700, product=tray),
        Pathway("Cross aisle", ((2500, 4535), (9500, 4535)), 304.8, 2700, product=tray),
        Pathway("MDA feed", ((9500, 4535), (11600, 4535)), 457.2, 2700, product=tray),
    ]  # fmt: skip
    assert route(lay, lay.racks[0], lay.racks[1]).length_m > 0


def test_a_pathway_ending_short_of_a_rack_drops_at_its_end():
    lay = Layout(Floor("TR", rect(0, 0, 6000, 4000), ceiling_mm=3000))
    lay.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name="MDA"), 4000, 1700,
              facing="west")  # fmt: skip
    lay.pathways.append(Pathway("Feed", ((500, 2000), (3900, 2000)), 304.8, 2400))
    (d,) = drops(lay)
    assert d.point == (3900, 2000) and d.pathway == "Feed"
    lay.pathways[0] = Pathway("Feed", ((500, 2000), (3700, 2000)), 304.8, 2400)  # 300 short
    assert drops(lay) == []
