"""Gray Modified two-phase flow pressure gradient correlation."""

import math

from unfpy.core.numba_utils import njit
from unfpy.flow.friction import friction_factor, n_re_pipe

_PI = 3.141592653589793
_G = 9.81
_CONVERT_PA_ATMA = 9.869232667160129e-06
_CONVERT_SEC_DAY = 1.1574074074074073e-05


@njit
def _gray_gradient_jit(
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
    JIT-ядро градиента давления Gray Modified.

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
    :param p_atma: давление, атма. Type: float
    :param calibr_grav: коэффициент калибровки гравитационной составляющей. Type: float
    :param calibr_fric: коэффициент калибровки фрикционной составляющей. Type: float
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

    if vm == 0.0:
        h_l = 1.0
        f = 0.0
    else:
        r = vsl / vsg if vsg > 0 else 1000.0

        e1 = 28.5 * sigma_l_Nm / (rho_n * vm**2)
        if r >= 0.007:
            e = e1
        else:
            e = eps_m + r * (e1 - eps_m) / 0.007

        nv = rho_n**2 * vm**4 / (_G * sigma_l_Nm * (rho_liq_kgm3 - rho_gas_kgm3))
        nd = _G * (rho_liq_kgm3 - rho_gas_kgm3) * d_m**2 / sigma_l_Nm
        b = 0.0814 * (1.0 - 0.0554 * math.log(1.0 + 730.0 * r / (r + 1.0)))
        h_l = (r + math.exp(-2.314 * (nv * (1.0 + 250.0 / nd)) ** b)) / (r + 1.0)
        h_l = max(0.0, min(1.0, h_l))

        roughness_d = e / d_m
        f_n = friction_factor(n_re, roughness_d)

        y = max(lam_l / h_l**2, 1e-6) if h_l > 0 else 1e-6
        if 1.0 < y < 1.2:
            s = math.log(2.2 * y - 1.2)
        else:
            ln_y = max(math.log(y), 1e-6)
            s = ln_y / (-0.0523 + 3.182 * ln_y - 0.8725 * ln_y**2 + 0.01853 * ln_y**4)
        f = f_n * math.exp(s)

    rho_s = rho_liq_kgm3 * h_l + rho_gas_kgm3 * (1.0 - h_l)
    dpdl_g = c_p * rho_s * _G * math.sin(math.radians(theta_deg))
    dpdl_f = c_p * f * rho_n * vm**2 / (2.0 * d_m) if d_m > 0 else 0.0

    return (
        dpdl_g * calibr_grav + dpdl_f * calibr_fric,
        dpdl_g * calibr_grav,
        dpdl_f * calibr_fric,
        0.0,
        vsl,
        vsg,
        h_l,
        0.0,
    )


def gray_gradient(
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
    Градиент давления Gray Modified для двухфазного потока в трубе.

    Портировано из unf_GrayModifiedGradient (u7_Multiphase_PVT.txt v7.58).
    Удержание жидкости по Gray (1974) с модифицированной эффективной шероховатостью.
    Трение через фактор Муди с S-коррекцией (аналог Beggs-Brill).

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
    :param calibr_grav: коэффициент калибровки гравитационной составляющей. Type: float
    :param calibr_fric: коэффициент калибровки фрикционной составляющей. Type: float
    :return: (dpdl_total, dpdl_grav, dpdl_fric, dpdl_acc, vsl, vsg, hl, fpat), градиенты в атм/м. Type: tuple
    """
    return _gray_gradient_jit(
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
