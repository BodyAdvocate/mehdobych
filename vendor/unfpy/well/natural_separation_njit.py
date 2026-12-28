"""JIT-ядро модели естественной сепарации для ПКВ (периодически-качающий ввод)."""

from unfpy.core.numba_utils import njit


@njit
def _dr_dz_pkv(r_i, h_i, r_pump, r_cas, h_p, l_i, vr_sl, rho_liq, rho_gas_kgm3, mu_liq_cP):
    """
    Радиальное смещение пузырька на единицу высоты (правая часть ОДУ, ПКВ).

    :param r_i: текущая радиальная позиция пузырька, м. Type: float
    :param h_i: текущая эквивалентная высота пузырька, м. Type: float
    :param r_pump: радиус приёмного модуля, м. Type: float
    :param r_cas: радиус обсадной колонны, м. Type: float
    :param h_p: опорная высота (высота зоны приёма), м. Type: float
    :param l_i: масштаб длины межфазной границы, м. Type: float
    :param vr_sl: радиальная скорость жидкости, м/с. Type: float
    :param rho_liq: плотность жидкости, кг/м3. Type: float
    :param rho_gas_kgm3: плотность газа, кг/м3. Type: float
    :param mu_liq_cP: вязкость жидкости, сП. Type: float
    :return: dr/dz. Type: float
    """
    if l_i <= 0 or r_i <= 0:
        return 0.0
    drho = rho_liq - rho_gas_kgm3
    mu_l = mu_liq_cP * 0.001
    a_i = 54.0 * mu_l / (l_i**2 * drho * 9.81)
    b_i = (r_pump + (h_i / h_p) * (r_cas - r_pump)) * vr_sl
    c_i = (2.0 * l_i**2 * rho_liq) / (9.0 * mu_l * r_i**3) * b_i + 1.0 / r_i
    return -a_i * b_i * c_i


@njit
def calc_r_trajectory_pkv_jit(
    h_start: float,
    r_start: float,
    h_int: float,
    d_cas_m: float,
    d_intake_m: float,
    pkv_ratio: float,
    l_i: float,
    vsl_msec: float,
    rho_liq_rc_kgm3: float,
    rho_gas_rc_kgm3: float,
    mu_liq_cP: float,
    sign: int,
    r_cas: float,
    r_pump: float,
) -> float:
    """
    Траектория пузырька в затрубье для модели ПКВ (периодически-качающий ввод).

    Интегрирует ОДУ радиального смещения пузырька с учётом ПКВ-геометрии.
    Интегрирование выполняется методом Эйлера с адаптивным шагом.

    :param h_start: начальная высота, м. Type: float
    :param r_start: начальная радиальная позиция, м. Type: float
    :param h_int: высота зоны приёма, м. Type: float
    :param d_cas_m: внутренний диаметр обсадной колонны, м. Type: float
    :param d_intake_m: наружный диаметр приёмного модуля, м. Type: float
    :param pkv_ratio: доля хода вверх в цикле ПКВ (0..1). Type: float
    :param l_i: масштаб длины межфазной границы, м. Type: float
    :param vsl_msec: средняя скорость жидкости, м/с. Type: float
    :param rho_liq_rc_kgm3: плотность жидкости в рабочих условиях, кг/м3. Type: float
    :param rho_gas_rc_kgm3: плотность газа в рабочих условиях, кг/м3. Type: float
    :param mu_liq_cP: вязкость жидкости, сП. Type: float
    :param sign: направление интегрирования (+1 вверх, -1 вниз). Type: int
    :param r_cas: радиус обсадной колонны, м. Type: float
    :param r_pump: радиус приёмного модуля, м. Type: float
    :return: конечная радиальная позиция, м. Type: float
    """
    pkv = pkv_ratio

    dh = h_int / 20.0
    dr = (r_cas - r_pump) / 100.0

    tan_b1 = (r_cas - r_pump) / max(1e-9, h_int) / max(1e-9, pkv)
    vr_sl = tan_b1 * vsl_msec

    h_i = h_start
    r_i = r_start

    if r_i > r_pump and sign < 0 and h_i < 0:
        if h_int * pkv > 0 and r_cas > r_pump:
            h_i = (r_i - r_pump) / (r_cas - r_pump) * h_int * pkv
        r_i = r_start

    for _ in range(1000):
        hpkv = h_int * pkv
        if h_i < hpkv:
            h_i_e = h_i
        else:
            h_i_e = (h_int - h_i) * pkv / max(1e-9, 1.0 - pkv)

        dr_dz_i = _dr_dz_pkv(r_i, h_i_e, r_pump, r_cas, h_int, l_i, vr_sl, rho_liq_rc_kgm3, rho_gas_rc_kgm3, mu_liq_cP)

        if abs(dr_dz_i * dh) < dr:
            h_i -= dh * sign
            r_i -= dr_dz_i * dh * sign
        else:
            if abs(dr_dz_i) > 1e-9:
                h_i += dr / dr_dz_i * sign
            r_i += dr * sign

        # ri_track1(h_i): линейная граница 0 -> r_pump, h_int*pkv -> r_cas
        hpkv_val = h_int * pkv
        if hpkv_val <= 0:
            ri1 = r_pump
        else:
            ri1 = r_pump + (h_i / max(1e-9, hpkv_val)) * (r_cas - r_pump)

        if sign > 0:
            if r_i < ri1:
                if r_i > r_cas:
                    return r_cas
            else:
                r_i = min(ri1, r_cas)
                return max(r_pump, min(r_cas, r_i))
        else:
            if r_i < r_pump:
                return r_pump
            # ri_track2(h_i): h_int*pkv -> r_cas, h_int -> r_pump
            hpkv2 = h_int * pkv
            dh_range = h_int - hpkv2
            if dh_range <= 0:
                ri2 = r_pump
            else:
                ri2 = r_cas - (h_i - hpkv2) / dh_range * (r_cas - r_pump)
            if h_i > h_int * pkv and r_i >= ri2:
                r_i = max(r_pump, min(r_cas, ri2))
                return r_i

    return max(r_pump, min(r_cas, r_i))
