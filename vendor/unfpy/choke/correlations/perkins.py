"""Корреляция Perkins (1993) для многофазного потока через штуцер.

Плоские функции, зависящие только от геометрии штуцера и локальных параметров потока.
Не зависят от Feed/PVT — все свойства флюида передаются как аргументы.
"""

import math

from unfpy.core.numba_utils import njit


@njit
def perkins_mass_flow_kgsec(
    p_r: float,
    p_up_atma: float,
    t_up_C: float,
    rho_gas_kgm3: float,
    rho_oil_kgm3: float,
    rho_wat_kgm3: float,
    fm_gas: float,
    fm_oil: float,
    fm_wat: float,
    cv_gas_JkgC: float,
    cv_oil_JkgC: float,
    cv_wat_JkgC: float,
    k_gas: float,
    d_choke_m: float,
    d_pipe_m: float,
    c_discharge: float,
) -> tuple[float, float]:
    """
    Массовый расход и его производная по отношению давлений (Perkins).

    :param p_r: Отношение давлений p_down/p_up, безразмерное
    :param p_up_atma: Давление вверх по потоку, атм
    :param t_up_C: Температура вверх по потоку, °C
    :param rho_gas_kgm3: Плотность газа, кг/м³
    :param rho_oil_kgm3: Плотность нефти, кг/м³
    :param rho_wat_kgm3: Плотность воды, кг/м³
    :param fm_gas: Массовая доля газа
    :param fm_oil: Массовая доля нефти
    :param fm_wat: Массовая доля воды
    :param cv_gas_JkgC: Изохорная теплоёмкость газа, Дж/(кг·°C)
    :param cv_oil_JkgC: Теплоёмкость нефти, Дж/(кг·°C)
    :param cv_wat_JkgC: Теплоёмкость воды, Дж/(кг·°C)
    :param k_gas: Показатель адиабаты газа
    :param d_choke_m: Диаметр штуцера, м
    :param d_pipe_m: Диаметр трубы, м
    :param c_discharge: Коэффициент расхода Cd
    :return: (mass_flow_kgsec, dWi_dPr) — расход кг/с и производная
    """
    n = max(k_gas, 1.01)

    alpha = (
        rho_gas_kgm3 * (fm_oil / rho_oil_kgm3 + fm_wat / rho_wat_kgm3)
        if (rho_oil_kgm3 > 0 and rho_wat_kgm3 > 0)
        else 0.0
    )
    lam = (
        fm_gas + (fm_gas * cv_gas_JkgC + fm_oil * cv_oil_JkgC + fm_wat * cv_wat_JkgC) / (cv_gas_JkgC * (k_gas - 1.0))
        if (cv_gas_JkgC > 0 and k_gas > 1.0)
        else fm_gas + fm_oil + fm_wat
    )
    beta = fm_gas / n * (p_r ** (-1.0 - 1.0 / n))
    gamma_ = fm_gas + alpha
    delta = fm_gas * (p_r ** (-1.0 / n)) + alpha

    area_up = math.pi * d_pipe_m**2 / 4.0
    area_throat = math.pi * d_choke_m**2 / 4.0
    ar = area_throat / area_up if area_up > 0 else 0.0

    p_up_Pa = p_up_atma * 101325.0

    denom2 = 1.0 - (ar * gamma_ / delta) ** 2 if delta != 0 else 1.0
    energy = lam * (1.0 - p_r ** (1.0 - 1.0 / n)) + alpha * (1.0 - p_r)

    if delta <= 0 or denom2 <= 0 or energy <= 0:
        return 0.0, 0.0

    inside = 2.0 * p_up_Pa * rho_gas_kgm3 / (delta**2) * energy / denom2
    wi_kgsec = c_discharge * area_throat * math.sqrt(inside)

    term1 = (2.0 * lam * (1.0 - p_r ** (1.0 - 1.0 / n)) + 2.0 * alpha * (1.0 - p_r)) * beta
    term2 = delta * denom2 * (lam * (1.0 - 1.0 / n) * (p_r ** (-1.0 / n)) + alpha)
    wi_deriv = term1 - term2

    return wi_kgsec, wi_deriv


@njit
def perkins_critical_ratio(
    p_up_atma: float,
    t_up_C: float,
    rho_gas_kgm3: float,
    rho_oil_kgm3: float,
    rho_wat_kgm3: float,
    fm_gas: float,
    fm_oil: float,
    fm_wat: float,
    cv_gas_JkgC: float,
    cv_oil_JkgC: float,
    cv_wat_JkgC: float,
    k_gas: float,
    d_choke_m: float,
    d_pipe_m: float,
    c_discharge: float,
) -> float:
    """
    Критическое отношение давлений (максимум расхода) для Perkins.

    Бисекция по производной dWi/dPr = 0.

    :param p_up_atma: Давление вверх по потоку, атм
    :param t_up_C: Температура вверх по потоку, °C
    :param rho_gas_kgm3: Плотность газа, кг/м³
    :param rho_oil_kgm3: Плотность нефти, кг/м³
    :param rho_wat_kgm3: Плотность воды, кг/м³
    :param fm_gas: Массовая доля газа
    :param fm_oil: Массовая доля нефти
    :param fm_wat: Массовая доля воды
    :param cv_gas_JkgC: Изохорная теплоёмкость газа, Дж/(кг·°C)
    :param cv_oil_JkgC: Теплоёмкость нефти, Дж/(кг·°C)
    :param cv_wat_JkgC: Теплоёмкость воды, Дж/(кг·°C)
    :param k_gas: Показатель адиабаты газа
    :param d_choke_m: Диаметр штуцера, м
    :param d_pipe_m: Диаметр трубы, м
    :param c_discharge: Коэффициент расхода Cd
    :return: Критическое отношение p_crit/p_up, безразмерное
    """
    _, d_lo = perkins_mass_flow_kgsec(
        0.05,
        p_up_atma,
        t_up_C,
        rho_gas_kgm3,
        rho_oil_kgm3,
        rho_wat_kgm3,
        fm_gas,
        fm_oil,
        fm_wat,
        cv_gas_JkgC,
        cv_oil_JkgC,
        cv_wat_JkgC,
        k_gas,
        d_choke_m,
        d_pipe_m,
        c_discharge,
    )
    _, d_hi = perkins_mass_flow_kgsec(
        0.95,
        p_up_atma,
        t_up_C,
        rho_gas_kgm3,
        rho_oil_kgm3,
        rho_wat_kgm3,
        fm_gas,
        fm_oil,
        fm_wat,
        cv_gas_JkgC,
        cv_oil_JkgC,
        cv_wat_JkgC,
        k_gas,
        d_choke_m,
        d_pipe_m,
        c_discharge,
    )

    if d_lo <= 0:
        return 0.05
    if d_hi >= 0:
        return 0.95

    p_lo, p_hi = 0.05, 0.95
    for _ in range(50):
        p_mid = (p_lo + p_hi) / 2.0
        _, d_mid = perkins_mass_flow_kgsec(
            p_mid,
            p_up_atma,
            t_up_C,
            rho_gas_kgm3,
            rho_oil_kgm3,
            rho_wat_kgm3,
            fm_gas,
            fm_oil,
            fm_wat,
            cv_gas_JkgC,
            cv_oil_JkgC,
            cv_wat_JkgC,
            k_gas,
            d_choke_m,
            d_pipe_m,
            c_discharge,
        )
        if d_mid > 0:
            p_lo = p_mid
        else:
            p_hi = p_mid
        if (p_hi - p_lo) < 1e-5:
            break
    return (p_lo + p_hi) / 2.0


def perkins_q_liq_sm3day(
    p_up_atma: float,
    p_down_atma: float,
    t_up_C: float,
    rho_gas_kgm3: float,
    rho_oil_kgm3: float,
    rho_wat_kgm3: float,
    fm_gas: float,
    fm_oil: float,
    fm_wat: float,
    cv_gas_JkgC: float,
    cv_oil_JkgC: float,
    cv_wat_JkgC: float,
    k_gas: float,
    rho_oil_sc_kgm3: float,
    rho_wat_sc_kgm3: float,
    d_choke_m: float,
    d_pipe_m: float,
    c_discharge: float,
    calibr_fr: float = 1.0,
) -> tuple[float, float]:
    """
    Дебит жидкости через штуцер по Perkins, ст. м³/сут.

    Возвращает (q_liq_sm3day, p_crit_atma).

    :param p_up_atma: Давление вверх по потоку, атм
    :param p_down_atma: Давление вниз по потоку, атм
    :param t_up_C: Температура вверх по потоку, °C
    :param rho_gas_kgm3: Плотность газа, кг/м³
    :param rho_oil_kgm3: Плотность нефти, кг/м³
    :param rho_wat_kgm3: Плотность воды, кг/м³
    :param fm_gas: Массовая доля газа
    :param fm_oil: Массовая доля нефти
    :param fm_wat: Массовая доля воды
    :param cv_gas_JkgC: Изохорная теплоёмкость газа, Дж/(кг·°C)
    :param cv_oil_JkgC: Теплоёмкость нефти, Дж/(кг·°C)
    :param cv_wat_JkgC: Теплоёмкость воды, Дж/(кг·°C)
    :param k_gas: Показатель адиабаты газа
    :param rho_oil_sc_kgm3: Плотность нефти в ст. условиях, кг/м³
    :param rho_wat_sc_kgm3: Плотность воды в ст. условиях, кг/м³
    :param d_choke_m: Диаметр штуцера, м
    :param d_pipe_m: Диаметр трубы, м
    :param c_discharge: Коэффициент расхода Cd
    :param calibr_fr: Калибровочный коэффициент
    :return: (q_liq_sm3day, p_crit_atma)
    """
    if d_choke_m >= d_pipe_m:
        return 0.0, 0.0
    if p_up_atma <= 0 or p_down_atma <= 0:
        return 0.0, 0.0
    if rho_oil_sc_kgm3 <= 0 or rho_wat_sc_kgm3 <= 0:
        return 0.0, 0.0

    flow_params = {
        'p_up_atma': p_up_atma,
        't_up_C': t_up_C,
        'rho_gas_kgm3': rho_gas_kgm3,
        'rho_oil_kgm3': rho_oil_kgm3,
        'rho_wat_kgm3': rho_wat_kgm3,
        'fm_gas': fm_gas,
        'fm_oil': fm_oil,
        'fm_wat': fm_wat,
        'cv_gas_JkgC': cv_gas_JkgC,
        'cv_oil_JkgC': cv_oil_JkgC,
        'cv_wat_JkgC': cv_wat_JkgC,
        'k_gas': k_gas,
        'd_choke_m': d_choke_m,
        'd_pipe_m': d_pipe_m,
        'c_discharge': c_discharge,
    }

    p_r_actual = p_down_atma / p_up_atma
    p_r_crit = perkins_critical_ratio(**flow_params)
    p_crit_atma = p_r_crit * p_up_atma

    p_r = max(p_r_actual, p_r_crit)

    wi_kgsec, _ = perkins_mass_flow_kgsec(p_r=p_r, **flow_params)
    wi_kgday = wi_kgsec * 86400.0

    q_liq = wi_kgday * (fm_oil / rho_oil_sc_kgm3 + fm_wat / rho_wat_sc_kgm3) * calibr_fr
    return q_liq, p_crit_atma
