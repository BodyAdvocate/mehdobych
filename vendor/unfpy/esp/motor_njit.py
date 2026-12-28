"""Оптимизированные njit-функции расчёта ESP двигателя (метод Gridin).

Плоские функции для массовых расчётов: эквивалентная схема T-модели,
расчёт кабеля, простая модель двигателя.
Класс ESPMotor — обёртка для прототипирования; данные функции — для массовых расчётов.
"""

import math

from unfpy.core.constants import PI
from unfpy.core.numba_utils import njit


@njit
def gridin_params(
    R2p: float,
    R1: float,
    Xk: float,
    Ix: float,
    phix: float,
    u_phase_v: float,
    s: float,
    f_hz: float,
    M0_Nm: float,
) -> tuple:
    """
    Расчёт параметров двигателя по эквивалентной схеме Gridin при заданном скольжении.

    Определяет момент, ток, КПД, мощности по T-модели асинхронной машины.

    :param R2p: Сопротивление ротора, приведённое к статору, Ом. Type: float
    :param R1: Сопротивление статора, Ом. Type: float
    :param Xk: Реактивное сопротивление короткого замыкания, Ом. Type: float
    :param Ix: Ток намагничивания, А. Type: float
    :param phix: Угол тока намагничивания, рад. Type: float
    :param u_phase_v: Фазное напряжение, В. Type: float
    :param s: Скольжение [0, 1). Type: float
    :param f_hz: Частота питания, Гц. Type: float
    :param M0_Nm: Момент холостого хода (потери трения), Нм. Type: float
    :return: (m_shaft_Nm, i_phase, cosphi, p_electr_kw, p_shaft_kw, eff). Type: tuple
    """
    if s < 1e-6:
        s = 1e-6

    R2s = R2p / s
    denom = (R1 + R2s) ** 2 + Xk**2
    omega = f_hz * 2.0 * PI

    m_shaft_Nm = 3.0 * u_phase_v**2 * R2s / (omega * denom) - M0_Nm

    I2 = u_phase_v / denom**0.5
    phi2 = math.atan2(Xk, R1 + R2s)

    cos_diff = math.cos(phix - phi2)
    i_phase = (Ix**2 + I2**2 + 2.0 * Ix * I2 * cos_diff) ** 0.5

    if i_phase > 0:
        cosphi = (Ix * math.cos(phix) + I2 * math.cos(phi2)) / i_phase
    else:
        cosphi = 1.0
    if cosphi > 1.0:
        cosphi = 1.0
    elif cosphi < -1.0:
        cosphi = -1.0

    p_electr_kw = 3.0 * u_phase_v * i_phase * cosphi / 1000.0
    p_shaft_kw = m_shaft_Nm * f_hz * (1.0 - s) * 2.0 * PI / 1000.0
    eff = p_shaft_kw / p_electr_kw if p_electr_kw > 0 else 0.0

    return (m_shaft_Nm, i_phase, cosphi, p_electr_kw, p_shaft_kw, eff)


@njit
def gridin_R2p(
    RM: float,
    s: float,
    a: float,
    b_g: float,
) -> float:
    """
    Расчёт R2' — сопротивления ротора, приведённого к статору (метод Gridin).

    :param RM: Опорное сопротивление, Ом. Type: float
    :param s: Номинальное скольжение. Type: float
    :param a: Коэффициент a = alpha/xi*(1-eff)/eff*(1-s)/s - 1. Type: float
    :param b_g: Коэффициент b_g = (lam+xi-1)/xi. Type: float
    :return: R2', Ом. Type: float
    """
    g = 1.0 / s**2 + 2.0 * a / s + a**2
    inner = (b_g / s + a) ** 2 - g
    if inner < 0.0:
        inner = 0.0
    return RM / g * (b_g / s + a + inner**0.5)


@njit
def cable_voltage_drop(
    r_Ohmkm: float,
    x_Ohmkm: float,
    length_m: float,
    i_a: float,
    cosphi: float,
    t_C: float,
) -> tuple:
    """
    Расчёт падения напряжения и потерь мощности в кабеле ПЭД.

    Учёт температурной зависимости сопротивления меди (alpha=0.004 1/°C от 20°C).

    :param r_Ohmkm: Активное сопротивление кабеля, Ом/км. Type: float
    :param x_Ohmkm: Реактивное сопротивление кабеля, Ом/км. Type: float
    :param length_m: Длина кабеля, м. Type: float
    :param i_a: Линейный ток, А. Type: float
    :param cosphi: Коэффициент мощности. Type: float
    :param t_C: Температура кабеля, °C. Type: float
    :return: (du_lin_V, d_power_W, r_ohm). Type: tuple
    """
    temp_factor = 1.0 + 0.004 * (t_C - 20.0)
    r_ohm = r_Ohmkm * length_m / 1000.0 * temp_factor
    x_ohm = x_Ohmkm * length_m / 1000.0

    sin_phi = (1.0 - cosphi**2) ** 0.5

    du_phase = i_a * (r_ohm * cosphi + x_ohm * sin_phi)
    du_lin = du_phase * 1.7320508075688772

    d_power_w = 3.0 * i_a**2 * r_ohm

    return (du_lin, d_power_w, r_ohm)


@njit
def motor_simple(
    p_shaft_kw: float,
    f_hz: float,
    s_nom: float,
    eff_nom: float,
    cosphi_nom: float,
    u_phase_v: float,
) -> tuple:
    """
    Простая модель двигателя: масштабирование номинальных параметров.

    Модель ID=0: момент по мощности и частоте, КДП и cosphi — номинальные.

    :param p_shaft_kw: Мощность на валу, кВт. Type: float
    :param f_hz: Частота питания, Гц. Type: float
    :param s_nom: Номинальное скольжение. Type: float
    :param eff_nom: Номинальный КПД. Type: float
    :param cosphi_nom: Номинальный коэффициент мощности. Type: float
    :param u_phase_v: Фазное напряжение, В. Type: float
    :return: (m_Nm, i_phase, cosphi, p_electr_kw, p_shaft_kw, eff). Type: tuple
    """
    s = s_nom
    omega = f_hz * (1.0 - s) * 2.0 * PI

    if omega > 0:
        m_Nm = p_shaft_kw * 1000.0 / omega
    else:
        m_Nm = 0.0

    eff = eff_nom

    if eff > 0:
        p_electr_kw = p_shaft_kw / eff
    else:
        p_electr_kw = 0.0

    denom = 3.0 * u_phase_v * cosphi_nom
    if denom > 0:
        i_phase = p_electr_kw * 1000.0 / denom
    else:
        i_phase = 0.0

    return (m_Nm, i_phase, cosphi_nom, p_electr_kw, p_shaft_kw, eff)
