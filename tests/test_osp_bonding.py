"""Bonding and grounding of outside plant: strand, closures, entrances (#670)."""

import itertools

import pytest

from ictdesign.cabling.osp import Closure, Placement
from ictdesign.pathways import osp_bonding
from ictdesign.pathways.aerial import Span
from ictdesign.pathways.osp_bonding import OspBondingError, bonds
from ictdesign.pathways.structures import Attachment, Pole, Structure
from ictdesign.pathways.underground import DuctRoute
from ictdesign.spaces.floor import rect
from ictdesign.spaces.site import Site, SiteBuilding


def _line(n: int, span_mm: float = 50000, **poles) -> Site:
    ps = [poles.get(f"P-{k}", Pole(f"P-{k}", span_mm * k, 0, 12.2)) for k in range(n + 1)]
    site = Site("Campus", poles=ps)
    site.pathways += [
        Span(f"S-{k}", ((span_mm * k, 0), (span_mm * (k + 1), 0)), a=f"P-{k}", b=f"P-{k + 1}")
        for k in range(n)
    ]
    return site


def _strand(site):
    return sorted(b.at for b in bonds(site) if b.kind in ("strand", "joint-use"))


def test_strand_grounded_at_its_ends_and_four_times_a_mile():
    assert _strand(_line(4)) == ["P-0", "P-4"]  # 200 m
    # 1,000 m of 50 m spans: no run of strand between grounds past 402.3 m
    site = _line(20)
    at = sorted(int(t[2:]) for t in _strand(site))
    assert at[0] == 0 and at[-1] == 20
    assert all(b - a <= 8 for a, b in itertools.pairwise(at))
    assert len(at) == 4


def test_joint_use_pole_bonds_to_the_supply_ground_and_resets_the_interval():
    supply = Pole("P-6", 300000, 0, 12.2, attachments=(Attachment(10.0, "supply"),))
    site = _line(12, **{"P-6": supply})
    got = [(b.kind, b.at) for b in bonds(site)]
    assert ("joint-use", "P-6") in got
    assert sorted(t for k, t in got) == ["P-0", "P-12", "P-6"]


def test_branching_strand_grounds_every_end():
    site = _line(2)
    site.poles.append(Pole("P-9", 50000, 50000, 12.2))
    site.pathways.append(Span("S-9", ((50000, 0), (50000, 50000)), a="P-1", b="P-9"))
    assert _strand(site) == ["P-0", "P-2", "P-9"]
    assert len({b.refs for b in bonds(site)}) == 1  # one run of strand


def test_closure_bonds_only_cables_with_metal():
    site = Site(
        "Campus",
        structures=[
            Structure("HH-1", 0, 0, "handhole-30x48x36-t22"),
            Structure("HH-2", 300000, 0, "handhole-30x48x36-t22"),
        ],
    )
    site.pathways.append(
        DuctRoute("D-1", ((0, 0), (300000, 0)), a="HH-1", b="HH-2", elevation_mm=-610)
    )
    site.closures.append(Closure("SC-1", "HH-2"))
    site.cables.append(Placement("F-1", "loose-tube-144", ("D-1",)))
    assert bonds(site) == []
    site.cables.append(Placement("F-2", "loose-tube-armored-144", ("D-1",)))
    (b,) = bonds(site)
    assert (b.kind, b.at, b.refs, b.to, b.conductor) == (
        "closure",
        "SC-1",
        ("F-2",),
        "structure ground",
        "6 AWG",
    )


def test_entrance_bond_for_a_metallic_cable_at_a_building():
    site = Site("Campus", structures=[Structure("HH-1", 0, 0, "handhole-30x48x36-t22")])
    site.buildings.append(SiteBuilding("HQ", rect(10000, -5000, 20000, 10000)))
    site.pathways.append(
        DuctRoute("D-1", ((0, 0), (10000, 0)), a="HH-1", b="HQ", elevation_mm=-610)
    )
    site.cables.append(Placement("F-1", "direct-buried-96", ("D-1",)))
    site.cables.append(Placement("F-2", "loose-tube-144", ("D-1",)))
    (b,) = bonds(site)
    assert (b.kind, b.at, b.refs, b.conductor, b.max_length_m) == (
        "entrance",
        "HQ",
        ("F-1",),
        "14 AWG",
        6.0,
    )
    assert osp_bonding.schedule(site) == [
        ("entrance", "HQ", "F-1", "building bonding point", "14 AWG", 6.0)
    ]


def test_unknown_rule():
    with pytest.raises(OspBondingError, match="Unknown bonding rule"):
        osp_bonding.bond_rule("rebar")
