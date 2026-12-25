import pytest

from ictdesign import units


def test_exact_factors():
    assert units.in_to_mm(1) == 25.4
    assert units.ft_to_m(1) == 0.3048
    assert units.N_PER_LBF == pytest.approx(4.4482216152605, abs=1e-12)
    assert units.lb_per_ft_to_kg_per_m(1) == pytest.approx(1.48816394, abs=1e-8)
    assert units.M3_PER_YD3 == pytest.approx(0.764554857984)


@pytest.mark.parametrize(
    ("there", "back"),
    [("in_to_mm", "mm_to_in"), ("in2_to_mm2", "mm2_to_in2"), ("ft_to_m", "m_to_ft"),
     ("lb_per_ft_to_kg_per_m", "kg_per_m_to_lb_per_ft"), ("lbf_to_n", "n_to_lbf"),
     ("lb_to_kg", "kg_to_lb")],
)  # fmt: skip
def test_round_trips(there, back):
    assert getattr(units, back)(getattr(units, there)(0.23)) == pytest.approx(0.23)


@pytest.mark.parametrize(
    ("text", "mm"),
    [("6'", 1828.8), ('12"', 304.8), ("3' 6\"", 1066.8), ("3'-6\"", 1066.8), ("3’ 6”", 1066.8),
     ("3′ 6″", 1066.8), ("3 ft 6 in", 1066.8), ("6 feet", 1828.8), ("1 foot 6 inches", 457.2),
     ("6 1/2 in", 165.1), ("1'-9-1/2\"", 546.1), ("7/16 in.", 11.1125), ("1.5 ft", 457.2),
     (".5 in", 12.7), ("10mm", 10), ("2.5 M", 2500), ("30 cm", 300), ("1.2 km", 1_200_000),
     ("2 yd", 1828.8), ("1 mile", 1_609_344), ("  900   mm ", 900)],
)  # fmt: skip
def test_a_length_reads_in_any_unit(text, mm):
    assert units.length_mm(text) == mm  # exactly: the closest float to the exact conversion
    assert units.length_m(text) == mm / 1000


@pytest.mark.parametrize(
    "text",
    ["36", "", "ft", "-6 in", "3 ft 6", "1,200 mm", "6 in 3 ft", "5 parsecs", "1/0 in", "nan m"],
)
def test_what_is_not_a_length_says_so(text):
    with pytest.raises(units.UnitError, match=r"not a length|divides by zero"):
        units.length_mm(text)


def test_a_length_keeps_the_unit_it_was_written_in():
    assert units.read_length("100 ft") == (100.0, "ft")
    assert units.read_length("3 ft 6 in") == (3.5, "ft")  # exact in feet
    assert units.read_length("5' 7\"") == (67.0, "in")  # 5.58333... ft isn't


def test_lengths_written_for_people():
    marks = [units.length_text(v) for v in (0, 11.1125, 304.8, 1066.8, 3670.3, -914.4)]
    assert marks == ['0"', '7/16"', "1'-0\"", "3'-6\"", "12'-0 1/2\"", "-3'-0\""]
    words = [units.length_text(v, words=True) for v in (0, 914.4, 3657.6, 3670.3)]
    assert words == ["0 in", "36 in", "12 ft", "12 ft 1/2 in"]
    assert units.length_text(304.79) == "1'-0\""  # rounds up into the next foot
    assert units.length_text(100, denominator=8) == '3 7/8"'
    assert units.length_text(900, exact=True) == "900 mm"
    assert units.length_text(1066.84, "mm") == "1066.8 mm"
    with pytest.raises(units.UnitError, match="ft-in or mm"):
        units.length_text(900, "furlongs")


def test_a_written_length_reads_back_within_its_rounding():
    for sixteenths in range(1, 2400, 7):
        mm = sixteenths * 25.4 / 16
        for words in (False, True):
            assert units.length_mm(units.length_text(mm, words=words)) == pytest.approx(mm)
    for mm in range(10, 5000, 37):
        assert abs(units.length_mm(units.length_text(mm)) - mm) <= 25.4 / 32 + 1e-6
