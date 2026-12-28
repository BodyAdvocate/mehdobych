"""Utility functions for unifloc calculations."""

import math


def cosd(ang_deg: float) -> float:
    """
    Cosine of angle in degrees.

    :param ang_deg: angle in degrees. Type: float
    :return: cosine value. Type: float
    """
    return math.cos(math.radians(ang_deg))


def sind(ang_deg: float) -> float:
    """
    Sine of angle in degrees.

    :param ang_deg: angle in degrees. Type: float
    :return: sine value. Type: float
    """
    return math.sin(math.radians(ang_deg))


def is_equal(a: float, b: float, eps: float = 1e-4) -> bool:
    """
    Check if two values are approximately equal.

    :param a: first value. Type: float
    :param b: second value. Type: float
    :param eps: tolerance. Type: float
    :return: True if |a-b| < eps. Type: bool
    """
    return abs(a - b) < eps


def is_between(a: float, a0: float, a1: float) -> bool:
    """
    Check if value is between two bounds (inclusive, order-independent).

    :param a: value to check. Type: float
    :param a0: first bound. Type: float
    :param a1: second bound. Type: float
    :return: True if a is between a0 and a1. Type: bool
    """
    return (a0 <= a <= a1) or (a1 <= a <= a0)


def oil_api(gamma_oil: float) -> float:
    """
    Calculate API gravity from oil specific gravity.

    :param gamma_oil: oil specific gravity (relative to water). Type: float
    :return: API gravity. Type: float
    """
    return 141.5 / gamma_oil - 131.5
