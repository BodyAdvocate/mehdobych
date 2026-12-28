"""Water PVT correlations (PetroWiki/McCain 1990)."""

from unfpy.core.constants import (
    RHO_REF,
)
from unfpy.core.numba_utils import njit


@njit
def mu_wat_cP(p_MPa: float, t_K: float, salinity_ppm: float) -> float:
    """
    Calculate water viscosity (PetroWiki correlation).

    :param p_MPa: Pressure in MPa. Type: float
    :param t_K: Temperature in Kelvin. Type: float
    :param salinity_ppm: Salinity in ppm. Type: float
    :return: Water viscosity in cP. Type: float
    """
    wpTDS = salinity_ppm / 10000.0
    t_F = 1.8 * t_K - 460.0
    a = 109.574 - 8.40564 * wpTDS + 0.313314 * wpTDS**2 + 0.00872213 * wpTDS**3
    b = -1.12166 + 0.0263951 * wpTDS - 0.000679461 * wpTDS**2 - 5.47119e-5 * wpTDS**3 + 1.55586e-6 * wpTDS**4
    visc = a * t_F**b
    psi = p_MPa * 145.04
    return visc * (0.9994 + 4.0295e-5 * psi + 3.1062e-9 * psi**2)


@njit
def b_wat_m3m3(p_MPa: float, t_K: float) -> float:
    """
    Calculate water formation volume factor (McCain 1990).

    :param p_MPa: Pressure in MPa. Type: float
    :param t_K: Temperature in Kelvin. Type: float
    :return: Water FVF in m3/m3. Type: float
    """
    f = 1.8 * t_K - 460.0
    psi = p_MPa * 145.04
    dvwp = -1.95301e-9 * psi * f - 1.72834e-13 * psi**2 * f - 3.58922e-7 * psi - 2.25341e-10 * psi**2
    dvwt = -1.0001e-2 + 1.33391e-4 * f + 5.50654e-7 * f**2
    return (1.0 + dvwp) * (1.0 + dvwt)


@njit
def rho_wat_sc_kgm3(salinity_ppm: float) -> float:
    """
    Calculate water density at standard conditions.

    :param salinity_ppm: Salinity in ppm. Type: float
    :return: Water density at SC in kg/m3. Type: float
    """
    wpTDS = salinity_ppm / 10000.0
    # BwSC_d in g/cc, multiply by 1000 for kg/m3
    bwsc_gcc = 0.0160185 * (62.368 + 0.438603 * wpTDS + 0.00160074 * wpTDS**2)
    return bwsc_gcc * 1000.0


@njit
def salinity_from_rho_ppm(rho_sc: float) -> float:
    """
    Calculate salinity from water density at standard conditions (inverse of rho_wat_sc_kgm3).

    :param rho_sc: Water density at SC in kg/m3. Type: float
    :return: Salinity in ppm. Type: float
    """
    # rho_sc in kg/m3 -> BwSC_d in g/cc
    bwsc = rho_sc / 1000.0
    inner = 624.711071129603 * bwsc / 0.0160185 - 20192.9595437054
    return (inner**0.5 - 137.000074965329) * 10000.0


@njit
def salinity_ppm(gamma_wat: float) -> float:
    """
    Estimate salinity from water specific gravity.

    :param gamma_wat: Water specific gravity (water=1). Type: float
    :return: Salinity in ppm. Type: float
    """
    return salinity_from_rho_ppm(gamma_wat * RHO_REF)


@njit
def gwr_m3m3(p_MPa: float, t_K: float, salinity_ppm: float) -> float:
    """
    Calculate gas-water ratio.

    :param p_MPa: Pressure in MPa. Type: float
    :param t_K: Temperature in Kelvin. Type: float
    :param salinity_ppm: Salinity in ppm. Type: float
    :return: Gas-water ratio in m3/m3. Type: float
    """
    f = 1.8 * t_K - 460.0
    psi = p_MPa * 145.04
    wpTDS = salinity_ppm / 10000.0
    a = 8.15839 - 0.0612265 * f + 1.91663e-4 * f**2 - 2.1654e-7 * f**3
    b = 1.01021e-2 - 7.44241e-5 * f + 3.05553e-7 * f**2 - 2.94883e-10 * f**3
    c = (-9.02505 + 0.130237 * f - 8.53425e-4 * f**2 + 2.34122e-6 * f**3 - 2.37049e-9 * f**4) * 1e-7
    rswws = (a + b * psi + c * psi**2) * 0.1781
    return rswws * 10 ** (-0.0840655 * wpTDS * f ** (-0.285854))


@njit
def rho_wat_rc_kgm3(p_MPa: float, t_K: float, salinity_ppm: float) -> float:
    """
    Calculate water density at reservoir conditions (McCain 1990).

    :param p_MPa: Pressure in MPa. Type: float
    :param t_K: Temperature in Kelvin. Type: float
    :param salinity_ppm: Salinity in ppm. Type: float
    :return: Water density at RC in kg/m3. Type: float
    """
    # BwSC_d in g/cc -> rho_sc in kg/m3; divide by Bw to get RC density
    bwsc_gcc = 0.0160185 * (62.368 + 0.438603 * (salinity_ppm / 10000.0) + 0.00160074 * (salinity_ppm / 10000.0) ** 2)
    return bwsc_gcc * 1000.0 / b_wat_m3m3(p_MPa, t_K)


@njit
def cw_1atma(p_MPa: float, t_K: float, salinity_ppm: float) -> float:
    """
    Calculate water compressibility (PetroWiki correlation).

    :param p_MPa: Pressure in MPa. Type: float
    :param t_K: Temperature in Kelvin. Type: float
    :param salinity_ppm: Salinity in ppm. Type: float
    :return: Water compressibility in 1/atma. Type: float
    """
    f = 1.8 * t_K - 460.0
    psi = p_MPa * 145.04
    return 0.1 * 145.04 / (7.033 * psi + 0.5415 * salinity_ppm - 537.0 * f + 403300.0)


@njit
def cp_wat_JkgC(t_K: float, salinity_ppm: float) -> float:
    """
    Calculate water isobaric heat capacity (simplified IAPWS with McCain salinity correction).

    4th-order polynomial fit to IAPWS IF-97 data for pure water at atmospheric
    pressure, valid 0–200 °C. Salinity correction from McCain (1990): approximately
    0.35 % reduction per weight-percent total dissolved solids.

    :param t_K: Temperature in Kelvin. Type: float
    :param salinity_ppm: Salinity in ppm. Type: float
    :return: Water Cp in J/(kg·°C). Type: float
    """
    t_C = t_K - 273.15
    # Pure water Cp — 4th-order fit to IAPWS (0–200 °C)
    cp = 4218.0 - 1.0674 * t_C + 0.02833 * t_C**2 - 2.425e-4 * t_C**3 + 6.824e-7 * t_C**4
    # Salinity correction (McCain 1990)
    wpTDS = salinity_ppm / 10000.0
    cp *= 1.0 - 0.00347 * wpTDS
    return cp
