from pathlib import Path

import pytest

from ictdesign.cabling import details, trace
from ictdesign.cabling.racksheet import rack_set
from ictdesign.draw import Circle, Line, Text

FILES = Path(__file__).resolve().parent.parent / "docs" / "blog" / "files"


@pytest.fixture
def row_a() -> trace.Trace:
    return trace.load(FILES / "row-a.trace.json")


@pytest.fixture
def row_b() -> trace.Trace:
    return trace.load(FILES / "row-b.trace.json")


def texts(d) -> list[str]:
    return [it.text for it in d.items if isinstance(it, Text)]


def rows(d) -> list:
    """The lines across, one per row, in order."""
    return [it for it in d.items if isinstance(it, Line) and it.meta.kind == "detail"]


def test_the_sample_records_are_clean(row_a, row_b):
    assert row_a.problems() == [] and row_b.problems() == []


def test_a_panel_maps_front_ports_to_rear_positions(row_a):
    d = details.port_patch(row_a, "PP-A")
    assert d.title == "Port-patch detail: PP-A, 48 ports (NTS)"
    assert d.desc == "48 ports, 12 cabled."
    lines = rows(d)
    assert len(lines) == 48
    first = dict(lines[0].meta.data)
    assert (first["left"], first["right"]) == ("1DC.AD02-42:01", "1DC.AD02-42:MPO1.1")
    # Beyond the faces: the leaf's lane on the front, the far panel's position on the rear.
    t = texts(d)
    assert "LEAF-1 Eth1.2" in t and "1DC.AD03-42:MPO1.12" in t
    # Cabled rows take the plane's color and dash (multimode); spare rows are gray.
    assert {ln.stroke for ln in lines[:12]} == {"#009E73"} and all(ln.dash for ln in lines[:12])
    assert {ln.stroke for ln in lines[12:]} == {details.SPARE}


def test_a_port_patch_view_takes_a_slice(row_a):
    d = details.port_patch(row_a, "PP-B", start=13, count=8)
    assert d.title == "Port-patch detail: PP-B, ports 13 to 20 of 48 (NTS)"
    assert dict(rows(d)[0].meta.data)["left"] == "1DC.AD03-42:13"


def test_equipment_maps_ports_to_far_ends(row_a):
    d = details.port_patch(row_a, "LEAF-1")
    assert d.desc == "8 ports, 1 cabled."
    first = dict(rows(d)[0].meta.data)
    assert first["right"] == "1DC.AD02-42:02, 1DC.AD02-42:01"  # both lanes of the duplex port
    assert "SRV-1 P1" in texts(d)  # where the channel ends


def test_an_unknown_device_is_named():
    with pytest.raises(KeyError, match="SW-9"):
        details.port_patch(trace.load(FILES / "row-a.trace.json"), "SW-9")


def test_a_breakout_shows_lit_and_dark_positions(row_b):
    assert details.breakouts(row_b) == [0]
    d = details.breakout_detail(row_b, 0)
    assert d.desc == "6 of 8 positions lit."
    lit = [dict(ln.meta.data)["lit"] for ln in rows(d)]
    assert lit == ["yes"] * 6 + ["no"] * 2
    t = texts(d)
    assert "BD02-42:11 · dark" in t  # the leg reaches a cassette with nothing patched
    assert any("breakout-1c8p-8c1p" in x for x in t)


def test_patching_the_far_cassette_lights_the_dark_positions(row_b):
    bd02 = row_b.racks[1]
    srv4 = trace.Placement("SRV-4", "server-2", 30)
    row_b.racks[1] = trace.RackEntry(bd02.id, bd02.rack_type, (*bd02.devices, srv4))
    cord = trace.Connection(("SRV-4 front P1",), ("CAS-2 front 11", "CAS-2 front 12"),
                            assembly="lc-lc-duplex-os2-3m", plane="compute")  # fmt: skip
    row_b.connections.append(cord)
    assert details.breakout_detail(row_b, 0).desc == "8 of 8 positions lit."


def test_only_a_breakout_has_a_breakout_detail(row_b):
    with pytest.raises(ValueError, match="not a breakout"):
        details.breakout_detail(row_b, 1)


def test_a_cassette_shows_its_splices_apart(row_b):
    assert details.cassettes(row_b) == ["CAS-1", "CAS-2"]
    d = details.cassette_detail(row_b, "CAS-1")
    assert d.desc == "12 adapters, 12 spliced."
    assert len([it for it in d.items if isinstance(it, Circle)]) == 12  # a splice a row
    t = texts(d)
    assert "01 Blue" in t and "12 Aqua" in t  # fiber colors as text (K-2)
    assert "SRV-1 P2.2" in t and "BD02-42:SPLICE1.12" in t
    with pytest.raises(ValueError, match="not a splice-to-patch cassette"):
        details.cassette_detail(row_b, "SW-1")


def test_a_cassette_counts_a_mated_pair_and_a_splice(row_b):
    hops = row_b.path("SRV-1 front P2")
    assert [str(h) for h in hops] == [
        "SRV-1 P2.1", "BD01-42:02 (1C 1S)", "BD01-42:SPLICE1.2", "BD02-42:SPLICE1.2 (2C 2S)",
        "BD02-42:02",
    ]  # fmt: skip
    # Two mated pairs at 0.75 dB, two splices at 0.3 dB and 123 m of OS2 at 1.0 dB/km.
    assert hops[-1].loss_db == 2.223


def test_the_set_carries_the_details(row_b):
    ss = rack_set(row_b)
    assert [(s.number, s.title) for s in ss.ordered()][2:5] == [
        ("T-201", "Rack sheet, BD01, BD02"), ("T-501", "Detail sheets"), ("T-502", "Path traces"),
    ]  # fmt: skip
    assert [v.title for v in ss.sheets[1].views] == [
        "Cassette CAS-1",
        "Cassette CAS-2",
        "Breakout SW-1 Eth1 \\ SRV-1 P1",
    ]
    assert ss.check() == []


def test_a_dense_rack_sheet_gets_port_patch_details(row_a):
    ss = rack_set(row_a, scale="1:10")
    detail = next(s for s in ss.sheets if s.title == "Detail sheets")
    assert [v.title for v in detail.views] == ["Ports of PP-A", "Ports of PP-B"]
    assert any(n.startswith("Detail sheets (V-2, V-3): Ports of PP-A") for n in ss.sheets[0].notes)
