"""Корреляция Ансари — механистическая модель двухфазного течения (TUFFP 1988/1989)."""

import math

from unfpy.core.numba_utils import njit
from unfpy.flow.friction import friction_factor, friction_factor_fanning

# Инлайн константы (модуль-импорт недоступен внутри @njit)
_PI = math.pi
_CONVERT_ATMA_PA = 101325.0
_CONVERT_PA_ATMA = 1.0 / 101325.0
_CONVERT_SEC_DAY = 1.0 / 86400.0

# Целочисленные коды режима течения
FP_LIQ = 100
FP_GAS = 101
FP_BUBL = 102
FP_SLUG = 103
FP_DBUB = 104
FP_ANUL = 105
FP_NA = 199

_MAXIT = 100


@njit
def _func(a, b, c, d, e, g, i, x):
    """
    Вычислить функцию и производную для итерации itsafe.

    :param i: селектор случая (1-5). Type: int
    :param x: текущее приближение. Type: float
    :return: (f, df). Type: tuple
    """
    if i == 1:
        an = 0.5
        f = c * x**an + 1.2 * (a + b) - b / (1.0 - x)
        df = an * c * x ** (an - 1.0) - b / (1.0 - x) ** 2
    elif i == 2:
        t2 = math.sqrt(9.81 * g * (1.0 - math.sqrt(max(x, 1e-15))))
        t3 = 1.0 - x
        t4 = 1.0 - e
        t5 = 9.961 * t2
        t6 = c - (c + t5) * t3 / t4
        t7 = 1.2 * (a + b) + d * t4**0.5
        if e > 0.25:
            t7 = t6
        t8 = c * (1.0 - e / x) + t7 * e / x
        t9 = t6 * t4 - a
        t10 = t5 * t3 + t6 * t4
        t11 = b - e * t7
        t12 = x * t8 - e * t7
        t13 = t9 / t10
        t14 = t11 / t12
        f = t13 - t14
        dt2 = -0.25 * 9.81 * g / t2 / math.sqrt(max(x, 1e-15))
        dt5 = 9.961 * dt2
        dt6 = -(dt5 * t3 / t4 - (c + t5) / t4)
        dt7 = 0.0
        if e > 0.25:
            dt7 = dt6
        dt8 = c * (e / x**2) + dt7 * e / x - t7 * e / x**2
        dt9 = dt6 * t4
        dt10 = dt5 * t3 - t5 + dt6 * t4
        dt11 = -e * dt7
        dt12 = t8 + x * dt8 - e * dt7
        dt13 = dt9 / t10 - t9 * dt10 / t10**2
        dt14 = dt11 / t12 - t11 * dt12 / t12**2
        df = dt13 - dt14
    elif i == 3:
        t1 = e / (0.425 + 2.65 * (d + e))
        t2 = (1.0 - 2.0 * x / a) ** 2
        t3 = (b * t2 - (b - c) * t1) / t2
        t4 = (t3 * t2 - (d + e)) / (1.0 - t2)
        f = x**3 - 0.75 * a * g * t4 * (1.0 - t2)
        dt2 = -4.0 * (1.0 - 2.0 * x / a) / a
        dt3 = (b - c) * t1 * dt2 / t2**2
        dt4 = (dt3 * t2 + t3 * dt2) / (1.0 - t2) + (t3 * t2 - (d + e)) * dt2 / (1.0 - t2) ** 2
        df = 3.0 * x**2 - 0.75 * a * g * (dt4 * (1.0 - t2) - t4 * dt2)
    elif i == 4:
        t1 = 4.0 * x * (1.0 - x)
        z = 1.0 + c * x
        dt1 = 4.0 * (1.0 - 2.0 * x)
        dz = c
        f = b - z / t1 / (1.0 - t1) ** 2.5 + a / t1**3
        df = (
            -dz / t1 / (1.0 - t1) ** 2.5
            - 2.5 * z * dt1 / t1 / (1.0 - t1) ** 3.5
            + z * dt1 / t1**2 / (1.0 - t1) ** 2.5
            - 3.0 * a / t1**4 * dt1
        )
    else:  # i == 5
        t1 = 1.0 - (1.0 - 2.0 * x) ** 2
        dt1 = 4.0 * (1.0 - 2.0 * x)
        if abs(t1) < 1e-12 or abs(1.0 / t1 - 1.5) < 1e-12:
            x += 0.001
            t1 = 1.0 - (1.0 - 2.0 * x) ** 2
            dt1 = 4.0 * (1.0 - 2.0 * x)
        f = b - (2.0 - 1.5 * t1) * a / t1**3 / (1.0 - 1.5 * t1)
        df = (
            1.5 * dt1 * a / t1**3 / (1.0 - 1.5 * t1)
            + 3.0 * a * dt1 * (1.0 - 2.0 * t1) * (2.0 - 1.5 * t1) / t1**4 / (1.0 - 1.5 * t1) ** 2
        )
    return f, df


@njit
def _itsafe(a, b, c, d, e, g, i, x1, x2, xacc):
    """
    Безопасная итерация Ньютона-Рафсона в границах [x1, x2].

    :param i: селектор функции. Type: int
    :param x1: нижняя граница. Type: float
    :param x2: верхняя граница. Type: float
    :param xacc: допуск сходимости. Type: float
    :return: корень функции i. Type: float
    """
    fl, _ = _func(a, b, c, d, e, g, i, x1)
    fh, _ = _func(a, b, c, d, e, g, i, x2)
    if fl < 0.0:
        xl, xh = x1, x2
    else:
        xl, xh = x2, x1
        fl, fh = fh, fl

    result = 0.5 * (x1 + x2)
    dxold = abs(x2 - x1)
    dx = dxold
    f, df = _func(a, b, c, d, e, g, i, result)

    for _ in range(_MAXIT):
        if ((result - xh) * df - f) * ((result - xl) * df - f) >= 0.0 or abs(2.0 * f) > abs(dxold * df):
            dxold = dx
            dx = 0.5 * (xh - xl)
            result = xl + dx
            if xl == result:
                return result
        else:
            dxold = dx
            dx = f / df
            temp = result
            result -= dx
            if temp == result:
                return result
        if abs(dx) < xacc or abs(f) < xacc:
            return result
        f, df = _func(a, b, c, d, e, g, i, result)
        if f < 0.0:
            xl = result
        else:
            xh = result
        if f == 0.0:
            return result
    return result


@njit
def _single1(angr, di, ed, v, den, vis_pas, p_pa):
    """
    Градиент давления для однофазного течения (Па/м).

    :param angr: угол наклона, радианы. Type: float
    :param vis_pas: вязкость, Па·с. Type: float
    :param p_pa: давление, Па. Type: float
    :return: (pgf, pge, pga, pgt). Type: tuple
    """
    pge = den * math.sin(angr) * 9.81
    if v > 0 and vis_pas > 0:
        re = di * den * v / vis_pas
        ff = friction_factor(re, ed)
        pgf = 0.5 * den * ff * v * v / di
    else:
        pgf = 0.0
    ekk = den * v * v / p_pa if p_pa > 0 else 0.0
    if ekk > 0.95:
        ekk = 0.95
    pgt = pge + pgf
    pga = pgt * ekk
    return pgf, pge, pga, pgt


@njit
def _dbtran(hgg, vsg, di, ed, denl, deng, visl_pas, visg_pas, ang, surl):
    """
    Граничные скорости перехода в рассеянно-пузырьковый режим.

    :return: (vsl, vsg). Type: tuple
    """
    c = 2.0 * ((0.4 * surl) / ((denl - deng) * 9.81)) ** 0.5 * (denl / surl) ** 0.6 * (2.0 / di) ** 0.4
    vme = vsg + 1.5
    vsl = 0.0
    vmc = vme
    ratio = 1.0
    for _ in range(51):
        if hgg == 0.0:
            hg = vsg / vme
        else:
            hg = hgg
            vsg = hg * vme
            vsl = vme - vsg
        rhom = denl * (1.0 - hg) + deng * hg
        vism = visl_pas * (1.0 - hg) + visg_pas * hg
        re = di * rhom * vme / vism if vism > 0 else 0.0
        ffm = friction_factor(re, ed)
        denom = c * (ffm / 4.0) ** 0.4
        if denom == 0.0:
            break
        vmc = ((0.725 + 4.15 * math.sqrt(hg)) / denom) ** 0.8333
        ratio = vmc / vme if vme > 0 else 1.0
        if 0.99 <= ratio <= 1.01:
            break
        vme = (vmc + vme) / 2.0
    vm = (vmc + vme) / 2.0
    vsl = vm * (1.0 - hgg)
    if hgg > 0.0:
        vsg = vm * hgg
    return vsl, vsg


@njit
def _mpoint(di, ed, denl, deng, visl_pas, visg_pas, ang, surl):
    """
    Граничные точки переходов режима течения.

    :return: (vsgo, vsg1, vsl1, vsg2, vsl2, vsg3, vsl3). Type: tuple
    """
    alfa = 0.0174533 * ang
    dmin = 19.0 * math.sqrt((denl - deng) * surl / (denl**2 * 9.81))
    if ang > 70.0 and di > dmin * 0.95:
        vsl_tmp = 0.001
        vsgo = (vsl_tmp + 1.15 * (9.81 * (denl - deng) * surl / denl**2) ** 0.25 * math.sin(alfa)) / 3.0
    else:
        vsgo = -1.0

    vsg3 = 3.1 * (surl * 9.81 * math.sin(alfa) * (denl - deng)) ** 0.25 / math.sqrt(deng)

    vsg1, vsl1 = -1.0, -1.0
    if vsgo > 0.0:
        vsl1, vsg1 = _dbtran(0.25, -1.0, di, ed, denl, deng, visl_pas, visg_pas, ang, surl)

    vsg2 = 0.2
    vsl2, vsg2 = _dbtran(0.76, vsg2, di, ed, denl, deng, visl_pas, visg_pas, ang, surl)

    vsl3 = 0.0
    if vsg2 >= vsg3:
        vsg2 = vsg3
        vsl2, _ = _dbtran(0.0, vsg2, di, ed, denl, deng, visl_pas, visg_pas, ang, surl)
        vsl3 = vsl2
        if vsg1 < vsg2:
            return vsgo, vsg1, vsl1, vsg2, vsl2, vsg3, vsl3
        vsg1 = vsg2
        return vsgo, vsg1, vsl1, vsg2, vsl2, vsg3, vsl3

    vsl3 = vsg3 / 0.76 - vsg3
    return vsgo, vsg1, vsl1, vsg2, vsl2, vsg3, vsl3


@njit
def _fpup(vsl, vsg, di, ed, denl, deng, visl_pas, visg_pas, ang, surl):
    """
    Определить режим течения для восходящего наклонного/вертикального потока.

    :return: целочисленный код режима течения. Type: int
    """
    alfa = 0.0174533 * ang
    vsgo, vsg1, vsl1, vsg2, vsl2, vsg3, vsl3 = _mpoint(di, ed, denl, deng, visl_pas, visg_pas, ang, surl)

    if vsg >= vsg3:
        return FP_ANUL

    if vsg <= vsg2:
        vslb, _ = _dbtran(0.0, vsg, di, ed, denl, deng, visl_pas, visg_pas, ang, surl)
        if vsl < vslb:
            if vsgo > 0.0:
                vsgb = (vsl + 1.15 * (9.81 * (denl - deng) * surl / denl**2) ** 0.25 * math.sin(alfa)) / 3.0
                return FP_SLUG if vsg > vsgb else FP_BUBL
            else:
                return FP_SLUG
        else:
            return FP_DBUB
    else:
        vslb = vsg / 0.76 - vsg
        return FP_DBUB if vsl >= vslb else FP_SLUG


@njit
def _chkan(xmo2, ym, deld, ensc):
    """
    Проверка устойчивости кольцевого режима (критерий Барнеа).

    :return: (e, fpat_int). Type: tuple
    """
    ef = 4.0 * deld * (1.0 - deld)
    ec = ensc * (1.0 - 2.0 * deld) ** 2
    e = ef + ec
    if e > 0.12:
        return e, FP_SLUG
    delds = _itsafe(xmo2, ym, 0.0, 0.0, 0.0, 0.0, 5, 0.00001, 0.499, 0.00001)
    fpat = FP_SLUG if delds < deld else FP_ANUL
    return e, fpat


@njit
def _anmist(angr, di, ed, denl, deng, visl_pas, visg_pas, vsl, vsg, surl):
    """
    Градиент давления для кольцево-туманного режима (Па/м).

    :return: (fpat_int, e, pgf, pge, pga, pgt). Type: tuple
    """
    x = (deng / denl) ** 0.5 * 10000.0 * vsg * visg_pas / surl
    fe = 1.0 - math.exp(-0.125 * (x - 1.5))
    fe = max(0.0, min(1.0, fe))

    c = 300.0 if fe > 0.9 else 24.0 * (denl / deng) ** (1.0 / 3.0)

    alfc = 1.0 / (1.0 + fe * vsl / vsg)
    vsc = vsg + fe * vsl
    denc = deng * alfc + denl * (1.0 - alfc)
    visc = visg_pas * alfc + visl_pas * (1.0 - alfc)
    recs = denc * vsc * di / visc if visc > 0 else 0.0
    ffcs = friction_factor_fanning(recs, ed)
    rels = denl * vsl * di / visl_pas if visl_pas > 0 else 0.0
    ffls = friction_factor_fanning(rels, ed)

    if fe < 0.9999:
        relf = denl * vsl * (1.0 - fe) * di / visl_pas if visl_pas > 0 else 0.0
        fflf = friction_factor_fanning(relf, ed)
        a = (1.0 - fe) ** 2 * (fflf / ffls) if ffls > 0 else 1.0
    else:
        a = 1.0

    pgfcs = 4.0 * ffcs * denc * vsc * vsc / (2.0 * di)
    pgfls = 4.0 * ffls * denl * vsl * vsl / (2.0 * di)

    xm2 = pgfls / pgfcs if pgfcs > 0 else 0.0
    xmo2 = xm2 * a
    ym = 9.81 * math.sin(angr) * (denl - denc) / pgfcs if pgfcs > 0 else 0.0

    if fe < 0.9999:
        deld = _itsafe(xmo2, ym, c, 0.0, 0.0, 0.0, 4, 1e-6, 0.499, 1e-6)
        ec = 1.0 - alfc
        e, fpat = _chkan(xmo2, ym, deld, ec)
        if fpat == FP_SLUG:
            return FP_SLUG, e, 0.0, 0.0, 0.0, 0.0
        phic2 = (1.0 + c * deld) / (1.0 - 2.0 * deld) ** 5
    else:
        fe = 1.0
        deld = 0.0
        phic2 = 1.0
        e = 1.0 - alfc
        if e > 0.12:
            return FP_SLUG, e, 0.0, 0.0, 0.0, 0.0

    pgec = 9.81 * denc * math.sin(angr)
    pgfc = pgfcs * phic2
    pge = pgec
    pgf = pgfc
    pgt = pge + pgf
    pga = 0.0
    return FP_ANUL, e, pgf, pge, pga, pgt


@njit
def _bubble(angr, di, ed, denl, deng, visl_pas, visg_pas, vsl, vsg, surl, fpat):
    """
    Градиент давления для пузырькового/рассеянно-пузырькового режима (Па/м).

    :param fpat: код режима течения (FP_BUBL или FP_DBUB). Type: int
    :return: (e, pgf, pge, pga, pgt). Type: tuple
    """
    ens = vsl / (vsl + vsg) if (vsl + vsg) > 0 else 1.0
    visns = visl_pas * ens + visg_pas * (1.0 - ens)
    vs = 1.53 * (surl * 9.81 * (denl - deng) / denl**2) ** 0.25

    if fpat == FP_DBUB:
        e = ens
    else:
        emin = ens
        emax = 0.999
        e = _itsafe(vsl, vsg, vs, 0.0, 0.0, 0.0, 1, emin, emax, 0.001)

    den = denl * e + deng * (1.0 - e)
    pge = den * math.sin(angr) * 9.81
    re = den * (vsl + vsg) * di / visns if visns > 0 else 0.0
    ff = friction_factor(re, ed)
    pgf = 0.5 * den * ff * (vsl + vsg) ** 2 / di
    pga = 0.0
    pgt = pge + pgf
    return e, pgf, pge, pga, pgt


@njit
def _slug(angr, di, ed, denl, deng, visl_pas, visg_pas, vsl, vsg, surl):
    """
    Градиент давления для пробкового режима (Па/м).

    :return: (error_code, e, pgf, pge, pga, pgt); error_code 0=ok, 1/2/3=ошибка. Type: tuple
    """
    lls = 30.0 * di
    vtb = 1.2 * (vsl + vsg) + 0.35 * math.sqrt(9.81 * di * (denl - deng) / denl)
    vs = 1.53 * (9.81 * surl * (denl - deng) / denl**2) ** 0.25
    alfls = vsg / (0.425 + 2.65 * (vsl + vsg))

    alftb = _itsafe(vsl, vsg, vtb, vs, alfls, di, 2, 0.7, 0.9999, 1e-6)

    vltb = 9.916 * math.sqrt(9.81 * di * (1.0 - math.sqrt(max(alftb, 0.0))))
    vlls = vtb - (vtb + vltb) * (1.0 - alftb) / (1.0 - alfls)
    vgls = 1.2 * (vsl + vsg) + 1.53 * (9.81 * surl * (denl - deng) / denl**2) ** 0.25 * (1.0 - alfls) ** 0.5
    if alfls > 0.25:
        vgls = vlls
    vgtb = vtb * (1.0 - alfls / alftb) + vgls * alfls / alftb
    beta1 = (vlls * (1.0 - alfls) - vsl) / (vltb * (1.0 - alftb) + vlls * (1.0 - alfls))
    beta2 = (vsg - alfls * vgls) / (alftb * vgtb - alfls * vgls)

    beta = (beta1 + beta2) / 2.0
    if beta <= 0.0 or beta >= 1.0:
        return 1, 0.0, 0.0, 0.0, 0.0, 0.0

    lsu = lls / (1.0 - beta)
    ltb = lsu - lls

    g_nuss = visl_pas / (9.81 * (denl - deng))
    deln = _itsafe(di, vtb, vgls, vsl, vsg, g_nuss, 3, 1e-5, 0.499 * di, 1e-6)

    alftbn = (1.0 - 2.0 * deln / di) ** 2
    vgtbn = (vtb * alftbn - (vtb - vgls) * alfls) / alftbn if alftbn > 0 else 0.0
    vltbn = (vgtbn * alftbn - (vsl + vsg)) / (1.0 - alftbn) if (1.0 - alftbn) != 0 else 0.0
    lc = (vltbn + vtb) ** 2 / (2.0 * 9.81)

    ind = 0
    alftba = alftb
    if lc > 0.75 * ltb:
        ind = 1
        c_ = (vsg - vgls * alfls) / vtb
        d_ = 1.0 - vsg / vtb
        e_ = vtb - vlls
        f_ = (-2.0 * d_ * c_ * lls - 2.0 * (e_ * (1.0 - alfls)) ** 2 / 9.81) / d_**2
        g_ = (c_ * lls / d_) ** 2
        h_ = f_ * f_ - 4.0 * g_
        if h_ <= 0.0:
            return 2, 0.0, 0.0, 0.0, 0.0, 0.0
        ltb1 = (-f_ + math.sqrt(h_)) / 2.0
        ltb2 = (-f_ - math.sqrt(h_)) / 2.0
        if ltb1 <= 0.0 and ltb2 <= 0.0:
            return 3, 0.0, 0.0, 0.0, 0.0, 0.0
        ltb = max(ltb1, ltb2)
        alftba = 1.0 - 2.0 * (vtb - vlls) * (1.0 - alfls) / math.sqrt(2.0 * 9.81 * ltb)
        lsu = ltb + lls
        beta = ltb / lsu

    alfsu = alftba * beta + alfls * (1.0 - beta) if ind == 1 else alftb * beta + alfls * (1.0 - beta)
    esu = 1.0 - alfsu

    dens = denl * (1.0 - alfls) + deng * alfls
    pgels = 9.81 * math.sin(angr) * dens

    if ind == 1:
        pgetb = 9.81 * math.sin(angr) * (deng * alftba + denl * (1.0 - alftba))
    else:
        pgetb = 9.81 * math.sin(angr) * deng

    vslls = vlls * (1.0 - alfls)
    vsgls = vgls * alfls
    vmls = vslls + vsgls
    alfns = vsgls / vmls if vmls > 0 else 0.0
    visns = visl_pas * (1.0 - alfns) + visg_pas * alfns
    rels = dens * vmls * di / visns if visns > 0 else 0.0
    ffls = friction_factor(rels, ed)
    pgfls = dens * vmls**2 * ffls / (2.0 * di)

    pga = 0.0
    e = esu
    pge = pgels * (1.0 - beta) + pgetb * beta
    pgf = pgfls * (1.0 - beta)
    pgt = pge + pgf + pga
    return 0, e, pgf, pge, pga, pgt


@njit
def _ansari_core(di, ang1, roughness_d, vsl, vsg, rho_liq, rho_gas_kgm3, visl_pas, visg_pas, sigma, p_pa):
    """
    Ядро расчёта Ансари — все режимы течения. Возвращает целочисленный код режима.

    :return: (dpdl_g_pa, dpdl_f_pa, dpdl_a_pa, vsl, vsg, hl, fpat_int, err). Type: tuple
    """
    pgf_pa = 0.0
    pge_pa = 0.0
    pga_pa = 0.0
    hl = 0.0
    fpat = FP_NA
    err = 0

    angr = math.asin(math.sin(ang1 * _PI / 180.0))

    lam_l_den = vsl + vsg
    lam_l = vsl / lam_l_den if lam_l_den > 0 else 1.0

    if lam_l > 0.99999:
        fpat = FP_LIQ
        pgf_pa, pge_pa, pga_pa, pgt = _single1(angr, di, roughness_d, vsl, rho_liq, visl_pas, p_pa)
        hl = 1.0
    elif lam_l < 0.00001:
        fpat = FP_GAS
        pgf_pa, pge_pa, pga_pa, pgt = _single1(angr, di, roughness_d, vsg, rho_gas_kgm3, visg_pas, p_pa)
        hl = 0.0
    else:
        fpat = _fpup(vsl, vsg, di, roughness_d, rho_liq, rho_gas_kgm3, visl_pas, visg_pas, ang1, sigma)
        if fpat == FP_ANUL:
            fpat, hl, pgf_pa, pge_pa, pga_pa, pgt = _anmist(
                angr, di, roughness_d, rho_liq, rho_gas_kgm3, visl_pas, visg_pas, vsl, vsg, sigma
            )
            if fpat == FP_SLUG:
                ec, hl, pgf_pa, pge_pa, pga_pa, pgt = _slug(
                    angr, di, roughness_d, rho_liq, rho_gas_kgm3, visl_pas, visg_pas, vsl, vsg, sigma
                )
                if ec != 0:
                    err = ec
                    fpat = FP_NA
                else:
                    fpat = FP_SLUG
        elif fpat == FP_SLUG:
            ec, hl, pgf_pa, pge_pa, pga_pa, pgt = _slug(
                angr, di, roughness_d, rho_liq, rho_gas_kgm3, visl_pas, visg_pas, vsl, vsg, sigma
            )
            if ec != 0:
                err = ec
                fpat = FP_NA
        elif fpat in (FP_BUBL, FP_DBUB):
            hl, pgf_pa, pge_pa, pga_pa, pgt = _bubble(
                angr, di, roughness_d, rho_liq, rho_gas_kgm3, visl_pas, visg_pas, vsl, vsg, sigma, fpat
            )
        else:
            fpat = FP_NA

    return pge_pa, pgf_pa, pga_pa, vsl, vsg, hl, fpat, err


def ansari_gradient(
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
    Градиент давления Ансари для двухфазного восходящего течения — версия с Numba JIT.

    Действительна для восходящего течения (theta >= 75°). Углы ниже 75° фиксируются к 75.

    :param d_m: внутренний диаметр трубы, м. Type: float
    :param theta_deg: угол наклона от горизонтали, градусы. Type: float
    :param eps_m: шероховатость стенки трубы, м. Type: float
    :param ql_rcm3day: дебит жидкости при пластовых условиях, м3/сут. Type: float
    :param qg_rcm3day: дебит газа при пластовых условиях, м3/сут. Type: float
    :param mu_liq_cp: вязкость жидкости, сП. Type: float
    :param mu_gas_cp: вязкость газа, сП. Type: float
    :param sigma_l_Nm: поверхностное натяжение жидкость-газ, Н/м. Type: float
    :param rho_liq_kgm3: плотность жидкости, кг/м3. Type: float
    :param rho_gas_kgm3: плотность газа, кг/м3. Type: float
    :param p_atma: давление, атм. Type: float
    :param calibr_grav: калибровочный коэффициент гравитационного градиента. Type: float
    :param calibr_fric: калибровочный коэффициент градиента трения. Type: float
    :return: (dpdl_total, dpdl_grav, dpdl_fric, dpdl_acc, vsl, vsg, hl, fpat). Type: tuple
    """
    area = _PI * d_m**2 / 4.0
    roughness_d = eps_m / d_m if d_m > 0 else 0.0
    p_pa = p_atma * _CONVERT_ATMA_PA

    vsl = _CONVERT_SEC_DAY * ql_rcm3day / area if area > 0 else 0.0
    vsg = _CONVERT_SEC_DAY * qg_rcm3day / area if area > 0 else 0.0

    ang_orig = theta_deg
    ang1 = abs(theta_deg)
    ang1 = max(75.0, min(90.0, ang1))

    visl_pas = mu_liq_cp * 0.001
    visg_pas = mu_gas_cp * 0.001

    try:
        pge_pa, pgf_pa, pga_pa, vsl_out, vsg_out, hl, fpat_int, err = _ansari_core(
            d_m, ang1, roughness_d, vsl, vsg, rho_liq_kgm3, rho_gas_kgm3, visl_pas, visg_pas, sigma_l_Nm, p_pa
        )
        if err != 0:
            fpat_int = FP_NA
            pge_pa = pgf_pa = pga_pa = 0.0
            hl = 0.0
    except Exception:
        pge_pa = pgf_pa = pga_pa = 0.0
        hl = 0.0
        fpat_int = FP_NA

    c = _CONVERT_PA_ATMA
    sin_orig = math.sin(math.radians(ang_orig))
    sin_ang1 = math.sin(math.radians(ang1))
    if sin_ang1 != 0.0:
        dpdl_g = pge_pa * c * sin_orig / sin_ang1
    else:
        dpdl_g = 0.0
    dpdl_f = pgf_pa * c
    dpdl_a = pga_pa * c

    return (
        dpdl_g * calibr_grav + dpdl_f * calibr_fric,
        dpdl_g * calibr_grav,
        dpdl_f * calibr_fric,
        dpdl_a,
        vsl,
        vsg,
        hl,
        float(fpat_int),
    )
