"""network.pon.records: an FTTH design as flat records with ids, in a shared schema."""

import json

import pytest

from ictdesign.network.pon.ftth import design
from ictdesign.network.pon.records import FtthRecords, records
from ictdesign.serialize import dumps, from_dict, json_schema, loads, schema_file, to_dict
from ictdesign.spaces.streets import neighborhood


@pytest.fixture(scope="module")
def pair():
    d = design(neighborhood(parcels=120, seed=7))
    return d, records(d)


def test_same_design_gives_byte_identical_records(pair):
    _, r = pair
    again = records(design(neighborhood(parcels=120, seed=7)))
    assert dumps(r) == dumps(again)
    assert dumps(r) != dumps(records(design(neighborhood(parcels=120, seed=8))))


def test_records_round_trip_through_json(pair):
    _, r = pair
    data = json.loads(json.dumps(to_dict(r)))
    assert data["format"] == "ictdesign.ftth-records" and data["schema"] == 1
    assert from_dict(data) == r
    assert loads(dumps(r)) == r


def test_ids_are_unique_and_prefixed_by_kind(pair):
    _, r = pair
    groups = {"cable": r.cables, "fat": r.fats, "fdh": r.fdhs, "splice-case": r.splice_cases,
              "splitter": r.splitters, "ont": r.onts}  # fmt: skip
    ids = [x.id for items in groups.values() for x in items]
    assert len(ids) == len(set(ids))
    for kind, items in groups.items():
        assert all(x.id == f"{kind}:{x.name}" for x in items)


def test_records_carry_the_design(pair):
    d, r = pair
    assert [c.name for c in r.cables] == [c.name for c in d.cables]
    assert [c.points for c in r.cables] == [c.points for c in d.cables]
    assert {s.split for s in r.splitters} == {32}
    assert sum(len(s.onts) for s in r.splitters) == len(r.onts) == 120
    budgets = d.budgets()
    o = r.onts[0]
    assert o.max_loss_db == round(budgets[o.name].downstream.max_loss_db, 2)


def test_an_ont_sits_at_its_parcels_centroid_by_hand():
    """A 20 m by 30 m lot from (20 m, 5 m) to (40 m, 35 m) on the site grid has its centroid
    at (30 m, 20 m): the ONT's point, in mm."""
    from ictdesign.spaces.site import Site, SiteBuilding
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
    r = records(design(site))
    assert r.onts[0].point == (30000.0, 20000.0)
    assert [f.point for f in r.fats] == [(60000.0, 0.0)]  # midway along 30 m to 90 m


def test_schema_file_is_current():
    assert json.loads(schema_file("ftth-records").read_text(encoding="utf-8")) == \
        json_schema(FtthRecords)  # fmt: skip
