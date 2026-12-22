"""cabling.osp_records: outside plant as flat records with ids, in a shared schema."""

import json

import pytest

from ictdesign.cabling.osp import Closure, Placement, Slack
from ictdesign.cabling.osp_records import (
    ENCLOSURE_KINDS,
    LEVELS,
    OspRecords,
    from_ftth,
    from_site,  # fmt: skip
)
from ictdesign.network.pon.ftth import design
from ictdesign.pathways.aerial import Span
from ictdesign.pathways.structures import Pole, Structure
from ictdesign.pathways.underground import DuctRoute
from ictdesign.serialize import dumps, from_dict, json_schema, loads, schema_file, to_dict
from ictdesign.spaces.site import Site
from ictdesign.spaces.streets import neighborhood


@pytest.fixture(scope="module")
def pair():
    d = design(neighborhood(parcels=120, seed=7))
    return d, from_ftth(d)


def _campus() -> Site:
    """The cabling.osp example: a 144-fiber cable from MH-1 through two hand holes and up a
    pole line to P-2, with a closure in HH-2."""
    site = Site(
        "Campus",
        structures=[
            Structure("MH-1", 0, 0, "mh-4x6x7-h20", setting="roadway"),
            Structure("HH-2", 300000, 0, "handhole-30x48x36-t22"),
            Structure("HH-3", 700000, 0, "handhole-30x48x36-t22"),
        ],
        poles=[Pole("P-1", 705000, 0, length_m=12.2), Pole("P-2", 750000, 0, length_m=12.2)],
    )
    site.pathways += [
        DuctRoute("D-1", ((0, 0), (300000, 0)), a="MH-1", b="HH-2", elevation_mm=-610),
        DuctRoute("D-2", ((300000, 0), (700000, 0)), a="HH-2", b="HH-3", elevation_mm=-610),
        DuctRoute("D-3", ((700000, 0), (705000, 0)), a="HH-3", b="P-1", elevation_mm=-610),
        Span("S-1", ((705000, 0), (750000, 0)), a="P-1", b="P-2"),
    ]
    site.cables.append(
        Placement(
            "F-101",
            "loose-tube-144",
            ("D-1", "D-2", "D-3", "S-1"),
            reel_m=600,
            slack=(Slack("HH-2", 15), Slack("HH-3", 15, "closure"), Slack("P-2", 30, "snowshoe")),
        )
    )
    site.closures.append(Closure("SC-1", "HH-2"))
    return site  # fmt: skip


def test_same_design_gives_byte_identical_records(pair):
    _, r = pair
    assert dumps(r) == dumps(from_ftth(design(neighborhood(parcels=120, seed=7))))
    assert dumps(r) != dumps(from_ftth(design(neighborhood(parcels=120, seed=8))))
    assert dumps(from_site(_campus())) == dumps(from_site(_campus()))


@pytest.mark.parametrize("make", [lambda: from_ftth(design(neighborhood(parcels=60, seed=1))),
                                  lambda: from_site(_campus())])  # fmt: skip
def test_records_round_trip_through_json(make):
    r = make()
    data = json.loads(json.dumps(to_dict(r)))
    assert data["format"] == "ictdesign.osp-records" and data["schema"] == 1
    assert from_dict(data) == r
    assert loads(dumps(r)) == r


def test_ids_are_unique_and_prefixed_by_kind(pair):
    _, r = pair
    ids = [x.id for x in (*r.cables, *r.enclosures, *r.splitters, *r.onts)]
    assert len(ids) == len(set(ids))
    assert all(c.id == f"cable:{c.name}" and c.level in LEVELS for c in r.cables)
    assert all(e.id == f"{e.kind}:{e.name}" and e.kind in ENCLOSURE_KINDS for e in r.enclosures)
    assert all(s.id.startswith("splitter:") for s in r.splitters)
    assert all(o.id.startswith("ont:") for o in r.onts)


def test_ftth_records_carry_the_design(pair):
    d, r = pair
    assert [c.name for c in r.cables] == [c.name for c in d.cables]
    assert [c.points for c in r.cables] == [c.points for c in d.cables]
    kinds = [e.kind for e in r.enclosures]
    assert kinds.count("fat") == len(d.fats) and kinds.count("fdh") == len(d.fdhs)
    assert {s.split for s in r.splitters} == {32}
    assert sum(len(s.onts) for s in r.splitters) == len(r.onts) == 120
    o = r.onts[0]
    assert o.max_loss_db == round(d.budgets()[o.name].downstream.max_loss_db, 2)
    assert r.pon_class == "xgs-pon-n1"


def test_site_records_by_hand():
    """F-101 runs 300 + 400 + 5 + 45 = 750 m of pathway from MH-1 to P-2, and 60 m of slack
    (15 + 15 + 30) makes it 810 m; it splices all 144 fibers at its reel break in SC-1, in
    HH-2 at 300 m along the line."""
    r = from_site(_campus())
    (c,) = r.cables
    assert (c.id, c.level, c.a, c.b, c.fibers, c.length_m) == \
        ("cable:F-101", "backbone", "MH-1", "P-2", 144, 810.0)  # fmt: skip
    assert c.points == ((0, 0), (300000, 0), (700000, 0), (705000, 0), (750000, 0))
    (k,) = r.enclosures
    assert (k.id, k.kind, k.at, k.point, k.splices) == \
        ("closure:SC-1", "closure", "HH-2", (300000.0, 0.0), 144)  # fmt: skip
    assert (r.pon_class, r.splitters, r.onts) == ("", (), ())


def test_an_ont_sits_at_its_parcels_centroid_by_hand():
    """A 20 m by 30 m lot from (20 m, 5 m) to (40 m, 35 m) on the site grid has its centroid
    at (30 m, 20 m): the ONT's point, in mm."""
    from ictdesign.spaces.site import SiteBuilding
    from ictdesign.spaces.streets import Parcel, Street

    lots = [
        Parcel(
            f"P{k}",
            ((x, 5000), (x + 20000, 5000), (x + 20000, 35000), (x, 35000)),
            "Oak St",
            100 + 2 * k,
        )
        for k, x in enumerate((20000, 40000, 60000, 80000))
    ]
    co = ((0, -15000), (10000, -15000), (10000, -5000), (0, -5000))
    site = Site("Oak", buildings=[SiteBuilding("CO", co, origin_mm=co[0])],
                streets=[Street("Oak St", ((0, 0), (200000, 0)))], parcels=lots)  # fmt: skip
    r = from_ftth(design(site))
    assert r.onts[0].point == (30000.0, 20000.0)
    assert [e.point for e in r.enclosures if e.kind == "fat"] == [(60000.0, 0.0)]


def test_schema_file_is_current():
    assert json.loads(schema_file("osp-records").read_text(encoding="utf-8")) == \
        json_schema(OspRecords)  # fmt: skip
