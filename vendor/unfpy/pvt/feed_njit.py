"""Оптимизированные njit-функции расчёта потока для PVT-корреляций.

Плоские функции, вычисляющие все свойства fluid + feed за один вызов без Python-оверхеда.
Класс Feed остаётся обёрткой для прототипирования; данные функции — для массовых расчётов.

Реализованы:
- ``feed_calc_Standing`` — Standing 1977 + Beggs-Robinson + Vasquez-Beggs
- ``feed_calc_McCain`` — Valko-McCain 2003 + Velarde 1999 + McCain density
- ``feed_calc_Simple`` — линейная модель (pvt_correlation=2)
"""

import math

from unfpy.core.constants import (
    CONVERT_ATMA_MPA,
    CONVERT_MPA_ATMA,
    RHO_AIR,
    RHO_REF,
    T_K_ZERO_C,
)
from unfpy.core.numba_utils import njit
from unfpy.pvt.correlations.gas import b_gas_m3m3 as _bg
from unfpy.pvt.correlations.gas import mu_gas_cP as _mu_gas
from unfpy.pvt.correlations.gas import z_gas
from unfpy.pvt.correlations.oil import (
    bo_Standing_m3m3,
    co_VB_1MPa,
    dBo_drs_Standing,
    mu_dead_oil_Beggs_Robinson_cP,
    mu_dead_oil_Standing_cP,
    mu_oil_Standing_cP,
    mu_oil_Vasquez_Beggs_cP,
    mu_sat_oil_Beggs_Robinson_cP,
    pb_Standing_MPa,
    rs_Standing_m3m3,
)
from unfpy.pvt.correlations.oil_mccain import (
    bo_McCain_m3m3,
    co_McCain_1MPa,
    pb_Valko_McCain_MPa,
    rho_oil_McCain_kgm3,
    rs_Velarde_m3m3,
)
from unfpy.pvt.correlations.surface_tension import sigma_oil_gas_Nm as _sigma_oil
from unfpy.pvt.correlations.surface_tension import sigma_wat_gas_Nm as _sigma_wat
from unfpy.pvt.correlations.water import b_wat_m3m3 as _bw
from unfpy.pvt.correlations.water import mu_wat_cP as _mu_wat
from unfpy.pvt.correlations.water import salinity_ppm as _sal_ppm

# ---------------------------------------------------------------------------
# Standing
# ---------------------------------------------------------------------------

@njit
def feed_calc_Standing(
    gamma_gas: float,
    gamma_oil: float,
    gamma_wat: float,
    rsb_m3m3: float,
    rp_m3m3: float,
    pb_atma: float,
    b_oilb_m3m3: float,
    mu_oilb_cP: float,
    t_res_C: float,
    z_correlation: int,
    q_liq_sm3day: float,
    fw_fr: float,
    q_gas_free_sm3day: float,
    p_atma: float,
    t_C: float,
):
    """Рассчитать все свойства fluid + feed для корреляции Standing.

    В одном вызове выполняет: PVT-корреляции (Standing, Beggs-Robinson, Vasquez-Beggs,
    Lee-Gonzalez, McCain), расчёт feed-расходов, долей фаз, вязкостей и плотностей смеси.

    :param gamma_gas: Относительная плотность газа (воздух=1).
    :param gamma_oil: Относительная плотность нефти (вода=1).
    :param gamma_wat: Относительная плотность воды (вода=1).
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3.
    :param rp_m3m3: Рабочий газовый фактор, м3/м3.
    :param pb_atma: Давление насыщения пользователя, атм (<=0 — расчётное).
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3 (<=0 — расчётный).
    :param mu_oilb_cP: Вязкость нефти при pb, сП (<=0 — расчётная).
    :param t_res_C: Пластовая температура, °C.
    :param z_correlation: Метод z-фактора: 1=Dranchuk, 2=Kareem, 3=Brill-Beggs.
    :param q_liq_sm3day: Дебит жидкости в стандартных условиях, ст.м3/сут.
    :param fw_fr: Доля воды (обводнённость), 0..1.
    :param q_gas_free_sm3day: Свободный газ (не из растворённого), ст.м3/сут.
    :param p_atma: Давление расчётной точки, атм.
    :param t_C: Температура расчётной точки, °C.

    :return: Кортеж из 24 значений:
        0-20 — стандартные свойства (см. _feed_result),
        21 — co_1MPa: сжимаемость нефти, 1/МПа,
        22 — mu_deadoil_cP: вязкость мёртвой нефти, сП,
        23 — pb_calc_atma: расчётное давление насыщения, атм.
    """
    if p_atma < 1.0:
        p_atma = 1.0

    t_K = t_C + T_K_ZERO_C
    p_MPa = p_atma * CONVERT_ATMA_MPA

    rsb_calc_m3m3 = min(rsb_m3m3, rp_m3m3)
    pb_user_MPa = pb_atma * CONVERT_ATMA_MPA
    t_res_K = t_res_C + T_K_ZERO_C

    # --- Газ: z-фактор, FVF — нужны до oil_properties ---
    z = z_gas(t_K, p_MPa, gamma_gas, z_correlation)
    b_gas_m3m3 = _bg(t_K, p_MPa, z)

    # --- Калибровочные коэффициенты по данным пользователя (pb, bob, muob) ---
    if pb_user_MPa > 0:
        pb_corr_res_MPa = pb_Standing_MPa(rsb_calc_m3m3, gamma_gas, t_res_K, gamma_oil)
        p_fact = pb_corr_res_MPa / pb_user_MPa
    else:
        p_fact = 1.0

    if b_oilb_m3m3 > 0:
        bob_sat_res_m3m3 = bo_Standing_m3m3(rsb_calc_m3m3, gamma_gas, t_res_K, gamma_oil)
        b_fact = (b_oilb_m3m3 - 1.0) / (bob_sat_res_m3m3 - 1.0)
    else:
        b_fact = 1.0

    # Вязкость мёртвой нефти при текущей температуре (Beggs-Robinson 1974)
    mu_dead_cP = mu_dead_oil_Beggs_Robinson_cP(t_K, gamma_oil)

    if mu_oilb_cP > 0:
        mu_dead_res_cP = mu_dead_oil_Beggs_Robinson_cP(t_res_K, gamma_oil)
        mu_sat_res_cP = mu_sat_oil_Beggs_Robinson_cP(rsb_calc_m3m3, mu_dead_res_cP)
        mu_fact = mu_oilb_cP / mu_sat_res_cP
    else:
        mu_fact = 1.0

    # --- Свойства нефти: выше и ниже давления насыщения ---
    pb_corr_MPa = pb_Standing_MPa(rsb_calc_m3m3, gamma_gas, t_K, gamma_oil)
    p_eff_MPa = p_MPa * p_fact

    if p_eff_MPa > pb_corr_MPa:
        # Выше pb: газ полностью в растворе, нефть недонасыщена
        rs_m3m3 = rsb_calc_m3m3
        bob_sat_m3m3 = b_fact * (bo_Standing_m3m3(rsb_calc_m3m3, gamma_gas, t_K, gamma_oil) - 1.0) + 1.0
        co_1MPa = co_VB_1MPa(rsb_calc_m3m3, gamma_gas, t_K, gamma_oil, p_eff_MPa)
        b_oil_m3m3 = bob_sat_m3m3 * math.exp(co_1MPa * (pb_corr_MPa - p_eff_MPa))
        mu_sat_cP = mu_sat_oil_Beggs_Robinson_cP(rsb_calc_m3m3, mu_dead_cP)
        mu_oil_cP = mu_fact * mu_oil_Vasquez_Beggs_cP(mu_sat_cP, p_eff_MPa, pb_corr_MPa)
    else:
        # Ниже pb: Rs растёт с давлением (Standing 1977)
        rs_m3m3 = rs_Standing_m3m3(p_eff_MPa, gamma_gas, t_K, gamma_oil)
        drs_dp_m3m3MPa = (rs_Standing_m3m3(p_eff_MPa + 0.001, gamma_gas, t_K, gamma_oil) - rs_m3m3) / 0.001
        bo_sat_m3m3 = b_fact * (bo_Standing_m3m3(rs_m3m3, gamma_gas, t_K, gamma_oil) - 1.0) + 1.0
        dbo_drs_m3m3 = b_fact * dBo_drs_Standing(rs_m3m3, gamma_gas, t_K, gamma_oil)
        # Сжимаемость нефти через производные Bo и Rs
        co_1MPa = -1.0 / bo_sat_m3m3 * (dbo_drs_m3m3 * drs_dp_m3m3MPa - b_gas_m3m3 * drs_dp_m3m3MPa)
        b_oil_m3m3 = bo_sat_m3m3
        mu_oil_cP = mu_fact * mu_sat_oil_Beggs_Robinson_cP(rs_m3m3, mu_dead_cP)

    # --- Газ: вязкость (Lee-Gonzalez 1966) ---
    mu_gas_cP = _mu_gas(t_K, p_MPa, z, gamma_gas)

    # --- Вода: FVF (McCain 1990), вязкость (PetroWiki) ---
    sal_ppm = _sal_ppm(gamma_wat)
    b_wat_m3m3 = _bw(p_MPa, t_K)
    mu_wat_cP = _mu_wat(p_MPa, t_K, sal_ppm)

    # --- Поверхностное натяжение (Baker-Sverdloff) ---
    t_C_calc = t_K - T_K_ZERO_C
    sigma_oil_gas_Nm = _sigma_oil(p_MPa, t_C_calc, gamma_oil)
    sigma_wat_gas_Nm = _sigma_wat(p_MPa, t_C_calc)

    # --- Feed: расходы в стандартных условиях ---
    q_oil_sm_m3day = q_liq_sm3day * (1.0 - fw_fr)
    q_wat_sm_m3day = q_liq_sm3day * fw_fr
    # Свободный газ = весь газ (rp * q_oil + free) - растворённый (rs * q_oil)
    q_gas_insitu_sm3day = q_oil_sm_m3day * rp_m3m3 + q_gas_free_sm3day - rs_m3m3 * q_oil_sm_m3day
    if q_gas_insitu_sm3day < 0:
        q_gas_insitu_sm3day = 0.0

    # --- Feed: расходы в пластовых условиях ---
    q_oil_rc_m3day = q_oil_sm_m3day * b_oil_m3m3
    q_wat_rc_m3day = q_wat_sm_m3day * b_wat_m3m3
    q_gas_rc_m3day = q_gas_insitu_sm3day * b_gas_m3m3
    if q_gas_rc_m3day < 0:
        q_gas_rc_m3day = 0.0
    q_liq_rc_m3day = q_oil_rc_m3day + q_wat_rc_m3day
    q_mix_rc_m3day = q_liq_rc_m3day + q_gas_rc_m3day

    # --- Feed: доли фаз и вязкость смеси ---
    if q_mix_rc_m3day > 0:
        gas_fraction_d = q_gas_rc_m3day / q_mix_rc_m3day
        if q_liq_rc_m3day > 0:
            fw_rc_fr = q_wat_rc_m3day / q_liq_rc_m3day
            mu_liq_cP = mu_oil_cP * (1.0 - fw_rc_fr) + mu_wat_cP * fw_rc_fr
            mu_mix_cP = mu_liq_cP * (1.0 - gas_fraction_d) + mu_gas_cP * gas_fraction_d
        else:
            mu_liq_cP = 0.0
            mu_mix_cP = mu_gas_cP
    else:
        gas_fraction_d = 0.0
        mu_liq_cP = 0.0
        mu_mix_cP = 0.0

    # --- Плотности в пластовых условиях ---
    rho_oil_rc_kgm3 = (
        1000.0 * (gamma_oil + rs_m3m3 * gamma_gas * RHO_AIR / 1000.0) / b_oil_m3m3
        if b_oil_m3m3 > 0
        else 0.0
    )
    rho_wat_rc_kgm3 = 1000.0 * gamma_wat / b_wat_m3m3 if b_wat_m3m3 > 0 else 0.0
    rho_gas_rc_kgm3 = gamma_gas * RHO_AIR / b_gas_m3m3 if b_gas_m3m3 > 0 else 0.0

    pb_out_MPa = pb_corr_MPa / p_fact if p_fact != 0 else pb_corr_MPa
    pb_calc_atma = pb_out_MPa * CONVERT_MPA_ATMA

    return (
        rs_m3m3, b_oil_m3m3, b_gas_m3m3, b_wat_m3m3,
        mu_oil_cP, mu_gas_cP, mu_wat_cP, z,
        q_oil_rc_m3day, q_wat_rc_m3day, q_gas_rc_m3day, q_liq_rc_m3day, q_mix_rc_m3day,
        gas_fraction_d, mu_liq_cP, mu_mix_cP,
        rho_oil_rc_kgm3, rho_wat_rc_kgm3, rho_gas_rc_kgm3,
        sigma_oil_gas_Nm, sigma_wat_gas_Nm,
        co_1MPa, mu_dead_cP, pb_calc_atma,
    )


# ---------------------------------------------------------------------------
# McCain (Valko-McCain + Velarde)
# ---------------------------------------------------------------------------

@njit
def feed_calc_McCain(
    gamma_gas: float,
    gamma_oil: float,
    gamma_wat: float,
    rsb_m3m3: float,
    rp_m3m3: float,
    pb_atma: float,
    b_oilb_m3m3: float,
    mu_oilb_cP: float,
    t_res_C: float,
    z_correlation: int,
    q_liq_sm3day: float,
    fw_fr: float,
    q_gas_free_sm3day: float,
    p_atma: float,
    t_C: float,
):
    """Рассчитать все свойства fluid + feed для корреляции McCain.

    В одном вызове выполняет: PVT-корреляции (Valko-McCain 2003, Velarde 1999,
    McCain density, Beal 1946, Beggs-Robinson, Vasquez-Beggs, Lee-Gonzalez),
    расчёт feed-расходов, долей фаз, вязкостей и плотностей смеси.

    :param gamma_gas: Относительная плотность газа (воздух=1).
    :param gamma_oil: Относительная плотность нефти (вода=1).
    :param gamma_wat: Относительная плотность воды (вода=1).
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3.
    :param rp_m3m3: Рабочий газовый фактор, м3/м3.
    :param pb_atma: Давление насыщения пользователя, атм (<=0 — расчётное).
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3 (<=0 — расчётный).
    :param mu_oilb_cP: Вязкость нефти при pb, сП (<=0 — расчётная).
    :param t_res_C: Пластовая температура, °C.
    :param z_correlation: Метод z-фактора: 1=Dranchuk, 2=Kareem, 3=Brill-Beggs.
    :param q_liq_sm3day: Дебит жидкости в стандартных условиях, ст.м3/сут.
    :param fw_fr: Доля воды (обводнённость), 0..1.
    :param q_gas_free_sm3day: Свободный газ (не из растворённого), ст.м3/сут.
    :param p_atma: Давление расчётной точки, атм.
    :param t_C: Температура расчётной точки, °C.

    :return: Кортеж из 24 значений:
        0-20 — стандартные свойства (см. _feed_result),
        21 — co_1MPa: сжимаемость нефти, 1/МПа,
        22 — mu_deadoil_cP: вязкость мёртвой нефти, сП,
        23 — pb_calc_atma: расчётное давление насыщения, атм.
    """
    if p_atma < 1.0:
        p_atma = 1.0

    t_K = t_C + T_K_ZERO_C
    p_MPa = p_atma * CONVERT_ATMA_MPA

    rsb_calc_m3m3 = min(rsb_m3m3, rp_m3m3)
    pb_user_MPa = pb_atma * CONVERT_ATMA_MPA
    t_res_K = t_res_C + T_K_ZERO_C

    # --- Газ: z-фактор, FVF ---
    z = z_gas(t_K, p_MPa, gamma_gas, z_correlation)
    b_gas_m3m3 = _bg(t_K, p_MPa, z)

    # --- Калибровочные коэффициенты ---
    # Давление насыщения при пластовой температуре (Valko-McCain 2003)
    pb_corr_res_MPa = pb_Valko_McCain_MPa(rsb_calc_m3m3, gamma_gas, t_res_K, gamma_oil)

    if pb_user_MPa > 0:
        p_fact = pb_corr_res_MPa / pb_user_MPa
    else:
        p_fact = 1.0

    # b_fact: приведение Bo через плотность McCain
    if b_oilb_m3m3 > 0:
        co_res_1MPa = co_VB_1MPa(rsb_calc_m3m3, gamma_gas, t_res_K, gamma_oil, pb_corr_res_MPa)
        rho_res_sat_kgm3 = rho_oil_McCain_kgm3(
            pb_corr_res_MPa, gamma_gas, t_res_K, gamma_oil, rsb_calc_m3m3, pb_corr_res_MPa, co_res_1MPa
        )
        bob_sat_m3m3 = bo_McCain_m3m3(rsb_calc_m3m3, gamma_gas, gamma_oil * RHO_REF, rho_res_sat_kgm3)
        b_fact = (b_oilb_m3m3 - 1.0) / (bob_sat_m3m3 - 1.0)
    else:
        b_fact = 1.0

    # mu_fact: калибровка вязкости — разная логика для rsb < 350 и >= 350
    mu_dead_res_cP = mu_dead_oil_Standing_cP(t_res_K, gamma_oil)
    if mu_oilb_cP > 0:
        if rsb_calc_m3m3 < 350:
            # Для низкого ГФ — полная корреляция Standing (Beal 1946 + undersaturated)
            mu_at_pb_cP = mu_oil_Standing_cP(rsb_calc_m3m3, mu_dead_res_cP, pb_corr_res_MPa, pb_corr_res_MPa)
            mu_fact = mu_oilb_cP / mu_at_pb_cP
        else:
            # Для высокого ГФ — Beggs-Robinson насыщенная
            mu_sat_res_cP = mu_sat_oil_Beggs_Robinson_cP(rsb_calc_m3m3, mu_dead_res_cP)
            mu_fact = mu_oilb_cP / mu_sat_res_cP
    else:
        mu_fact = 1.0

    # --- Свойства нефти при текущих p, T ---
    p_eff_MPa = p_MPa * p_fact
    pb_corr_MPa = pb_Valko_McCain_MPa(rsb_calc_m3m3, gamma_gas, t_K, gamma_oil)

    # Газосодержание (Velarde-McCain 1999)
    rs_m3m3 = rs_Velarde_m3m3(p_eff_MPa, pb_corr_MPa, gamma_gas, t_K, gamma_oil, rsb_calc_m3m3)

    # Вязкость мёртвой нефти при текущей температуре (Beal 1946)
    mu_dead_cP = mu_dead_oil_Standing_cP(t_K, gamma_oil)

    if p_eff_MPa > pb_corr_MPa:
        # Выше pb: недонасыщенная нефть
        co_1MPa = co_VB_1MPa(rsb_calc_m3m3, gamma_gas, t_K, gamma_oil, p_eff_MPa)
        rho_sat_kgm3 = rho_oil_McCain_kgm3(
            pb_corr_MPa, gamma_gas, t_K, gamma_oil, rsb_calc_m3m3, pb_corr_MPa, co_1MPa
        )
        bob_sat_m3m3 = bo_McCain_m3m3(rsb_calc_m3m3, gamma_gas, gamma_oil * RHO_REF, rho_sat_kgm3)
        bob_sat_m3m3 = b_fact * (bob_sat_m3m3 - 1.0) + 1.0
        b_oil_m3m3 = bob_sat_m3m3 * math.exp(co_1MPa * (pb_corr_MPa - p_eff_MPa))
    else:
        # Ниже pb: насыщенная нефть
        co_1MPa = 0.0
        rho_oil_kgm3 = rho_oil_McCain_kgm3(p_eff_MPa, gamma_gas, t_K, gamma_oil, rs_m3m3, pb_corr_MPa, co_1MPa)
        b_oil_m3m3 = b_fact * (
            bo_McCain_m3m3(rs_m3m3, gamma_gas, gamma_oil * RHO_REF, rho_oil_kgm3) - 1.0
        ) + 1.0
        co_1MPa = co_McCain_1MPa(rsb_calc_m3m3, gamma_oil, t_K, p_eff_MPa, pb_corr_MPa)

    # Вязкость нефти — разная логика для rsb < 350 и >= 350
    if rsb_calc_m3m3 < 350:
        mu_oil_cP = mu_fact * mu_oil_Standing_cP(rs_m3m3, mu_dead_cP, p_eff_MPa, pb_corr_MPa)
    else:
        if p_eff_MPa > pb_corr_MPa:
            mu_sat_cP = mu_sat_oil_Beggs_Robinson_cP(rsb_calc_m3m3, mu_dead_cP)
            mu_oil_cP = mu_fact * mu_oil_Vasquez_Beggs_cP(mu_sat_cP, p_eff_MPa, pb_corr_MPa)
        else:
            mu_oil_cP = mu_fact * mu_sat_oil_Beggs_Robinson_cP(rs_m3m3, mu_dead_cP)

    # --- Газ: вязкость (Lee-Gonzalez 1966) ---
    mu_gas_cP = _mu_gas(t_K, p_MPa, z, gamma_gas)

    # --- Вода: FVF (McCain 1990), вязкость (PetroWiki) ---
    sal_ppm = _sal_ppm(gamma_wat)
    b_wat_m3m3 = _bw(p_MPa, t_K)
    mu_wat_cP = _mu_wat(p_MPa, t_K, sal_ppm)

    # --- Поверхностное натяжение (Baker-Sverdloff) ---
    t_C_calc = t_K - T_K_ZERO_C
    sigma_oil_gas_Nm = _sigma_oil(p_MPa, t_C_calc, gamma_oil)
    sigma_wat_gas_Nm = _sigma_wat(p_MPa, t_C_calc)

    # --- Feed: расходы в стандартных условиях ---
    q_oil_sm_m3day = q_liq_sm3day * (1.0 - fw_fr)
    q_wat_sm_m3day = q_liq_sm3day * fw_fr
    q_gas_insitu_sm3day = q_oil_sm_m3day * rp_m3m3 + q_gas_free_sm3day - rs_m3m3 * q_oil_sm_m3day
    if q_gas_insitu_sm3day < 0:
        q_gas_insitu_sm3day = 0.0

    # --- Feed: расходы в пластовых условиях ---
    q_oil_rc_m3day = q_oil_sm_m3day * b_oil_m3m3
    q_wat_rc_m3day = q_wat_sm_m3day * b_wat_m3m3
    q_gas_rc_m3day = q_gas_insitu_sm3day * b_gas_m3m3
    if q_gas_rc_m3day < 0:
        q_gas_rc_m3day = 0.0
    q_liq_rc_m3day = q_oil_rc_m3day + q_wat_rc_m3day
    q_mix_rc_m3day = q_liq_rc_m3day + q_gas_rc_m3day

    # --- Feed: доли фаз и вязкость смеси ---
    if q_mix_rc_m3day > 0:
        gas_fraction_d = q_gas_rc_m3day / q_mix_rc_m3day
        if q_liq_rc_m3day > 0:
            fw_rc_fr = q_wat_rc_m3day / q_liq_rc_m3day
            mu_liq_cP = mu_oil_cP * (1.0 - fw_rc_fr) + mu_wat_cP * fw_rc_fr
            mu_mix_cP = mu_liq_cP * (1.0 - gas_fraction_d) + mu_gas_cP * gas_fraction_d
        else:
            mu_liq_cP = 0.0
            mu_mix_cP = mu_gas_cP
    else:
        gas_fraction_d = 0.0
        mu_liq_cP = 0.0
        mu_mix_cP = 0.0

    # --- Плотности в пластовых условиях ---
    rho_oil_rc_kgm3 = (
        1000.0 * (gamma_oil + rs_m3m3 * gamma_gas * RHO_AIR / 1000.0) / b_oil_m3m3
        if b_oil_m3m3 > 0
        else 0.0
    )
    rho_wat_rc_kgm3 = 1000.0 * gamma_wat / b_wat_m3m3 if b_wat_m3m3 > 0 else 0.0
    rho_gas_rc_kgm3 = gamma_gas * RHO_AIR / b_gas_m3m3 if b_gas_m3m3 > 0 else 0.0

    pb_out_MPa = pb_corr_MPa / p_fact if p_fact != 0 else pb_corr_MPa
    pb_calc_atma = pb_out_MPa * CONVERT_MPA_ATMA

    return (
        rs_m3m3, b_oil_m3m3, b_gas_m3m3, b_wat_m3m3,
        mu_oil_cP, mu_gas_cP, mu_wat_cP, z,
        q_oil_rc_m3day, q_wat_rc_m3day, q_gas_rc_m3day, q_liq_rc_m3day, q_mix_rc_m3day,
        gas_fraction_d, mu_liq_cP, mu_mix_cP,
        rho_oil_rc_kgm3, rho_wat_rc_kgm3, rho_gas_rc_kgm3,
        sigma_oil_gas_Nm, sigma_wat_gas_Nm,
        co_1MPa, mu_dead_cP, pb_calc_atma,
    )


# ---------------------------------------------------------------------------
# Simple (pvt_correlation=2, прямые линии)
# ---------------------------------------------------------------------------

@njit
def feed_calc_Simple(
    gamma_gas: float,
    gamma_oil: float,
    gamma_wat: float,
    rsb_m3m3: float,
    rp_m3m3: float,
    pb_atma: float,
    b_oilb_m3m3: float,
    mu_oilb_cP: float,
    t_res_C: float,
    z_correlation: int,
    q_liq_sm3day: float,
    fw_fr: float,
    q_gas_free_sm3day: float,
    p_atma: float,
    t_C: float,
):
    """Рассчитать все свойства fluid + feed для упрощённой линейной модели.

    Линейные зависимости Rs и Bo от давления. Требует задания pb_atma > 0.
    Вязкость нефти — константа (mu_oilb_cP или 1.0 сП).

    :param gamma_gas: Относительная плотность газа (воздух=1).
    :param gamma_oil: Относительная плотность нефти (вода=1).
    :param gamma_wat: Относительная плотность воды (вода=1).
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3.
    :param rp_m3m3: Рабочий газовый фактор, м3/м3.
    :param pb_atma: Давление насыщения, атм (>0 — обязательно).
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3 (<=0 — расчётный).
    :param mu_oilb_cP: Вязкость нефти при pb, сП (<=0 — принимается 1.0).
    :param t_res_C: Пластовая температура, °C (не используется).
    :param z_correlation: Метод z-фактора: 1=Dranchuk, 2=Kareem, 3=Brill-Beggs.
    :param q_liq_sm3day: Дебит жидкости в стандартных условиях, ст.м3/сут.
    :param fw_fr: Доля воды (обводнённость), 0..1.
    :param q_gas_free_sm3day: Свободный газ (не из растворённого), ст.м3/сут.
    :param p_atma: Давление расчётной точки, атм.
    :param t_C: Температура расчётной точки, °C.

    :return: Кортеж из 24 значений:
        0-20 — стандартные свойства (см. _feed_result),
        21 — co_1MPa: сжимаемость нефти, 1/МПа,
        22 — mu_deadoil_cP: вязкость мёртвой нефти, сП,
        23 — pb_calc_atma: расчётное давление насыщения, атм.
    """
    if p_atma < 1.0:
        p_atma = 1.0

    t_K = t_C + T_K_ZERO_C
    p_MPa = p_atma * CONVERT_ATMA_MPA

    rsb_calc_m3m3 = min(rsb_m3m3, rp_m3m3)
    pb_user_MPa = pb_atma * CONVERT_ATMA_MPA

    # --- Газ: z-фактор, FVF ---
    z = z_gas(t_K, p_MPa, gamma_gas, z_correlation)
    b_gas_m3m3 = _bg(t_K, p_MPa, z)

    # --- Нефть: линейные зависимости ---
    # Rs: линейно от 0 до rsb при давлении от 0 до pb
    if p_MPa > pb_user_MPa:
        rs_m3m3 = rsb_calc_m3m3
    else:
        rs_m3m3 = p_MPa / pb_user_MPa * rsb_calc_m3m3

    # Bo: линейно от 1 до bob при давлении от 1 атм до pb
    if b_oilb_m3m3 > 0:
        if p_MPa > pb_user_MPa:
            b_oil_m3m3 = b_oilb_m3m3
        else:
            p_1atm_MPa = CONVERT_ATMA_MPA
            b_oil_m3m3 = 1.0 + (b_oilb_m3m3 - 1.0) * ((p_MPa - p_1atm_MPa) / (pb_user_MPa - p_1atm_MPa))
    else:
        # Расчётный Bo через материальный баланс
        b_oil_m3m3 = 1.0 + rs_m3m3 * (gamma_gas * RHO_AIR) / (gamma_oil * RHO_REF)

    # Вязкость нефти — константа
    mu_oil_cP = mu_oilb_cP if mu_oilb_cP >= 0 else 1.0

    # --- Газ: вязкость (Lee-Gonzalez 1966) ---
    mu_gas_cP = _mu_gas(t_K, p_MPa, z, gamma_gas)

    # --- Вода: FVF (McCain 1990), вязкость (PetroWiki) ---
    sal_ppm = _sal_ppm(gamma_wat)
    b_wat_m3m3 = _bw(p_MPa, t_K)
    mu_wat_cP = _mu_wat(p_MPa, t_K, sal_ppm)

    # --- Поверхностное натяжение (Baker-Sverdloff) ---
    t_C_calc = t_K - T_K_ZERO_C
    sigma_oil_gas_Nm = _sigma_oil(p_MPa, t_C_calc, gamma_oil)
    sigma_wat_gas_Nm = _sigma_wat(p_MPa, t_C_calc)

    # --- Feed: расходы в стандартных условиях ---
    q_oil_sm_m3day = q_liq_sm3day * (1.0 - fw_fr)
    q_wat_sm_m3day = q_liq_sm3day * fw_fr
    q_gas_insitu_sm3day = q_oil_sm_m3day * rp_m3m3 + q_gas_free_sm3day - rs_m3m3 * q_oil_sm_m3day
    if q_gas_insitu_sm3day < 0:
        q_gas_insitu_sm3day = 0.0

    # --- Feed: расходы в пластовых условиях ---
    q_oil_rc_m3day = q_oil_sm_m3day * b_oil_m3m3
    q_wat_rc_m3day = q_wat_sm_m3day * b_wat_m3m3
    q_gas_rc_m3day = q_gas_insitu_sm3day * b_gas_m3m3
    if q_gas_rc_m3day < 0:
        q_gas_rc_m3day = 0.0
    q_liq_rc_m3day = q_oil_rc_m3day + q_wat_rc_m3day
    q_mix_rc_m3day = q_liq_rc_m3day + q_gas_rc_m3day

    # --- Feed: доли фаз и вязкость смеси ---
    if q_mix_rc_m3day > 0:
        gas_fraction_d = q_gas_rc_m3day / q_mix_rc_m3day
        if q_liq_rc_m3day > 0:
            fw_rc_fr = q_wat_rc_m3day / q_liq_rc_m3day
            mu_liq_cP = mu_oil_cP * (1.0 - fw_rc_fr) + mu_wat_cP * fw_rc_fr
            mu_mix_cP = mu_liq_cP * (1.0 - gas_fraction_d) + mu_gas_cP * gas_fraction_d
        else:
            mu_liq_cP = 0.0
            mu_mix_cP = mu_gas_cP
    else:
        gas_fraction_d = 0.0
        mu_liq_cP = 0.0
        mu_mix_cP = 0.0

    # --- Плотности в пластовых условиях ---
    rho_oil_rc_kgm3 = (
        1000.0 * (gamma_oil + rs_m3m3 * gamma_gas * RHO_AIR / 1000.0) / b_oil_m3m3
        if b_oil_m3m3 > 0
        else 0.0
    )
    rho_wat_rc_kgm3 = 1000.0 * gamma_wat / b_wat_m3m3 if b_wat_m3m3 > 0 else 0.0
    rho_gas_rc_kgm3 = gamma_gas * RHO_AIR / b_gas_m3m3 if b_gas_m3m3 > 0 else 0.0

    co_1MPa = 0.0
    mu_deadoil_cP = mu_oilb_cP if mu_oilb_cP >= 0 else 1.0
    pb_calc_atma = pb_atma

    return (
        rs_m3m3, b_oil_m3m3, b_gas_m3m3, b_wat_m3m3,
        mu_oil_cP, mu_gas_cP, mu_wat_cP, z,
        q_oil_rc_m3day, q_wat_rc_m3day, q_gas_rc_m3day, q_liq_rc_m3day, q_mix_rc_m3day,
        gas_fraction_d, mu_liq_cP, mu_mix_cP,
        rho_oil_rc_kgm3, rho_wat_rc_kgm3, rho_gas_rc_kgm3,
        sigma_oil_gas_Nm, sigma_wat_gas_Nm,
        co_1MPa, mu_deadoil_cP, pb_calc_atma,
    )
