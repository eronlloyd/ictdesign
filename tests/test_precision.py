import math
import re
from pathlib import Path

import pytest

from ictdesign import precision as P
from ictdesign.draw import Drawing, Rect, to_svg
from ictdesign.draw.store import dumps

SRC = Path(__file__).resolve().parent.parent / "src" / "ictdesign"
LITERAL = re.compile(r"(?<![\w.])\d+(?:\.\d+)?e-\d+\b")
# Literal tolerances outside ictdesign.precision (#497): 273 on 2026-12-14, 200 once the limit
# checks moved onto the helpers (step 2), 164 once geometry in spaces, pathways.routing and draw
# took COINCIDENT_MM (step 4), 123 once whole parts are counted by round_up and round_down. Lower
# this as modules move onto within, at_least, close and coincident; never raise it.
BASELINE = 123
# Quantities formatted by hand, "{loss:.2f} dB", instead of by precision.fmt (step 3): 340 before
# the problem messages moved, 222 after, 81 once drawing labels and planning reports moved. What
# is left is mostly reference sheets, whose tables line up on fixed decimals, and routing's
# problem messages, which its stamps hash. Lower this too; never raise it.
# (Raised once, when the check first met the 0.7 branch: 335 more were already there in the
# modules written on it before.)
BY_HAND = re.compile(
    r":,?\.\d+f\} ?(?:mm²|mm|km|nm|m|GHz|THz|dBm|dB|%|kW|W|A|V|kg|N|°)(?![A-Za-z/²³])"
)
BY_HAND_BASELINE = 416


def test_limit_checks_forgive_float_noise_only():
    assert P.within(0.1 + 0.2, 0.3) and not P.within(0.3001, 0.3)
    assert P.within(40.000000000001, 40.0) and not P.within(40.0001, 40.0)
    assert P.within(1e6 * (1 + 5e-10), 1e6)  # relative above 1
    assert P.at_least(0.3, 0.1 + 0.2) and not P.at_least(0.2999, 0.3)
    assert P.close(0.1 + 0.2, 0.3) and not P.close(1.0, 1.0001)
    assert P.coincident((0, 0, 0), (0, 0, 5e-7)) and not P.coincident((0, 0), (0, 0.01))


def test_reporting_precision_comes_from_the_unit_in_the_name():
    assert P.unit_of("loss_db") == "db" and P.unit_of("rx_min_dbm") == "dbm"
    assert P.unit_of("fill_pct") == "pct" and P.unit_of("count") == ""
    assert [P.decimals(n) for n in ("length_km", "length_m", "od_mm", "tension_n")] == [3, 2, 1, 0]
    assert P.decimals("ratio") == 2  # no unit: two decimals
    assert P.fmt(3.14159, "loss_db") == "3.14 dB"
    assert P.fmt(-7.04, "rx_min_dbm") == "-7 dBm"
    assert P.fmt(12.5, "angle_deg") == "12.5°"
    assert P.fmt(2.0, "loss_db", unit=False) == "2"
    assert P.fmt(-0.004, "loss_db") == "0 dB" and P.fmt(5200.0, "load_w") == "5200 W"
    assert (
        P.reported(-0.004, "loss_db") == 0.0
        and math.copysign(1, P.reported(-0.004, "loss_db")) == 1
    )
    assert set(P.UNIT_TEXT) == set(P.REPORT_DECIMALS)


def test_outputs_keep_the_digits_the_policy_names():
    d = Drawing(view=(0, 0, 10, 10)).add(Rect(1.123456789, 2, 3, 4, stroke="#000"))
    assert "1.1235" in to_svg(d) and "1.12346" not in to_svg(d)
    assert "1.123457" in dumps(d) and "1.1234568" not in dumps(d)
    from ictdesign.ifc.model import _r

    assert _r(1.23456) == 1.235


def test_ifc_context_precision():
    pytest.importorskip("ifcopenshell")
    from ictdesign.ifc.write import to_ifc
    from ictdesign.spaces.floor import Floor, Layout, rect

    f = to_ifc(Layout(Floor("TR", rect(0, 0, 3000, 3000))))
    (ctx,) = [c for c in f.by_type("IfcGeometricRepresentationContext")
              if not c.is_a("IfcGeometricRepresentationSubContext")]  # fmt: skip
    assert ctx.Precision == P.IFC_CONTEXT_PRECISION


def test_no_new_literal_tolerances():
    count = sum(len(LITERAL.findall(p.read_text())) for p in SRC.rglob("*.py")
                if p.name != "precision.py")  # fmt: skip
    assert count <= BASELINE, (
        f"{count} literal tolerances (1e-9 and the like) outside ictdesign.precision, more than "
        f"the {BASELINE} allowed: use precision.within, at_least, close or coincident, or a "
        "named constant there."
    )


def test_no_new_quantities_formatted_by_hand():
    count = sum(len(BY_HAND.findall(p.read_text())) for p in SRC.rglob("*.py"))
    assert count <= BY_HAND_BASELINE, (
        f"{count} quantities formatted by hand, more than the {BY_HAND_BASELINE} allowed: write "
        "them with precision.fmt, which knows the decimals each unit is reported to."
    )


def test_counts_of_whole_parts_forgive_float_noise():
    assert P.round_up(0.3 / 0.1) == 3 and P.round_up(3.001) == 4
    assert P.round_down(0.3 / 0.1) == 3 and P.round_down(2.999) == 2


def test_snapped_geometry_keeps_a_micron():
    assert P.snap(1234.56789) == 1234.568
    assert P.GEOMETRY_DIGITS == P.IFC_DIGITS == 3
