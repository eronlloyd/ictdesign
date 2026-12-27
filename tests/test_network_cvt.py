"""The Cable Validation Tool workbook (network.cvt): port names, sheets, checks and the file."""

import csv
import io
import zipfile
from dataclasses import replace
from xml.etree import ElementTree

import pytest

from ictdesign.network import cvt
from ictdesign.network.cvt import CvtError, Nic, Sheet, Workbook, workbook
from ictdesign.network.netbox import superpod_build
from ictdesign.spaces.racks import device_type

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


@pytest.fixture(scope="module")
def gb300():
    return superpod_build("dgx-gb300", 1)


def names(slug: str, *ports: str) -> list[str]:
    return [cvt._port(device_type(slug), p) for p in ports]


def test_ports_by_operating_system():
    # By hand: a Q3400 has 72 cages of two ports, so p144 is the second port of cage 72.
    assert names("nvidia-q3400", "p1", "p2", "p3", "p144") == [
        "sw1p1", "sw1p2", "sw2p1", "sw72p2"]  # fmt: skip
    # Cumulus counts split ports from 0, and an SN5600 has 64 cages of two.
    assert names("nvidia-sn5600", "p1", "p2", "p128") == ["swp1s0", "swp1s1", "swp64s1"]
    assert names("nvidia-qm9700", "p1", "p64") == ["1/1", "32/2"]
    with pytest.raises(CvtError, match="no interface"):
        names("nvidia-q3400", "p145")


def test_every_known_link_is_written_once(gb300):
    w = workbook(gb300)
    links = w.sheet("Links").rows
    nodes = {r["NodeName"] for r in w.sheet("Nodes").rows}
    want = [c for c in gb300.cables if c.fabric != "oob"
            and c.a[0] in nodes and c.b[0] in nodes]  # fmt: skip
    assert len(links) == len(want)
    assert {r["Protocol"] for r in links} == {"ib", "ethernet"}
    assert [(r["A-Node"], r["Z-Node"]) for r in links] == [(c.a[0], c.b[0]) for c in want]


def test_nodes_and_floor(gb300):
    w = workbook(gb300, data_hall="DH1", first_tray=0)
    nodes = w.sheet("Nodes").rows
    trays = [r for r in nodes if r["Rack"] == "SU1-R01"]
    # An NVL72 rack holds 18 compute trays.
    assert [r["TrayIndex"] for r in trays] == list(range(18))
    assert all(r["NodeType"] == "Host" and r["Managed"] == "no" for r in trays)
    assert {r["NodeOS"] for r in nodes if r["NodeType"] == "Switch"} == {"nvos", "cumulus"}
    floor = w.sheet("DC Floor Layout").rows
    assert sum(r["RackType"] == "GB300_72x1" for r in floor) == 8
    assert len({r["Rack Group"] for r in floor}) == len(floor)
    assert {r["DataHall"] for r in floor} == {"DH1"}


def test_check_is_clean_once_the_nics_are_named(gb300):
    ports = ["ib1", "ib2", "ib3", "ib4", "eth1", "eth2"]
    kinds = [(p.kind, p.refs) for p in workbook(gb300).check()]
    assert sorted(kinds) == sorted(("nic name", (p,)) for p in ports)
    nics = {p: Nic(f"os-{p}", f"mlx5_{i}") for i, p in enumerate(ports)}
    assert workbook(gb300, nics=nics).check() == []
    # An InfiniBand port also needs its RDMA device; an Ethernet port doesn't.
    bare = {**nics, "ib1": Nic("os-ib1"), "eth1": Nic("os-eth1")}
    assert [p.refs for p in workbook(gb300, nics=bare).check()] == [("ib1",)]


def test_check_finds_a_bad_link(gb300):
    w = workbook(gb300)
    links = w.sheet("Links")
    first = links.rows[0]
    bad = ({**links.rows[1], "A-Port": first["A-Port"]}, {**links.rows[2], "Z-Node": "ghost"},
           {**links.rows[3], "Protocol": ""})  # fmt: skip
    sheets = tuple(replace(s, rows=(first, *bad)) if s is links else s for s in w.sheets)
    kinds = {p.kind for p in Workbook(sheets).check()}
    assert kinds == {"nic name", "port used twice", "node", "blank"}


def test_xlsx_holds_the_same_cells_as_the_csv(gb300):
    w = workbook(gb300, data_hall="A & B <1>")
    data = w.to_xlsx()
    assert data == w.to_xlsx()
    z = zipfile.ZipFile(io.BytesIO(data))
    assert z.testzip() is None
    for name in z.namelist():
        ElementTree.fromstring(z.read(name))
    for i, s in enumerate(w.sheets, 1):
        root = ElementTree.fromstring(z.read(f"xl/worksheets/sheet{i}.xml"))
        rows = root.findall(f".//{NS}row")
        assert len(rows) == len(s.rows) + 1
        text = [["".join(c.itertext()) for c in r] for r in rows]
        flat = [[v for v in line if v] for line in csv.reader(io.StringIO(w.csv(s.name)))]
        assert text == flat


def test_column_letters():
    assert [cvt._column(i) for i in (0, 25, 26, 51, 52, 701, 702)] == [
        "A", "Z", "AA", "AZ", "BA", "ZZ", "AAA"]  # fmt: skip


def test_errors(gb300):
    with pytest.raises(CvtError, match="No sheet"):
        workbook(gb300).sheet("Patch")
    with pytest.raises(CvtError, match="no compute or Ethernet links"):
        workbook(superpod_build("amd-helios"))
    assert Sheet("x", ("a",), (), ({"a": 1},)).rows[0]["a"] == 1
