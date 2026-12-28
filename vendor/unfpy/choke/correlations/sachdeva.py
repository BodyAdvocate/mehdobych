"""Корреляция Sachdeva (1984) для многофазного потока через штуцер.

Плоские функции, зависящие только от геометрии штуцера и локальных параметров потока.
Не зависят от Feed/PVT — все свойства флюида передаются как аргументы.

Модель Sachdeva — гомогенная: многофазная смесь рассматривается как единый
псевдофлюид с эффективным показателем адиабаты k_m. Критическое отношение
давлений имеет аналитическое решение (в отличие от Perkins, где требуется бисекция).
"""

import math

from unfpy.core.numba_utils import njit


@njit
def _mixture_props(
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
) -> tuple[float, float]:
    """
    Вычислить эффективный показатель адиабаты и плотность гомогенной смеси.

    Жидкие фазы (нефть, вода) считаются несжимаемыми: cp_oil ~ cv_oil, cp_wat ~ cv_wat.
    Для газа используется cp_gas = cv_gas * k_gas.

    :param rho_gas_kgm3: Плотность газа при рабочих условиях, кг/м³
    :param rho_oil_kgm3: Плотность нефти при рабочих условиях, кг/м³
    :param rho_wat_kgm3: Плотность воды при рабочих условиях, кг/м³
    :param fm_gas: Массовая доля газа в стандартных условиях
    :param fm_oil: Массовая доля нефти в стандартных условиях
    :param fm_wat: Массовая доля воды в стандартных условиях
    :param cv_gas_JkgC: Изохорная теплоёмкость газа, Дж/(кг·°C)
    :param cv_oil_JkgC: Изохорная (изобарная) теплоёмкость нефти, Дж/(кг·°C)
    :param cv_wat_JkgC: Изохорная (изобарная) теплоёмкость воды, Дж/(кг·°C)
    :param k_gas: Показатель адиабаты газа (cp_gas / cv_gas)
    :return: (k_m, rho_m) — показатель адиабаты смеси и плотность гомогенной смеси, кг/м³
    """
    cp_gas = cv_gas_JkgC * k_gas if k_gas > 0 else cv_gas_JkgC

    cp_m = fm_gas * cp_gas + fm_oil * cv_oil_JkgC + fm_wat * cv_wat_JkgC
    cv_m = fm_gas * cv_gas_JkgC + fm_oil * cv_oil_JkgC + fm_wat * cv_wat_JkgC

    k_m = cp_m / cv_m if cv_m > 0 else k_gas
    k_m = max(k_m, 1.01)

    denom = 0.0
    if rho_gas_kgm3 > 0:
        denom += fm_gas / rho_gas_kgm3
    if rho_oil_kgm3 > 0:
        denom += fm_oil / rho_oil_kgm3
    if rho_wat_kgm3 > 0:
        denom += fm_wat / rho_wat_kgm3
    rho_m = 1.0 / denom if denom > 0 else 0.0

    return k_m, rho_m


@njit
def sachdeva_mass_flow_kgsec(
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
    Массовый расход и его производная по отношению давлений (Sachdeva).

    :param p_r: Отношение давлений p_down/p_up, безразмерное
    :param p_up_atma: Давление вверх по потоку, атм
    :param t_up_C: Температура вверх по потоку, °C
    :param rho_gas_kgm3: Плотность газа при рабочих условиях, кг/м³
    :param rho_oil_kgm3: Плотность нефти при рабочих условиях, кг/м³
    :param rho_wat_kgm3: Плотность воды при рабочих условиях, кг/м³
    :param fm_gas: Массовая доля газа в стандартных условиях
    :param fm_oil: Массовая доля нефти в стандартных условиях
    :param fm_wat: Массовая доля воды в стандартных условиях
    :param cv_gas_JkgC: Изохорная теплоёмкость газа, Дж/(кг·°C)
    :param cv_oil_JkgC: Теплоёмкость нефти, Дж/(кг·°C)
    :param cv_wat_JkgC: Теплоёмкость воды, Дж/(кг·°C)
    :param k_gas: Показатель адиабаты газа
    :param d_choke_m: Диаметр штуцера, м
    :param d_pipe_m: Диаметр трубы, м
    :param c_discharge: Коэффициент расхода Cd
    :return: (mass_flow_kgsec, dWi_dPr) — расход кг/с и производная
    """
    k_m, rho_m = _mixture_props(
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
    )

    if rho_m <= 0 or p_up_atma <= 0 or p_r <= 0:
        return 0.0, 0.0

    area_throat = math.pi * d_choke_m**2 / 4.0
    p_up_Pa = p_up_atma * 101325.0
    km1 = k_m - 1.0

    if km1 <= 0:
        return 0.0, 0.0

    bracket = p_r ** (2.0 / k_m) - p_r ** ((k_m + 1.0) / k_m)

    if bracket <= 0:
        return 0.0, 0.0

    coeff = 2.0 * rho_m * p_up_Pa * k_m / km1
    wi_kgsec = c_discharge * area_throat * math.sqrt(coeff * bracket)

    d_bracket = 2.0 / k_m * p_r ** (2.0 / k_m - 1.0) - (k_m + 1.0) / k_m * p_r ** ((k_m + 1.0) / k_m - 1.0)
    wi_deriv = coeff * d_bracket

    return wi_kgsec, wi_deriv


@njit
def sachdeva_critical_ratio(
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
    Критическое отношение давлений (аналитическое) для Sachdeva.

    r_c = (2 / (k_m + 1)) ^ (k_m / (k_m - 1))

    :param p_up_atma: Давление вверх по потоку, атм
    :param t_up_C: Температура вверх по потоку, °C
    :param rho_gas_kgm3: Плотность газа при рабочих условиях, кг/м³
    :param rho_oil_kgm3: Плотность нефти при рабочих условиях, кг/м³
    :param rho_wat_kgm3: Плотность воды при рабочих условиях, кг/м³
    :param fm_gas: Массовая доля газа в стандартных условиях
    :param fm_oil: Массовая доля нефти в стандартных условиях
    :param fm_wat: Массовая доля воды в стандартных условиях
    :param cv_gas_JkgC: Изохорная теплоёмкость газа, Дж/(кг·°C)
    :param cv_oil_JkgC: Теплоёмкость нефти, Дж/(кг·°C)
    :param cv_wat_JkgC: Теплоёмкость воды, Дж/(кг·°C)
    :param k_gas: Показатель адиабаты газа
    :param d_choke_m: Диаметр штуцера, м
    :param d_pipe_m: Диаметр трубы, м
    :param c_discharge: Коэффициент расхода Cd
    :return: Критическое отношение p_crit/p_up, безразмерное
    """
    k_m, _ = _mixture_props(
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
    )

    km1 = k_m - 1.0
    if km1 <= 0:
        return 0.5

    return (2.0 / (k_m + 1.0)) ** (k_m / km1)


def sachdeva_q_liq_sm3day(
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
    Дебит жидкости через штуцер по Sachdeva, ст. м³/сут.

    Возвращает (q_liq_sm3day, p_crit_atma).

    :param p_up_atma: Давление вверх по потоку, атм
    :param p_down_atma: Давление вниз по потоку, атм
    :param t_up_C: Температура вверх по потоку, °C
    :param rho_gas_kgm3: Плотность газа при рабочих условиях, кг/м³
    :param rho_oil_kgm3: Плотность нефти при рабочих условиях, кг/м³
    :param rho_wat_kgm3: Плотность воды при рабочих условиях, кг/м³
    :param fm_gas: Массовая доля газа в стандартных условиях
    :param fm_oil: Массовая доля нефти в стандартных условиях
    :param fm_wat: Массовая доля воды в стандартных условиях
    :param cv_gas_JkgC: Изохорная теплоёмкость газа, Дж/(кг·°C)
    :param cv_oil_JkgC: Теплоёмкость нефти, Дж/(кг·°C)
    :param cv_wat_JkgC: Теплоёмкость воды, Дж/(кг·°C)
    :param k_gas: Показатель адиабаты газа
    :param rho_oil_sc_kgm3: Плотность нефти в стандартных условиях, кг/м³
    :param rho_wat_sc_kgm3: Плотность воды в стандартных условиях, кг/м³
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
    p_r_crit = sachdeva_critical_ratio(**flow_params)
    p_crit_atma = p_r_crit * p_up_atma

    p_r = max(p_r_actual, p_r_crit)

    wi_kgsec, _ = sachdeva_mass_flow_kgsec(p_r=p_r, **flow_params)
    wi_kgday = wi_kgsec * 86400.0

    q_liq = wi_kgday * (fm_oil / rho_oil_sc_kgm3 + fm_wat / rho_wat_sc_kgm3) * calibr_fr
    return q_liq, p_crit_atma
