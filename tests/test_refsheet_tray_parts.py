"""The sheet that names the parts of a cable tray system (#1086)."""

import doctest
import importlib
import math
from itertools import combinations

from ictdesign.draw import Circle, Polyline
from ictdesign.pathways.assemblies import bom
from ictdesign.pathways.components import accessories, components, fitting_kinds
from ictdesign.refsheets import sheet

tray_parts = importlib.import_module("ictdesign.refsheets.tray_parts")


def labels(kind):
    return [i for i in tray_parts.room_view().items
            if isinstance(i, kind) and i.layer == "labels"]  # fmt: skip


def test_module_doctests():
    assert doctest.testmod(tray_parts).failed == 0


def test_the_sheet_fits_every_format():
    s = sheet("cable-tray-parts")
    assert s.category == "Pathways and spaces"
    assert all(not s.check(f) for f in s.formats)
    assert all(p.name in s.alt for p in tray_parts.parts())


def test_every_named_part_is_in_the_room_and_has_the_librarys_name():
    found = components(tray_parts.room())
    there = {c.kind for c in found} | {c.carrier for c in found}
    there |= {slug for c in found for slug in c.fitted}
    known = {**accessories(), **fitting_kinds()}
    for p in tray_parts.parts():
        assert p.kind in there, p.name
        if p.side == "right" and p.kind in known:
            assert p.name.startswith(known[p.kind]["label"])


def test_every_leader_ends_on_its_part():
    found = components(tray_parts.room())
    for p in tray_parts.parts():
        like = [c for c in found if p.kind in (c.kind, c.carrier, *c.fitted)]
        x, y, z = p.at_mm

        def off(c, x=x, y=y, z=z):  # how far a point is from a piece's line, or from its middle
            a, b = c.points[0], c.points[-1]
            long = math.dist(a, b)
            way = [q - r for q, r in zip(b, a, strict=True)]
            t = sum(w * (v - q) for w, v, q in zip(way, (x, y, z), a, strict=True))
            t = min(max(t / long**2, 0), 1) if long else 0
            return math.dist((x, y, z), [q + w * t for q, w in zip(a, way, strict=True)])

        assert min(map(off, like)) < 750, p.name


def test_the_named_spots_stand_apart():
    dots = [(c.cx, c.cy) for c in labels(Circle)]
    assert len(dots) == len(tray_parts.parts())
    assert min(math.dist(a, b) for a, b in combinations(dots, 2)) > 300


def test_no_two_leaders_cross():
    def turn(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    lines = [pair for p in labels(Polyline) for pair in zip(p.points, p.points[1:], strict=False)]
    for (a, b), (c, d) in combinations(lines, 2):
        assert not (turn(a, b, c) * turn(a, b, d) < 0 and turn(c, d, a) * turn(c, d, b) < 0)


def test_the_room_takes_the_parts_it_names():
    names = [name for _, _, _, name, _ in bom(tray_parts.room())]
    for word in ("Vertical bend segment 30°", "Box connector", "Cover, solid, flanged", "Reducer"):
        assert any(word in n for n in names), word
