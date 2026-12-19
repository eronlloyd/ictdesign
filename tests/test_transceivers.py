"""Transceivers from data/transceivers.toml (#364, step 2)."""

import pytest

from ictdesign.network.topology import optic
from ictdesign.optical.transceivers import (
    TransceiverError,
    bom,
    from_part_number,
    transceiver,
    transceivers,
)
from ictdesign.parts.formfactors import form_factor


def test_every_row_loads_and_part_numbers_parse_back():
    all_ = transceivers()
    assert len(all_) >= 30
    numbers = [t.part_number for t in all_.values()]
    assert len(set(numbers)) == len(numbers)
    for t in all_.values():
        assert from_part_number(t.part_number) is t
        assert t.source and t.reaches_m
        assert t.total_gbps <= max(form_factor(t.form_factor).gbps)
        assert t.lit_fibers <= t.fibers_per_connector * t.connectors


def test_issue_optics_are_covered():
    names = {t.interface for t in transceivers().values()}
    for want in (
        "10GBASE-SR",
        "10GBASE-LR",
        "10GBASE-ER",
        "100GBASE-SR4",
        "400GBASE-DR4",
        "400GBASE-FR4",
        "100GBASE-LR4",
        "100G-CWDM4",
        "100G-PSM4",
        "400GBASE-SR8",
    ):
        assert want in names


def test_lr4_on_multimode_is_refused():
    [p] = transceiver("qsfp28-100gbase-lr4").check(fiber="om4")
    assert p.kind == "fiber" and "Clause 88" in p.source


def test_reach_by_category():
    t = transceiver("qsfp28-100gbase-sr4")
    assert (t.reach_on("OM3"), t.reach_on("om4"), t.reach_on("os2")) == (70, 100, None)
    assert [p.kind for p in t.check(fiber="om4", length_m=120)] == ["reach"]
    assert t.check(fiber="om4", length_m=100) == []
    with pytest.raises(TransceiverError):
        t.reach_on("cat6a")


def test_cages():
    q28 = transceiver("qsfp28-100gbase-sr4")
    assert [p.kind for p in q28.check(cage="sfp28")] == ["cage"]
    assert [p.kind for p in q28.check(cage="osfp")] == ["cage"]
    assert [p.kind for p in q28.check(cage="qsfp-plus")] == ["cage"]
    assert q28.check(cage="qsfp-dd") == [] and q28.check(cage="qsfp112") == []
    assert transceiver("sfp-plus-10gbase-sr").check(cage="sfp28") == []


def test_apc_cord_on_upc_port():
    t = transceiver("qsfp28-100gbase-sr4")
    assert [p.kind for p in t.check(connector="mpo", polish="apc")] == ["polish"]
    assert [p.kind for p in t.check(connector="lc", polish="upc")] == ["connector"]
    assert transceiver("qsfp112-400gbase-dr4").check(connector="mpo", polish="apc") == []


def test_twin_port_and_breakout():
    t = transceiver("osfp-2x400gbase-dr4")
    assert (t.ports, t.gbps, t.total_gbps) == (2, 400, 800)
    assert t.part_number == "XCVR-OSFP-2X400GBASE-DR4"
    assert t.breakout_into() == (4, "100GBASE-DR")
    assert transceiver("qsfp28-100gbase-lr4").breakout_into() is None


def test_spec_and_describe():
    t = transceiver("qsfp-dd-400gbase-sr8")
    spec = dict(t.spec())
    assert spec["Connector"] == "1 × MPO-16" and spec["Fibers lit per port"] == "16 of 16"
    assert spec["Management"] == "CMIS" and spec["Part number"] == t.part_number
    assert t.describe() == "400GBASE-SR8 QSFP-DD, 400G, multimode 850 nm, MPO-16/UPC, 100 m"


def test_bom_groups_by_part_number():
    a, b = transceiver("sfp28-25gbase-sr"), transceiver("sfp28-25gbase-lr")
    lines = bom([a, b, a])
    assert [(n, pn) for n, pn, _ in lines] == [(2, a.part_number), (1, b.part_number)]


def test_unknown():
    with pytest.raises(TransceiverError):
        transceiver("nope")
    with pytest.raises(TransceiverError):
        from_part_number("XCVR-NOPE")


def test_topology_optics_read_from_transceivers():
    """The rows the old data/optics.toml held, unchanged."""
    expect = {
        "ndr-400g-sr4": ("mpo", "apc", 1, 12, 8, "mmf", 50, 400),
        "ndr-400g-dr4": ("mpo", "apc", 1, 12, 8, "smf", 500, 400),
        "xdr-800g-sr4": ("mpo", "apc", 1, 12, 8, "mmf", 50, 800),
        "xdr-800g-dr4": ("mpo", "apc", 1, 12, 8, "smf", 500, 800),
        "800gbase-dr8": ("mpo", "apc", 1, 16, 16, "smf", 500, 800),
        "800gbase-sr8": ("mpo", "apc", 1, 16, 16, "mmf", 100, 800),
    }
    keys = ("connector", "polish", "connectors", "fibers_per_connector", "lit_fibers", "fiber",
            "reach_m", "gbps")  # fmt: skip
    for slug, values in expect.items():
        o = optic(slug)
        assert tuple(o[k] for k in keys) == values, slug
        assert o["slug"] == slug and o["name"] and o["source"]
