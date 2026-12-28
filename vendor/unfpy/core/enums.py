"""Enumerations for unifloc calculations (from u7_const.txt v7.58)."""

from enum import IntEnum


class HCorrelation(IntEnum):
    """Hydraulic correlation for multiphase flow."""

    BEGGS_BRILL = 0
    ANSARI = 1
    UNIFIED = 2
    GRAY = 3
    HAGEDORN_BROWN = 4
    SAKHAROV_MOKHOV = 5
    GRON = 6
    KRILOV_LUTOSHKIN = 7
    GAS = 10
    WATER = 11


class PVTCorrelation(IntEnum):
    """PVT correlation set."""

    STANDING = 0
    MCCAIN = 1
    STRAIGHT_LINE = 2


class ZCorrelation(IntEnum):
    """Z-factor correlation."""

    BB = 0
    DRANCHUK = 1
    KAREEM = 2


class TempCalcMethod(IntEnum):
    """Temperature calculation method in well."""

    START_END = 0
    GEO_GRAD = 1
    AMBIENT = 2
    LENGTH = 3


class SeparCalcMethod(IntEnum):
    """Gas separation calculation method."""

    BY_CORRELATION = 0
    PRESSURE_MANUAL = 1
    VALUE_MANUAL = 2
    FULLY_MANUAL = 3


class CalcResults(IntEnum):
    """Level of detail for saved calculation results."""

    NO_CURVES = 0
    MAIN_CURVES = 1
    ALL_CURVES = 2


class ChokeMethod(IntEnum):
    """Методика расчёта штуцера."""

    PERKINS = 0
    SACHDEVA = 1


class GLVPortSize(IntEnum):
    """Standard port sizes for Weatherford R1 GLV (in 0.01 mm)."""

    R1_1_8 = 318
    R1_5_32 = 397
    R1_3_16 = 476
    R1_1_4 = 635
    R1_5_16 = 794
