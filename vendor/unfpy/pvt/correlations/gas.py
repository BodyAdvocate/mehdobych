"""Gas PVT correlations: z-factor, FVF, viscosity, derivatives, heat capacity, gradient."""

import math

from unfpy.core.numba_utils import njit

# Universal gas constant J/(mol·K), air molar mass kg/mol
_R = 8.31
_M_AIR = 0.029


@njit
def pseudo_pressure_Standing_MPa(gamma_gas: float) -> float:
    """
    Pseudocritical pressure by Standing correlation.

    :param gamma_gas: Gas specific gravity (air=1). Type: float
    :return: Pseudocritical pressure in MPa. Type: float
    """
    return 4.6 + 0.1 * gamma_gas - 0.258 * gamma_gas**2


@njit
def pseudo_temperature_Standing_K(gamma_gas: float) -> float:
    """
    Pseudocritical temperature by Standing correlation.

    :param gamma_gas: Gas specific gravity (air=1). Type: float
    :return: Pseudocritical temperature in K. Type: float
    """
    return 93.3 + 180 * gamma_gas - 6.94 * gamma_gas**2


@njit
def pseudo_pressure_MPa(gamma_gas: float) -> float:
    """
    Simplified pseudocritical pressure.

    :param gamma_gas: Gas specific gravity (air=1). Type: float
    :return: Pseudocritical pressure in MPa. Type: float
    """
    return 4.9 - 0.4 * gamma_gas


@njit
def pseudo_temperature_K(gamma_gas: float) -> float:
    """
    Simplified pseudocritical temperature.

    :param gamma_gas: Gas specific gravity (air=1). Type: float
    :return: Pseudocritical temperature in K. Type: float
    """
    return 95 + 171 * gamma_gas


@njit
def z_factor_BB(Tpr: float, Ppr: float) -> float:
    """
    Simple explicit z-factor (Brill-Beggs correlation).

    :param Tpr: Pseudo-reduced temperature. Type: float
    :param Ppr: Pseudo-reduced pressure. Type: float
    :return: Z-factor (dimensionless). Type: float
    """
    a = 1.39 * (Tpr - 0.92) ** 0.5 - 0.36 * Tpr - 0.101
    b = (
        Ppr * (0.62 - 0.23 * Tpr)
        + Ppr**2 * (0.006 / (Tpr - 0.86) - 0.037)
        + 0.32 * Ppr**6 / math.exp(20.723 * (Tpr - 1))
    )
    # log10 via natural log
    c = 0.132 - 0.32 * math.log(Tpr) / math.log(10)
    d = math.exp(0.715 - 1.128 * Tpr + 0.42 * Tpr**2)
    return a + (1 - a) * math.exp(-b) + c * Ppr**d


@njit
def _dranchuk_residual(Tpr: float, Ppr: float, z: float) -> float:
    """
    Dranchuk-Abou-Kassem equation residual (= 0 when z is correct).

    :param Tpr: Pseudo-reduced temperature. Type: float
    :param Ppr: Pseudo-reduced pressure. Type: float
    :param z: Trial z-factor. Type: float
    :return: Residual value. Type: float
    """
    a1, a2, a3, a4, a5 = 0.3265, -1.07, -0.5339, 0.01569, -0.05165
    a6, a7, a8, a9 = 0.5475, -0.7361, 0.1844, 0.1056
    a10, a11 = 0.6134, 0.721
    rho_r = 0.27 * Ppr / (z * Tpr)
    return (
        -z
        + (a1 + a2 / Tpr + a3 / Tpr**3 + a4 / Tpr**4 + a5 / Tpr**5) * rho_r
        + (a6 + a7 / Tpr + a8 / Tpr**2) * rho_r**2
        - a9 * (a7 / Tpr + a8 / Tpr**2) * rho_r**5
        + a10 * (1 + a11 * rho_r**2) * rho_r**2 / Tpr**3 * math.exp(-a11 * rho_r**2)
        + 1.0
    )


@njit
def z_factor_Dranchuk(Tpr: float, Ppr: float) -> float:
    """
    Dranchuk-Abou-Kassem z-factor solved by bisection.

    :param Tpr: Pseudo-reduced temperature. Type: float
    :param Ppr: Pseudo-reduced pressure. Type: float
    :return: Z-factor (dimensionless). Type: float
    """
    z_low, z_hi = 0.1, 5.0
    z_mid = 0.5 * (z_low + z_hi)
    for _ in range(200):
        z_mid = 0.5 * (z_low + z_hi)
        if _dranchuk_residual(Tpr, Ppr, z_low) * _dranchuk_residual(Tpr, Ppr, z_mid) < 0:
            z_hi = z_mid
        else:
            z_low = z_mid
        if abs(z_low - z_hi) < 1e-6:
            break
    # fallback to BB if solution diverged
    if z_mid > 4.99:
        return z_factor_BB(Tpr, Ppr)
    return z_mid


@njit
def z_factor_Kareem(Tpr: float, Ppr: float) -> float:
    """
    Kareem 2016 explicit z-factor correlation.

    :param Tpr: Pseudo-reduced temperature. Type: float
    :param Ppr: Pseudo-reduced pressure. Type: float
    :return: Z-factor (dimensionless). Type: float
    :raises: Reference: Kareem et al. 2016, J Petrol Explor Prod Technol 6:481-492
    """
    a = (
        0.0,  # index 0 unused (1-based in VBA)
        0.317842,
        0.382216,
        -7.768354,
        14.290531,
        0.000002,
        -0.004693,
        0.096254,
        0.16672,
        0.96691,
        0.063069,
        -1.966847,
        21.0581,
        -27.0246,
        16.23,
        207.783,
        -488.161,
        176.29,
        1.88453,
        3.05921,
    )

    t = 1.0 / Tpr
    t2 = t**2
    t3 = t**3

    AA = (a[1] * t * math.exp(a[2] * (1 - t) ** 2) * Ppr) ** 2
    bb = a[3] * t + a[4] * t2 + a[5] * t**6 * Ppr**6
    CC = a[9] + a[8] * t * Ppr + a[7] * t2 * Ppr**2 + a[6] * t3 * Ppr**3
    dd = a[10] * t * math.exp(a[11] * (1 - t) ** 2)
    EE = a[12] * t + a[13] * t2 + a[14] * t3
    FF = a[15] * t + a[16] * t2 + a[17] * t3
    gg = a[18] + a[19] * t

    DPpr = dd * Ppr
    y = DPpr / ((1 + AA) / CC - AA * bb / CC**3)
    y2 = y**2

    z = DPpr * (1 + y + y2 - y**3) / (DPpr + EE * y2 - FF * y**gg) / (1 - y) ** 3
    return z


@njit
def z_gas(t_K: float, p_MPa: float, gamma_gas: float, z_cor: int = 2) -> float:
    """
    Z-factor dispatcher for gas.

    :param t_K: Temperature in Kelvin. Type: float
    :param p_MPa: Pressure in MPa. Type: float
    :param gamma_gas: Gas specific gravity (air=1). Type: float
    :param z_cor: Correlation selector: 1=Dranchuk, 2=Kareem (default), else=BB. Type: int
    :return: Z-factor (dimensionless). Type: float
    """
    if z_cor == 1:
        T_pc = pseudo_temperature_Standing_K(gamma_gas)
        p_pc = pseudo_pressure_Standing_MPa(gamma_gas)
        return z_factor_Dranchuk(t_K / T_pc, p_MPa / p_pc)
    elif z_cor == 2:
        T_pc = pseudo_temperature_Standing_K(gamma_gas)
        p_pc = pseudo_pressure_Standing_MPa(gamma_gas)
        return z_factor_Kareem(t_K / T_pc, p_MPa / p_pc)
    else:
        T_pc = pseudo_temperature_K(gamma_gas)
        p_pc = pseudo_pressure_MPa(gamma_gas)
        return z_factor_BB(t_K / T_pc, p_MPa / p_pc)


@njit
def b_gas_m3m3(t_K: float, p_MPa: float, z: float) -> float:
    """
    Gas formation volume factor.

    :param t_K: Temperature in Kelvin. Type: float
    :param p_MPa: Pressure in MPa. Type: float
    :param z: Z-factor (dimensionless). Type: float
    :return: Gas FVF in m3/m3. Type: float
    """
    return 0.00034722 * t_K * z / p_MPa


@njit
def mu_gas_cP(t_K: float, p_MPa: float, z: float, gamma_gas: float) -> float:
    """
    Gas viscosity by Lee-Gonzalez 1966 correlation.

    :param t_K: Temperature in Kelvin. Type: float
    :param p_MPa: Pressure in MPa. Type: float
    :param z: Z-factor (dimensionless). Type: float
    :param gamma_gas: Gas specific gravity (air=1). Type: float
    :return: Gas viscosity in cP. Type: float
    """
    r = 1.8 * t_K
    mwg = 28.966 * gamma_gas
    # gas density in g/cm3
    gd = p_MPa * mwg / (z * t_K * 8.31)
    a = (9.379 + 0.01607 * mwg) * r**1.5 / (209.2 + 19.26 * mwg + r)
    b = 3.448 + 986.4 / r + 0.01009 * mwg
    c = 2.447 - 0.2224 * b
    return 0.0001 * a * math.exp(b * gd**c)


@njit
def dz_dt(t_K: float, p_MPa: float, gamma_gas: float, z_cor: int = 2) -> float:
    """
    Numerical derivative dZ/dT by forward difference (dT=0.1 K).

    :param t_K: Temperature in Kelvin. Type: float
    :param p_MPa: Pressure in MPa. Type: float
    :param gamma_gas: Gas specific gravity (air=1). Type: float
    :param z_cor: Z-factor correlation selector. Type: int
    :return: dZ/dT in 1/K. Type: float
    """
    dtz = 0.1
    z1 = z_gas(t_K, p_MPa, gamma_gas, z_cor)
    z2 = z_gas(t_K + dtz, p_MPa, gamma_gas, z_cor)
    return (z2 - z1) / dtz


@njit
def dz_dp(t_K: float, p_MPa: float, gamma_gas: float, z_cor: int = 2) -> float:
    """
    Numerical derivative dZ/dP by forward difference (dP=0.01 MPa).

    :param t_K: Temperature in Kelvin. Type: float
    :param p_MPa: Pressure in MPa. Type: float
    :param gamma_gas: Gas specific gravity (air=1). Type: float
    :param z_cor: Z-factor correlation selector. Type: int
    :return: dZ/dP in 1/MPa. Type: float
    """
    dp = 0.01
    z1 = z_gas(t_K, p_MPa, gamma_gas, z_cor)
    z2 = z_gas(t_K, p_MPa + dp, gamma_gas, z_cor)
    return (z2 - z1) / dp


@njit
def gas_heat_capacity_ratio(gamma_gas: float, t_K: float) -> float:
    """
    Ideal gas heat capacity ratio k = Cp/Cv.

    :param gamma_gas: Gas specific gravity (air=1). Type: float
    :param t_K: Temperature in Kelvin. Type: float
    :return: Heat capacity ratio k (dimensionless). Type: float
    :raises: Valid for 25-150 C, gamma_gas 0.55-2.0
    """
    # eq 6 from Campbell (2013), valid 25-150 C, gg 0.55-2
    a = 0.000286
    k = (1.6 - 0.44 * gamma_gas + 0.097 * gamma_gas**2) * (1 + 0.0385 * gamma_gas - a * t_K)
    return k


@njit
def gas_cv_JkgC(gamma_gas: float, p_MPa: float, t_K: float, z: float) -> float:
    """
    Gas heat capacity at constant volume Cv via real-gas relation.

    Cv = z * R / (Mg * (k - 1)), where R=8.31 J/(mol·K), Mg=0.029*gamma_gas kg/mol.

    :param gamma_gas: Gas specific gravity (air=1). Type: float
    :param p_MPa: Pressure in MPa. Type: float
    :param t_K: Temperature in Kelvin. Type: float
    :param z: Z-factor (dimensionless). Type: float
    :return: Cv in J/(kg·C). Type: float
    """
    k = gas_heat_capacity_ratio(gamma_gas, t_K)
    mg = _M_AIR * gamma_gas
    return z * _R / (mg * (k - 1))


@njit
def gas_cp_JkgC(gamma_gas: float, p_MPa: float, t_K: float, z: float) -> float:
    """
    Gas heat capacity at constant pressure Cp = Cv * k.

    :param gamma_gas: Gas specific gravity (air=1). Type: float
    :param p_MPa: Pressure in MPa. Type: float
    :param t_K: Temperature in Kelvin. Type: float
    :param z: Z-factor (dimensionless). Type: float
    :return: Cp in J/(kg·C). Type: float
    """
    k = gas_heat_capacity_ratio(gamma_gas, t_K)
    return gas_cv_JkgC(gamma_gas, p_MPa, t_K, z) * k


def gas_gradient_atmm(
    d_m: float,
    theta_deg: float,
    eps_m: float,
    qg_rcm3day: float,
    mu_g_cP: float,
    rho_g_kgm3: float,
    p_atma: float,
) -> float:
    """
    Gas pressure gradient in atm/m (gravity + friction, from VBA unf_GasGradient).

    :param d_m: Pipe inner diameter, m. Type: float
    :param theta_deg: Pipe inclination angle from horizontal, degrees. Type: float
    :param eps_m: Pipe roughness, m. Type: float
    :param qg_rcm3day: Gas volumetric flow rate at reservoir conditions, m3/day. Type: float
    :param mu_g_cP: Gas viscosity, cP. Type: float
    :param rho_g_kgm3: Gas density at reservoir conditions, kg/m3. Type: float
    :param p_atma: Pressure, atma (unused, kept for API consistency). Type: float
    :return: Total pressure gradient (gravity + friction), atm/m. Type: float
    """
    from unfpy.flow.friction import friction_factor

    _SEC_PER_DAY = 86400.0
    _PA_TO_ATM = 1.0 / 101325.0
    _G = 9.81

    ap_m2 = math.pi * d_m**2 / 4.0
    vsg = qg_rcm3day / (_SEC_PER_DAY * ap_m2)

    roughness_d = eps_m / d_m
    n_re = 1000.0 * rho_g_kgm3 * vsg * d_m / mu_g_cP if mu_g_cP > 0.0 else 0.0
    f_n = friction_factor(n_re, roughness_d)

    sin_theta = math.sin(math.radians(theta_deg))
    dpdlg = rho_g_kgm3 * _G * _PA_TO_ATM * sin_theta
    dpdlf = _PA_TO_ATM * f_n * rho_g_kgm3 * vsg**2 / (2.0 * d_m)
    return dpdlg + dpdlf
