"""Dressing a switch rack: the side split, bundles, install order and drawing."""

import csv
import io

import pytest

from ictdesign.cabling import dressing
from ictdesign.cabling.dressing import Bundle, DressingError, check, dress, dressing_drawing
from ictdesign.draw import to_svg
from ictdesign.netbox import with_ids
from ictdesign.network.netbox import superpod_build, to_netbox


@pytest.fixture(scope="module")
def build():
    return superpod_build("dgx-b200")


@pytest.fixture(scope="module")
def leaves(build):
    return dress(build, "SU1-NET")


def test_every_switch_cable_is_in_one_bundle(build, leaves):
    ends = [(b.switch, p) for b in leaves.bundles for p in b.ports]
    want = [e for c in build.cables if c.fabric == "compute" for e in (c.a, c.b)
            if build.racks[e[0]] == "SU1-NET" and e[0] != "ufm"]  # fmt: skip
    assert sorted(ends) == sorted(want)
    assert len(ends) == len(set(ends))


def test_each_switch_splits_down_the_middle(leaves):
    # A QM9700's 64 ports: 1 to 32 to the left, 33 to 64 to the right.
    for b in leaves.bundles:
        numbers = [int(p[1:]) for p in b.ports]
        assert (max(numbers) <= 32) if b.side == "left" else (min(numbers) > 32)


def test_install_order(leaves):
    # Cables that leave the rack first, then the lowest switch first.
    keys = [(b.inside, b.lowest_u) for b in leaves.bundles]
    assert keys == sorted(keys)
    assert [b.number for b in leaves.bundles] == list(range(1, len(leaves.bundles) + 1))


def test_a_bundle_holds_at_most(build):
    assert {b.count for b in dress(build, "SPINE", most=10).bundles} == {10, 2}


def test_ties_and_straps_by_hand():
    ports = tuple(f"p{i}" for i in range(7))
    b = Bundle(1, "s", 1, "left", "R", ports, ports, 3.0)
    # Seven round cables pack as one in the middle and six about it: three across.
    assert b.diameter_mm == 9.0
    assert b.strap_mm == 49  # 9π + 20 = 48.3
    # 2134 mm less 305 mm at each end leaves two spaces of 762 mm: three ties.
    assert b.ties(2.134) == 3
    assert b.ties(2.14) == 4
    assert b.ties(0.5) == 1
    with pytest.raises(DressingError):
        b.ties(0)


def test_check_free_units_and_side_space(build, leaves):
    assert [p.kind for p in check(leaves)] == ["free units"] * 2
    crowded = check(leaves, side_space_mm=20)
    assert [p.refs[1] for p in crowded if p.kind == "side space"] == ["left", "right"]
    moved = dressing.RackDressing("R", leaves.bundles, 60, leaves.devices | {"ufm": (5.0, 1.0)})
    assert check(moved) == []


def test_spares(build, leaves):
    # 508 cables, four of them with both ends in the rack: 512 ends, so three spares.
    assert leaves.spares == 3
    assert dress(build, "SPINE").spares == 2


def test_a_label_has_the_id_its_cable_has_in_netbox(build, leaves):
    data = with_ids(to_netbox(build))
    ends = {c["custom_fields"]["part_id"]: {f"{t['device']}:{t['name']}" for t in (
            *c["a_terminations"], *c["b_terminations"])} for c in data["cables"]}  # fmt: skip
    for row in csv.DictReader(io.StringIO(dressing.label_csv(leaves))):
        assert ends[row["Id"]] == {row["near_end"], row["far_end"]}


def test_labels(leaves):
    rows = list(csv.DictReader(io.StringIO(dressing.label_csv(leaves))))
    assert len(rows) == sum(b.count for b in leaves.bundles)
    assert rows[0] == {
        "Id": "cable:compute-264",
        "bundle": "1",
        "near_end": "su1-r8-leaf1:p1",
        "far_end": "node1:ib8",
        "side": "left",
    }


@pytest.mark.parametrize("feed", ["top", "bottom"])
def test_drawing_shows_every_bundle(leaves, feed):
    d = dressing_drawing(leaves, feed=feed)
    svg = to_svg(d)
    assert svg.count("<title>Bundle ") == len(leaves.bundles)
    assert f"feeding from the {feed}" in d.desc


def test_errors(build, leaves):
    with pytest.raises(DressingError, match="no switch"):
        dress(build, "SU1-R01")
    with pytest.raises(DressingError, match="at least one"):
        dress(build, "SPINE", most=0)
    with pytest.raises(DressingError, match="top or the bottom"):
        dressing_drawing(leaves, feed="side")
    with pytest.raises(DressingError, match="no position"):
        dress(superpod_build("dgx-b200", stack=False), "SPINE")
