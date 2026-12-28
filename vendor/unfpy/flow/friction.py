"""Friction factor and Reynolds number calculations."""

import math

from unfpy.core.numba_utils import njit


@njit
def friction_factor(n_re: float, roughness_d: float) -> float:
    """
    Moody (Darcy-Weisbach) friction factor using Brkic explicit approximation.

    Laminar: f = 64/Re. Turbulent: Brkic (2011) approximation of Colebrook.

    :param n_re: Reynolds number. Type: float
    :param roughness_d: relative pipe roughness (eps/d). Type: float
    :return: Darcy friction factor. Type: float
    """
    if n_re == 0.0:
        return 0.0
    if n_re < 2000.0:
        return 64.0 / n_re
    # Brkic explicit approximation (case 3 in VBA)
    s = math.log(n_re / (1.816 * math.log(1.1 * n_re / math.log(1.0 + 1.1 * n_re))))
    f1 = -2.0 * math.log10(roughness_d / 3.71 + 2.0 * s / n_re)
    return 1.0 / f1**2


@njit
def friction_factor_fanning(n_re: float, roughness_d: float) -> float:
    """
    Fanning friction factor (= Darcy / 4).

    :param n_re: Reynolds number. Type: float
    :param roughness_d: relative pipe roughness. Type: float
    :return: Fanning friction factor. Type: float
    """
    return friction_factor(n_re, roughness_d) / 4.0


@njit
def n_re_pipe(rho: float, v: float, d: float, mu: float) -> float:
    """
    Reynolds number for pipe flow.

    :param rho: fluid density, kg/m3. Type: float
    :param v: velocity, m/s. Type: float
    :param d: pipe inner diameter, m. Type: float
    :param mu: dynamic viscosity, cP. Type: float
    :return: Reynolds number (dimensionless). Type: float
    """
    # mu in cP -> Pa.s = mu * 0.001, so Re = rho*v*d / (mu*0.001) = 1000*rho*v*d/mu
    if mu == 0.0:
        return 0.0
    return 1000.0 * rho * v * d / mu
