"""Однофазный газовый градиент давления (из VBA unf_GasGradient)."""

import math

from unfpy.core.numba_utils import njit
from unfpy.flow.friction import friction_factor, n_re_pipe

_PI = math.pi
_G = 9.81
_CONVERT_PA_ATMA = 9.869232667160129e-06
_CONVERT_SEC_DAY = 1.1574074074074073e-05


@njit
def _gas_gradient_jit(
    d_m: float,
    theta_deg: float,
    eps_m: float,
    qg_rcm3day: float,
    mu_gas_cp: float,
    rho_gas_kgm3: float,
    calibr_grav: float,
    calibr_fric: float,
) -> tuple:
    """
    Вычислительное ядро газового градиента — @njit совместимо.

    :param d_m: внутренний диаметр трубы, м. Type: float
    :param theta_deg: угол наклона от горизонтали, градусы. Type: float
    :param eps_m: шероховатость стенки, м. Type: float
    :param qg_rcm3day: дебит газа в пластовых условиях, м3/сут. Type: float
    :param mu_gas_cp: вязкость газа, сП. Type: float
    :param rho_gas_kgm3: плотность газа, кг/м3. Type: float
    :param calibr_grav: коэффициент калибровки гравитации. Type: float
    :param calibr_fric: коэффициент калибровки трения. Type: float
    :return: (dpdl_total, dpdl_grav, dpdl_fric, dpdl_acc, vsl, vsg, hl, fpat). Type: tuple
    """
    area = _PI * d_m**2 / 4.0
    vsg = _CONVERT_SEC_DAY * qg_rcm3day / area if area > 0 else 0.0

    n_re = n_re_pipe(rho_gas_kgm3, vsg, d_m, mu_gas_cp)
    roughness_d = eps_m / d_m if d_m > 0 else 0.0
    f_n = friction_factor(n_re, roughness_d)

    c = _CONVERT_PA_ATMA
    dpdl_g = c * rho_gas_kgm3 * _G * math.sin(math.radians(theta_deg))
    dpdl_f = c * f_n * rho_gas_kgm3 * vsg**2 / (2.0 * d_m) if d_m > 0 else 0.0

    return (
        dpdl_g * calibr_grav + dpdl_f * calibr_fric,
        dpdl_g * calibr_grav,
        dpdl_f * calibr_fric,
        0.0,
        0.0,
        vsg,
        0.0,
        float(101),  # fpat = gas
    )


def gas_gradient(
    d_m: float,
    theta_deg: float,
    eps_m: float,
    qg_rcm3day: float,
    mu_gas_cp: float,
    rho_gas_kgm3: float,
    p_atma: float,
    calibr_grav: float = 1.0,
    calibr_fric: float = 1.0,
) -> tuple:
    """
    Однофазный газовый градиент давления для газлифтных и затрубных расчётов.

    :param d_m: внутренний диаметр трубы, м. Type: float
    :param theta_deg: угол наклона от горизонтали, градусы. Type: float
    :param eps_m: шероховатость стенки, м. Type: float
    :param qg_rcm3day: дебит газа в пластовых условиях, м3/сут. Type: float
    :param mu_gas_cp: вязкость газа, сП. Type: float
    :param rho_gas_kgm3: плотность газа, кг/м3. Type: float
    :param p_atma: давление, атм (не используется, сохранён для совместимости интерфейса). Type: float
    :param calibr_grav: коэффициент калибровки гравитации. Type: float
    :param calibr_fric: коэффициент калибровки трения. Type: float
    :return: (dpdl_total, dpdl_grav, dpdl_fric, dpdl_acc, vsl, vsg, hl, fpat)
             градиенты в атм/м. Type: tuple
    """
    return _gas_gradient_jit(d_m, theta_deg, eps_m, qg_rcm3day, mu_gas_cp, rho_gas_kgm3, calibr_grav, calibr_fric)
