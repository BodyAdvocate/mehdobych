"""njit-функции расчёта сепарации газа для ESP.

Полиномиальная аппроксимация поверхности сепарации с экстраполяцией
за пределами рабочей области. Порт gas_separator.py на @njit.

Данные передаются как numpy-массивы (theta — плоский 29*12,
gmin/gmax/qmin/qmax — по 29 элементов).
"""

import numpy as np

from unfpy.core.numba_utils import njit


@njit
def sepfactor_approx_jit(
    theta: np.ndarray, sep_type_idx: int, g: float, q: float, f: float, deriv: int
) -> float:
    """
    Полиномиальная аппроксимация коэффициента сепарации или его производных.

    Формула (deriv=0):
        t0*g^4 + t1*g^3 + t2*g^2*q + t3*g^2 + t4*g*q + t5*g*f
        + t6*q^2 + t7*q*f + t8*g + t9*q + t10*f + t11

    :param theta: Плоский массив коэффициентов, 29*12 элементов. Type: np.ndarray
    :param sep_type_idx: Индекс сепаратора (0-based, 0..28). Type: int
    :param g: Газовая доля, %. Type: float
    :param q: Расход, м3/сут. Type: float
    :param f: Частота вращения, об/мин. Type: float
    :param deriv: 0=значение, 1=dG, 2=dQ, 3=dF. Type: int
    :return: Коэффициент сепарации или производная, %. Type: float
    """
    base = sep_type_idx * 12
    t0 = theta[base]
    t1 = theta[base + 1]
    t2 = theta[base + 2]
    t3 = theta[base + 3]
    t4 = theta[base + 4]
    t5 = theta[base + 5]
    t6 = theta[base + 6]
    t7 = theta[base + 7]
    t8 = theta[base + 8]
    t9 = theta[base + 9]
    t10 = theta[base + 10]
    t11 = theta[base + 11]

    if deriv == 1:
        return (
            4.0 * t0 * g * g * g
            + 3.0 * t1 * g * g
            + 2.0 * t2 * g * q
            + 2.0 * t3 * g
            + t4 * q
            + t5 * f
            + t8
        )
    elif deriv == 2:
        return t2 * g * g + t4 * g + 2.0 * t6 * q + t7 * f + t9
    elif deriv == 3:
        return t5 * g + t7 * q + t10

    return (
        t0 * g * g * g * g
        + t1 * g * g * g
        + t2 * g * g * q
        + t3 * g * g
        + t4 * g * q
        + t5 * g * f
        + t6 * q * q
        + t7 * q * f
        + t8 * g
        + t9 * q
        + t10 * f
        + t11
    )


@njit
def sepfactor_jit(
    theta: np.ndarray,
    gmin: np.ndarray,
    gmax: np.ndarray,
    qmin: np.ndarray,
    qmax: np.ndarray,
    sep_type_idx: int,
    g: float,
    q: float,
    f: float,
) -> float:
    """
    Коэффициент сепарации с экстраполяцией за пределами рабочей области.

    Основная область: gmin <= g <= gmax AND qmin <= q <= qmax.
    Вне области — параболическая экстраполяция по 8 регионам.
    Результат ограничен [0, 100].

    :param theta: Плоский массив коэффициентов, 29*12. Type: np.ndarray
    :param gmin: Мин. газовая доля по сепараторам, 29 элементов. Type: np.ndarray
    :param gmax: Макс. газовая доля по сепараторам, 29 элементов. Type: np.ndarray
    :param qmin: Мин. расход по сепараторам, 29 элементов. Type: np.ndarray
    :param qmax: Макс. расход по сепараторам, 29 элементов. Type: np.ndarray
    :param sep_type_idx: Индекс сепаратора (0-based, 0..28). Type: int
    :param g: Газовая доля, %. Type: float
    :param q: Расход, м3/сут. Type: float
    :param f: Частота вращения, об/мин. Type: float
    :return: Коэффициент сепарации, % [0, 100]. Type: float
    """
    result = 0.0
    mult = 1.3

    gi = gmin[sep_type_idx]
    ga = gmax[sep_type_idx]
    qi = qmin[sep_type_idx]
    qa = qmax[sep_type_idx]

    in_g = g >= gi and g <= ga
    in_q = q >= qi and q <= qa

    if in_g and in_q:
        result = sepfactor_approx_jit(theta, sep_type_idx, g, q, f, 0)

    elif q < qi and in_g:
        mx = qi
        func = sepfactor_approx_jit(theta, sep_type_idx, g, mx, f, 0)
        dfunc = sepfactor_approx_jit(theta, sep_type_idx, g, mx, f, 2)
        ka = dfunc / mx
        kb = -dfunc
        result = ka * q * q + kb * q + func

    elif q > qa and in_g:
        mx = qa
        mx2 = mult * mx
        if q > mx2:
            result = 0.0
        else:
            func = sepfactor_approx_jit(theta, sep_type_idx, g, mx, f, 0)
            dfunc = sepfactor_approx_jit(theta, sep_type_idx, g, mx, f, 2)
            r = mx - mx2
            ka = (dfunc * r - func) / r / r
            kb = dfunc - 2.0 * ka * mx
            kc = -ka * mx2 * mx2 - kb * mx2
            result = ka * q * q + kb * q + kc

    elif g < gi and in_q:
        mx = gi
        func = sepfactor_approx_jit(theta, sep_type_idx, mx, q, f, 0)
        dfunc = sepfactor_approx_jit(theta, sep_type_idx, mx, q, f, 1)
        ka = (mx * dfunc - func) / mx / mx
        kb = dfunc - 2.0 * mx * ka
        result = ka * g * g + kb * g

    elif g > ga and in_q:
        mx = ga
        mx2 = 100.0
        if g > mx2:
            result = 0.0
        else:
            func = sepfactor_approx_jit(theta, sep_type_idx, mx, q, f, 0)
            dfunc = sepfactor_approx_jit(theta, sep_type_idx, mx, q, f, 1)
            r = mx - mx2
            ka = (dfunc * r - func) / r / r
            kb = dfunc - 2.0 * ka * mx
            kc = -ka * mx2 * mx2 - kb * mx2
            result = ka * g * g + kb * g + kc

    elif g < gi and q < qi:
        md = gi
        mx = qi
        func = sepfactor_approx_jit(theta, sep_type_idx, md, mx, f, 0)
        dfunc = sepfactor_approx_jit(theta, sep_type_idx, md, mx, f, 2)
        ka = dfunc / mx
        kb = -dfunc
        func = ka * q * q + kb * q + func
        dfunc = sepfactor_approx_jit(theta, sep_type_idx, mx, md, f, 1)
        ka = (mx * dfunc - func) / mx / mx
        kb = dfunc - 2.0 * mx * ka
        result = ka * g * g + kb * g

    elif g < gi and q > qa:
        mx = qa
        mx2 = mult * mx
        if q > mx2:
            result = 0.0
        else:
            md = gi
            func = sepfactor_approx_jit(theta, sep_type_idx, md, mx, f, 0)
            dfunc = sepfactor_approx_jit(theta, sep_type_idx, md, mx, f, 2)
            r = mx - mx2
            ka = (dfunc * r - func) / r / r
            kb = dfunc - 2.0 * ka * mx
            kc = -ka * mx2 * mx2 - kb * mx2
            func = ka * q * q + kb * q + kc
            dfunc = sepfactor_approx_jit(theta, sep_type_idx, mx, qa, f, 1)
            ka = (mx * dfunc - func) / mx / mx
            kb = dfunc - 2.0 * mx * ka
            result = ka * g * g + kb * g

    elif g > ga and q < qi:
        md = ga
        mx = qi
        func = sepfactor_approx_jit(theta, sep_type_idx, md, mx, f, 0)
        dfunc = sepfactor_approx_jit(theta, sep_type_idx, md, mx, f, 2)
        ka = dfunc / mx
        kb = -dfunc
        func = ka * q * q + kb * q + func
        mx2 = 100.0
        if g > mx2:
            result = 0.0
        else:
            dfunc = sepfactor_approx_jit(theta, sep_type_idx, md, mx, f, 1)
            r = md - mx2
            ka = (dfunc * r - func) / r / r
            kb = dfunc - 2.0 * ka * md
            kc = -ka * mx2 * mx2 - kb * mx2
            result = ka * g * g + kb * g + kc

    elif g > ga and q > qa:
        mx = qa
        mx2 = mult * mx
        if q > mx2:
            result = 0.0
        else:
            md = ga
            func = sepfactor_approx_jit(theta, sep_type_idx, md, mx, f, 0)
            dfunc = sepfactor_approx_jit(theta, sep_type_idx, md, mx, f, 2)
            r = mx - mx2
            ka = (dfunc * r - func) / r / r
            kb = dfunc - 2.0 * ka * mx
            kc = -ka * mx2 * mx2 - kb * mx2
            func = ka * q * q + kb * q + kc
            mx2_g = 100.0
            if g > mx2_g:
                result = 0.0
            else:
                dfunc = sepfactor_approx_jit(theta, sep_type_idx, md, mx, f, 1)
                r = md - mx2_g
                ka = (dfunc * r - func) / r / r
                kb = dfunc - 2.0 * ka * md
                kc = -ka * mx2_g * mx2_g - kb * mx2_g
                result = ka * g * g + kb * g + kc

    if result < 0.0:
        return 0.0
    if result > 100.0:
        return 100.0
    return result
