"""Units: the library works in metric (mm, mm², m, kg/m, N); imperial is a translation layer.

Measured values are soft conversions with exact factors, rounded only for display.
Designations (trade sizes, bar sizes) are hard conversions, looked up in each module's tables.
"""

MM_PER_IN = 25.4
M_PER_FT = 0.3048
KG_PER_LB = 0.45359237
STANDARD_GRAVITY = 9.80665  # m/s²
N_PER_LBF = KG_PER_LB * STANDARD_GRAVITY  # 4.4482216152605
KG_PER_M_PER_LB_PER_FT = KG_PER_LB / M_PER_FT
M3_PER_YD3 = (3 * M_PER_FT) ** 3
L_PER_US_GAL = 3.785411784


def in_to_mm(value: float) -> float:
    """Inches to millimeters.

    Parameters
    ----------
    value
        The value, in inches.

    Returns
    -------
    float
        The value, in millimeters.
    """
    return value * MM_PER_IN


def mm_to_in(value: float) -> float:
    """Millimeters to inches.

    Parameters
    ----------
    value
        The value, in millimeters.

    Returns
    -------
    float
        The value, in inches.
    """
    return value / MM_PER_IN


def in2_to_mm2(value: float) -> float:
    """Square inches to square millimeters.

    Parameters
    ----------
    value
        The value, in square inches.

    Returns
    -------
    float
        The value, in square millimeters.
    """
    return value * MM_PER_IN**2


def mm2_to_in2(value: float) -> float:
    """Square millimeters to square inches.

    Parameters
    ----------
    value
        The value, in square millimeters.

    Returns
    -------
    float
        The value, in square inches.
    """
    return value / MM_PER_IN**2


def ft_to_m(value: float) -> float:
    """Feet to meters.

    Parameters
    ----------
    value
        The value, in feet.

    Returns
    -------
    float
        The value, in meters.
    """
    return value * M_PER_FT


def m_to_ft(value: float) -> float:
    """Meters to feet.

    Parameters
    ----------
    value
        The value, in meters.

    Returns
    -------
    float
        The value, in feet.
    """
    return value / M_PER_FT


def lb_per_ft_to_kg_per_m(value: float) -> float:
    """Pounds per foot to kilograms per meter.

    Parameters
    ----------
    value
        The value, in pounds per foot.

    Returns
    -------
    float
        The value, in kilograms per meter.
    """
    return value * KG_PER_M_PER_LB_PER_FT


def kg_per_m_to_lb_per_ft(value: float) -> float:
    """Kilograms per meter to pounds per foot.

    Parameters
    ----------
    value
        The value, in kilograms per meter.

    Returns
    -------
    float
        The value, in pounds per foot.
    """
    return value / KG_PER_M_PER_LB_PER_FT


def lbf_to_n(value: float) -> float:
    """Pounds-force to newtons.

    Parameters
    ----------
    value
        The value, in pounds-force.

    Returns
    -------
    float
        The value, in newtons.
    """
    return value * N_PER_LBF


def n_to_lbf(value: float) -> float:
    """Newtons to pounds-force.

    Parameters
    ----------
    value
        The value, in newtons.

    Returns
    -------
    float
        The value, in pounds-force.
    """
    return value / N_PER_LBF


def kg_to_lb(value: float) -> float:
    """Kilograms to pounds.

    Parameters
    ----------
    value
        The value, in kilograms.

    Returns
    -------
    float
        The value, in pounds.
    """
    return value / KG_PER_LB


def lb_to_kg(value: float) -> float:
    """Pounds to kilograms.

    Parameters
    ----------
    value
        The value, in pounds.

    Returns
    -------
    float
        The value, in kilograms.
    """
    return value * KG_PER_LB


def m3_to_yd3(value: float) -> float:
    """Cubic meters to cubic yards.

    Parameters
    ----------
    value
        The value, in cubic meters.

    Returns
    -------
    float
        The value, in cubic yards.
    """
    return value / M3_PER_YD3


def l_to_us_gal(value: float) -> float:
    """Liters to US gallons.

    Parameters
    ----------
    value
        The value, in liters.

    Returns
    -------
    float
        The value, in US gallons.
    """
    return value / L_PER_US_GAL


def psf_to_pa(value: float) -> float:
    """Pounds-force per square foot to pascals (a wind pressure).

    Parameters
    ----------
    value
        The value, in lbf/ft².

    Returns
    -------
    float
        The value, in pascals.
    """
    return value * N_PER_LBF / M_PER_FT**2


def psi_to_mpa(value: float) -> float:
    """Pounds-force per square inch to megapascals (a stress or modulus).

    Parameters
    ----------
    value
        The value, in lbf/in².

    Returns
    -------
    float
        The value, in MPa (N/mm²).
    """
    return value * N_PER_LBF / MM_PER_IN**2


def f_to_c(value: float) -> float:
    """Degrees Fahrenheit to degrees Celsius.

    Parameters
    ----------
    value
        The temperature, °F.

    Returns
    -------
    float
        The temperature, °C.
    """
    return (value - 32) * 5 / 9


def c_to_f(value: float) -> float:
    """Degrees Celsius to degrees Fahrenheit.

    Parameters
    ----------
    value
        The temperature, °C.

    Returns
    -------
    float
        The temperature, °F.
    """
    return value * 9 / 5 + 32
