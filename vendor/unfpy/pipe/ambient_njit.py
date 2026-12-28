"""Плоские njit-функции для модели теплопередачи Hasan-Kabir (1994) в скважине.

Уровень 1 — ядро. Только float аргументы, без объектов, без dict/kwargs.
"""

import math

from unfpy.core.numba_utils import njit


@njit
def hk_td_d(
    therm_cond_form_WmC: float,
    density_form_kgm3: float,
    sp_heat_form_JkgC: float,
    rwb_m: float,
    t_calc_hr: float,
) -> float:
    """
    Безразмерное время td по Hasan-Kabir (1994).

    td = alpha * t / rwb^2, где alpha — температуропроводность формации.

    :param therm_cond_form_WmC: Теплопроводность формации, Вт/(м·C).
    :param density_form_kgm3: Плотность формации, кг/м3.
    :param sp_heat_form_JkgC: Удельная теплоёмкость формации, Дж/(кг·C).
    :param rwb_m: Радиус скважины, м.
    :param t_calc_hr: Время работы скважины, ч.
    :return: Безразмерное время td. Type: float
    """
    alpha = therm_cond_form_WmC / (density_form_kgm3 * sp_heat_form_JkgC)
    t_sec = t_calc_hr * 3600.0
    return alpha * t_sec / (rwb_m ** 2)


@njit
def hk_f_td(td: float) -> float:
    """
    Безразмерная функция времени f(td) по Hasan-Kabir (1994).

    f(td) = ln(exp(-0.2*td) + (1.5 - 0.3719*exp(-td)) * sqrt(td))

    :param td: Безразмерное время td.
    :return: f(td). Type: float
    """
    return math.log(
        math.exp(-0.2 * td) + (1.5 - 0.3719 * math.exp(-td)) * td ** 0.5
    )


@njit
def hk_Uto_cas(
    rwb_m: float,
    rco_m: float,
    rci_m: float,
    k_cem: float,
    k_cas: float,
    ht_fluid: float,
) -> float:
    """
    Общий коэффициент теплопередачи — зона обсадной колонны (ниже насоса, жидкость в затрубе).

    Uto = 1 / (ln(rwb/rco)/k_cem + ln(rco/rci)/k_cas + 1/(rci*ht_fluid))

    :param rwb_m: Радиус скважины, м.
    :param rco_m: Наружный радиус обсадной колонны, м.
    :param rci_m: Внутренний радиус обсадной колонны, м.
    :param k_cem: Теплопроводность цемента, Вт/(м·C).
    :param k_cas: Теплопроводность обсадной колонны, Вт/(м·C).
    :param ht_fluid: Коэффициент теплоотдачи жидкости внутри колонны, Вт/(м2·C).
    :return: Uto, Вт/(м2·C). Type: float
    """
    return 1.0 / (
        math.log(rwb_m / rco_m) / k_cem
        + math.log(rco_m / rci_m) / k_cas
        + 1.0 / (rci_m * ht_fluid)
    )


@njit
def hk_Uto_tub_liqcas(
    rwb_m: float,
    rco_m: float,
    rci_m: float,
    rto_m: float,
    rti_m: float,
    k_cem: float,
    k_cas: float,
    ht_cas_liq: float,
    ht_cas_gas: float,
    k_tub: float,
    ht_fluid: float,
) -> float:
    """
    Общий коэффициент теплопередачи — зона НКТ, жидкость в затрубе.

    Учитывает термическое сопротивление цемента, обсадной колонны,
    затрубного пространства (жидкость + газ), стенки НКТ и жидкости внутри НКТ.

    :param rwb_m: Радиус скважины, м.
    :param rco_m: Наружный радиус обсадной колонны, м.
    :param rci_m: Внутренний радиус обсадной колонны, м.
    :param rto_m: Наружный радиус НКТ, м.
    :param rti_m: Внутренний радиус НКТ, м.
    :param k_cem: Теплопроводность цемента, Вт/(м·C).
    :param k_cas: Теплопроводность обсадной колонны, Вт/(м·C).
    :param ht_cas_liq: Коэффициент конвекции жидкость-затруб, Вт/(м2·C).
    :param ht_cas_gas: Коэффициент конвекции газ-затруб, Вт/(м2·C).
    :param k_tub: Теплопроводность НКТ, Вт/(м·C).
    :param ht_fluid: Коэффициент теплоотдачи жидкости внутри НКТ, Вт/(м2·C).
    :return: Uto, Вт/(м2·C). Type: float
    """
    return 1.0 / (
        math.log(rwb_m / rco_m) / k_cem
        + math.log(rco_m / rci_m) / k_cas
        + 1.0 / (rto_m * (ht_cas_gas + ht_cas_liq))
        + math.log(rto_m / rti_m) / k_tub
        + 1.0 / (rti_m * ht_fluid)
    )


@njit
def hk_Uto_tub_gascas(
    rwb_m: float,
    rco_m: float,
    rci_m: float,
    rto_m: float,
    rti_m: float,
    k_cem: float,
    k_cas: float,
    ht_cas_gas: float,
    k_tub: float,
    ht_fluid: float,
) -> float:
    """
    Общий коэффициент теплопередачи — зона НКТ, газ в затрубе.

    :param rwb_m: Радиус скважины, м.
    :param rco_m: Наружный радиус обсадной колонны, м.
    :param rci_m: Внутренний радиус обсадной колонны, м.
    :param rto_m: Наружный радиус НКТ, м.
    :param rti_m: Внутренний радиус НКТ, м.
    :param k_cem: Теплопроводность цемента, Вт/(м·C).
    :param k_cas: Теплопроводность обсадной колонны, Вт/(м·C).
    :param ht_cas_gas: Коэффициент конвекции газ-затруб, Вт/(м2·C).
    :param k_tub: Теплопроводность НКТ, Вт/(м·C).
    :param ht_fluid: Коэффициент теплоотдачи жидкости внутри НКТ, Вт/(м2·C).
    :return: Uto, Вт/(м2·C). Type: float
    """
    return 1.0 / (
        math.log(rwb_m / rco_m) / k_cem
        + math.log(rco_m / rci_m) / k_cas
        + 1.0 / (rto_m * ht_cas_gas)
        + math.log(rto_m / rti_m) / k_tub
        + 1.0 / (rti_m * ht_fluid)
    )


@njit
def hk_Lr(
    w_kgsec: float,
    Uto: float,
    cp_JkgC: float,
    td: float,
    k_f: float,
) -> float:
    """
    Параметр релаксации Lr [1/м] для уравнения температуры Hasan-Kabir.

    Lr = 2*pi / (cp * w) * U_eff,
    где U_eff = Uto * k_f / (k_f + Uto * f(td)).

    При нулевом расходе возвращает 10000.0 (мгновенная релаксация).

    :param w_kgsec: Массовый расход, кг/с.
    :param Uto: Общий коэффициент теплопередачи, Вт/(м2·C).
    :param cp_JkgC: Удельная теплоёмкость флюида, Дж/(кг·C).
    :param td: f(td) — безразмерная функция времени.
    :param k_f: Теплопроводность формации, Вт/(м·C).
    :return: Lr, 1/м. Type: float
    """
    if w_kgsec == 0.0:
        return 10000.0
    U_eff = Uto * k_f / (k_f + Uto * td)
    return 2.0 * math.pi / (cp_JkgC * w_kgsec) * U_eff


@njit
def hk_amb_temp_C(
    t_surface_C: float,
    t_bottom_C: float,
    h_surface_m: float,
    h_bottom_m: float,
    h_vert_m: float,
) -> float:
    """
    Температура формации на заданной вертикальной глубине (линейная интерполяция).

    :param t_surface_C: Температура на устье, C.
    :param t_bottom_C: Температура на забое, C.
    :param h_surface_m: Глубина устья, м.
    :param h_bottom_m: Глубина забоя, м.
    :param h_vert_m: Вертикальная глубина расчётной точки, м.
    :return: Температура формации, C. Type: float
    """
    dh = h_bottom_m - h_surface_m
    if dh == 0.0:
        return t_surface_C
    frac = (h_vert_m - h_surface_m) / dh
    return t_surface_C + (t_bottom_C - t_surface_C) * frac


@njit
def hk_amb_temp_grad_Cm(
    t_surface_C: float,
    t_bottom_C: float,
    h_surface_m: float,
    h_bottom_m: float,
) -> float:
    """
    Градиент температуры формации dT/dz, C/м.

    :param t_surface_C: Температура на устье, C.
    :param t_bottom_C: Температура на забое, C.
    :param h_surface_m: Глубина устья, м.
    :param h_bottom_m: Глубина забоя, м.
    :return: dT/dz, C/м. Type: float
    """
    dh = h_bottom_m - h_surface_m
    if dh == 0.0:
        return 0.0
    return (t_bottom_C - t_surface_C) / dh


@njit
def hk_dtdl_Cm(
    t_C: float,
    t_amb_C: float,
    Lr: float,
    sin_theta: float,
    cp_JkgC: float,
    v_ms: float,
    dvdL_msm: float,
    Cj_Catm: float,
    dPdL_atmm: float,
    G: float,
    sign: float,
) -> float:
    """
    Градиент температуры dT/dl по модели Hasan-Kabir (1994).

    dT/dl = sign * (T - T_amb) * Lr - g*sin(theta)/cp + v/cp * dv/dL - Cj * dP/dL

    :param t_C: Температура флюида в точке, C.
    :param t_amb_C: Температура формации в точке, C.
    :param Lr: Параметр релаксации, 1/м.
    :param sin_theta: sin(угла наклона от горизонтали).
    :param cp_JkgC: Удельная теплоёмкость флюида, Дж/(кг·C).
    :param v_ms: Скорость смеси, м/с.
    :param dvdL_msm: Градиент скорости, (м/с)/м.
    :param Cj_Catm: Коэффициент Джоуля-Томсона, C/атм.
    :param dPdL_atmm: Градиент давления, атм/м.
    :param G: Ускорение свободного падения, м/с2.
    :param sign: Знак направления потока (+1 или -1).
    :return: dT/dl, C/м. Type: float
    """
    dt_dl = sign * (t_C - t_amb_C) * Lr
    dt_dl -= G * sin_theta / cp_JkgC + v_ms / cp_JkgC * dvdL_msm - Cj_Catm * dPdL_atmm
    return dt_dl
