"""Корреляция Грона для двухфазного градиента давления в трубе."""

import math

from unfpy.core.numba_utils import njit
from unfpy.flow.friction import n_re_pipe

_PI = 3.141592653589793
_G = 9.81
_CONVERT_PA_ATMA = 9.869232667160129e-06
_CONVERT_SEC_DAY = 1.1574074074074073e-05


@njit
def _calc_gron_gradient(
    d_m: float,
    theta_deg: float,
    eps_m: float,
    ql_rcm3day: float,
    qg_rcm3day: float,
    mu_liq_cp: float,
    mu_gas_cp: float,
    sigma_l_Nm: float,
    rho_liq_kgm3: float,
    rho_gas_kgm3: float,
    calibr_grav: float,
    calibr_fric: float,
) -> tuple:
    """
    Внутренний JIT-расчёт градиента Грона.

    Корреляция применима для диаметров 0.015-0.0762 м, с определёнными ограничениями
    по вязкости жидкости для каждого диапазона диаметров.

    :param d_m: внутренний диаметр трубы, м. Type: float
    :param theta_deg: угол наклона от горизонтали, градусы. Type: float
    :param eps_m: шероховатость стенки, м. Type: float
    :param ql_rcm3day: дебит жидкости в пластовых условиях, м3/сут. Type: float
    :param qg_rcm3day: дебит газа в пластовых условиях, м3/сут. Type: float
    :param mu_liq_cp: вязкость жидкости, сП. Type: float
    :param mu_gas_cp: вязкость газа, сП. Type: float
    :param sigma_l_Nm: поверхностное натяжение, Н/м. Type: float
    :param rho_liq_kgm3: плотность жидкости, кг/м3. Type: float
    :param rho_gas_kgm3: плотность газа, кг/м3. Type: float
    :param calibr_grav: коэффициент калибровки гравитации. Type: float
    :param calibr_fric: коэффициент калибровки трения. Type: float
    :return: (dpdl_total, dpdl_grav, dpdl_fric, dpdl_acc, vsl, vsg, hl, fpat). Type: tuple
    """
    area = _PI * d_m**2 / 4.0
    c_p = _CONVERT_PA_ATMA
    sin_theta = math.sin(math.radians(theta_deg))

    q_total = ql_rcm3day + qg_rcm3day
    vsl = _CONVERT_SEC_DAY * ql_rcm3day / area if area > 0 else 0.0
    vsg = _CONVERT_SEC_DAY * qg_rcm3day / area if area > 0 else 0.0

    if ql_rcm3day <= 0.0 or q_total <= 0.0:
        lam_l = 1.0 if q_total == 0.0 else 0.0
        rho_n = rho_liq_kgm3 * lam_l + rho_gas_kgm3 * (1.0 - lam_l)
        dpdl_g = c_p * rho_n * _G * sin_theta
        return (
            dpdl_g * calibr_grav, dpdl_g * calibr_grav, 0.0, 0.0,
            vsl, vsg, lam_l, 0.0,
        )

    lam_l = ql_rcm3day / q_total
    vm = vsl + vsg
    e = eps_m / d_m if d_m > 0 else 0.0

    rho_n = rho_liq_kgm3 * lam_l + rho_gas_kgm3 * (1.0 - lam_l)
    mu_n = mu_liq_cp * lam_l + mu_gas_cp * (1.0 - lam_l)
    n_re = n_re_pipe(rho_n, vm, d_m, mu_n)
    n_fr = vm**2 / (_G * d_m) if d_m > 0 else 0.0

    delta_rho = rho_liq_kgm3 - rho_gas_kgm3

    # Определение применимости и коэффициентов по диаметру и вязкости
    mu_l = mu_liq_cp
    applicable = (
        0.015 <= d_m <= 0.0762
        and (
            (0.06 < d_m < 0.067 and 0.0 < mu_l <= 450.0)
            or (0.035 < d_m < 0.04 and 0.0 < mu_l <= 1500.0)
            or (0.048 < d_m < 0.053 and 0.0 < mu_l <= 750.0)
            or (0.0732 < d_m < 0.0792 and 0.0 < mu_l <= 300.0)
        )
    )

    if not applicable:
        # Вне области применимости — fallback: no-slip holdup, стандартное трение
        rho_s = rho_liq_kgm3 * lam_l + rho_gas_kgm3 * (1.0 - lam_l)
        dpdl_g = c_p * rho_s * _G * sin_theta
        dpdl_f = 0.0
        return (
            dpdl_g * calibr_grav + dpdl_f * calibr_fric, dpdl_g * calibr_grav,
            dpdl_f * calibr_fric, 0.0, vsl, vsg, lam_l, 0.0,
        )

    # Число Рейнольдса по газу
    n_re_g = 1000.0 * rho_gas_kgm3 * vm * d_m / mu_gas_cp if mu_gas_cp > 0 else 0.0

    # Параметр w — определяет режим потока
    mu_ratio = mu_gas_cp / mu_l if mu_l > 0 else 0.0
    w_arg = n_re_g * n_fr * rho_gas_kgm3 / delta_rho if delta_rho > 0 else 0.0
    w = w_arg ** (1.0 / 3.0) if w_arg > 0 else 0.0
    w_boundary = (8.2 - 1.7 * 0.01 * mu_ratio**(-0.6)) * math.exp(
        8.0 + 62.0 * mu_ratio * (1.0 - lam_l)
    ) if mu_ratio > 0 else 1e30
    flow_pattern = 1.0 if w <= w_boundary else 2.0

    # Коэффициент c1
    c1 = (2.24 * math.exp(0.05 * mu_l) / (1.0 + 1.1 * 0.05 * mu_l)
           - 8.0 * 0.001 * mu_l**0.6 * (d_m / 0.015 - 1.0))

    # Коэффициент c2
    if mu_l <= 40.0:
        c2 = (1.0 + 0.11 * math.exp(0.05 * mu_l) / (1.0 + 1.1 * 0.05 * mu_l)
              - (0.1 - 2.52 * 0.001 * (mu_l - 1.0)) * (d_m / 0.015 - 1.0))
    else:
        c2 = 1.0 + 0.11 * math.exp(0.05 * mu_l) / (1.0 + 1.1 * 0.05 * mu_l)

    # Коэффициент трения Грона: f = 0.067 * (158/Re + 2*e/d)^0.2
    f_arg = 158.0 / n_re + 2.0 * e if n_re > 0 else 2.0 * e
    f = 0.067 * f_arg**0.2 if f_arg > 0 else 0.0

    # Удержание жидкости по Грону
    denom = c1 + c2 * n_fr**(-0.5) if n_fr > 0 else c1
    hl = lam_l / denom if denom > 0 else lam_l
    hl = max(0.0, min(1.0, hl))

    rho_s = rho_liq_kgm3 + delta_rho
    dpdl_g = c_p * rho_s * _G * sin_theta

    # Трение: по газовой и жидкостной компонентам скорости
    if hl > 0.0 and hl < 1.0:
        dpdl_f = c_p * f * (
            rho_liq_kgm3 * vsl**2 / (1.0 - hl)
            + rho_gas_kgm3 * vsg**2 / hl
        ) / (2.0 * d_m) if d_m > 0 else 0.0
    elif hl >= 1.0:
        dpdl_f = c_p * f * rho_liq_kgm3 * vsl**2 / (2.0 * d_m) if d_m > 0 else 0.0
    else:
        dpdl_f = c_p * f * rho_gas_kgm3 * vsg**2 / (2.0 * d_m) if d_m > 0 else 0.0

    return (
        dpdl_g * calibr_grav + dpdl_f * calibr_fric,
        dpdl_g * calibr_grav,
        dpdl_f * calibr_fric,
        0.0,
        vsl,
        vsg,
        hl,
        flow_pattern,
    )


def gron_gradient(
    d_m: float,
    theta_deg: float,
    eps_m: float,
    ql_rcm3day: float,
    qg_rcm3day: float,
    mu_liq_cp: float,
    mu_gas_cp: float,
    sigma_l_Nm: float,
    rho_liq_kgm3: float,
    rho_gas_kgm3: float,
    p_atma: float,
    calibr_grav: float = 1.0,
    calibr_fric: float = 1.0,
) -> tuple:
    """
    Градиент давления по корреляции Грона для двухфазного потока в трубе.

    :param d_m: внутренний диаметр трубы, м. Type: float
    :param theta_deg: угол наклона от горизонтали, градусы. Type: float
    :param eps_m: шероховатость стенки, м. Type: float
    :param ql_rcm3day: дебит жидкости в пластовых условиях, м3/сут. Type: float
    :param qg_rcm3day: дебит газа в пластовых условиях, м3/сут. Type: float
    :param mu_liq_cp: вязкость жидкости, сП. Type: float
    :param mu_gas_cp: вязкость газа, сП. Type: float
    :param sigma_l_Nm: поверхностное натяжение, Н/м. Type: float
    :param rho_liq_kgm3: плотность жидкости, кг/м3. Type: float
    :param rho_gas_kgm3: плотность газа, кг/м3. Type: float
    :param p_atma: давление, атм (не используется в корреляции). Type: float
    :param calibr_grav: коэффициент калибровки гравитации. Type: float
    :param calibr_fric: коэффициент калибровки трения. Type: float
    :return: (dpdl_total, dpdl_grav, dpdl_fric, dpdl_acc, vsl, vsg, hl, fpat). Type: tuple
    """
    return _calc_gron_gradient(
        d_m, theta_deg, eps_m,
        ql_rcm3day, qg_rcm3day,
        mu_liq_cp, mu_gas_cp, sigma_l_Nm,
        rho_liq_kgm3, rho_gas_kgm3,
        calibr_grav, calibr_fric,
    )
