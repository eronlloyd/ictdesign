"""Labels for the physical channel (cabling.labels, #571 step 12)."""

import csv
import io

from ictdesign.cabling import devices, enclosures, horizontal
from ictdesign.cabling.devices import Device
from ictdesign.cabling.enclosures import Enclosure
from ictdesign.cabling.horizontal import ConsolidationPoint, Jack, Outlet
from ictdesign.cabling.labels import (
    KINDS,
    check,
    label_csv,
    label_rows,
    label_table,
    labels,
)
from ictdesign.pathways import drops, firestop
from ictdesign.pathways.drops import Drop, PullBox, Sleeve, SurfaceRaceway
from ictdesign.pathways.firestop import RatedBarrier
from ictdesign.planning.floor.part_list import ids_in
from ictdesign.spaces import bonding, entrance, sizing
from ictdesign.spaces.bonding import Bond, Busbar
from ictdesign.spaces.entrance import Demarc, EntranceConduit, Protector
from ictdesign.spaces.floor import Floor, Layout, Pathway, Space, floor_plan, rect
from ictdesign.spaces.racks import Rack, rack_type


def _layout() -> Layout:
    lay = Layout(Floor("Level 2", rect(0, 0, 20000, 10000)))
    lay.outlets += [
        Outlet("2-101", 5000, 100, jacks=(Jack(link="2TR.A01-40:01"), Jack(link="2TR.A01-40:02"))),
        Outlet("2-102", 7000, 100, jacks=(Jack(link="2TR.A01-40:03"), Jack(link="2TR.A01-40:04"))),
    ]
    lay.consolidation_points.append(ConsolidationPoint("CP-1", 6000, 3000))
    lay.pathways.append(Pathway("C-1", ((1000, 5000), (19000, 5000)), 27, carrier="conduit"))
    lay.pathway_items.append(Sleeve("S-1", 10000, 5000, rated=True))
    lay.barriers.append(RatedBarrier("Wall", ((10000, 0), (10000, 10000)), 1))
    lay.bonding += [Busbar("SBB-2", 18000, 9000), Bond("BC-1", "pathway", "SBB-2", "C-1")]
    lay.entrance += [EntranceConduit("EC-1", ((0, 9000), (2000, 9000))),
                     Protector("PR-1", 2500, 9000), Demarc("DM-1", 3000, 9000)]  # fmt: skip
    lay.enclosures.append(Enclosure("SC-1", 15000, 9000, "wall-splice-48"))
    lay.devices.append(Device("PH-1", 5000, 600, type="ip-phone", outlet="2-101"))
    return lay


def test_every_kind_is_labeled():
    found = labels(_layout())
    assert {lb.kind for lb in found} == set(KINDS)
    by = {(lb.kind, lb.element): lb for lb in found}
    assert by[("firestop", "FS-1")].text == "FS-1 W-L-1xxx"
    assert by[("bond", "BC-1")].text == "SBB-2 / C-1"
    assert by[("pathway-item", "S-1")].copies == 2
    assert by[("cable", "2-101 jack 1")].copies == 2


def test_prefix():
    by = {(lb.kind, lb.element): lb.text for lb in labels(_layout(), "2")}
    assert by[("pathway", "C-1")] == "2-C-1"
    assert by[("jack", "2-101 jack 1")] == "2TR.A01-40:01"  # a link is already whole
    assert by[("bond", "BC-1")] == "2-SBB-2 / C-1"


def test_clean_and_problems():
    assert check(_layout()) == []
    lay = _layout()
    lay.outlets[1] = Outlet("2-102", 7000, 100,
                            jacks=(Jack(link="2TR.A01-40:01"), Jack()))  # fmt: skip
    lay.pathways.append(Pathway("C-1", ((0, 0), (100, 0)), 27, carrier="conduit"))
    lay.devices.append(Device("PH 1 (lobby) é", 0, 0, type="ip-phone", outlet="2-102"))
    found = {(p.kind, p.warning) for p in check(lay)}
    assert found == {("duplicate", False), ("unlabeled", True), ("text", False)}
    dup = [p for p in check(lay) if p.kind == "duplicate"]
    assert {p.refs for p in dup} == {("2-101 jack 1", "2-102 jack 1"), ("C-1", "C-1")}


def test_long_label():
    lay = _layout()
    lay.devices.append(Device("X" * 40, 0, 0, type="ip-phone", outlet="2-101", jacks=(2,)))
    assert [p.kind for p in check(lay)] == ["text"]
    assert check(lay, max_chars=50) == []


def test_exports():
    lay = _layout()
    rows = label_rows(lay)
    assert rows[0] == ("2-101", "outlet", "2-101", 1, "5000", "100")
    text = label_csv(lay)
    assert text.splitlines()[0] == "Id,Label,Kind,Element,Copies,X (mm),Y (mm)"
    assert len(text.splitlines()) == len(rows) + 1
    assert text.splitlines()[1].startswith("outlet:2-101,2-101,outlet,")
    assert len(label_table(lay).rows) == len(rows)


def test_the_ids_of_the_labels_and_schedules_are_on_the_plan():
    """One id for a part on the plan, its label and its schedule (#942)."""
    lay = _layout()
    lay.pathway_items += [Drop("D-1", 5000, 200, outlets=("2-101",)),
                          SurfaceRaceway("SR-1", ((6000, 0), (9000, 0)), 50, 20),
                          PullBox("PB-1", 5000, 5000, "C-1")]  # fmt: skip
    tr = Space("telecommunications-room", "TR-2", rect(16000, 6000, 4000, 4000))
    rack = Rack(rack_type("generic-cabinet-42u-600x1070"), name="A01")
    lay.spaces.append(tr)
    lay.place(rack, 17000, 7000, facility_id="A01")
    shown = set(ids_in(floor_plan(lay, links=True, problems=False)))
    texts = [label_csv(lay), *(m.schedule_csv(lay) for m in (
        bonding, devices, drops, enclosures, entrance, firestop, horizontal, sizing)),
        horizontal.cable_schedule_csv(lay)]  # fmt: skip
    for text in texts:
        head, *rows = csv.reader(io.StringIO(text))
        ids = [r[0] for r in rows]
        assert head[0] == "Id" and ids
        assert len(set(ids)) == len(ids)
        assert {i.partition("/jack:")[0] for i in ids} <= shown
