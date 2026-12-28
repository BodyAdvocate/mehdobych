"""Numba-JIT диспетчер расчёта штуцера по int-селектору метода.

Плоские @njit-функции для массовых расчётов. Не зависят от объектов (Feed, Choke).
Все свойства флюида передаются как позиционные аргументы.

Для одиночных расчётов с PVT — использовать класс Choke.
Для массовых расчётов (оптимизация, бутстрэп) — вызывать функции отсюда напрямую.
"""

import math

from unfpy.core.numba_utils import njit

# ---------------------------------------------------------------------------
# Диспетчер массового расхода
# ---------------------------------------------------------------------------


@njit
def mass_flow_kgsec(
    method: int,
    p_r: float,
    p_up_atma: float,
    t_up_C: float,
    rho_gas_kgm3: float,
    rho_oil_kgm3: float,
    rho_wat_kgm3: float,
    fm_gas: float,
    fm_oil: float,
    fm_wat: float,
    cv_gas_JkgC: float,
    cv_oil_JkgC: float,
    cv_wat_JkgC: float,
    k_gas: float,
    d_choke_m: float,
    d_pipe_m: float,
    c_discharge: float,
) -> tuple[float, float]:
    """
    Массовый расход и производная по методу (0=Perkins, 1=Sachdeva).

    :param method: 0=Perkins, 1=Sachdeva
    :return: (wi_kgsec, dWi_dPr)
    """
    if method == 0:
        # Perkins inline
        n = max(k_gas, 1.01)
        if rho_oil_kgm3 > 0 and rho_wat_kgm3 > 0:
            alpha = rho_gas_kgm3 * (fm_oil / rho_oil_kgm3 + fm_wat / rho_wat_kgm3)
        else:
            alpha = 0.0
        if cv_gas_JkgC > 0 and k_gas > 1.0:
            lam = fm_gas + (fm_gas * cv_gas_JkgC + fm_oil * cv_oil_JkgC + fm_wat * cv_wat_JkgC) / (
                cv_gas_JkgC * (k_gas - 1.0)
            )
        else:
            lam = fm_gas + fm_oil + fm_wat
        beta = fm_gas / n * (p_r ** (-1.0 - 1.0 / n))
        gamma_ = fm_gas + alpha
        delta = fm_gas * (p_r ** (-1.0 / n)) + alpha
        area_up = math.pi * d_pipe_m**2 / 4.0
        area_throat = math.pi * d_choke_m**2 / 4.0
        ar = area_throat / area_up if area_up > 0 else 0.0
        p_up_Pa = p_up_atma * 101325.0
        if delta != 0:
            denom2 = 1.0 - (ar * gamma_ / delta) ** 2
        else:
            denom2 = 1.0
        energy = lam * (1.0 - p_r ** (1.0 - 1.0 / n)) + alpha * (1.0 - p_r)
        if delta <= 0 or denom2 <= 0 or energy <= 0:
            return 0.0, 0.0
        inside = 2.0 * p_up_Pa * rho_gas_kgm3 / (delta**2) * energy / denom2
        wi_kgsec = c_discharge * area_throat * math.sqrt(inside)
        term1 = (2.0 * lam * (1.0 - p_r ** (1.0 - 1.0 / n)) + 2.0 * alpha * (1.0 - p_r)) * beta
        term2 = delta * denom2 * (lam * (1.0 - 1.0 / n) * (p_r ** (-1.0 / n)) + alpha)
        wi_deriv = term1 - term2
        return wi_kgsec, wi_deriv

    elif method == 1:
        # Sachdeva inline: mixture props
        cp_gas = cv_gas_JkgC * k_gas if k_gas > 0 else cv_gas_JkgC
        cp_m = fm_gas * cp_gas + fm_oil * cv_oil_JkgC + fm_wat * cv_wat_JkgC
        cv_m = fm_gas * cv_gas_JkgC + fm_oil * cv_oil_JkgC + fm_wat * cv_wat_JkgC
        k_m = cp_m / cv_m if cv_m > 0 else k_gas
        if k_m < 1.01:
            k_m = 1.01
        denom = 0.0
        if rho_gas_kgm3 > 0:
            denom += fm_gas / rho_gas_kgm3
        if rho_oil_kgm3 > 0:
            denom += fm_oil / rho_oil_kgm3
        if rho_wat_kgm3 > 0:
            denom += fm_wat / rho_wat_kgm3
        rho_m = 1.0 / denom if denom > 0 else 0.0

        if rho_m <= 0 or p_up_atma <= 0 or p_r <= 0:
            return 0.0, 0.0
        area_throat = math.pi * d_choke_m**2 / 4.0
        p_up_Pa = p_up_atma * 101325.0
        km1 = k_m - 1.0
        if km1 <= 0:
            return 0.0, 0.0
        bracket = p_r ** (2.0 / k_m) - p_r ** ((k_m + 1.0) / k_m)
        if bracket <= 0:
            return 0.0, 0.0
        coeff = 2.0 * rho_m * p_up_Pa * k_m / km1
        wi_kgsec = c_discharge * area_throat * math.sqrt(coeff * bracket)
        d_bracket = 2.0 / k_m * p_r ** (2.0 / k_m - 1.0) - (k_m + 1.0) / k_m * p_r ** ((k_m + 1.0) / k_m - 1.0)
        wi_deriv = coeff * d_bracket
        return wi_kgsec, wi_deriv

    return 0.0, 0.0


# ---------------------------------------------------------------------------
# Критическое отношение давлений
# ---------------------------------------------------------------------------


@njit
def critical_ratio(
    method: int,
    p_up_atma: float,
    t_up_C: float,
    rho_gas_kgm3: float,
    rho_oil_kgm3: float,
    rho_wat_kgm3: float,
    fm_gas: float,
    fm_oil: float,
    fm_wat: float,
    cv_gas_JkgC: float,
    cv_oil_JkgC: float,
    cv_wat_JkgC: float,
    k_gas: float,
    d_choke_m: float,
    d_pipe_m: float,
    c_discharge: float,
) -> float:
    """
    Критическое отношение давлений по методу (0=Perkins, 1=Sachdeva).

    :param method: 0=Perkins (бисекция), 1=Sachdeva (аналитическое)
    :return: p_crit/p_up, безразмерное
    """
    if method == 0:
        # Perkins: бисекция по производной
        _, d_lo = mass_flow_kgsec(
            method,
            0.05,
            p_up_atma,
            t_up_C,
            rho_gas_kgm3,
            rho_oil_kgm3,
            rho_wat_kgm3,
            fm_gas,
            fm_oil,
            fm_wat,
            cv_gas_JkgC,
            cv_oil_JkgC,
            cv_wat_JkgC,
            k_gas,
            d_choke_m,
            d_pipe_m,
            c_discharge,
        )
        _, d_hi = mass_flow_kgsec(
            method,
            0.95,
            p_up_atma,
            t_up_C,
            rho_gas_kgm3,
            rho_oil_kgm3,
            rho_wat_kgm3,
            fm_gas,
            fm_oil,
            fm_wat,
            cv_gas_JkgC,
            cv_oil_JkgC,
            cv_wat_JkgC,
            k_gas,
            d_choke_m,
            d_pipe_m,
            c_discharge,
        )
        if d_lo <= 0:
            return 0.05
        if d_hi >= 0:
            return 0.95
        p_lo, p_hi = 0.05, 0.95
        for _ in range(50):
            p_mid = (p_lo + p_hi) / 2.0
            _, d_mid = mass_flow_kgsec(
                method,
                p_mid,
                p_up_atma,
                t_up_C,
                rho_gas_kgm3,
                rho_oil_kgm3,
                rho_wat_kgm3,
                fm_gas,
                fm_oil,
                fm_wat,
                cv_gas_JkgC,
                cv_oil_JkgC,
                cv_wat_JkgC,
                k_gas,
                d_choke_m,
                d_pipe_m,
                c_discharge,
            )
            if d_mid > 0:
                p_lo = p_mid
            else:
                p_hi = p_mid
            if (p_hi - p_lo) < 1e-5:
                break
        return (p_lo + p_hi) / 2.0

    elif method == 1:
        # Sachdeva: аналитическое
        cp_gas = cv_gas_JkgC * k_gas if k_gas > 0 else cv_gas_JkgC
        cp_m = fm_gas * cp_gas + fm_oil * cv_oil_JkgC + fm_wat * cv_wat_JkgC
        cv_m = fm_gas * cv_gas_JkgC + fm_oil * cv_oil_JkgC + fm_wat * cv_wat_JkgC
        k_m = cp_m / cv_m if cv_m > 0 else k_gas
        if k_m < 1.01:
            k_m = 1.01
        km1 = k_m - 1.0
        if km1 <= 0:
            return 0.5
        return (2.0 / (k_m + 1.0)) ** (k_m / km1)

    return 0.5


# ---------------------------------------------------------------------------
# Дебит жидкости (полный расчёт)
# ---------------------------------------------------------------------------


@njit
def q_liq_sm3day(
    method: int,
    p_up_atma: float,
    p_down_atma: float,
    t_up_C: float,
    rho_gas_kgm3: float,
    rho_oil_kgm3: float,
    rho_wat_kgm3: float,
    fm_gas: float,
    fm_oil: float,
    fm_wat: float,
    cv_gas_JkgC: float,
    cv_oil_JkgC: float,
    cv_wat_JkgC: float,
    k_gas: float,
    rho_oil_sc_kgm3: float,
    rho_wat_sc_kgm3: float,
    d_choke_m: float,
    d_pipe_m: float,
    c_discharge: float,
    calibr_fr: float = 1.0,
) -> tuple[float, float]:
    """
    Дебит жидкости через штуцер, ст. м3/сут.

    :param method: 0=Perkins, 1=Sachdeva
    :return: (q_liq_sm3day, p_crit_atma)
    """
    if d_choke_m >= d_pipe_m:
        return 0.0, 0.0
    if p_up_atma <= 0 or p_down_atma <= 0:
        return 0.0, 0.0
    if rho_oil_sc_kgm3 <= 0 or rho_wat_sc_kgm3 <= 0:
        return 0.0, 0.0

    p_r_crit = critical_ratio(
        method,
        p_up_atma,
        t_up_C,
        rho_gas_kgm3,
        rho_oil_kgm3,
        rho_wat_kgm3,
        fm_gas,
        fm_oil,
        fm_wat,
        cv_gas_JkgC,
        cv_oil_JkgC,
        cv_wat_JkgC,
        k_gas,
        d_choke_m,
        d_pipe_m,
        c_discharge,
    )
    p_crit_atma = p_r_crit * p_up_atma

    p_r_actual = p_down_atma / p_up_atma
    if p_r_actual < p_r_crit:
        p_r = p_r_crit
    else:
        p_r = p_r_actual

    wi_kgsec, _ = mass_flow_kgsec(
        method,
        p_r,
        p_up_atma,
        t_up_C,
        rho_gas_kgm3,
        rho_oil_kgm3,
        rho_wat_kgm3,
        fm_gas,
        fm_oil,
        fm_wat,
        cv_gas_JkgC,
        cv_oil_JkgC,
        cv_wat_JkgC,
        k_gas,
        d_choke_m,
        d_pipe_m,
        c_discharge,
    )
    wi_kgday = wi_kgsec * 86400.0

    q_liq = wi_kgday * (fm_oil / rho_oil_sc_kgm3 + fm_wat / rho_wat_sc_kgm3) * calibr_fr
    return q_liq, p_crit_atma
