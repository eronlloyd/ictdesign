"""The AI fabric sheets (#417): leaf-spine, rail-optimized and fiber per GPU."""

import doctest

import pytest

from ictdesign.network.clos import fabric_report, leaf_spine
from ictdesign.network.rail import fabric_counts, superpod, superpods
from ictdesign.refsheets import fabrics, sheet

SLUGS = ("leaf-spine-fabrics", "rail-optimized-fabrics", "fiber-per-gpu")


def test_module_doctests():
    assert doctest.testmod(fabrics).failed == 0


@pytest.mark.parametrize("slug", SLUGS)
def test_each_sheet_fits_every_format_and_is_filed_under_networking(slug):
    s = sheet(slug)
    assert s.category == "Networking"
    assert all(not s.check(f) for f in s.formats)


def test_a_split_row_matches_a_hand_count():
    # 48 x 100G down and 4 x 400G up: 4,800 over 1,600 Gb/s is 3:1.
    r = fabric_report(leaf_spine(spines=4, leaves=16, uplink_gbps=400, downlinks=48,
                                 downlink_gbps=100))  # fmt: skip
    assert r.oversubscription == pytest.approx(3.0)
    assert fabrics.split_rows()[0][-2] == "3:1"


def test_an_oversubscription_under_one_reads_as_a_rounded_ratio():
    assert "0.75:1" in [row[-2] for row in fabrics.split_rows()]


def test_a_two_tier_non_blocking_fabric_takes_about_two_cables_per_gpu_per_plane():
    for slug in fabrics.GENERATIONS:
        c = fabric_counts(superpod(slug, fabrics.SUS))
        row = superpods()[slug]
        if c.cores == 0:
            gpus = c.nodes * row["gpus_per_node"]
            per_plane = (c.node_links + c.spine_links) / row["planes"]
            assert per_plane / gpus == pytest.approx(2.0, abs=0.05)


def test_the_fiber_rows_are_the_model_counts():
    for slug, row in zip(fabrics.GENERATIONS, fabrics.fiber_rows(), strict=True):
        c = fabric_counts(superpod(slug, fabrics.SUS))
        assert row[4] == f"{c.strands:,}"
        assert row[3] == f"{c.modules:,}"
