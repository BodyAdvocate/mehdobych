"""McCain-based oil PVT correlations (Valko-McCain 2003, Velarde 1999, McCain density)."""

import math

from unfpy.core.constants import CONVERT_M3M3_SCFBBL, CONVERT_MPA_PSIA
from unfpy.core.numba_utils import njit


@njit
def pb_Valko_McCain_MPa(rsb_m3m3: float, gamma_gas: float, t_K: float, gamma_oil: float) -> float:
    """
    Bubble point pressure, Valko-McCain 2003.

    :param rsb_m3m3: Solution GOR at bubble point, m3/m3. Type: float
    :param gamma_gas: Gas specific gravity (air=1). Type: float
    :param t_K: Temperature, K. Type: float
    :param gamma_oil: Oil specific gravity (water=1). Type: float
    :return: Bubble point pressure, MPa. Type: float
    """
    MIN_RSB = 1.8
    MAX_RSB = 800.0
    rsb_old = rsb_m3m3

    rsb_m3m3 = max(MIN_RSB, min(MAX_RSB, rsb_m3m3))

    API = 141.5 / gamma_oil - 131.5
    ln_rsb = math.log(rsb_m3m3)
    Z1 = -4.814074834 + 0.7480913 * ln_rsb + 0.1743556 * ln_rsb**2 - 0.0206 * ln_rsb**3
    Z2 = 1.27 - 0.0449 * API + 4.36e-4 * API**2 - 4.76e-6 * API**3
    Z3 = 4.51 - 10.84 * gamma_gas + 8.39 * gamma_gas**2 - 2.34 * gamma_gas**3
    Z4 = -7.2254661 + 0.043155 * t_K - 8.5548e-5 * t_K**2 + 6.00696e-8 * t_K**3
    z = Z1 + Z2 + Z3 + Z4
    lnpb = 2.498006 + 0.713 * z + 0.0075 * z**2
    pb = math.exp(lnpb)

    if rsb_old < MIN_RSB:
        pb = (pb - 0.1013) * rsb_old / MIN_RSB + 0.1013
    elif rsb_old > MAX_RSB:
        pb = (pb - 0.1013) * rsb_old / MAX_RSB + 0.1013
    return pb


@njit
def rs_Velarde_m3m3(
    p_MPa: float, pb_MPa: float, gamma_gas: float, t_K: float, gamma_oil: float, rsb_m3m3: float
) -> float:
    """
    Solution GOR, Velarde-McCain 1999.

    :param p_MPa: Pressure, MPa. Type: float
    :param pb_MPa: Bubble point pressure, MPa. Type: float
    :param gamma_gas: Gas specific gravity (air=1). Type: float
    :param t_K: Temperature, K. Type: float
    :param gamma_oil: Oil specific gravity (water=1). Type: float
    :param rsb_m3m3: Solution GOR at bubble point, m3/m3. Type: float
    :return: Solution GOR, m3/m3. Type: float
    """
    MAX_RS = 800.0
    # Outside range of correlation: linear interpolation
    if pb_MPa > pb_Valko_McCain_MPa(MAX_RS, gamma_gas, t_K, gamma_oil):
        return rsb_m3m3 * (p_MPa / pb_MPa) if p_MPa < pb_MPa else rsb_m3m3

    if pb_MPa <= 0:
        return 0.0

    Pr = (p_MPa - 0.101) / (pb_MPa - 0.101)

    if Pr <= 0:
        return 0.0
    if Pr >= 1:
        return rsb_m3m3

    API = 141.5 / gamma_oil - 131.5
    t_F = 1.8 * t_K - 460.0

    a1 = 1.8653e-4 * gamma_gas**1.672608 * API**0.92987 * t_F**0.247235 * pb_MPa**1.056052
    a2 = 0.1004 * gamma_gas ** (-1.00475) * API**0.337711 * t_F**0.132795 * pb_MPa**0.302065
    a3 = 0.9167 * gamma_gas ** (-1.48548) * API ** (-0.164741) * t_F ** (-0.09133) * pb_MPa**0.047094

    Rsr = a1 * Pr**a2 + (1.0 - a1) * Pr**a3
    return Rsr * rsb_m3m3


@njit
def bo_McCain_m3m3(rs_m3m3: float, gamma_gas: float, rho_sto_kgm3: float, rho_oil_kgm3: float) -> float:
    """
    Oil FVF, McCain mass balance approach.

    :param rs_m3m3: Solution GOR, m3/m3. Type: float
    :param gamma_gas: Gas specific gravity (air=1). Type: float
    :param rho_sto_kgm3: Stock-tank oil density, kg/m3. Type: float
    :param rho_oil_kgm3: Reservoir oil density, kg/m3. Type: float
    :return: Oil FVF, m3/m3. Type: float
    """
    return (rho_sto_kgm3 + 1.22117 * rs_m3m3 * gamma_gas) / rho_oil_kgm3


@njit
def rho_oil_McCain_kgm3(
    p_MPa: float, gamma_gas: float, t_K: float, gamma_oil: float, rs_m3m3: float, pb_MPa: float, co: float
) -> float:
    """
    Oil density, McCain iterative method.

    :param p_MPa: Pressure, MPa. Type: float
    :param gamma_gas: Gas specific gravity (air=1). Type: float
    :param t_K: Temperature, K. Type: float
    :param gamma_oil: Oil specific gravity (water=1). Type: float
    :param rs_m3m3: Solution GOR at current conditions, m3/m3. Type: float
    :param pb_MPa: Bubble point pressure, MPa. Type: float
    :param co: Oil compressibility, 1/MPa. Type: float
    :return: Oil density, kg/m3. Type: float
    """
    MAX_RS = 800.0
    if rs_m3m3 > MAX_RS:
        rs_m3m3 = MAX_RS
        pb_MPa = pb_Valko_McCain_MPa(rs_m3m3, gamma_gas, t_K, gamma_oil)

    # Iterative pseudo-density at SC
    ropo = 845.8 - 0.9 * rs_m3m3
    a0, a1, a2, a3, a4, a5 = -799.21, 1361.8, -3.70373, 0.003, 2.98914, -0.00223

    for _ in range(100):
        ropo_old = ropo
        roa = a0 + a1 * gamma_gas + a2 * gamma_gas * ropo + a3 * gamma_gas * ropo**2 + a4 * ropo + a5 * ropo**2
        ropo = (rs_m3m3 * gamma_gas + 818.81 * gamma_oil) / (0.81881 + rs_m3m3 * gamma_gas / roa)
        if abs(ropo - ropo_old) < 1e-6:
            break

    # Temperature and pressure corrections
    t_F_60 = 1.8 * t_K - 520.0
    p_ref = p_MPa if p_MPa <= pb_MPa else pb_MPa

    dpp = (0.167 + 16.181 * 10 ** (-0.00265 * ropo)) * (2.32328 * p_ref) - 0.16 * (
        0.299 + 263 * 10 ** (-0.00376 * ropo)
    ) * (0.14503774 * p_ref) ** 2
    pbs = ropo + dpp
    dPT = (0.04837 + 337.094 * pbs ** (-0.951)) * t_F_60**0.938 - (
        0.346 - 0.3732 * 10 ** (-0.001 * pbs)
    ) * t_F_60**0.475
    rho = pbs - dPT

    if p_MPa > pb_MPa:
        rho = rho * math.exp(co * (p_MPa - pb_MPa))
    return rho


@njit
def co_McCain_1MPa(rsb_m3m3: float, gamma_oil: float, t_K: float, p_MPa: float, pb_MPa: float) -> float:
    """
    Oil compressibility (saturated), McCain correlation.

    :param rsb_m3m3: Solution GOR at bubble point, m3/m3. Type: float
    :param gamma_oil: Oil specific gravity (water=1). Type: float
    :param t_K: Temperature, K. Type: float
    :param p_MPa: Pressure, MPa. Type: float
    :param pb_MPa: Bubble point pressure, MPa. Type: float
    :return: Oil compressibility, 1/MPa. Type: float
    """
    rsb_scfstb = rsb_m3m3 * CONVERT_M3M3_SCFBBL
    t_F = t_K * 9.0 / 5.0 - 459.67
    API = 141.5 / gamma_oil - 131.5
    p_psia = p_MPa * CONVERT_MPA_PSIA
    pb_psia = pb_MPa * CONVERT_MPA_PSIA

    co_1psi = math.exp(
        -7.573
        - 1.45 * math.log(p_psia)
        - 0.383 * math.log(pb_psia)
        + 1.402 * math.log(t_F)
        + 0.256 * math.log(API)
        + 0.449 * math.log(rsb_scfstb)
    )
    # convert 1/psia -> 1/MPa
    return co_1psi * CONVERT_MPA_PSIA
