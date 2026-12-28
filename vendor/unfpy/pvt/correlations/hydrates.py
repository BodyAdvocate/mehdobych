"""Hydrate and scale formation correlations."""

import math

from unfpy.core.constants import CONVERT_ATMA_MPA, CONVERT_ATMA_PSI, CONVERT_MPA_ATMA
from unfpy.core.numba_utils import njit


@njit
def hydrate_p_Makogon_atma(t_C: float, gamma_gas: float = 0.7) -> float:
    """
    Hydrate equilibrium pressure by Makogon correlation.

    :param t_C: Temperature in Celsius. Type: float
    :param gamma_gas: Gas specific gravity (air=1). Type: float. Default: 0.7
    :return: Hydrate equilibrium pressure in atma. Type: float
    """
    gg = gamma_gas
    b = 2.681 - 3.811 * gg + 1.679 * gg**2
    k = -0.006 + 0.121 * gg
    a = b + 0.0497 * (t_C + k * t_C**2) - 1
    return math.exp(a) * CONVERT_MPA_ATMA


@njit
def hydrate_t_Moitee_C(p_atma: float, gamma_gas: float = 0.7) -> float:
    """
    Hydrate equilibrium temperature by Moitee correlation.

    :param p_atma: Pressure in atma. Type: float
    :param gamma_gas: Gas specific gravity (air=1). Type: float. Default: 0.7
    :return: Hydrate equilibrium temperature in Celsius. Type: float
    """
    gg = gamma_gas
    p_psi = p_atma * CONVERT_ATMA_PSI
    c1, c2, c3 = -238.24469, 78.99667, -5.352544
    c4, c5, c6 = 349.473877, -150.854675, -27.604065
    lp = math.log10(p_psi)
    T_F = c1 + c2 * lp + c3 * lp**2 + c4 * gg + c5 * gg**2 + c6 * gg * lp
    return (T_F - 32) * 5 / 9


@njit
def hydrate_t_Sun_C(p_atma: float, gamma_gas: float = 0.7) -> float:
    """
    Hydrate equilibrium temperature by Sun correlation.

    :param p_atma: Pressure in atma. Type: float
    :param gamma_gas: Gas specific gravity (air=1). Type: float. Default: 0.7
    :return: Hydrate equilibrium temperature in Celsius. Type: float
    """
    gg = gamma_gas
    p_MPa = p_atma * CONVERT_ATMA_MPA
    c1, c2, c3, c4 = 4.343295, 0.0010734, -0.091984, -1.071989
    t1K = 1000 / (c1 + c2 * p_MPa + c3 * math.log(p_MPa) + c4 * gg)
    return t1K - 273.0


@njit
def hydrate_dt_Hammerschmidt_C(c_w_perc: float, inhibitor: int = 1) -> float:
    """
    Temperature depression for hydrate inhibition by Hammerschmidt correlation.

    Inhibitor types: 1=methanol, 2=ethylene glycol, 3=triethylene glycol (TEG).

    :param c_w_perc: Inhibitor concentration as % weight. Type: float
    :param inhibitor: Inhibitor type 1-3. Type: int. Default: 1
    :return: Temperature depression in Celsius. Type: float
    """
    if inhibitor == 2:
        M, k = 62.07, 2700.0  # ethylene glycol
    elif inhibitor == 3:
        M, k = 150.17, 5400.0  # TEG
    else:
        M, k = 32.04, 2335.0  # methanol
    return k * c_w_perc / (100.0 * M - c_w_perc * M)


@njit
def hydrate_dt_Carroll_C(c_w_perc: float, inhibitor: int = 1) -> float:
    """
    Temperature depression for hydrate inhibition by Carroll correlation.

    Inhibitor types: 1=methanol, 2=ethylene glycol, 3=triethylene glycol (TEG).

    :param c_w_perc: Inhibitor concentration as % weight. Type: float
    :param inhibitor: Inhibitor type 1-3. Type: int. Default: 1
    :return: Temperature depression in Celsius. Type: float
    """
    if inhibitor == 2:
        M, a = 62.07, -1.25
    elif inhibitor == 3:
        M, a = 150.17, -15.0
    else:
        M, a = 32.04, 0.21
    M_H2O = 18.0
    WI = c_w_perc / 100.0
    xl = (WI / M) / (WI / M + (1 - WI) / M_H2O)
    return -72.0 * (a * xl**2 + math.log(1 - xl))


@njit
def scale_SI_OddoTomson(
    p_atm: float,
    t_C: float,
    q_liq: float,
    fw: float,
    rp_m3m3: float,
    NaK: float,
    Ca2: float,
    Mg2: float,
    Ba2: float,
    Sr2: float,
    Cl: float,
    SO4: float,
    HCO3: float,
    CO2_mol: float,
    mode: int = 0,
) -> float:
    """
    Oddo-Tomson saturation index for mineral scaling prediction.

    All ion concentrations in mg/L. SI > 0 means supersaturation (scale risk).
    Mode: 1=CaCO3(classic), 2=CaCO3(fugacity), 3=CaSO4, 4=BaSO4, 5=MgSO4.

    :param p_atm: Pressure in atm. Type: float
    :param t_C: Temperature in Celsius. Type: float
    :param q_liq: Liquid flow rate, m3/day. Type: float
    :param fw: Water fraction (0-100). Type: float
    :param rp_m3m3: GOR, m3/m3. Type: float
    :param NaK: Na+ + K+ concentration, mg/L. Type: float
    :param Ca2: Ca2+ concentration, mg/L. Type: float
    :param Mg2: Mg2+ concentration, mg/L. Type: float
    :param Ba2: Ba2+ concentration, mg/L. Type: float
    :param Sr2: Sr2+ concentration, mg/L. Type: float
    :param Cl: Cl- concentration, mg/L. Type: float
    :param SO4: SO4 2- concentration, mg/L. Type: float
    :param HCO3: HCO3- concentration, mg/L. Type: float
    :param CO2_mol: CO2 molar fraction in gas. Type: float
    :param mode: Scale type selector 1-5. Type: int. Default: 0
    :return: Saturation index (SI > 0 scale forms). Type: float
    :rtype: float
    """
    # Ionic strength (mol/L)
    mu = (Cl / 35.45 + HCO3 / 61 + NaK / 23 + 2 * (Ca2 / 20.04 + Mg2 / 12.15 + Ba2 / 68.5 + Sr2 / 44 + SO4 / 48)) / 2000

    # VBA uses 14.224 psi/atm for this correlation
    p_psi = p_atm * 14.224
    t_F = 9 / 5 * t_C + 32

    # Flow rates in field units
    qo_bpd = q_liq * (1 - fw / 100) * 1000 / 158.99
    qw_bpd = q_liq * (fw / 100) * 1000 / 158.99
    qg_mscfd = q_liq * (1 - fw / 100) * rp_m3m3 / 28.3168

    # CO2 fugacity coefficient (Oddo-Tomson empirical)
    co2_fug = math.exp(
        (0.1 + 0.12 * (0.205 + 0.0115 * t_C) ** 0.5 - 4.576e-4 * t_C) * (p_atm / 10) ** 0.5
        - (8.63e-2 - 1.45e-2 * (4.43 + 2.25 * t_C) ** 0.5 + 3.77e-4 * t_C) * p_atm / 10
        + (7.86e-3 - 1.747e-3 * (2.804 + 0.158 * t_C) ** 0.5 + 0.17e-4 * t_C) * (p_atm / 10) ** 1.5
    )

    # CO2 mole fraction at reservoir conditions (partitioning between phases)
    if qg_mscfd > 0:
        co2_mol_pt = CO2_mol / (1 + (p_psi * co2_fug * (0.5 * qw_bpd + 10 * qo_bpd) * 1e-5) / (qg_mscfd * (t_F + 460)))
    else:
        co2_mol_pt = CO2_mol

    co2_pp = p_atm * co2_fug * co2_mol_pt

    # CO2 solubility in water, mg/L
    log_pw = (
        math.log10(co2_pp * 14.224)
        - 2.212
        - 6.51e-3 * t_F
        + 1.019e-5 * t_F**2
        - 1.29e-5 * p_psi
        - 7.7e-2 * mu**0.5
        - 5.9e-2 * mu
    )
    co2_wat = 44 * 1000.0 * 10**log_pw

    if mode == 1:
        # CaCO3 saturation index (classic, using dissolved CO2)
        return (
            math.log10(Ca2 / 40.08 / 1000 * (HCO3 / 61 / 1000) ** 2 / (co2_wat / 44 / 1000))
            + 3.801
            + 0.008115 * t_F
            + 9.028e-6 * t_F**2
            - 7.419e-5 * p_psi
            - 1.966 * mu**0.5
            + 0.695 * mu
            - 0.01136 * mu**1.5
            - 1.604e-4 * t_F * mu**0.5
        )

    elif mode == 2:
        # CaCO3 saturation index (fugacity method)
        return (
            math.log10(Ca2 / 40.08 / 1000 * (HCO3 / 61 / 1000) ** 2 / (p_psi * co2_mol_pt * co2_fug))
            + 6.039
            + 0.014462 * t_F
            - 9.44e-7 * t_F**2
            - 6.185e-5 * p_psi
            - 1.895 * mu**0.5
            + 0.662 * mu
            + 0.03654 * mu**1.5
            - 8.0e-7 * t_F * mu**0.5
        )

    elif mode == 3:
        # CaSO4·2H2O (gypsum) saturation index
        a, b, c, d = 3.559, -0.000266, 9.029e-6, -5.586e-5
        e, f, g, h = -0.847, 0.0524, 0.0852, -0.00209
        return (
            math.log10(Ca2 / 40.08 / 1000 * (SO4 / 96.06 / 1000) / (p_psi * co2_mol_pt * co2_fug))
            + a
            + b * t_F
            + c * t_F**2
            + d * p_psi
            + e * mu**0.5
            + f * mu
            + g * mu**1.5
            + h * t_F * mu**0.5
        )

    elif mode == 4:
        # BaSO4 saturation index
        a, b, c, d = 10.147, -0.004946, 1.165e-5, -5.315e-5
        e, f, g, h = -4.003, 2.787, -0.619, 0.00185
        return (
            math.log10(Ba2 / 137.86 / 1000 * (SO4 / 96.06 / 1000) / (p_psi * co2_mol_pt * co2_fug))
            + a
            + b * t_F
            + c * t_F**2
            + d * p_psi
            + e * mu**0.5
            + f * mu
            + g * mu**1.5
            + h * t_F * mu**0.5
        )

    elif mode == 5:
        # MgSO4 saturation index
        a, b, c, d = 2.301, 0.00174, 4.553e-6, -7.801e-6
        e, f, g, h = -3.969, 2.28, -0.459, -6.037e-4
        return (
            math.log10(Mg2 / 24.32 / 1000 * (SO4 / 96.06 / 1000) / (p_psi * co2_mol_pt * co2_fug))
            + a
            + b * t_F
            + c * t_F**2
            + d * p_psi
            + e * mu**0.5
            + f * mu
            + g * mu**1.5
            + h * t_F * mu**0.5
        )

    return 0.0
