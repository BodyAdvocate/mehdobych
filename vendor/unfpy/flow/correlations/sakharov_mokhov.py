"""Корреляция Сахарова-Мохова для двухфазного градиента давления."""

import math

from unfpy.core.numba_utils import njit
from unfpy.flow.friction import n_re_pipe

_PI = 3.141592653589793
_G = 9.81
_CONVERT_PA_ATMA = 9.869232667160129e-06
_CONVERT_SEC_DAY = 1.1574074074074073e-05


@njit
def _calc_sm_gradient(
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
    Внутренний JIT-расчёт градиента Сахарова-Мохова.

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
        dpdl_f = 0.0
        return (
            dpdl_g * calibr_grav + dpdl_f * calibr_fric,
            dpdl_g * calibr_grav,
            dpdl_f * calibr_fric,
            0.0,
            vsl,
            vsg,
            lam_l,
            float(0),
        )

    lam_l = ql_rcm3day / q_total
    vm = vsl + vsg
    e = eps_m / d_m if d_m > 0 else 0.0

    rho_n = rho_liq_kgm3 * lam_l + rho_gas_kgm3 * (1.0 - lam_l)
    mu_n = mu_liq_cp * lam_l + mu_gas_cp * (1.0 - lam_l)
    n_re = n_re_pipe(rho_n, vm, d_m, mu_n)
    n_fr = vm**2 / (_G * d_m) if d_m > 0 else 0.0

    delta_rho = rho_liq_kgm3 - rho_gas_kgm3
    # Weber-like number: sigma / (delta_rho * d^2 * g)
    we = sigma_l_Nm / (delta_rho * d_m**2 * _G) if (delta_rho > 0 and d_m > 0) else 1.0
    # Kutateladze-like parameter
    ku_arg = (rho_liq_kgm3**2 / delta_rho**2 * n_fr**2 / we) if we > 0 else 0.0
    ku = ku_arg**0.25 if ku_arg > 0 else 0.0

    # Mokhov friction factor
    f_mohov = (
        (
            (0.13 * ku + 1.0) / (1.13 * ku + 1.0) * delta_rho / rho_liq_kgm3 * 2.0 * (1.0 - lam_l) / n_fr * sin_theta
            + 0.11 * (68.0 / n_re + e) ** 0.25
        )
        if n_fr > 0 and n_re > 0
        else 0.0
    )

    dpdl_g = c_p * rho_n * _G * sin_theta
    dpdl_f = c_p * f_mohov * rho_n * vm**2 / (2.0 * d_m) if d_m > 0 else 0.0

    return (
        dpdl_g * calibr_grav + dpdl_f * calibr_fric,
        dpdl_g * calibr_grav,
        dpdl_f * calibr_fric,
        0.0,
        vsl,
        vsg,
        lam_l,
        float(0),
    )


def sakharov_mokhov_gradient(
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
    Градиент давления Сахарова-Мохова для двухфазного потока в трубе.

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
    return _calc_sm_gradient(
        d_m,
        theta_deg,
        eps_m,
        ql_rcm3day,
        qg_rcm3day,
        mu_liq_cp,
        mu_gas_cp,
        sigma_l_Nm,
        rho_liq_kgm3,
        rho_gas_kgm3,
        calibr_grav,
        calibr_fric,
    )
