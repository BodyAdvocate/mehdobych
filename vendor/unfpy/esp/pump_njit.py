"""njit-функции для расчёта ЭЦН: газовая деградация, вязкостная коррекция, напор-перепад, нагрев ступени."""

import math

from unfpy.core.numba_utils import njit


@njit
def gas_correction_factor(gas_correct_model: int, gas_frac: float) -> float:
    """
    Коэффициент газовой деградации напора ЭЦН.

    Полиномиальные модели зависимости напора от объёмной доли газа на приёме.

    :param gas_correct_model: Номер модели (0-4). Type: int
        0 — без коррекции (возвращает 1.0)
        1 — стандартный ЭЦН, деградация при ~25% GVF
        2 — газовый обработчик (gas handler), деградация при ~50% GVF
        3 — продвинутый газовый обработчик, ~75% GVF
        4 — с газовым сепаратором, ~40% GVF
    :param gas_frac: Объёмная доля газа (gas_fraction_d), безразмерная. Type: float
    :return: Коэффициент газовой коррекции, безразмерный. Type: float
    """
    b = gas_frac
    if b < 0.0:
        b = 0.0
    elif b > 0.999:
        b = 0.999

    if gas_correct_model == 0:
        return 1.0
    elif gas_correct_model == 1:
        return -9.0 * b * b + 0.6 * b + 1.0
    elif gas_correct_model == 2:
        return -2.0 * b * b + 0.05 * b + 1.0
    elif gas_correct_model == 3:
        return -1.4 * b * b + 0.15 * b + 1.0
    elif gas_correct_model == 4:
        return -4.0 * b * b + 0.2 * b + 1.0

    return 1.0


@njit
def visc_correction_factors(nu_cSt: float, h_BEP_ft: float, q_BEP_gpm: float):
    """
    Вязкостная коррекция характеристик ЭЦН по методу SPE.

    Вычисляет поправочные коэффициенты для расхода, напора и КПД
    на основе кинематической вязкости и параметров в точке BEP.

    Формулы:
        gamma = -7.5946 + 6.6504*ln(h_BEP_ft) + 12.8429*ln(q_BEP_gpm)
        q_star = exp((39.5276 + 26.5606*ln(nu_cSt) - gamma) / 51.6565)
        cq = 1 - 4.0327e-3*q_star - 1.724e-4*q_star^2
        ce = 1 - 3.3075e-2*q_star + 2.8875e-4*q_star^2
        cp = 1/ce

    :param nu_cSt: Кинематическая вязкость смеси, сСт. Type: float
    :param h_BEP_ft: Напор в точке BEP, футы. Type: float
    :param q_BEP_gpm: Расход в точке BEP, gpm. Type: float
    :return: (cq, q_star, cp, ce) — коррекция расхода, параметр q_star,
        коррекция мощности, коррекция КПД. Type: tuple
    """
    if nu_cSt < 5.0:
        return (1.0, 0.0, 1.0, 1.0)

    if q_BEP_gpm <= 0.0 or h_BEP_ft <= 0.0:
        return (1.0, 0.0, 1.0, 1.0)

    gamma = -7.5946 + 6.6504 * math.log(h_BEP_ft) + 12.8429 * math.log(q_BEP_gpm)
    q_star = math.exp((39.5276 + 26.5606 * math.log(nu_cSt) - gamma) / 51.6565)

    cq = 1.0 - 4.0327e-3 * q_star - 1.724e-4 * q_star * q_star
    if cq < 0.0:
        return (1.0, q_star, 1.0, 1.0)

    ce = 1.0 - 3.3075e-2 * q_star + 2.8875e-4 * q_star * q_star
    cp = 1.0 / ce if ce > 0.0 else 1.0

    return (cq, q_star, cp, ce)


@njit
def head_dP_atma(rho_mix_kgm3: float, head_m: float) -> float:
    """
    Перепад давления по напору и плотности смеси.

    dP [атма] = rho [кг/м3] * g [м/с2] * h [м] / 101325 [Па/атм]

    :param rho_mix_kgm3: Плотность смеси в рабочих условиях, кг/м3. Type: float
    :param head_m: Напор, м. Type: float
    :return: Перепад давления, атма. Type: float
    """
    return rho_mix_kgm3 * 9.81 * head_m / 101325.0


@njit
def stage_dT_C(g: float, head_m: float, cmix_JkgC: float, eff_d: float) -> float:
    """
    Прирост температуры на ступени насоса за счёт потерь мощности.

    dT = g * h / cmix * (1 - eff) / eff

    :param g: Ускорение свободного падения, м/с2. Type: float
    :param head_m: Напор ступени, м. Type: float
    :param cmix_JkgC: Удельная теплоёмкость смеси, Дж/(кг*К). Type: float
    :param eff_d: КПД ступени, безразмерный (0-1). Type: float
    :return: Прирост температуры, °C. Type: float
    """
    if eff_d <= 0.0 or cmix_JkgC <= 0.0:
        return 0.0
    return g * head_m / cmix_JkgC * (1.0 - eff_d) / eff_d
