"""Surface tension correlations (Baker-Sverdloff)."""

from unfpy.core.numba_utils import njit


@njit
def sigma_oil_gas_Nm(p_MPa: float, t_C: float, gamma_oil: float) -> float:
    """
    Calculate oil-gas surface tension (Baker-Sverdloff correlation).

    :param p_MPa: Pressure in MPa. Type: float
    :param t_C: Temperature in Celsius. Type: float
    :param gamma_oil: Oil specific gravity (relative to water). Type: float
    :return: Oil-gas surface tension in N/m. Type: float
    """
    # API gravity from specific gravity
    oil_api = 141.5 / gamma_oil - 131.5
    t_F = t_C * 1.8 + 32.0
    # p_atma from MPa: 1 MPa = 10 atm (approx), psia = MPa * 145.04 / 14.7 * 14.7
    p_psia = p_MPa * 145.04

    st68 = 39.0 - 0.2571 * oil_api
    st100 = 37.5 - 0.2571 * oil_api

    if t_F < 68.0:
        sto_dyncm = st68
    else:
        tst = min(t_F, 100.0)
        sto_dyncm = (st68 - ((tst - 68.0) * (st68 - st100) / 32.0)) * (2.71828182845904 ** (-0.00086306 * p_psia))

    return max(sto_dyncm, 0.0) / 1000.0


@njit
def sigma_wat_gas_Nm(p_MPa: float, t_C: float) -> float:
    """
    Calculate water-gas surface tension.

    :param p_MPa: Pressure in MPa. Type: float
    :param t_C: Temperature in Celsius. Type: float
    :return: Water-gas surface tension in N/m. Type: float
    """
    # Overriding correlation used in CPVT.calc_ST (line 1193 VBA)
    stw_dyncm = 10 ** (-(1.19 + 0.01 * p_MPa)) * 1000.0
    return stw_dyncm / 1000.0


@njit
def sigma_liq_gas_Nm(sigma_oilgas_Nm: float, sigma_watgas_Nm: float, fw: float) -> float:
    """
    Calculate liquid-gas surface tension as watercut-weighted average.

    :param sigma_oilgas_Nm: Oil-gas surface tension in N/m. Type: float
    :param sigma_watgas_Nm: Water-gas surface tension in N/m. Type: float
    :param fw: Water fraction (0-1). Type: float
    :return: Liquid-gas surface tension in N/m. Type: float
    """
    return sigma_watgas_Nm * fw + sigma_oilgas_Nm * (1.0 - fw)
