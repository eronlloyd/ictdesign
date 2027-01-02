"""What changed between two states of a layout, in words (``spaces.layout_changes``)."""

import copy
from dataclasses import fields, replace

import pytest

from ictdesign import package, versions
from ictdesign.errors import ICTDesignError
from ictdesign.serialize import from_dict, to_dict
from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, PlacedRack, Space, rect
from ictdesign.spaces.layout_changes import LISTS, compare
from ictdesign.spaces.racks import Device, Rack, device_type, rack_type
from tests.test_layout_record import office

CABINET = rack_type("generic-cabinet-42u-600x1070")


def hall(n=4, *, names=True, **kw):
    lay = Layout(Floor("Hall 1", rect(0, 0, 12000, 9000)), **kw)
    for i in range(n):
        lay.place(Rack(CABINET, name=f"A{i + 1}" if names else ""), 1200 + 600 * i, 1200)
    lay.pathways.append(Pathway("Tray 1", ((900, 900), (6000, 900), (6000, 5000)), 300))
    return lay


def said(a, b):
    return [c.message for c in compare(a, b)]


def edited(change, lay=None):
    lay = lay or hall()
    new = from_dict(to_dict(lay))
    change(new)
    return said(lay, new)


def test_nothing_changed():
    assert said(office(), from_dict(to_dict(office()))) == []


def test_every_list_of_a_layout_is_compared():
    lists = {f.name for f in fields(Layout) if "list" in str(f.type)}
    assert lists == {*LISTS, "spaces", "perforated", "patch_cables"}


def test_racks():
    def move(new):
        new.racks[2].x_mm += 600

    def turn(new):
        new.racks[0].facing = "north"

    assert edited(move) == ["Rack A3 moves 600 mm east."]
    assert edited(turn) == ["Rack A1: facing changes from south to north."]
    assert edited(lambda n: n.racks.pop(1)) == ["Rack A2 is removed."]
    assert edited(lambda n: n.racks.reverse()) == []

    def rename(new):
        new.racks[0].rack.name = "B1"

    assert edited(rename) == ["Rack A1 is now named B1."]


def test_a_rack_turned_a_quarter_in_place_is_not_moved():
    lay = Layout(Floor("Hall", rect(0, 0, 9000, 9000)))
    lay.racks.append(PlacedRack(Rack(CABINET, name="A1"), 3000, 3000))
    new = from_dict(to_dict(lay))
    p = new.racks[0]
    p.facing, p.x_mm, p.y_mm = "east", 3000 - 235, 3000 + 235
    assert said(lay, new) == ["Rack A1: facing changes from south to east."]


def test_racks_with_no_name_are_matched_with_the_nearest():
    def change(new):
        new.racks[3].y_mm += 1200
        del new.racks[0]

    assert edited(change, hall(names=False)) == [
        "Rack with no name is removed.",
        "Rack with no name moves 1.2 m south.",
    ]


def test_what_is_in_a_rack():
    lay = hall(1)
    shelf = device_type("fiber-enclosure-1u")
    lay.racks[0].rack.devices += [Device(shelf, 40, name="FP-1"), Device(shelf, 38, name="FP-2"),
                                  Device(shelf, 30)]  # fmt: skip

    def change(new):
        d = new.racks[0].rack.devices
        d[0] = replace(d[0], position=36)
        d[1] = replace(d[1], face="rear")
        d[2] = Device(device_type("server-2u"), 20, name="S1")

    assert edited(change, lay) == [
        "Rack A1: a fiber-enclosure-1u is removed from U30.",
        "Rack A1: FP-1 moves from U40 to U36.",
        "Rack A1: FP-2 is different in its details.",
        "Rack A1: S1 is added at U20.",
    ]


def test_pathways():
    def reroute(new):
        new.pathways[0] = replace(new.pathways[0], points=((900, 900), (6000, 900), (6000, 7000)))

    def widen(new):
        new.pathways[0] = replace(new.pathways[0], width_mm=450, elevation_mm=3000)

    assert edited(reroute) == ["Pathway Tray 1 takes another way: 11.2 m, it was 9.2 m long."]
    assert edited(widen) == [
        "Pathway Tray 1: width changes from 300 mm to 450 mm.",
        "Pathway Tray 1: elevation changes from 2,700 mm to 3,000 mm.",
    ]


def test_an_office_floor():
    def change(new):
        new.outlets[0] = replace(new.outlets[0], x_mm=3600)
        new.devices.pop()
        new.pathway_items[1] = replace(new.pathway_items[1], diameter_mm=53)
        new.perforated.append((1200.0, 1200.0))

    assert edited(change, office()) == [
        "Perforated tiles added: 1.",
        "Sleeve S-1: diameter changes from 27 mm to 53 mm.",
        "Outlet 2-100 moves 600 mm east.",
        "Device KS-1 is removed.",
    ]


def test_the_building_is_told_once():
    data = to_dict(office())
    data["spaces"][1]["outline"] = [list(q) for q in rect(30000, 14000, 6000, 5000)]
    assert said(office(), from_dict(data)) == ["Room TR-2 is resized, from 36 to 30 m²."]


def test_racks_are_measured_from_a_building_drawn_elsewhere():
    room = Space("computer-room", "Hall", rect(0, 0, 12000, 9000))
    columns = [Keepout(f"C{i}", rect(3000 * i, 6000, 400, 400), "column") for i in range(1, 4)]
    lay = hall(2, spaces=[room])
    lay.floor.keepouts.extend(columns)

    def by(points):
        return tuple((x + 10000, y) for x, y in points)

    new = Layout(
        replace(lay.floor, outline=by(lay.floor.outline),
                keepouts=[replace(k, outline=by(k.outline)) for k in columns]),
        [replace(room, outline=by(room.outline))],
        [replace(p, x_mm=p.x_mm + 10000) for p in lay.racks],
        [replace(p, points=by(p.points)) for p in lay.pathways],
    )  # fmt: skip
    new.racks[1].y_mm += 600
    out = said(lay, new)
    assert out == ["All of Hall 1 is drawn 10 m east of where it was. That is left out below.",
                   "Rack A2 moves 600 mm south."]  # fmt: skip


def leaves(data, path=()):
    if isinstance(data, dict | list):
        for k, v in data.items() if isinstance(data, dict) else enumerate(data):
            yield from leaves(v, (*path, k))
    elif isinstance(data, int | float) and not isinstance(data, bool):
        yield path, data + 1
        yield path, data * 2 + 100
    elif isinstance(data, bool):
        yield path, not data
    else:
        yield path, f"{data}x"


def test_no_change_goes_untold():
    """Each value in a layout of everything is changed on its own, and each is told of."""
    lay = office()
    data = to_dict(lay)
    tried = 0
    for path, value in leaves({k: v for k, v in data.items() if k not in ("format", "schema")}):
        other = copy.deepcopy(data)
        at = other
        for k in path[:-1]:
            at = at[k]
        at[path[-1]] = value
        try:
            new = from_dict(other)
            changed = to_dict(new) != data
        except (ICTDesignError, ValueError, TypeError, KeyError):
            continue  # not a layout any more
        if changed:
            tried += 1
            assert compare(lay, new), path
    assert tried > 150


def test_versions_say_what_changed_on_the_floor():
    p = versions.save(package.package("Hall 1", hall()), "C01", purpose="For construction")
    new = from_dict(to_dict(hall()))
    new.racks[2].x_mm += 600
    (change,) = versions.diff(versions.at(p, "C01"), p.replace(new))
    assert (change.kind, change.item, change.message) == ("moved", "A3",
                                                          "Rack A3 moves 600 mm east.")  # fmt: skip


@pytest.mark.parametrize("name", ["", "Rack 7"])
def test_a_part_is_not_named_twice(name):
    a = Layout(Floor("Hall", rect(0, 0, 9000, 9000)))
    b = Layout(a.floor, racks=[PlacedRack(Rack(CABINET, name=name), 0, 0)])
    assert said(a, b) == [f"{name or 'Rack with no name'} is added."]
