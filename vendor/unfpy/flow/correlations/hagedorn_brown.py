"""Hagedorn-Brown Modified two-phase flow pressure gradient."""

import math

from unfpy.core.numba_utils import njit
from unfpy.flow.friction import friction_factor, n_re_pipe

_PI = 3.141592653589793
_G = 9.81
_CONVERT_PA_ATMA = 9.869232667160129e-06
_CONVERT_SEC_DAY = 1.1574074074074073e-05
_CONVERT_CP_PASEC = 0.001
_CONVERT_M_FT = 3.280839895013123

# Коэффициенты полиномиального фита Hl/phi (VBA lines 3285-3295)
_B0, _B1, _B2, _B3, _B4 = -0.1030658, 0.617774, -0.632946, 0.29598, -0.0401
_C0, _C1, _C2, _C3, _C4 = 0.9116257, -4.821756, 1232.25, -22253.58, 116174.3

# 0.8 ft/s скорость всплытия пузыря → м/с
_VS_BUBBLE_M = 0.24384


@njit
def _hagedorn_brown_jit(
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
    calibr_grav: float,
    calibr_fric: float,
) -> tuple:
    """
    Вычислительное ядро Hagedorn-Brown Modified — @njit совместимо.

    Портировано из unf_HagedornandBrawnmodified (u7_Multiphase_PVT.txt v7.58).
    Использует безразмерные группы Данс-Роса для holdup вне туманного режима;
    модель скорости всплытия пузыря для туманного режима.
    Трение через Муди для смеси без скольжения; член трения использует rho_n^2/rho_tp.

    :param d_m: внутренний диаметр трубы, м. Type: float
    :param theta_deg: угол наклона от горизонтали, градусы. Type: float
    :param eps_m: шероховатость стенки, м. Type: float
    :param ql_rcm3day: дебит жидкости в пластовых условиях, м3/сут. Type: float
    :param qg_rcm3day: дебит газа в пластовых условиях, м3/сут. Type: float
    :param mu_liq_cp: вязкость жидкости, сП. Type: float
    :param mu_gas_cp: вязкость газа, сП. Type: float
    :param sigma_l_Nm: поверхностное натяжение жидкость-газ, Н/м. Type: float
    :param rho_liq_kgm3: плотность жидкости, кг/м3. Type: float
    :param rho_gas_kgm3: плотность газа, кг/м3. Type: float
    :param p_atma: давление, атм (используется в комплексе H-B). Type: float
    :param calibr_grav: коэффициент калибровки гравитации. Type: float
    :param calibr_fric: коэффициент калибровки трения. Type: float
    :return: (dpdl_total, dpdl_grav, dpdl_fric, dpdl_acc, vsl, vsg, hl, fpat). Type: tuple
    """
    c_p = _CONVERT_PA_ATMA
    area = _PI * d_m**2 / 4.0
    q_total = ql_rcm3day + qg_rcm3day

    lam_l = ql_rcm3day / q_total if q_total > 0 else 1.0
    vsl = _CONVERT_SEC_DAY * ql_rcm3day / area if area > 0 else 0.0
    vsg = _CONVERT_SEC_DAY * qg_rcm3day / area if area > 0 else 0.0
    vm = vsl + vsg

    rho_n = rho_liq_kgm3 * lam_l + rho_gas_kgm3 * (1.0 - lam_l)
    mu_n = mu_liq_cp * lam_l + mu_gas_cp * (1.0 - lam_l)
    n_re = n_re_pipe(rho_n, vm, d_m, mu_n)
    roughness_d = eps_m / d_m if d_m > 0 else 0.0

    if vm > 0.0:
        # Критерий туманного режима (VBA line 3309): a в единицах ft/s
        a = 1.071 - (0.2218 * (vm * _CONVERT_M_FT) ** 2) / (d_m * _CONVERT_M_FT)
        a = max(a, 0.13)
        b_frac = vsg / vm

        if b_frac >= a:
            # Не туманный: корреляция H-B через безразмерные группы Данс-Роса
            n_lv = vsl * (rho_liq_kgm3 / (_G * sigma_l_Nm)) ** 0.25
            n_gv = vsg * (rho_liq_kgm3 / (_G * sigma_l_Nm)) ** 0.25
            n_d = d_m * (rho_liq_kgm3 * _G / sigma_l_Nm) ** 0.5
            n_l = mu_liq_cp * _CONVERT_CP_PASEC * (_G / (rho_liq_kgm3 * sigma_l_Nm**3)) ** 0.25

            # Поправочный коэффициент из кривой n_l (VBA line 3317)
            n_lc = -0.0259 * n_l**4 + 0.1011 * n_l**3 - 0.1272 * n_l**2 + 0.0619 * n_l + 0.0018

            # Комплекс безразмерного holdup H-B (VBA line 3318)
            hb_complex = (n_lv / max(n_gv**0.575, 1e-10)) * (n_lc / max(n_d, 1e-10)) * p_atma**0.1

            # Защита от log10(0) при нулевом дебите жидкости (n_lv = 0)
            x = math.log10(max(hb_complex, 1e-10)) + 6.0
            hl_phi = _B0 + _B1 * x + _B2 * x**2 + _B3 * x**3 + _B4 * x**4

            # Вторичная поправка phi (VBA line 3320-3321)
            b_phi = (n_gv * n_l**0.38) / max(n_d**2.14, 1e-10)
            phi = _C0 + _C1 * b_phi + _C2 * b_phi**2 + _C3 * b_phi**3 + _C4 * b_phi**4

            h_l = hl_phi * phi
            h_l = max(h_l, lam_l)
        else:
            # Туманный (пробка/пузырь): модель скорости всплытия пузыря (VBA line 3332)
            disc = max((1.0 + vm / _VS_BUBBLE_M) ** 2 - 4.0 * (vsg / _VS_BUBBLE_M), 0.0)
            h_l = 1.0 - 0.5 * (1.0 + vm / _VS_BUBBLE_M - math.sqrt(disc))

        h_l = max(0.0, min(1.0, h_l))

        rho_tp = rho_liq_kgm3 * h_l + rho_gas_kgm3 * (1.0 - h_l)
        f = friction_factor(n_re, roughness_d)

        dpdl_g = c_p * rho_tp * _G * math.sin(math.radians(theta_deg))
        # H-B трение: использует rho_n^2 / rho_tp (VBA line 3344)
        dpdl_f = c_p * f * rho_n**2 * vm**2 / (2.0 * d_m * rho_tp) if d_m > 0 and rho_tp > 0 else 0.0
    else:
        h_l = lam_l
        rho_tp = rho_n
        f = 0.0
        dpdl_g = c_p * rho_tp * _G * math.sin(math.radians(theta_deg))
        dpdl_f = 0.0

    return (
        dpdl_g * calibr_grav + dpdl_f * calibr_fric,
        dpdl_g * calibr_grav,
        dpdl_f * calibr_fric,
        0.0,
        vsl,
        vsg,
        h_l,
        float(0),
    )


def hagedorn_brown_gradient(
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
    Градиент давления Hagedorn-Brown Modified для двухфазного потока в трубе.

    Публичная обёртка над @njit ядром. Результаты в атм/м.

    :param d_m: внутренний диаметр трубы, м. Type: float
    :param theta_deg: угол наклона от горизонтали, градусы. Type: float
    :param eps_m: шероховатость стенки, м. Type: float
    :param ql_rcm3day: дебит жидкости в пластовых условиях, м3/сут. Type: float
    :param qg_rcm3day: дебит газа в пластовых условиях, м3/сут. Type: float
    :param mu_liq_cp: вязкость жидкости, сП. Type: float
    :param mu_gas_cp: вязкость газа, сП. Type: float
    :param sigma_l_Nm: поверхностное натяжение жидкость-газ, Н/м. Type: float
    :param rho_liq_kgm3: плотность жидкости, кг/м3. Type: float
    :param rho_gas_kgm3: плотность газа, кг/м3. Type: float
    :param p_atma: давление, атм. Type: float
    :param calibr_grav: коэффициент калибровки гравитации. Type: float
    :param calibr_fric: коэффициент калибровки трения. Type: float
    :return: (dpdl_total, dpdl_grav, dpdl_fric, dpdl_acc, vsl, vsg, hl, fpat). Градиенты в атм/м. Type: tuple
    """
    return _hagedorn_brown_jit(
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
        p_atma,
        calibr_grav,
        calibr_fric,
    )
