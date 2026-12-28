"""Корреляция Beggs-Brill для двухфазного потока в трубе."""

import math

from unfpy.core.numba_utils import njit
from unfpy.flow.friction import friction_factor, n_re_pipe

_PI = 3.141592653589793
_G = 9.81
_CONVERT_PA_ATMA = 9.869232667160129e-06
_CONVERT_SEC_DAY = 1.1574074074074073e-05

# Коэффициенты удержания [расслоенный, перемежающийся, распределённый]
_A = (0.98, 0.845, 1.065)
_B = (0.4846, 0.5351, 0.5824)
_C = (0.0868, 0.0173, 0.0609)
_E = (0.011, 2.96, 1.0)
_F = (-3.768, 0.305, 0.0)
_GC = (3.539, -0.4473, 0.0)
_H = (-1.614, 0.0978, 0.0)

_FP_SEG = 0
_FP_INT = 1
_FP_DIST = 2
_FP_TRANS = 3


@njit
def _holdup_base(fp: int, lam_l: float, n_fr: float, n_lv: float, theta_deg: float, payne: bool = False) -> float:
    """
    Жидкостное удержание для одного режима потока с поправкой на наклон.

    :param fp: индекс режима (0-расслоенный, 1-перемежающийся, 2-распределённый). Type: int
    :param lam_l: безотрывное удержание жидкости. Type: float
    :param n_fr: число Фруда. Type: float
    :param n_lv: скоростное число жидкости. Type: float
    :param theta_deg: угол наклона, градусы. Type: float
    :param payne: применить поправку Пейна. Type: bool
    :return: доля удержания жидкости. Type: float
    """
    hl0 = _A[fp] * lam_l ** _B[fp] / n_fr ** _C[fp]
    cc_arg = _E[fp] * lam_l ** _F[fp] * n_lv ** _GC[fp] * n_fr ** _H[fp]
    cc = max(0.0, (1.0 - lam_l) * math.log(max(cc_arg, 1e-10)))
    theta_r = math.radians(theta_deg)
    psi = 1.0 + cc * (math.sin(1.8 * theta_r) - 0.333 * math.sin(1.8 * theta_r) ** 3)
    if payne:
        factor = 0.924 if theta_deg > 0 else 0.685
        hl = max(min(1.0, factor * hl0 * psi), lam_l)
    else:
        hl = max(min(1.0, hl0 * psi), lam_l)
    return hl


@njit
def _flow_pattern(lam_l: float, n_fr: float) -> int:
    """
    Определение режима потока по Beggs-Brill.

    :param lam_l: безотрывное удержание жидкости. Type: float
    :param n_fr: число Фруда. Type: float
    :return: индекс режима потока (0-3). Type: int
    """
    if n_fr >= 316.0 * lam_l**0.302 or n_fr >= 0.5 * lam_l**-6.738:
        return _FP_DIST
    if n_fr <= 0.000925 * lam_l**-2.468:
        return _FP_SEG
    if n_fr <= 0.1 * lam_l**-1.452:
        return _FP_TRANS
    return _FP_INT


@njit
def _beggs_brill_core(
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
    Ядро расчёта градиента давления Beggs-Brill (JIT-компилируемое).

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
    :param calibr_grav: коэффициент калибровки гравитации. Type: float
    :param calibr_fric: коэффициент калибровки трения. Type: float
    :return: (dpdl_total, dpdl_grav, dpdl_fric, dpdl_acc, vsl, vsg, hl, fpat). Type: tuple
    """
    area = _PI * d_m**2 / 4.0
    roughness_d = eps_m / d_m if d_m > 0 else 0.0
    c_p = _CONVERT_PA_ATMA

    q_total = ql_rcm3day + qg_rcm3day

    if ql_rcm3day == 0.0 or q_total == 0.0:
        vsl = 0.0
        vsg = _CONVERT_SEC_DAY * qg_rcm3day / area if area > 0 else 0.0
        hl = 1.0 if q_total == 0.0 else 0.0
        lam_l = 1.0 if q_total == 0.0 else 0.0
        rho_s = rho_liq_kgm3 * hl + rho_gas_kgm3 * (1.0 - hl)
        rho_n = rho_liq_kgm3 * lam_l + rho_gas_kgm3 * (1.0 - lam_l)
        dpdl_g = c_p * rho_s * _G * math.sin(math.radians(theta_deg))
        n_re = n_re_pipe(rho_n, vsg, d_m, mu_gas_cp)
        fn = friction_factor(n_re, roughness_d)
        dpdl_f = c_p * fn * rho_n * vsg**2 / (2.0 * d_m) if d_m > 0 else 0.0
        return (
            dpdl_g * calibr_grav + dpdl_f * calibr_fric,
            dpdl_g * calibr_grav,
            dpdl_f * calibr_fric,
            0.0,
            vsl,
            vsg,
            hl,
            float(0),
        )

    lam_l = ql_rcm3day / q_total
    vsl = _CONVERT_SEC_DAY * ql_rcm3day / area
    vsg = _CONVERT_SEC_DAY * qg_rcm3day / area
    vm = vsl + vsg

    rho_n = rho_liq_kgm3 * lam_l + rho_gas_kgm3 * (1.0 - lam_l)
    mu_n = mu_liq_cp * lam_l + mu_gas_cp * (1.0 - lam_l)

    n_re = n_re_pipe(rho_n, vm, d_m, mu_n)
    n_fr = vm**2 / (_G * d_m)
    n_lv = vsl * (rho_liq_kgm3 / (_G * sigma_l_Nm)) ** 0.25

    fp = _flow_pattern(lam_l, n_fr)

    if fp == _FP_TRANS:
        l2 = 0.000925 * lam_l**-2.468
        l3 = 0.1 * lam_l**-1.452
        aa = (l3 - n_fr) / (l3 - l2)
        hl = aa * _holdup_base(_FP_SEG, lam_l, n_fr, n_lv, theta_deg) + (1.0 - aa) * _holdup_base(
            _FP_INT, lam_l, n_fr, n_lv, theta_deg
        )
    else:
        hl = _holdup_base(fp, lam_l, n_fr, n_lv, theta_deg)

    # S-фактор двухфазного трения Beggs-Brill
    fn = friction_factor(n_re, roughness_d)
    y = max(lam_l / hl**2, 1e-6)
    fy = max(math.log(y), 1e-6)
    if 1.0 < y < 1.2:
        s = math.log(2.2 * y - 1.2)
    else:
        s = fy / (-0.0523 + 3.182 * fy - 0.8725 * fy**2 + 0.01853 * fy**4)
    f = fn * math.exp(s)

    rho_s = rho_liq_kgm3 * hl + rho_gas_kgm3 * (1.0 - hl)
    dpdl_g = c_p * rho_s * _G * math.sin(math.radians(theta_deg))
    dpdl_f = c_p * f * rho_n * vm**2 / (2.0 * d_m)

    return (
        dpdl_g * calibr_grav + dpdl_f * calibr_fric,
        dpdl_g * calibr_grav,
        dpdl_f * calibr_fric,
        0.0,
        vsl,
        vsg,
        hl,
        float(fp),
    )


def beggs_brill_gradient(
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
    Градиент давления Beggs-Brill для двухфазного потока в трубе.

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
    :param p_atma: давление, атма (не используется, для совместимости интерфейса). Type: float
    :param calibr_grav: коэффициент калибровки гравитации. Type: float
    :param calibr_fric: коэффициент калибровки трения. Type: float
    :return: (dpdl_total, dpdl_grav, dpdl_fric, dpdl_acc, vsl, vsg, hl, fpat), градиенты в атм/м. Type: tuple
    """
    return _beggs_brill_core(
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
