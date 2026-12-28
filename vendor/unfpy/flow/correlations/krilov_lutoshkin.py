"""Корреляция Крылова-Лутошкина для двухфазного градиента давления в трубе."""

import math

from unfpy.core.numba_utils import njit

_PI = 3.141592653589793
_G = 9.81
_CONVERT_PA_ATMA = 9.869232667160129e-06
_CONVERT_SEC_DAY = 1.1574074074074073e-05


@njit
def _k_diameter(d_m: float) -> float:
    """
    Коэффициент k в зависимости от диаметра трубы (эмпирическая таблица).

    :param d_m: внутренний диаметр, м. Type: float
    :return: коэффициент k. Type: float
    """
    if 0.035 < d_m < 0.04:
        return 1.06
    if 0.048 < d_m < 0.053:
        return 0.87
    if 0.059 < d_m < 0.068:
        return 0.73
    if 0.073 < d_m < 0.0792:
        return 0.65
    # Интерполяция для промежуточных диаметров — среднее значение
    return 0.8


@njit
def _calc_kl_gradient(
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
    Внутренний JIT-расчёт градиента Крылова-Лутошкина.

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
    rho_n = rho_liq_kgm3 * lam_l + rho_gas_kgm3 * (1.0 - lam_l)

    # Критическая скорость газа для определения режима
    q_l = ql_rcm3day
    q_g = qg_rcm3day
    v_g_crit = 1.75 * d_m**2.5 + 1.25 * q_l

    # sigma_o/sigma_w ~ 1.0 (в RC интерфейсе используем единое sigma)
    sigma_ratio_cbrt = 1.0

    if q_g < v_g_crit:
        # Пузырьковый режим
        flow_pattern = 1.0
        denom = q_g + q_l + 0.233 * d_m**2 * sigma_ratio_cbrt
        h_g = q_g / denom if denom > 0 else 0.0
    else:
        # Пробковый режим
        flow_pattern = 2.0
        d_qg = d_m * q_g**0.5
        denom = d_qg + 0.6023 * q_l + 0.0942 * d_m**1.5 * sigma_ratio_cbrt
        h_g = d_qg / denom if denom > 0 else 0.0

    h_g = max(0.0, min(1.0, h_g))
    hl = 1.0 - h_g

    rho_s = rho_gas_kgm3 * h_g + rho_liq_kgm3 * (1.0 - h_g)
    dpdl_g = c_p * rho_s * _G * sin_theta

    # Коэффициенты трения газа и жидкости
    k = _k_diameter(d_m)

    # dpdl_f по Крылову-Лутошкину (VBA, единицы СИ, q в м3/сут)
    term_g = 9.07e-9 * q_g**2 / d_m**5.33 if d_m > 0 else 0.0
    term_l = 7.95e-6 * q_l**1.75 * mu_liq_cp**0.25 / d_m**4.75 if d_m > 0 else 0.0
    q_gl = q_g * q_l * 1e6
    term_gl = 1.08e-7 * q_l**(1.0 / 3.0) * mu_liq_cp**0.025 * q_gl**k / d_m**3 if d_m > 0 and q_gl > 0 else 0.0
    dpdl_f = c_p * (term_g + term_l + term_gl)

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


def krilov_lutoshkin_gradient(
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
    Градиент давления по корреляции Крылова-Лутошкина для двухфазного потока.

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
    return _calc_kl_gradient(
        d_m, theta_deg, eps_m,
        ql_rcm3day, qg_rcm3day,
        mu_liq_cp, mu_gas_cp, sigma_l_Nm,
        rho_liq_kgm3, rho_gas_kgm3,
        calibr_grav, calibr_fric,
    )
