"""Standing-based oil PVT correlations (Standing 1977, Beal 1946, Beggs-Robinson, Vasquez-Beggs)."""

import math

from unfpy.core.constants import CONVERT_ATMA_MPA, CONVERT_M3M3_SCFBBL, T_K_ZERO_C
from unfpy.core.numba_utils import njit


@njit
def pb_Standing_MPa(rsb_m3m3: float, gamma_gas: float, t_K: float, gamma_oil: float) -> float:
    """
    Bubble point pressure, Standing 1977.

    :param rsb_m3m3: Solution GOR at bubble point, m3/m3. Type: float
    :param gamma_gas: Gas specific gravity (air=1). Type: float
    :param t_K: Temperature, K. Type: float
    :param gamma_oil: Oil specific gravity (water=1). Type: float
    :return: Bubble point pressure, MPa. Type: float
    """
    MIN_RSB = 1.8
    rsb_old = rsb_m3m3
    if rsb_m3m3 < MIN_RSB:
        rsb_m3m3 = MIN_RSB

    yg = 1.225 + 0.001648 * t_K - 1.769 / gamma_oil
    pb = 0.5197 * (rsb_m3m3 / gamma_gas) ** 0.83 * 10**yg

    if rsb_old < MIN_RSB:
        pb = (pb - 0.1013) * rsb_old / MIN_RSB + 0.1013
    return pb


@njit
def rs_Standing_m3m3(p_MPa: float, gamma_gas: float, t_K: float, gamma_oil: float) -> float:
    """
    Solution GOR, Standing 1977.

    :param p_MPa: Pressure, MPa. Type: float
    :param gamma_gas: Gas specific gravity (air=1). Type: float
    :param t_K: Temperature, K. Type: float
    :param gamma_oil: Oil specific gravity (water=1). Type: float
    :return: Solution GOR, m3/m3. Type: float
    """
    yg = 1.225 + 0.001648 * t_K - 1.769 / gamma_oil
    return gamma_gas * (1.92 * p_MPa / 10**yg) ** 1.204


def drs_dp_Standing_numerical_1MPa(p_MPa: float, gamma_gas: float, t_K: float, gamma_oil: float) -> float:
    """
    Численная производная dRs/dp для корреляции Стендинга (конечные разности вперёд, dp=0.001 МПа).

    :param p_MPa: Давление, МПа. Type: float
    :param gamma_gas: Относительная плотность газа (воздух=1). Type: float
    :param t_K: Температура, К. Type: float
    :param gamma_oil: Относительная плотность нефти (вода=1). Type: float
    :return: Производная dRs/dp, (м3/м3)/МПа. Type: float
    """
    dp = 0.001
    rs1 = rs_Standing_m3m3(p_MPa, gamma_gas, t_K, gamma_oil)
    rs2 = rs_Standing_m3m3(p_MPa + dp, gamma_gas, t_K, gamma_oil)
    return (rs2 - rs1) / dp


@njit
def bo_Standing_m3m3(rs_m3m3: float, gamma_gas: float, t_K: float, gamma_oil: float) -> float:
    """
    Oil formation volume factor (saturated), Standing 1977.

    :param rs_m3m3: Solution GOR, m3/m3. Type: float
    :param gamma_gas: Gas specific gravity (air=1). Type: float
    :param t_K: Temperature, K. Type: float
    :param gamma_oil: Oil specific gravity (water=1). Type: float
    :return: Oil FVF, m3/m3. Type: float
    """
    f = 5.615 * rs_m3m3 * (gamma_gas / gamma_oil) ** 0.5 + 2.25 * t_K - 575
    return 0.972 + 0.000147 * f**1.175


@njit
def bo_above_pb_m3m3(p_MPa: float, pb_MPa: float, co: float, bo_sat: float) -> float:
    """
    Oil FVF above bubble point pressure.

    :param p_MPa: Pressure, MPa. Type: float
    :param pb_MPa: Bubble point pressure, MPa. Type: float
    :param co: Oil compressibility, 1/MPa. Type: float
    :param bo_sat: Oil FVF at bubble point, m3/m3. Type: float
    :return: Oil FVF, m3/m3. Type: float
    """
    if p_MPa <= pb_MPa:
        return bo_sat
    return bo_sat * math.exp(co * (pb_MPa - p_MPa))


@njit
def rho_oil_Standing_kgm3(
    rs_m3m3: float, gamma_gas: float, gamma_oil: float, p_MPa: float, b_oil_m3m3: float, pb_MPa: float, co: float
) -> float:
    """
    Oil density, Standing approach.

    :param rs_m3m3: Solution GOR at current conditions, m3/m3. Type: float
    :param gamma_gas: Gas specific gravity (air=1). Type: float
    :param gamma_oil: Oil specific gravity (water=1). Type: float
    :param p_MPa: Pressure, MPa. Type: float
    :param b_oil_m3m3: Oil FVF at current conditions, m3/m3. Type: float
    :param pb_MPa: Bubble point pressure, MPa. Type: float
    :param co: Oil compressibility, 1/MPa. Type: float
    :return: Oil density, kg/m3. Type: float
    """
    rho = (1000.0 * gamma_oil + 1.224 * gamma_gas * rs_m3m3) / b_oil_m3m3
    if p_MPa > pb_MPa:
        rho = rho * math.exp(co * (p_MPa - pb_MPa))
    return rho


@njit
def mu_dead_oil_Standing_cP(t_K: float, gamma_oil: float) -> float:
    """
    Dead oil viscosity, Beal 1946 (used in Standing).

    :param t_K: Temperature, K. Type: float
    :param gamma_oil: Oil specific gravity (water=1). Type: float
    :return: Dead oil viscosity, cP. Type: float
    """
    api = 141.5 / gamma_oil - 131.5
    # Beal 1946 correlation
    return (0.32 + 1.8e7 / api**4.53) * (360 / (1.8 * t_K - 260)) ** (10 ** (0.43 + 8.33 / api))


@njit
def mu_dead_oil_Beggs_Robinson_cP(t_K: float, gamma_oil: float) -> float:
    """
    Dead oil viscosity, Beggs-Robinson 1974.

    :param t_K: Temperature, K. Type: float
    :param gamma_oil: Oil specific gravity (water=1). Type: float
    :return: Dead oil viscosity, cP. Type: float
    """
    t_F = t_K * 9.0 / 5.0 - 459.67
    x = t_F ** (-1.163) * math.exp(13.108 - 6.591 / gamma_oil)
    return 10.0**x - 1.0


@njit
def mu_sat_oil_Beggs_Robinson_cP(rs_m3m3: float, mu_dead: float) -> float:
    """
    Saturated oil viscosity, Beggs-Robinson 1974.

    :param rs_m3m3: Solution GOR, m3/m3. Type: float
    :param mu_dead: Dead oil viscosity, cP. Type: float
    :return: Saturated oil viscosity, cP. Type: float
    """
    rs_scfbbl = rs_m3m3 * CONVERT_M3M3_SCFBBL
    a = 10.715 * (rs_scfbbl + 100.0) ** (-0.515)
    b = 5.44 * (rs_scfbbl + 150.0) ** (-0.338)
    return a * mu_dead**b


@njit
def mu_oil_Vasquez_Beggs_cP(mu_sat: float, p_MPa: float, pb_MPa: float) -> float:
    """
    Undersaturated oil viscosity, Vasquez-Beggs 1980.

    :param mu_sat: Saturated oil viscosity at pb, cP. Type: float
    :param p_MPa: Pressure, MPa. Type: float
    :param pb_MPa: Bubble point pressure, MPa. Type: float
    :return: Oil viscosity, cP. Type: float
    """
    m = 957.0 * p_MPa**1.187 * math.exp(-11.513 - 0.01302 * p_MPa)
    return mu_sat * (p_MPa / pb_MPa) ** m


@njit
def mu_oil_Standing_cP(rs_m3m3: float, mu_dead: float, p_MPa: float, pb_MPa: float) -> float:
    """
    Oil viscosity, Standing combined (saturated + undersaturated correction).

    :param rs_m3m3: Solution GOR at current pressure, m3/m3. Type: float
    :param mu_dead: Dead oil viscosity, cP. Type: float
    :param p_MPa: Pressure, MPa. Type: float
    :param pb_MPa: Bubble point pressure, MPa. Type: float
    :return: Oil viscosity, cP. Type: float
    """
    a = 5.6148 * rs_m3m3 * (0.1235e-5 * rs_m3m3 - 0.00074)
    b = 0.68 / 10 ** (0.000484 * rs_m3m3) + 0.25 / 10 ** (0.006176 * rs_m3m3) + 0.062 / 10 ** (0.021 * rs_m3m3)
    mu = 10**a * mu_dead**b

    if p_MPa > pb_MPa:
        # Vasquez-Beggs undersaturated correction (Standing formulation)
        mu = mu + 0.14504 * (p_MPa - pb_MPa) * (0.024 * mu**1.6 + 0.038 * mu**0.56)
    return mu


@njit
def co_VB_1MPa(rs_m3m3: float, gamma_gas: float, t_K: float, gamma_oil: float, p_MPa: float) -> float:
    """
    Oil compressibility, Vasquez-Beggs correlation.

    :param rs_m3m3: Solution GOR, m3/m3. Type: float
    :param gamma_gas: Gas specific gravity (air=1). Type: float
    :param t_K: Temperature, K. Type: float
    :param gamma_oil: Oil specific gravity (water=1). Type: float
    :param p_MPa: Pressure, MPa. Type: float
    :return: Oil compressibility, 1/MPa. Type: float
    """
    return (28.1 * rs_m3m3 + 30.6 * t_K - 1180.0 * gamma_gas + 1784.0 / gamma_oil - 10910.0) / (100000.0 * p_MPa)


@njit
def co_VB_1atma(rs_m3m3: float, gamma_gas: float, t_C: float, gamma_oil: float, p_atma: float) -> float:
    """
    Oil compressibility, Vasquez-Beggs correlation, atma/°C user API.

    :param rs_m3m3: Solution GOR, m3/m3. Type: float
    :param gamma_gas: Gas specific gravity (air=1). Type: float
    :param t_C: Temperature, °C. Type: float
    :param gamma_oil: Oil specific gravity (water=1). Type: float
    :param p_atma: Pressure, atma. Type: float
    :return: Oil compressibility, 1/atma. Type: float
    """
    t_K = t_C + T_K_ZERO_C
    p_MPa = p_atma * CONVERT_ATMA_MPA
    co_MPa = co_VB_1MPa(rs_m3m3, gamma_gas, t_K, gamma_oil, p_MPa)
    return co_MPa * CONVERT_ATMA_MPA  # 1/MPa -> 1/atma


@njit
def mu_oil_Grace_cP(p_MPa: float, pb_MPa: float, rho_kgm3: float, bp_rho_kgm3: float) -> float:
    """
    Вязкость нефти по корреляции Grace.

    Использует плотность нефти для расчёта вязкости. Выше давления насыщения
    применяется поправка на недонасыщенность.

    :param p_MPa: Давление, МПа. Type: float
    :param pb_MPa: Давление насыщения, МПа. Type: float
    :param rho_kgm3: Плотность нефти при текущих условиях, кг/м3. Type: float
    :param bp_rho_kgm3: Плотность нефти при давлении насыщения, кг/м3. Type: float
    :return: Вязкость нефти, сП. Type: float
    :rtype: float
    """
    # kg/m3 -> lb/ft3
    density = rho_kgm3 * 0.06243
    bp_density = bp_rho_kgm3 * 0.06243
    rotr = 0.0008 * density**3 - 0.1017 * density**2 + 4.3344 * density - 63.001
    mu = math.exp(0.0281 * rotr**3 - 0.0447 * rotr**2 + 1.2802 * rotr + 0.0359)
    if pb_MPa < p_MPa:
        robtr = (
            -68.1067 * math.log(bp_density) ** 3
            + 783.2173 * math.log(bp_density) ** 2
            - 2992.2353 * math.log(bp_density)
            + 3797.6
        )
        m = math.exp(0.1124 * robtr**3 - 0.0618 * robtr**2 + 0.7356 * robtr + 2.3328)
        mu = mu * (rho_kgm3 / bp_rho_kgm3) ** m
    return mu


@njit
def drs_dp_Standing_1MPa(p_MPa: float, gamma_gas: float, t_K: float, gamma_oil: float) -> float:
    """
    Аналитическая производная dRs/dp по корреляции Standing.

    :param p_MPa: Давление, МПа. Type: float
    :param gamma_gas: Относительная плотность газа (воздух=1). Type: float
    :param t_K: Температура, К. Type: float
    :param gamma_oil: Относительная плотность нефти (вода=1). Type: float
    :return: Производная dRs/dp, (м3/м3)/МПа. Type: float
    :rtype: float
    """
    yg = 1.225 + 0.001648 * t_K - 1.769 / gamma_oil
    return gamma_gas * (1.92 / 10**yg) ** 1.204 * 1.204 * p_MPa**0.204


@njit
def dBo_drs_Standing(rs_m3m3: float, gamma_gas: float, t_K: float, gamma_oil: float) -> float:
    """
    Derivative dBo/dRs for Standing saturated oil FVF.

    :param rs_m3m3: Solution GOR, m3/m3. Type: float
    :param gamma_gas: Gas specific gravity (air=1). Type: float
    :param t_K: Temperature, K. Type: float
    :param gamma_oil: Oil specific gravity (water=1). Type: float
    :return: dBo/dRs, m3/m3 per m3/m3. Type: float
    """
    alpha = 5.615 * (gamma_gas / gamma_oil) ** 0.5
    f = alpha * rs_m3m3 + 2.25 * t_K - 575.0
    return 0.000147 * 1.175 * f ** (1.175 - 1) * alpha
