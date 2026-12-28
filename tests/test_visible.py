"""What hides what in a 3D view: geometry.visible.paint_order against the nearest face at
sampled points of the page."""

import doctest
import math
import random

import pytest

from ictdesign.geometry import visible
from ictdesign.geometry.plan import inside
from ictdesign.geometry.visible import TOUCH_MM, Surface, _plane, paint_order

NEAR = 1.0  # two faces nearer than this at a point: either may show


def _at(s, x, y):
    """The surface's depth at a point of the page, or None where it isn't."""
    page = [(p[0], p[1]) for p in s.outline]
    if not inside((x, y), page) or any(inside((x, y), [(p[0], p[1]) for p in h]) for h in s.holes):
        return None
    plane = _plane(s.outline)
    return None if plane is None else plane[0] * x + plane[1] * y + plane[2]


def _on_an_edge(surfaces, x, y):
    for s in surfaces:
        for loop in (s.outline, *s.holes):
            for i, (x1, y1, _) in enumerate(loop):
                x0, y0, _ = loop[i - 1]
                n = math.hypot(x1 - x0, y1 - y0)
                if n and abs((x1 - x0) * (y - y0) - (y1 - y0) * (x - x0)) / n < 2 * TOUCH_MM:
                    return True
    return False


def _box(points):
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return min(xs) - 1, min(ys) - 1, max(xs) + 1, max(ys) + 1


def _near(boxes, x, y):
    return [i for i, (x0, y0, x1, y1) in enumerate(boxes) if x0 <= x <= x1 and y0 <= y <= y1]


def wrong(surfaces, seed=0, samples=600, order=paint_order):
    """Sampled points where the last thing painted isn't the nearest face."""
    r = random.Random(seed)
    boxes = [_box(s.outline) for s in surfaces]
    x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
    painted = [(p.index, part) for p in order(surfaces) for part in p.parts]
    parts = [_box(part) for _, part in painted]
    bad = []
    for _ in range(samples):
        x, y = r.uniform(x0, x1), r.uniform(y0, y1)
        near = _near(boxes, x, y)
        if _on_an_edge([surfaces[i] for i in near], x, y):
            continue
        depths = {i: z for i in near if (z := _at(surfaces[i], x, y)) is not None}
        shown = [painted[i][0] for i in _near(parts, x, y) if inside((x, y), painted[i][1])]
        assert set(shown) == set(depths), "every face is painted where it is, cut or not"
        if depths and depths[shown[-1]] > min(depths.values()) + NEAR:
            bad.append((x, y))
    return bad


def drawn_over(surfaces, clear=1.0):
    """The edges that show over a face in front of them: which surface's edge, over which."""
    order = paint_order(surfaces)
    boxes = [_box(s.outline) for s in surfaces]
    bad = set()
    for n, piece in enumerate(order):
        a, b, c = _plane(surfaces[piece.index].outline) or (0.0, 0.0, 0.0)
        for start, end in piece.edges:
            for t in (0.03, 0.25, 0.5, 0.75, 0.97):
                x, y = (p + t * (q - p) for p, q in zip(start, end, strict=True))
                here = {i for i in _near(boxes, x, y) if i != piece.index}
                if any(p.index in here and any(inside((x, y), part) for part in p.parts)
                       for p in order[n + 1 :]):  # fmt: skip
                    continue  # painted over in turn
                bad |= {
                    (piece.index, i)
                    for i in here
                    if not surfaces[i].width
                    and (depth := _at(surfaces[i], x, y)) is not None
                    and depth < a * x + b * y + c - 3 * clear
                    and _from_the_side(surfaces[i], x, y) > clear
                }
    return bad


def _from_the_side(s, x, y):
    """How far a point is from the nearest side of a face."""
    out = math.inf
    for loop in (s.outline, *s.holes):
        for i, q in enumerate(loop):
            p = loop[i - 1]
            u, v = q[0] - p[0], q[1] - p[1]
            n = u * u + v * v
            t = max(0.0, min(1.0, ((x - p[0]) * u + (y - p[1]) * v) / n)) if n else 0.0
            out = min(out, math.hypot(x - p[0] - t * u, y - p[1] - t * v))
    return out


def box(at, size, turn):
    """The three faces seen of a box, its corner at ``at``, in a view from above."""
    a, e = math.radians(turn), math.radians(35)
    ca, sa, ce, se = math.cos(a), math.sin(a), math.cos(e), math.sin(e)

    def view(p):
        u, w = p[0] * ca + p[1] * sa, -p[0] * sa + p[1] * ca
        return u, -(p[2] * ce + w * se), w * ce - p[2] * se

    out = []
    for axis in range(3):
        for end in (0, 1):
            j, k = (axis + 1) % 3, (axis + 2) % 3
            corners = []
            for q, s in ((0, 0), (1, 0), (1, 1), (0, 1)):
                p = list(at)
                p[axis] += size[axis] * end
                p[j] += size[j] * q
                p[k] += size[k] * s
                corners.append(view(p))
            out.append(Surface(tuple(corners)))
    return out


def test_the_examples_run():
    assert doctest.testmod(visible).failed == 0


@pytest.mark.parametrize("seed", range(8))
def test_long_and_short_solids_that_run_through_each_other(seed):
    r = random.Random(seed)
    faces = []
    for _ in range(14):
        size = [r.choice((40, 60, 900, 2500)) for _ in range(3)]
        faces += box([r.uniform(0, 1500) for _ in range(3)], size, 30)
    assert wrong(faces, seed) == []


@pytest.mark.parametrize("seed", range(20))
def test_any_flat_faces_at_all(seed):
    """Triangles and quadrilaterals thrown anywhere, most of them cutting some other."""
    r = random.Random(seed)
    faces = []
    for _ in range(25):
        o, u, v = ([r.uniform(-900, 900) for _ in range(3)] for _ in range(3))
        ends = ((0, 0), (1, 0), (1, 1), (0, 1))[: r.choice((3, 4))]
        faces.append(Surface(tuple(tuple(o[k] + a * u[k] + b * v[k] for k in range(3))
                                   for a, b in ends)))  # fmt: skip
    assert wrong(faces, seed) == []


def test_concave_faces_and_holes():
    def flat(points, a, b, c):
        return tuple((x, y, a * x + b * y + c) for x, y in points)

    channel = [(0, 0), (900, 0), (900, 600), (700, 600), (700, 200), (200, 200), (200, 600),
               (0, 600)]  # fmt: skip
    window = [(100, 100), (800, 100), (800, 150), (100, 150)]
    ring = [(500 + 300 * math.cos(t / 12 * math.tau), 300 + 280 * math.sin(t / 12 * math.tau))
            for t in range(12)]  # fmt: skip
    hole = [(500 + (x - 500) / 2, 300 + (y - 300) / 2) for x, y in ring]
    holes = [[(x / 6 + 250 + 300 * k, y / 6 + 100) for x, y in ring] for k in (0, 1)]
    plate = [(200, 60), (880, 60), (880, 640), (200, 640)]
    faces = [
        Surface(flat(channel, 0.4, 0, 0), (flat(window, 0.4, 0, 0),)),
        Surface(flat(ring, -0.4, 0.1, 300), (flat(hole, -0.4, 0.1, 300),)),
        Surface(flat(plate[::-1], 0, 0.5, 50), tuple(flat(h, 0, 0.5, 50) for h in holes)),
        Surface(flat([(0, 280), (900, 280), (900, 330), (0, 330)], 0, 0, 120)),
    ]
    for order in (faces, faces[::-1]):
        assert wrong(order, samples=4000) == []


def test_a_face_is_cut_only_when_it_has_to_be():
    solids = box((0, 0, 0), (100, 100, 2000), 30) + box((0, 100, 1000), (100, 3000, 100), 30)
    pieces = paint_order(solids)
    assert all(p.whole for p in pieces) and len(pieces) == len(solids)
    through = box((0, 0, 0), (100, 100, 2000), 30) + box((25, -900, 1000), (50, 2000, 50), 30)
    assert not all(p.whole for p in paint_order(through))


def test_a_cut_keeps_the_faces_own_edges():
    post = Surface(((-20, -50, 0), (20, -50, 0), (20, 50, 0), (-20, 50, 0)))
    beam = Surface(((-100, 0, -40), (100, 0, 40), (100, 10, 40), (-100, 10, -40)))
    pieces = [p for p in paint_order([post, beam]) if p.index == 1]
    around = sum(math.dist(*e) for p in pieces for e in p.edges)
    assert len(pieces) == 2 and around == pytest.approx(2 * (200 + 10))


def test_a_line_runs_behind_and_in_front():
    wall = Surface(((0, 0, 0), (100, 0, 0), (100, 100, 0), (0, 100, 0)))
    through = Surface(((20, 50, -30), (80, 50, 30)), width=6)
    order = paint_order([through, wall])
    assert [p.index for p in order] == [0, 1, 0]
    (ends,) = order[2].parts
    assert ends[0] == (20, 50) and 50 < ends[1][0] < 55, "it goes in where its near side does"
    assert paint_order([Surface(((5, 5, 0), (5, 5, 90)), width=6)]) == [], "seen from its end"


def test_the_same_faces_give_the_same_order():
    r = random.Random(3)
    faces = []
    for _ in range(12):
        size = [r.uniform(50, 1500) for _ in range(3)]
        faces += box([r.uniform(0, 900) for _ in range(3)], size, 20)
    assert paint_order(faces) == paint_order(list(faces)) and paint_order([]) == []


def test_a_pod_on_racking_hides_what_is_behind_it(monkeypatch):
    """Cabinets, trays and a contained aisle on racking, seen from above at an angle: the drawing
    that showed cabinets through the posts and tray ends over the beams in front of them."""
    from ictdesign.ifc import view
    from ictdesign.ifc.model import ifc_model
    from ictdesign.pathways.racking import put_up
    from ictdesign.spaces.floor import Floor, Layout, Pathway, PlacedRack, RackGroup, rect
    from ictdesign.spaces.racks import Rack, rack_type
    from ictdesign.supports.racking import Racking

    cabinet = rack_type("generic-cabinet-42u-600x1070")
    racks = [
        PlacedRack(Rack(cabinet, name=f"{row}{i}"), 2000 + 600 * i, y, way, RackGroup(row, row))
        for row, y, way in (("a", 2000, "south"), ("b", 4270, "north"))
        for i in range(4)
    ]
    lay = Layout(Floor("Pod", rect(0, 0, 7000, 7300), ceiling_mm=4000), racks=racks)
    for y in (2535, 4805):
        ends = ((1800, y), (4600, y))
        lay.pathways.append(Pathway(f"Tray {y}", ends, elevation_mm=2600,
                                    product="generic:ladder-24x4"))  # fmt: skip
    frame = Racking("Pod", xs_mm=(1940, 4460), ys_mm=(2050.8, 3019.2, 4320.8, 5289.2),
                    levels_mm=(2600, 3000))  # fmt: skip
    seen = []

    def spy(faces):
        seen.append(faces)
        return paint_order(faces)

    monkeypatch.setattr(view, "paint_order", spy)
    model = ifc_model(put_up(lay, frame))
    first = view.model_view(model, labels=False)
    assert wrong(seen[0], samples=1500) == []

    def by_middles(faces):
        far = [-sum(p[2] for p in s.outline) / len(s.outline) for s in faces]
        return sorted(paint_order(faces), key=lambda p: far[p.index])

    assert wrong(seen[0], samples=1500, order=by_middles), "sorting by the middles draws it wrong"
    assert view.model_view(model, labels=False) == first


def test_a_whole_hall_hides_what_is_behind_it(monkeypatch):
    """The stress test of every 3D view: a hall of cabinets, trays, contained aisles and racking,
    seen from above at an angle and along a row. A review of its sheet found more wrong than any
    test did, so it is drawn and checked with every change."""
    from dataclasses import replace

    from ictdesign.ifc import view
    from ictdesign.ifc.model import ifc_model
    from ictdesign.planning.floor.hall_file import example
    from ictdesign.planning.floor.pod_fit import fit_pods
    from ictdesign.planning.floor.racking import best_racking
    from ictdesign.planning.floor.rows import Room, Spacing
    from ictdesign.spaces.containment import close_aisles

    ask = example().request()
    spacing = replace(Spacing.of(ask["rules"]), post_gap_mm=120, bay_cabinets=6)
    fit = fit_pods(Room.of(ask["room"]), spacing, ask["racks"], ask["trays"])
    best = best_racking(
        fit.plans[:1], lambda p: close_aisles(p.place(ask["room"], ask["rack"]), "cold")
    )[0]
    seen = []

    def spy(faces):
        seen.append(faces)
        return paint_order(faces)

    monkeypatch.setattr(view, "paint_order", spy)
    model = ifc_model(best.layout)
    for azimuth_deg, elevation_deg in ((30, 40), (0, 0)):
        view.model_view(model, azimuth_deg=azimuth_deg, elevation_deg=elevation_deg, labels=False)
        assert len(seen[-1]) > 5000
        assert wrong(seen[-1], samples=1500) == []


def _apart(p, a, b):
    """How far a point is from a segment."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / ((dx * dx + dy * dy) or 1.0)
    t = max(0.0, min(1.0, t))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def test_a_cut_face_is_drawn_no_bigger_than_it_is(monkeypatch):
    """A pipe's thin cut end once came out as a toothed ring, and a rod three times too thick: the
    lines that close the gaps between a face's parts ran past the face."""
    from ictdesign.ifc import view
    from ictdesign.ifc.model import ifc_model
    from ictdesign.spaces.floor import Floor, Layout, Pathway, rect

    lay = Layout(Floor("Room", rect(0, 0, 6000, 3000), ceiling_mm=3600))
    lay.pathways += [
        Pathway("Conduit", ((500, 2000), (5500, 2000)), elevation_mm=2700,
                product="conduit:emt-103"),
        Pathway("Tray", ((500, 1000), (5500, 1000)), elevation_mm=2700,
                product="generic:ladder-12x4"),
    ]  # fmt: skip
    seen, order = [], paint_order

    def spy(faces):
        pieces = order(faces)
        seen.extend((p, faces[p.index]) for p in pieces if not faces[p.index].width)
        return pieces

    monkeypatch.setattr(view, "paint_order", spy)
    view.model_view(ifc_model(lay, detail="fine"), azimuth_deg=25, elevation_deg=30)
    lines = 0
    for piece, face in seen:
        page = [(p[0], p[1]) for p in face.outline]
        for (a, b), width in view._seams(piece, 20.0):
            lines += 1
            size = math.dist(a, b)
            nx, ny = (a[1] - b[1]) / size * width / 2, (b[0] - a[0]) / size * width / 2
            for x, y in (a, b):
                for q in ((x + nx, y + ny), (x - nx, y - ny)):
                    past = 0.0 if inside(q, page) else min(
                        _apart(q, page[i - 1], page[i]) for i in range(len(page)))  # fmt: skip
                    assert past <= 0.51, "wider than the thin line round every face"
    assert lines > 50


def test_no_line_of_a_conduit_shows_through_a_pull_box(monkeypatch):
    """A side of a round pipe seen almost on edge is too thin to compare with the box in front of
    it. Its lines were painted over the box."""
    from ictdesign.ifc import view
    from ictdesign.ifc.model import ifc_model
    from ictdesign.pathways.drops import PullBox
    from ictdesign.spaces.floor import Floor, Layout, Pathway, rect

    lay = Layout(Floor("Level 1", rect(0, 0, 9000, 5000), ceiling_mm=3300))
    for name, ends, kind in (
        ("C-1", ((400, 1500), (4500, 1500)), "emt-78"),
        ("C-1 on", ((4500, 1500), (8600, 1500)), "emt-53"),
        ("C-2", ((4500, 1500), (4500, 4600)), "emt-53"),
    ):
        lay.pathways.append(Pathway(name, ends, 60.0, 2700, product=f"conduit:{kind}"))
    lay.pathway_items.append(PullBox("PB-1", 4500, 1500, "C-1"))
    seen = []
    monkeypatch.setattr(view, "paint_order", lambda faces: seen.append(faces) or paint_order(faces))
    model = ifc_model(lay, detail="fine")
    for turn in (20, 30, 35, 40, 50):
        view.model_view(model, azimuth_deg=turn, elevation_deg=30, labels=False)
    assert [drawn_over(faces) for faces in seen] == [set()] * 5


def test_a_face_too_thin_to_see_is_left_out():
    wall = Surface(((0, 0, 0), (100, 0, 0), (100, 100, 0), (0, 100, 0)))
    sliver = Surface(((20, 50, 30), (80, 50, 30), (80, 50 + TOUCH_MM, 90), (20, 50 + TOUCH_MM, 90)))
    assert [p.index for p in paint_order([wall, sliver])] == [0]


def test_a_face_cut_in_parts_is_filled_whole_first_so_no_gap_shows():
    # a rod through a hole in a plate: the plate's face is cut, part behind the rod, part before
    plate = Surface(((0, 0, 0), (100, 0, 0), (100, 100, 100), (0, 100, 100)),
                    (((40, 40, 40), (40, 60, 60), (60, 60, 60), (60, 40, 40)),))  # fmt: skip
    rod = [Surface(((x, 0, 30), (x + 8, 0, 30), (x + 8, 100, 70), (x, 100, 70))) for x in (42, 50)]
    pieces = [p for p in paint_order([plate, *rod]) if p.index == 0]
    assert abs(_area(pieces[0].loop)) == pytest.approx(100 * 100 - 20 * 20)
    assert not any(p.loop for p in pieces[1:])


def _area(points):
    return sum(points[i - 1][0] * p[1] - p[0] * points[i - 1][1] for i, p in enumerate(points)) / 2


def test_a_slab_a_post_goes_through_stays_whole():
    """The post is cut where it meets the slab, so no hairline runs across the slab."""

    def seen(x, y, z):  # from the front and above
        return x, -0.5 * y - z, y - 0.5 * z

    slab = Surface(tuple(seen(*p) for p in ((0, 0, 0), (900, 0, 0), (900, 900, 0), (0, 900, 0))))
    corners = [(400, 400), (440, 380), (480, 400), (480, 440), (440, 460), (400, 440)]
    post = [Surface((seen(*a, -99), seen(*b, -99), seen(*b, 99), seen(*a, 99)))
            for a, b in zip(corners, corners[1:] + corners[:1], strict=True)]  # fmt: skip
    pieces = paint_order([slab, *post])
    assert [p.whole for p in pieces if p.index == 0] == [True]
    assert len(pieces) > 7
