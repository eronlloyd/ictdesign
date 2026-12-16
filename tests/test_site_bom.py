"""Outside plant bill of materials, schedules and sag chart (#670)."""

import pytest

from ictdesign.cabling.osp import Closure, Placement, Slack, osp_cable
from ictdesign.pathways import aerial
from ictdesign.pathways.aerial import Span
from ictdesign.pathways.structures import Guy, Pole, Structure
from ictdesign.pathways.underground import DuctRoute
from ictdesign.spaces.site import Site
from ictdesign.spaces.site_bom import bom, bom_drawing, bom_table, occurrences, schedules

LASHED = (osp_cable("loose-tube-armored-144").line(),)


def _site() -> Site:
    site = Site("Campus")
    site.structures += [
        Structure("HH-1", 0, 0, "handhole-30x48x36-t22"),
        Structure("HH-2", 200000, 0, "handhole-30x48x36-t22"),
    ]
    site.poles += [
        Pole("P-1", 250000, 0, 12.2, guys=(Guy(6.0, 8.0, 180),)),
        Pole("P-2", 300000, 0, 12.2),
        Pole("P-3", 350000, 0, 12.2),
    ]
    site.pathways += [
        DuctRoute(
            "D-1",
            ((0, 0), (200000, 0)),
            a="HH-1",
            b="HH-2",
            ducts=2,
            innerducts=3,
            innerduct_mm=27,
            elevation_mm=-610,
        ),
        DuctRoute(
            "D-2",
            ((200000, 0), (250000, 0)),
            a="HH-2",
            b="P-1",
            formation="bore",
            elevation_mm=-1200,
        ),
        Span(
            "S-1", ((250000, 0), (300000, 0)), a="P-1", b="P-2", cables=LASHED, heights_m=(7.0, 7.0)
        ),
        Span(
            "S-2", ((300000, 0), (350000, 0)), a="P-2", b="P-3", cables=LASHED, heights_m=(7.0, 7.0)
        ),
    ]
    site.cables.append(
        Placement(
            "F-1",
            "loose-tube-armored-144",
            ("D-1", "D-2", "S-1", "S-2"),
            slack=(Slack("HH-2", 15),),
        )
    )
    site.closures.append(Closure("SC-1", "HH-2"))
    return site


def _lines(site):
    return {slug: (q, unit, level) for q, unit, slug, _, level in bom(site)}


def test_bom_counts_and_lengths():
    got = _lines(_site())
    assert got["generic:handhole-30x48x36-t22"] == (2, "each", "element")
    assert got["generic:pole-wood-12.2m-class-4"] == (3, "each", "element")
    assert got["generic:duct-pvc40-103"] == (450, "m", "element")  # 2 x 200 + 50
    assert got["generic:innerduct-27mm"] == (1200, "m", "element")  # 2 x 3 x 200
    assert got["generic:strand-6m"] == (100, "m", "element")
    assert got["generic:osp-cable-loose-tube-armored-144"] == (365, "m", "element")
    assert got["generic:guy-strand-6m"] == (10, "m", "accessory")  # hypot(6, 8)
    assert got["generic:guy-anchor"] == (1, "each", "accessory")
    assert got["generic:dome-closure-144"][0] == 1


def test_bom_follows_locating_and_bonding():
    got = _lines(_site())
    assert "generic:tracer-12-awg" not in got  # an armored cable is its own locate conductor
    assert got["generic:warning-tape-orange"] == (200, "m", "accessory")  # trenched D-1 only
    assert got["generic:bond-strand"] == (2, "each", "hardware")
    assert got["generic:ground-rod"] == (2, "each", "hardware")
    assert got["generic:bond-closure"] == (1, "each", "hardware")


def test_bom_levels_and_table():
    site = _site()
    assert {r[4] for r in bom(site, levels=("element",))} == {"element"}
    t = bom_table(site)
    assert [r.text for r in t.rows if not isinstance(r, tuple)] == [
        "Plant",
        "Accessories",
        "Bonding hardware",
    ]
    assert bom_drawing(site).title == "Outside plant bill of materials"
    assert {o.key.split(":")[0] for o in occurrences(site)} >= {
        "structure",
        "pole",
        "duct-route",
        "span",
        "cable",
        "closure",
        "bond",
    }


def test_schedules_leave_out_the_empty_ones():
    titles = [t.title for t in schedules(_site())]
    assert titles == [
        "Structures",
        "Duct routes",
        "Duct positions",
        "Spans",
        "Sag chart",
        "Pole loading",
        "Cables",
        "Bonds",
    ]


def test_sag_chart_tension_falls_and_sag_grows_with_heat():
    rows = aerial.sag_chart(_site(), temperatures_c=(-20, 0, 40))
    assert len(rows) == 6  # 3 temperatures x 2 spans, one section
    s1 = [r for r in rows if r[2] == "S-1"]
    tensions = [float(r[5]) for r in s1]
    sags = [float(r[6]) for r in s1]
    assert tensions == sorted(tensions, reverse=True) and sags == sorted(sags)
    # at the stringing temperature the chart agrees with sag_tension's lashed state
    st = aerial.sag_tension("6m", 50.0, cables=LASHED)
    (row,) = aerial.sag_chart(_site(), temperatures_c=(st.lashed.temperature_c,))[:1]
    assert float(row[5]) == pytest.approx(st.lashed.tension_n / 1000, abs=0.01)
