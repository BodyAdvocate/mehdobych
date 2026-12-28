"""TUFFP Unified mechanistic model for two-phase pipe flow (Zhang et al., 2001-2003)."""

import math

from unfpy.core.numba_utils import njit

PI = 3.141592653589793
G = 9.81
CONVERT_PA_ATMA = 9.869232667160129e-06
CONVERT_SEC_DAY = 1.1574074074074073e-05

_E1 = 1e-4  # iteration tolerance
_FEC = 0.75  # max entrainment fraction
_HLSC = 0.36  # min slug holdup
_SURW = 0.0731  # water surface tension, N/m
_DENGO = 1.2  # air density at atm, kg/m3

# Flow pattern int codes (matches VBA)
FPT_LIQ = 200
FPT_GAS = 201
FPT_BUB = 202
FPT_INT = 203
FPT_STR = 204
FPT_SLUG = 205
FPT_DB = 206
FPT_ANN = 207
FPT_NA = 299


@njit
def _ff_haaland(re: float, ed: float) -> float:
    """
    Коэффициент трения Фаннинга по уравнению Хааланда с зонами ламинара и переходного режима.

    :param re: число Рейнольдса. Type: float
    :param ed: относительная шероховатость трубы. Type: float
    :return: коэффициент трения Фаннинга. Type: float
    """
    if re <= 0:
        return 0.0
    if re < 2000.0:
        return 16.0 / re
    fr3 = 1.0 / (3.6 * math.log10(6.9 / 3000.0 + (ed / 3.7) ** 1.11)) ** 2
    if re > 3000.0:
        return 1.0 / (3.6 * math.log10(6.9 / re + (ed / 3.7) ** 1.11)) ** 2
    # плавный переход ламинар-турбулентный
    fr2 = 16.0 / 2000.0
    return fr2 + (fr3 - fr2) * (re - 2000.0) / 1000.0


@njit
def _wetted_angle(af: float, axp: float, d: float) -> float:
    """
    Угол смачивания (полуугловой параметр) через итерацию Ньютона по площади.

    :param af: площадь поперечного сечения плёнки, м2. Type: float
    :param axp: площадь поперечного сечения трубы, м2. Type: float
    :param d: диаметр трубы, м. Type: float
    :return: параметр угла смачивания AN (рад). Type: float
    """
    if af >= axp:
        return 2.0 * PI
    an1 = PI * 0.5
    for _ in range(200):
        denom = math.cos(an1) - 1.0
        if abs(denom) < 1e-12:
            break
        an2 = an1 - 0.5 * (8.0 * af / d / d + math.sin(an1) - an1) / denom
        if an2 > 2.0 * PI:
            an2 = 1.5 * PI
        if an2 < 0.0:
            an2 = 1e-6
        if abs((an2 - an1) / (an1 + 1e-12)) <= _E1:
            return an2
        an1 = an2
    return an1


@njit
def _wetted_fraction(
    an: float, d: float, hlf: float, vsl_ref: float, vsg_ref: float, ang: float, denl: float, deng: float, surl: float
) -> float:
    """
    Доля смоченного периметра стенки (корреляция Grolman et al. 1996).

    :param an: угол смачивания из _wetted_angle. Type: float
    :param d: диаметр трубы, м. Type: float
    :param hlf: удержание жидкости в плёнке. Type: float
    :param vsl_ref: референтная скорость жидкости для корреляции. Type: float
    :param vsg_ref: референтная скорость газа. Type: float
    :param ang: угол наклона трубы от горизонтали, градусы. Type: float
    :param denl: плотность жидкости, кг/м3. Type: float
    :param deng: плотность газа, кг/м3. Type: float
    :param surl: поверхностное натяжение, Н/м. Type: float
    :return: доля смоченного периметра (0..1). Type: float
    """
    if abs(ang) >= 85.0:
        return 1.0
    th0 = an / (2.0 * PI)
    denom_cos = (denl - deng) * math.cos(math.radians(ang))
    if abs(denom_cos) < 1e-12 or (1.0 - hlf) <= 0:
        return 1.0
    th = (
        th0 * (_SURW / surl) ** 0.15
        + deng
        * (denl * vsl_ref * vsl_ref * d / surl) ** 0.25
        * (vsg_ref * vsg_ref / ((1.0 - hlf) ** 2 * G * d)) ** 0.8
        / denom_cos
    )
    return min(th, 1.0)


@njit
def _perimeters_and_hydraulics(d: float, th: float, af: float, ac: float, axp: float):
    """
    Смоченные периметры и гидравлические диаметры фаз.

    :param d: диаметр трубы. Type: float
    :param th: доля смоченного периметра. Type: float
    :param af: площадь плёнки, м2. Type: float
    :param ac: площадь ядра, м2. Type: float
    :param axp: площадь трубы, м2. Type: float
    :return: (SF, sc, si, DF, thf, DC). Type: tuple
    """
    SF = PI * d * th
    sc = PI * d * (1.0 - th)
    ab = d * d * (PI * th - math.sin(2.0 * th * PI) / 2.0) / 4.0
    si = (SF * (ab - af) + d * math.sin(PI * th) * af) / ab if ab > 1e-12 else SF
    DF = 4.0 * af / SF if SF > 1e-12 else d
    thf = 2.0 * af / (SF + si) if (SF + si) > 1e-12 else 0.0
    DC = 4.0 * ac / (sc + si) if (sc + si) > 1e-12 else d
    return SF, sc, si, DF, thf, DC


@njit
def _singlee(d: float, ed: float, ang: float, p_pa: float, den: float, v: float, vis_pasec: float):
    """
    Градиенты давления при однофазном течении (Па/м).

    :param d: диаметр, м. Type: float
    :param ed: относительная шероховатость. Type: float
    :param ang: угол наклона, градусы. Type: float
    :param p_pa: давление, Па. Type: float
    :param den: плотность, кг/м3. Type: float
    :param v: скорость, м/с. Type: float
    :param vis_pasec: вязкость, Па·с. Type: float
    :return: (ff, pgt, pgf, pge, pga) в Па/м. Type: tuple
    """
    pge = -den * math.sin(math.radians(ang)) * G
    re = abs(d * den * v / vis_pasec) if vis_pasec > 0 else 0.0
    ff = _ff_haaland(re, ed)
    pgf = -2.0 * ff * den * v * v / d if d > 0 else 0.0
    ekk = den * v * v / p_pa if p_pa > 0 else 0.0
    if ekk > 0.95:
        ekk = 0.95
    pgt_raw = (pge + pgf) / (1.0 - ekk) if (1.0 - ekk) > 0 else pge + pgf
    pga = pgt_raw * ekk
    pgt = pge + pgf + pga
    # жидкость: ускорение не учитывается
    if den > 400.0:
        pgt = pge + pgf
        pga = 0.0
    return ff, pgt, pgf, pge, pga


@njit
def _dbflow(d: float, ed: float, ang: float, vsl: float, vsg: float, denl: float, deng: float, visl_pasec: float):
    """
    Градиенты давления при дисперсно-пузырьковом течении (Па/м).

    :param d: диаметр, м. Type: float
    :param ed: относительная шероховатость. Type: float
    :param ang: угол наклона, градусы. Type: float
    :param vsl: приведённая скорость жидкости, м/с. Type: float
    :param vsg: приведённая скорость газа, м/с. Type: float
    :param denl: плотность жидкости. Type: float
    :param deng: плотность газа. Type: float
    :param visl_pasec: вязкость жидкости, Па·с. Type: float
    :return: (hl, fm, pgt, pgf, pge, pga). Type: tuple
    """
    vm = vsg + vsl
    hl = vsl / vm if vm > 0 else 1.0
    denm = (1.0 - hl) * deng + hl * denl
    dens = denm + hl * (denl - denm) / 3.0
    rem1 = abs(dens * d * vm / visl_pasec) if visl_pasec > 0 else 0.0
    fm = _ff_haaland(rem1, ed)
    pgf = -2.0 * fm * dens * vm**2 / d if d > 0 else 0.0
    pge = -G * denm * math.sin(math.radians(ang))
    pga = 0.0
    pgt = pgf + pge + pga
    return hl, fm, pgt, pgf, pge, pga


@njit
def _buflow(
    d: float, ed: float, ang: float, vsl: float, vsg: float, denl: float, deng: float, visl_pasec: float, surl: float
):
    """
    Градиенты давления при пузырьковом течении (Па/м).

    :param d: диаметр, м. Type: float
    :param ed: относительная шероховатость. Type: float
    :param ang: угол наклона, градусы. Type: float
    :param vsl: приведённая скорость жидкости, м/с. Type: float
    :param vsg: приведённая скорость газа, м/с. Type: float
    :param denl: плотность жидкости. Type: float
    :param deng: плотность газа. Type: float
    :param visl_pasec: вязкость жидкости, Па·с. Type: float
    :param surl: поверхностное натяжение, Н/м. Type: float
    :return: (hl, fm, pgt, pgf, pge, pga). Type: tuple
    """
    vm = vsg + vsl
    vo = 1.53 * (G * (denl - deng) * surl / denl / denl) ** 0.25 * math.sin(math.radians(ang))
    if abs(ang) < 10.0 or abs(vo) < 1e-12:
        hl = vsl / vm if vm > 0 else 1.0
    else:
        disc = (vm - vo) ** 2 + 4.0 * vsl * vo
        hl = (math.sqrt(max(disc, 0.0)) - vsg - vsl + vo) / (2.0 * vo)
        hl = max(0.0, min(1.0, hl))
    denm = (1.0 - hl) * deng + hl * denl
    dens = denm + hl * (denl - denm) / 3.0
    rem1 = abs(dens * d * vm / visl_pasec) if visl_pasec > 0 else 0.0
    fm = _ff_haaland(rem1, ed)
    pgf = -2.0 * fm * dens * vm**2 / d if d > 0 else 0.0
    pge = -G * denm * math.sin(math.radians(ang))
    pga = 0.0
    pgt = pgf + pge + pga
    return hl, fm, pgt, pgf, pge, pga


@njit
def _entrainment(
    deng: float, vsg: float, d: float, visg_pasec: float, surl: float, denl: float, vsl_ref: float, visl_pasec: float
) -> float:
    """
    Доля захваченной жидкости по Oliemans et al. (1986).

    :param deng: плотность газа, кг/м3. Type: float
    :param vsg: приведённая скорость газа, м/с. Type: float
    :param d: диаметр, м. Type: float
    :param visg_pasec: вязкость газа, Па·с. Type: float
    :param surl: поверхностное натяжение, Н/м. Type: float
    :param denl: плотность жидкости, кг/м3. Type: float
    :param vsl_ref: референтная скорость жидкости, м/с. Type: float
    :param visl_pasec: вязкость жидкости, Па·с. Type: float
    :return: доля захваченной жидкости. Type: float
    """
    resg = abs(deng * vsg * d / visg_pasec) if visg_pasec > 0 else 1.0
    web = abs(deng * vsg * vsg * d / surl) if surl > 0 else 0.0
    fro = abs(math.sqrt(G * d) / vsg) if vsg > 0 else 0.0
    resl = abs(denl * vsl_ref * d / visl_pasec) if visl_pasec > 0 else 0.0
    ccc = (
        (
            0.003
            * web**1.8
            * fro**0.92
            * resl**0.7
            * (denl / deng) ** 0.38
            * (visl_pasec / visg_pasec) ** 0.97
            / resg**1.24
        )
        if resg > 0
        else 0.0
    )
    fe = ccc / (1.0 + ccc) if (1.0 + ccc) > 0 else 0.0
    return min(fe, _FEC)


@njit
def _buslug(d: float, vsl: float) -> float:
    """
    Критическая скорость перехода пузырьковый → снарядный режим.

    :param d: диаметр, м. Type: float
    :param vsl: приведённая скорость жидкости, м/с. Type: float
    :return: критическая скорость газа vbu. Type: float
    """
    vo = 0.35 * math.sqrt(G * d)
    hgc = 0.25
    return vsl * hgc / (1.0 - hgc) + vo * hgc


@njit
def _dislug(
    d: float, ed: float, ang: float, vsg: float, denl: float, deng: float, visl_pasec: float, surl: float
) -> float:
    """
    Переход дисперсно-пузырьковый → снарядный: критическая скорость жидкости (vdb).

    :param d: диаметр трубы, м. Type: float
    :param ed: относительная шероховатость. Type: float
    :param ang: угол наклона, градусы. Type: float
    :param vsg: приведённая скорость газа, м/с. Type: float
    :param denl: плотность жидкости, кг/м3. Type: float
    :param deng: плотность газа, кг/м3. Type: float
    :param visl_pasec: вязкость жидкости, Па·с. Type: float
    :param surl: поверхностное натяжение, Н/м. Type: float
    :return: критическая скорость жидкости vdb. Type: float
    """
    cc = 1.25 - 0.5 * abs(math.sin(math.radians(ang)))

    # Метод 1: баланс импульса
    vdb1 = 2.0
    for _i in range(100):
        vm = vdb1 + vsg
        hlb = vdb1 / vm if vm > 0 else 0.0
        denm = (1.0 - hlb) * deng + hlb * denl
        rem1 = abs(denm * d * vm / visl_pasec) if visl_pasec > 0 else 0.0
        fm = _ff_haaland(rem1, ed)
        denom = fm * denm
        numer = (1.0 / hlb - 1.0) * 6.32 * cc * math.sqrt((denl - deng) * G * surl) if hlb > 0 else 0.0
        vmn = math.sqrt(numer / denom) if denom > 0 else vm
        if abs((vmn - vm) / (vm + 1e-12)) <= _E1:
            break
        vm = (vmn + 19.0 * vm) / 20.0
        vdb1 = max(vm - vsg, 1e-6)
    vdb1 = max(vmn - vsg, 1e-6)

    # Метод 2: максимальная упаковка пузырей
    ve = 2.0
    for _ in range(200):
        hlb = ve / (vsg + ve) if (vsg + ve) > 0 else 0.0
        vm2 = vsg + ve
        denm2 = (1.0 - hlb) * deng + hlb * denl
        rem2 = abs(denm2 * d * vm2 / visl_pasec) if visl_pasec > 0 else 0.0
        fm2 = _ff_haaland(rem2, ed)
        dc = 2.0 * math.sqrt(0.4 * surl / ((denl - deng) * G)) if (denl - deng) > 0 else d
        dv = (denl / surl) ** 0.6 * (2.0 * fm2 / d) ** 0.4 if (surl > 0 and d > 0) else 0.0
        en = 4.15 * math.sqrt(1.0 - hlb) + 0.725
        vn = (en / (dc * dv)) ** 0.83 - vsg if (dc * dv > 0) else ve
        if abs((vn - ve) / (ve + 1e-12)) <= _E1:
            break
        ve = (vn + 9.0 * ve) / 10.0
    vdb2 = max(vn, 1e-6)

    return max(vdb1, vdb2)


@njit
def _stslug(
    d: float,
    ed: float,
    ang: float,
    vsg: float,
    denl: float,
    deng: float,
    visl_pasec: float,
    visg_pasec: float,
    surl: float,
) -> float:
    """
    Переход снарядный → расслоённый/кольцевой для нисходящего/горизонтального течения.

    :param d: диаметр, м. Type: float
    :param ed: относительная шероховатость. Type: float
    :param ang: угол наклона, градусы (<=0). Type: float
    :param vsg: приведённая скорость газа, м/с. Type: float
    :param denl: плотность жидкости. Type: float
    :param deng: плотность газа. Type: float
    :param visl_pasec: вязкость жидкости, Па·с. Type: float
    :param visg_pasec: вязкость газа, Па·с. Type: float
    :param surl: поверхностное натяжение. Type: float
    :return: критическая скорость жидкости vst. Type: float
    """
    axp = PI * d * d / 4.0
    cs = (32.0 * math.cos(math.radians(ang)) ** 2 + 16.0 * math.sin(math.radians(ang)) ** 2) * d
    cc = 1.25 - 0.5 * abs(math.sin(math.radians(ang)))
    vdb = _dislug(d, ed, ang, vsg, denl, deng, visl_pasec, surl)

    vst = 0.5
    vm = vst + vsg
    hls = 1.0 / (1.0 + (vm / 8.66) ** 1.39)
    hls = max(hls, _HLSC)
    feo = 0.0
    hlfo = vst / vm if vm > 0 else 0.0
    hlso = hls

    for _ in range(200):
        if vst > vdb:
            vst = vdb
            break

        fe = _entrainment(deng, vsg, d, visg_pasec, surl, denl, vst, visl_pasec)
        fe = (fe + 9.0 * feo) / 10.0
        feo = fe

        vt = (
            1.3 * vm
            + (0.54 * math.cos(math.radians(ang)) + 0.35 * math.sin(math.radians(ang)))
            * math.sqrt(G * d * (denl - deng) / denl)
            if denl > 0
            else 1.3 * vm
        )

        hlf_new = ((hls * (vt - vm) + vst) * (vsg + vst * fe) - vt * vst * fe) / (vt * vsg) if vt * vsg > 0 else hlfo
        if hlf_new <= 0.0:
            hlf_new = abs(hlf_new)
        if hlf_new >= 1.0:
            hlf_new = 1.0 / hlf_new if hlf_new > 0 else 0.5
        hlf = (hlf_new + 9.0 * hlfo) / 10.0
        hlfo = hlf

        hlc = (1.0 - hlf) * vst * fe / (vm - vst * (1.0 - fe)) if (vm - vst * (1.0 - fe)) != 0 else 0.0
        hlc = max(hlc, 0.0)
        af = hlf * axp
        ac = (1.0 - hlf) * axp

        an = _wetted_angle(af, axp, d)
        th = _wetted_fraction(an, d, hlf, vst, vsg, ang, denl, deng, surl)
        SF, sc, si, DF, thf, DC = _perimeters_and_hydraulics(d, th, af, ac, axp)

        vf = vst * (1.0 - fe) / hlf if hlf > 0 else 0.0
        vc = (vm - vst * (1.0 - fe)) / (1.0 - hlf) if (1.0 - hlf) > 0 else 0.0
        denc = (denl * hlc + deng * (1.0 - hlf - hlc)) / (1.0 - hlf) if (1.0 - hlf) > 0 else deng

        ref = abs(denl * vf * DF / visl_pasec) if visl_pasec > 0 else 0.0
        rec = abs(deng * vc * DC / visg_pasec) if visg_pasec > 0 else 0.0
        ff = 0.046 / max(ref, 1e-3) ** 0.2
        fc = 0.046 / max(rec, 1e-3) ** 0.2

        vsgt = 5.0 * math.sqrt(_DENGO / deng) if deng > 0 else 5.0
        fi = fc * (1.0 + 15.0 * (2.0 * thf / d) ** 0.5 * (vsg / vsgt - 1.0)) if d > 0 else fc
        fi = max(fi, fc)

        term = (
            (
                sc * fc * deng * vc * abs(vc) / (2.0 * ac)
                + si * fi * deng * (vc - vf) * abs(vc - vf) * (1.0 / af + 1.0 / ac) / 2.0
                - (denl - denc) * G * math.sin(math.radians(ang))
            )
            if (ac > 0 and af > 0)
            else 0.0
        )
        abcd = term * af * 2.0 / (SF * ff * denl) if (SF * ff * denl) > 0 else 0.0

        if abcd < 0.0:
            vfn = vf * 0.9
        else:
            vfn = math.sqrt(abcd)

        if abs((vfn - vf) / (vf + 1e-12)) <= _E1:
            vst = vfn * hlf / (1.0 - fe) if (1.0 - fe) > 0 else vst
            break

        vf = (vfn + 9.0 * vf) / 10.0
        vst = vf * hlf / (1.0 - fe) if (1.0 - fe) > 0 else vst
        vm = vst + vsg

        dpex = (
            ((denl * (vm - vf) * (vt - vf) * hlf + denc * (vm - vc) * (vt - vc) * (1.0 - hlf)) * d / cs / 4.0)
            if cs > 0
            else 0.0
        )
        remx = abs(d * vm * denl / visl_pasec) if visl_pasec > 0 else 0.0
        fm = 1.0 / (3.6 * math.log10(6.9 / max(remx, 1.0) + (ed / 3.7) ** 1.11)) ** 2
        dpsl = fm * denl * vm * vm / 2.0
        ad = (
            (dpsl + dpex) / (3.16 * cc * math.sqrt(surl * (denl - deng) * G)) if (surl * (denl - deng) * G) > 0 else 1.0
        )
        hls = 1.0 / (1.0 + ad)
        hls = max(hls, _HLSC)
        hls = (hls + 9.0 * hlso) / 10.0
        hlso = hls

    return min(vst, vdb)


@njit
def _anslug(
    d: float,
    ed: float,
    ang: float,
    vsl: float,
    denl: float,
    deng: float,
    visl_pasec: float,
    visg_pasec: float,
    surl: float,
) -> float:
    """
    Переход снарядный → кольцевой для восходящего течения: критическая скорость газа (van).

    :param d: диаметр, м. Type: float
    :param ed: относительная шероховатость. Type: float
    :param ang: угол наклона, градусы (>0). Type: float
    :param vsl: приведённая скорость жидкости, м/с. Type: float
    :param denl: плотность жидкости. Type: float
    :param deng: плотность газа. Type: float
    :param visl_pasec: вязкость жидкости, Па·с. Type: float
    :param visg_pasec: вязкость газа, Па·с. Type: float
    :param surl: поверхностное натяжение. Type: float
    :return: критическая скорость газа кольцевого перехода. Type: float
    """
    axp = PI * d * d / 4.0
    cs = (32.0 * math.cos(math.radians(ang)) ** 2 + 16.0 * math.sin(math.radians(ang)) ** 2) * d
    cc = 1.25 - 0.5 * abs(math.sin(math.radians(ang)))
    an1 = PI * 0.5

    van = 10.0
    vm = vsl + van
    hls = 1.0 / (1.0 + (vm / 8.66) ** 1.39)
    hls = max(hls, _HLSC)
    hlso = hls
    feo = 0.0
    hlfo = vsl / vm if vm > 0 else 0.0

    for _ in range(200):
        fe = _entrainment(deng, van, d, visg_pasec, surl, denl, vsl, visl_pasec)
        fe = (fe + 9.0 * feo) / 10.0
        feo = fe

        vt = (
            (
                1.3 * vm
                + (0.54 * math.cos(math.radians(ang)) + 0.35 * math.sin(math.radians(ang)))
                * math.sqrt(G * d * (denl - deng) / denl)
            )
            if denl > 0
            else 1.3 * vm
        )

        hlf_new = ((hls * (vt - vm) + vsl) * (van + vsl * fe) - vt * vsl * fe) / (vt * van) if vt * van > 0 else hlfo
        if hlf_new <= 0.0:
            hlf_new = abs(hlf_new)
        if hlf_new >= 1.0:
            hlf_new = 1.0 / hlf_new if hlf_new > 0 else 0.5
        hlf = (hlf_new + 9.0 * hlfo) / 10.0
        hlfo = hlf

        hlc = (1.0 - hlf) * vsl * fe / (vm - vsl * (1.0 - fe)) if abs(vm - vsl * (1.0 - fe)) > 1e-12 else 0.0
        hlc = max(hlc, 0.0)
        af = hlf * axp
        ac = (1.0 - hlf) * axp

        an2 = an1
        for _ in range(200):
            denom = math.cos(an2) - 1.0
            if abs(denom) < 1e-12:
                break
            an2_new = an2 - 0.5 * (8.0 * af / d / d + math.sin(an2) - an2) / denom
            an2_new = max(min(an2_new, 2.0 * PI), 0.25 * PI)
            if abs((an2_new - an2) / (an2 + 1e-12)) <= _E1:
                an2 = an2_new
                break
            an2 = an2_new
        an = min(an2, 2.0 * PI)

        th = _wetted_fraction(an, d, hlf, vsl, van, ang, denl, deng, surl)
        SF, sc, si, DF, thf, DC = _perimeters_and_hydraulics(d, th, af, ac, axp)

        vf = vsl * (1.0 - fe) / hlf if hlf > 0 else 0.0
        vc = (vm - vsl * (1.0 - fe)) / (1.0 - hlf) if (1.0 - hlf) > 0 else 0.0
        denc = (denl * hlc + deng * (1.0 - hlf - hlc)) / (1.0 - hlf) if (1.0 - hlf) > 0 else deng

        ref = abs(denl * vf * DF / visl_pasec) if visl_pasec > 0 else 0.0
        rec = abs(deng * vc * DC / visg_pasec) if visg_pasec > 0 else 0.0

        fr2 = 16.0 / 2000.0
        fr3 = 1.0 / (3.6 * math.log10(6.9 / 3000.0 + (ed / 3.7) ** 1.11)) ** 2
        if ref < 2000.0:
            ff = 16.0 / max(ref, 1e-6)
        elif ref > 3000.0:
            ff = 1.0 / (3.6 * math.log10(6.9 / ref + (ed / 3.7) ** 1.11)) ** 2
        else:
            ff = fr2 + (fr3 - fr2) * (ref - 2000.0) / 1000.0
        fc = 1.0 / (3.6 * math.log10(6.9 / max(rec, 1.0) + (ed / 3.7) ** 1.11)) ** 2

        vsgt = 5.0 * math.sqrt(_DENGO / deng) if deng > 0 else 5.0
        fi = fc * (1.0 + 15.0 * (2.0 * thf / d) ** 0.5 * (van / vsgt - 1.0)) if d > 0 else fc
        fi = max(fi, fc)

        abcd = (
            (
                (
                    SF * ff * denl * vf * abs(vf) / (2.0 * af)
                    - sc * fc * deng * vc * vc / (2.0 * ac)
                    + (denl - denc) * G * math.sin(math.radians(ang))
                )
                * 2.0
                / (si * fi * deng * (1.0 / af + 1.0 / ac))
            )
            if (af > 0 and ac > 0 and si > 0)
            else 0.0
        )

        vcn = math.sqrt(abcd) + vf if abcd >= 0 else vc * 0.9

        if abs((vcn - vc) / (vc + 1e-12)) <= _E1:
            van = vcn * (1.0 - hlf) - vsl * fe
            break

        vc = (vcn + 9.0 * vc) / 10.0
        van = vc * (1.0 - hlf) - vsl * fe
        vm = vsl + van

        dpex = (
            ((denl * (vm - vf) * (vt - vf) * hlf + denc * (vm - vc) * (vt - vc) * (1.0 - hlf)) * d / cs / 4.0)
            if cs > 0
            else 0.0
        )
        remx = abs(d * vm * denl / visl_pasec) if visl_pasec > 0 else 0.0
        fm = 1.0 / (3.6 * math.log10(6.9 / max(remx, 1.0) + (ed / 3.7) ** 1.11)) ** 2
        dpsl = fm * denl * vm * vm / 2.0
        ad = (
            (dpsl + dpex) / (3.16 * cc * math.sqrt(surl * (denl - deng) * G)) if (surl * (denl - deng) * G) > 0 else 1.0
        )
        hls = 1.0 / (1.0 + ad)
        hls = max(hls, _HLSC)
        hls = (hls + 9.0 * hlso) / 10.0
        hlso = hls

    return van


@njit
def _itflow(
    d: float,
    ed: float,
    ang: float,
    vsl: float,
    vsg: float,
    denl: float,
    deng: float,
    visl_pasec: float,
    visg_pasec: float,
    surl: float,
):
    """
    Градиенты давления при перемежающемся (снарядном) течении (Па/м).

    :param d: диаметр, м. Type: float
    :param ed: относительная шероховатость. Type: float
    :param ang: угол наклона, градусы. Type: float
    :param vsl: приведённая скорость жидкости, м/с. Type: float
    :param vsg: приведённая скорость газа, м/с. Type: float
    :param denl: плотность жидкости. Type: float
    :param deng: плотность газа. Type: float
    :param visl_pasec: вязкость жидкости, Па·с. Type: float
    :param visg_pasec: вязкость газа, Па·с. Type: float
    :param surl: поверхностное натяжение. Type: float
    :return: (hl, ff, pgt, pgf, fpt, cu, hlf, vf, fqn, rsu, hls, icon, vc, cs, cf, pgg, pga). Type: tuple
    """
    axp = PI * d * d / 4.0
    vm = vsl + vsg
    hls = 1.0 / (1.0 + (vm / 8.66) ** 1.39)
    hls = max(hls, _HLSC)
    hlso = hls
    vt = (
        (
            1.3 * vm
            + (0.54 * math.cos(math.radians(ang)) + 0.35 * math.sin(math.radians(ang)))
            * math.sqrt(G * d * (denl - deng) / denl)
        )
        if denl > 0
        else 1.3 * vm
    )
    cs = (32.0 * math.cos(math.radians(ang)) ** 2 + 16.0 * math.sin(math.radians(ang)) ** 2) * d
    cc = 1.25 - 0.5 * abs(math.sin(math.radians(ang)))

    cf = cs * vm / vsl - cs if vsl > 0 else cs
    cf = max(cf, 1e-6)
    hlf = vsl / vm if vm > 0 else 1.0
    vf = hlf
    icon = 0
    fpt = FPT_INT

    for icon in range(101):
        cu = cf + cs
        vfn = (
            ((cu * vsl - cs * hls * vm) * vt / (cf * vt * hls + cu * (vsl - hls * vm)))
            if abs(cf * vt * hls + cu * (vsl - hls * vm)) > 1e-12
            else vf
        )
        vf = (vfn + 9.0 * vf) / 10.0

        hlfn = (cf * vt * hls + cu * (vsl - hls * vm)) / (cf * vt) if abs(cf * vt) > 1e-12 else hlf
        if hlfn <= 0.0 or hlfn >= 1.0:
            hlfn = vsl / vm if vm > 0 else 0.5
        hlf = (hlfn + 4.0 * hlf) / 5.0

        vc = (vm - hlf * vf) / (1.0 - hlf) if (1.0 - hlf) > 1e-12 else 0.0
        af = hlf * axp
        ac = (1.0 - hlf) * axp

        dpex = (
            ((denl * (vm - vf) * (vt - vf) * hlf + deng * (vm - vc) * (vt - vc) * (1.0 - hlf)) * d / cs / 4.0)
            if cs > 0
            else 0.0
        )
        rem1 = abs(denl * vm * d / visl_pasec) if visl_pasec > 0 else 0.0
        fm = 1.0 / (3.6 * math.log10(6.9 / max(rem1, 1.0) + (ed / 3.7) ** 1.11)) ** 2
        dpsl = fm * denl * vm * vm / 2.0
        ad = (
            (dpsl + dpex) / (3.16 * cc * math.sqrt(surl * (denl - deng) * G)) if (surl * (denl - deng) * G) > 0 else 1.0
        )
        hls = 1.0 / (1.0 + ad)
        hls = max(hls, _HLSC)
        hls = (hls + 9.0 * hlso) / 10.0
        hlso = hls

        an = _wetted_angle(af, axp, d)
        vsgf = vc * (1.0 - hlf)
        vslf = vf * hlf
        th = _wetted_fraction(an, d, hlf, vslf, vsgf, ang, denl, deng, surl)
        SF, sc, si, DF, thf, DC = _perimeters_and_hydraulics(d, th, af, ac, axp)

        ref = abs(denl * vf * DF / visl_pasec) if visl_pasec > 0 else 0.0
        rec = abs(deng * vc * DC / visg_pasec) if visg_pasec > 0 else 0.0

        fr2 = 16.0 / 2000.0
        fr3 = 1.0 / (3.6 * math.log10(6.9 / 3000.0 + (ed / 3.7) ** 1.11)) ** 2
        if ref < 2000.0:
            ff = 16.0 / max(ref, 1e-6)
        elif ref > 3000.0:
            ff = 1.0 / (3.6 * math.log10(6.9 / ref + (ed / 3.7) ** 1.11)) ** 2
        else:
            ff = fr2 + (fr3 - fr2) * (ref - 2000.0) / 1000.0

        if rec < 2000.0:
            fc = 16.0 / max(rec, 1e-6)
        elif rec > 3000.0:
            # VBA использует отрицательный знак внутри log — воспроизведено точно
            val = -3.6 * math.log10(6.9 / rec + (ed / 3.7) ** 1.11)
            fc = 1.0 / val**2 if abs(val) > 1e-12 else 0.0
        else:
            fc = fr2 + (fr3 - fr2) * (rec - 2000.0) / 1000.0

        vsgt = 5.0 * math.sqrt(_DENGO / deng) if deng > 0 else 5.0
        fi = fc * (1.0 + 15.0 * (2.0 * thf / d) ** 0.5 * (vsgf / vsgt - 1.0)) if d > 0 else fc
        fi = max(fi, fc)
        fi = min(fi, 1.0)

        fsl = denl * (vm - vf) * (vt - vf) - deng * (vm - vc) * (vt - vc)
        abcd = (
            SF * ff * denl * vf * abs(vf) / 2.0 / max(af, 1e-12)
            - sc * fc * deng * vc * abs(vc) / 2.0 / max(ac, 1e-12)
            - si * fi * deng * (vc - vf) * abs(vc - vf) / 2.0 * (1.0 / max(af, 1e-12) + 1.0 / max(ac, 1e-12))
            + (denl - deng) * G * math.sin(math.radians(ang))
        )
        abef = (
            3.0 * SF * visl_pasec * vf / max(thf, 1e-12) / max(af, 1e-12)
            - SF * fi * deng * (vc - vf) * abs(vc - vf) / 4.0 / max(af, 1e-12)
            - sc * fc * deng * vc * abs(vc) / 2.0 / max(ac, 1e-12)
            - si * fi * deng * (vc - vf) * abs(vc - vf) / 2.0 * (1.0 / max(af, 1e-12) + 1.0 / max(ac, 1e-12))
            + (denl - deng) * G * math.sin(math.radians(ang))
        )

        cfn = fsl / abcd if abs(abcd) > 1e-12 else cf
        cfm = fsl / abef if abs(abef) > 1e-12 else cf

        if ref > 3000.0:
            cfo = cfn
        elif ref < 2000.0:
            cfo = cfm
        else:
            cfo = (cfn * (ref - 2000.0) + cfm * (3000.0 - ref)) / 1000.0

        if cfo < 0.0:
            cfo = 0.5 * cs * (vm / vsl - 1.0) if vsl > 0 else cs

        if abs((cfo - cf) / (cf + 1e-12)) < _E1 or icon >= 100:
            cf = cfo
            break
        cf = (cfo + 9.0 * cf) / 10.0

    cf = max(cf, 1e-12)
    cu = cf + cs

    denm = denl * hls + deng * (1.0 - hls)
    dens = denm + hls * (denl - denm) / 3.0
    res = abs(dens * vm * d / visl_pasec) if visl_pasec > 0 else 0.0

    if res < 2000.0:
        fs = 16.0 / max(res, 1e-6)
    elif res > 3000.0:
        fs = 1.0 / (3.6 * math.log10(6.9 / res + (ed / 3.7) ** 1.11)) ** 2
    else:
        fr2 = 16.0 / 2000.0
        fr3 = 1.0 / (3.6 * math.log10(6.9 / 3000.0 + (ed / 3.7) ** 1.11)) ** 2
        fs = fr2 + (fr3 - fr2) * (res - 2000.0) / 1000.0

    fqn = vt / cu if cu > 0 else 0.0
    rsu = cs / cu if cu > 0 else 0.0

    fos = ((denl * (vm - vf) * (vt - vf) * hlf + deng * (vm - vc) * (vt - vc) * (1.0 - hlf)) / cs) if cs > 0 else 0.0
    dps = -fs * dens * vm * vm * 2.0 / d - denm * G * math.sin(math.radians(ang)) - fos if d > 0 else 0.0

    fof = fos * cs / cf if cf > 0 else 0.0
    dpf = (
        (
            fof
            - SF * ff * denl * vf * abs(vf) / (2.0 * axp)
            - sc * fc * deng * vc * abs(vc) / (2.0 * axp)
            - (denl * hlf + deng * (1.0 - hlf)) * G * math.sin(math.radians(ang))
        )
        if axp > 0
        else 0.0
    )

    pgt = (dps * cs + dpf * cf) / cu if cu > 0 else 0.0
    pgf = (
        -(
            (fs * dens * vm * vm * 2.0 / d) * cs
            + (SF * ff * denl * vf * abs(vf) / (2.0 * axp) + sc * fc * deng * vc * abs(vc) / (2.0 * axp)) * cf
        )
        / cu
        if (d > 0 and axp > 0 and cu > 0)
        else 0.0
    )
    pgg = pgt - pgf
    pga = 0.0
    hl = (cf * hlf + hls * cs) / cu if cu > 0 else hlf

    if abs(cf) < d:
        fpt = FPT_BUB if res < 2000.0 else FPT_DB
    if abs(cf) > 199.0 * cs or hlf > hls:
        fpt = FPT_ANN
        if vf < 0.0:
            vf = vsl / hlf if hlf > 0 else 0.0

    return hl, ff, pgt, pgf, fpt, cu, hlf, vf, fqn, rsu, hls, icon, vc, cs, cf, pgg, pga


@njit
def _saflow(
    d: float,
    ed: float,
    ang: float,
    vsl: float,
    vsg: float,
    denl: float,
    deng: float,
    visl_pasec: float,
    visg_pasec: float,
    surl: float,
    p_pa: float,
    fpt_in: int,
):
    """
    Градиенты давления при расслоённом/кольцевом течении (Па/м).

    :param d: диаметр, м. Type: float
    :param ed: относительная шероховатость. Type: float
    :param ang: угол наклона, градусы. Type: float
    :param vsl: приведённая скорость жидкости, м/с. Type: float
    :param vsg: приведённая скорость газа, м/с. Type: float
    :param denl: плотность жидкости. Type: float
    :param deng: плотность газа. Type: float
    :param visl_pasec: вязкость жидкости, Па·с. Type: float
    :param visg_pasec: вязкость газа, Па·с. Type: float
    :param surl: поверхностное натяжение. Type: float
    :param p_pa: давление, Па. Type: float
    :param fpt_in: начальный код режима течения. Type: int
    :return: (hl, ff, pgt, pgf, fpt, hlf, vf, SF, thf, icon, hlc, vc, pgg, pga). Type: tuple
    """
    axp = PI * d * d / 4.0

    fe = _entrainment(deng, vsg, d, visg_pasec, surl, denl, vsl, visl_pasec)
    fe = min(fe, 1.0)

    vf = vsl
    hlf = vsl / (vsl + vsg) if (vsl + vsg) > 0 else 0.5
    fpt = fpt_in
    icon = 0

    ff = 0.0
    fc = 0.0
    fi = 0.0
    SF = 1.0
    sc = 1.0
    si = 0.0
    thf = 0.0
    vc = vsg
    hlc = 0.0
    denc = deng

    for icon in range(10001):
        hlfn = vsl * (1.0 - fe) / vf if abs(vf) > 1e-12 else hlf
        if hlfn <= 0.0:
            hlfn = abs(hlfn)
        if hlfn >= 1.0:
            hlfn = 1.0 - 1.0 / hlfn if hlfn > 1.0 else 0.5
        hlf = (hlfn + 4.0 * hlf) / 5.0

        vc = (vsg + fe * vsl) / (1.0 - hlf) if (1.0 - hlf) > 1e-12 else vsg + fe * vsl
        af = hlf * axp
        ac = (1.0 - hlf) * axp
        hlc = vsl * fe / vc if abs(vc) > 1e-12 else 0.0
        hlc = max(hlc, 0.0)
        denc = (denl * hlc + deng * (1.0 - hlf - hlc)) / (1.0 - hlf) if (1.0 - hlf) > 1e-12 else deng

        an = _wetted_angle(af, axp, d)
        th = _wetted_fraction(an, d, hlf, vsl, vsg, ang, denl, deng, surl)
        fpt = FPT_ANN if th > 0.9 else FPT_STR
        SF, sc, si, DF, thf, DC = _perimeters_and_hydraulics(d, th, af, ac, axp)

        ref = abs(denl * vf * DF / visl_pasec) if visl_pasec > 0 else 0.0
        rec = abs(deng * vc * DC / visg_pasec) if visg_pasec > 0 else 0.0

        fr2 = 16.0 / 2000.0
        fr3 = 1.0 / (3.6 * math.log10(6.9 / 3000.0 + (ed / 3.7) ** 1.11)) ** 2
        if ref < 2000.0:
            ff = 16.0 / max(ref, 1e-6)
        elif ref > 3000.0:
            ff = 1.0 / (3.6 * math.log10(6.9 / ref + (ed / 3.7) ** 1.11)) ** 2
        else:
            ff = fr2 + (fr3 - fr2) * (ref - 2000.0) / 1000.0
        if rec < 2000.0:
            fc = 16.0 / max(rec, 1e-6)
        elif rec > 3000.0:
            fc = 1.0 / (3.6 * math.log10(6.9 / rec + (ed / 3.7) ** 1.11)) ** 2
        else:
            fc = fr2 + (fr3 - fr2) * (rec - 2000.0) / 1000.0

        vsgt = 5.0 * math.sqrt(_DENGO / deng) if deng > 0 else 5.0
        # расслоённый интерфейсный ff (Andritsos 1987 / Zhang 2001)
        frs = fc * (1.0 + 15.0 * (2.0 * thf / d) ** 0.5 * (vsg / vsgt - 1.0)) if d > 0 else fc
        # кольцевой интерфейсный ff (Ambrosini 1991)
        reg = abs(vc * deng * d / visg_pasec) if visg_pasec > 0 else 0.0
        wed = deng * vc * vc * d / surl if surl > 0 else 0.0
        fs_amb = 0.046 / max(reg, 1e-3) ** 0.2
        shi = abs(fe * deng * (vc - vf) ** 2 / 2.0)
        thfo = thf * math.sqrt(shi * deng) / visg_pasec if visg_pasec > 0 else 0.0
        fra = (
            fs_amb * (1.0 + 13.8 * (thfo - 200.0 * math.sqrt(deng / denl)) * wed**0.2 / max(reg, 1.0) ** 0.6)
            if denl > 0
            else fs_amb
        )
        if rec > 10000.0:
            fi = (10000.0 * frs / rec + fra) / (1.0 + 10000.0 / rec)
        else:
            fi = (fra + frs) / 2.0
        if fpt == FPT_ANN:
            fi = fra
        fi = max(fi, fc)
        fi = min(fi, 1.0)

        term = (
            (
                sc * fc * deng * vc * abs(vc) / (2.0 * ac)
                + si * fi * deng * (vc - vf) * abs(vc - vf) * (1.0 / af + 1.0 / ac) / 2.0
                - (denl - denc) * G * math.sin(math.radians(ang))
            )
            if (ac > 0 and af > 0)
            else 0.0
        )
        abcd = term * af * 2.0 / (SF * ff * denl) if (SF * ff * denl) > 0 else 0.0
        vfn = math.sqrt(abcd) if abcd >= 0 else -math.sqrt(-abcd)

        vfm_num = (
            (
                sc * fc * deng * vc * abs(vc) / (2.0 * ac)
                + si * fi * deng * (vc - vf) * abs(vc - vf) * (1.0 / af + 1.0 / ac) / 2.0
                - (denl - denc) * G * math.sin(math.radians(ang))
                + SF * fi * deng * (vc - vf) * abs(vc - vf) / (4.0 * af)
            )
            if af > 0 and ac > 0
            else 0.0
        )
        vfm = vfm_num * af * thf / (3.0 * SF * visl_pasec) if (SF * visl_pasec > 0) else vfn

        if ref > 3000.0:
            vfo = vfn
        elif ref < 2000.0:
            vfo = vfm
        else:
            vfo = (vfn * (ref - 2000.0) + vfm * (3000.0 - ref)) / 1000.0

        if abs((vfo - vf) / (vf + 1e-12)) < _E1 or icon >= 10000:
            vf = vfo
            break
        vf = (vfo + 9.0 * vf) / 10.0

    hlfn = vsl * (1.0 - fe) / vf if abs(vf) > 1e-12 else hlf
    if hlfn <= 0.0:
        hlfn = abs(hlfn)
    if hlfn >= 1.0:
        hlfn = 1.0 - 1.0 / hlfn if hlfn > 1.0 else 0.5
    hlf = (hlfn + 4.0 * hlf) / 5.0
    vc = (vsg + fe * vsl) / (1.0 - hlf) if (1.0 - hlf) > 1e-12 else vsg + fe * vsl
    af = hlf * axp
    ac = (1.0 - hlf) * axp
    hlc = vsl * fe / vc if abs(vc) > 1e-12 else 0.0
    hlc = max(hlc, 0.0)
    denc = (denl * hlc + deng * (1.0 - hlf - hlc)) / (1.0 - hlf) if (1.0 - hlf) > 1e-12 else deng

    if fpt == FPT_ANN:
        dpf = (
            (-si * fi * deng * (vc - vf) * abs(vc - vf) / (2.0 * ac) - denc * G * math.sin(math.radians(ang)))
            if ac > 0
            else 0.0
        )
    else:
        dpf = (
            (
                -SF * ff * denl * vf * abs(vf) / (2.0 * axp)
                - sc * fc * deng * vc * abs(vc) / (2.0 * axp)
                - (denl * hlf + denc * (1.0 - hlf)) * G * math.sin(math.radians(ang))
            )
            if axp > 0
            else 0.0
        )

    denom_acc = 1.0 - deng * vc * vsg / (p_pa * (1.0 - hlf)) if p_pa > 0 and (1.0 - hlf) > 0 else 1.0
    pgt = dpf / denom_acc if abs(denom_acc) > 1e-12 else dpf
    pgg = -(denl * hlf + denc * (1.0 - hlf)) * G * math.sin(math.radians(ang))
    pgf = dpf + (denl * hlf + denc * (1.0 - hlf)) * G * math.sin(math.radians(ang))
    pga = pgt - pgf - pgg
    hl = hlf + hlc

    return hl, ff, pgt, pgf, fpt, hlf, vf, SF, thf, icon, hlc, vc, pgg, pga


@njit
def _zhangmodel(
    d: float,
    ed: float,
    ang: float,
    vsl: float,
    vsg: float,
    denl: float,
    deng: float,
    visl_cp: float,
    visg_cp: float,
    surl: float,
    p_atma: float,
):
    """
    Ядро модели Zhang et al. unified TUFFP (все единицы SI внутри).

    :param d: диаметр, м. Type: float
    :param ed: относительная шероховатость. Type: float
    :param ang: угол наклона, градусы. Type: float
    :param vsl: приведённая скорость жидкости, м/с. Type: float
    :param vsg: приведённая скорость газа, м/с. Type: float
    :param denl: плотность жидкости, кг/м3. Type: float
    :param deng: плотность газа, кг/м3. Type: float
    :param visl_cp: вязкость жидкости, сП. Type: float
    :param visg_cp: вязкость газа, сП. Type: float
    :param surl: поверхностное натяжение, Н/м. Type: float
    :param p_atma: давление, атм. Type: float
    :return: (hl, pgt, pgf, pgg, pga, fpt_int) градиенты в атм/м. Type: tuple
    """
    p_pa = p_atma * 101325.0
    visl = visl_cp * 0.001
    visg = visg_cp * 0.001

    vm = vsl + vsg
    ens = vsl / vm if vm > 0 else 1.0

    if ens >= 0.99999:
        ff, pgt, pgf, pge, pga = _singlee(d, ed, ang, p_pa, denl, vsl, visl)
        return 1.0, pgt / 101325.0, pgf / 101325.0, pge / 101325.0, pga / 101325.0, FPT_LIQ
    if ens <= 0.00001:
        ff, pgt, pgf, pge, pga = _singlee(d, ed, ang, p_pa, deng, vsg, visg)
        return 0.0, pgt / 101325.0, pgf / 101325.0, pge / 101325.0, pga / 101325.0, FPT_GAS

    vdb = _dislug(d, ed, ang, vsg, denl, deng, visl, surl)
    if vsl > vdb:
        hl, fm, pgt, pgf, pge, pga = _dbflow(d, ed, ang, vsl, vsg, denl, deng, visl)
        return hl, pgt / 101325.0, pgf / 101325.0, pge / 101325.0, pga / 101325.0, FPT_DB

    if ang <= 0.0:
        vst = _stslug(d, ed, ang, vsg, denl, deng, visl, visg, surl)
        if vsl < vst:
            hl, ff, pgt, pgf, fpt, hlf, vf, SF, thf, icon, hlc, vc, pgg, pga = _saflow(
                d, ed, ang, vsl, vsg, denl, deng, visl, visg, surl, p_pa, FPT_STR
            )
            return hl, pgt / 101325.0, pgf / 101325.0, pgg / 101325.0, pga / 101325.0, fpt
        else:
            hl, ff, pgt, pgf, fpt, cu, hlf, vf, fqn, rsu, hls, icon, vc, cs, cf, pgg, pga = _itflow(
                d, ed, ang, vsl, vsg, denl, deng, visl, visg, surl
            )
            if fpt == FPT_DB:
                hl, fm, pgt, pgf, pge, pga = _dbflow(d, ed, ang, vsl, vsg, denl, deng, visl)
                return hl, pgt / 101325.0, pgf / 101325.0, pge / 101325.0, pga / 101325.0, FPT_DB
            if fpt in (FPT_STR, FPT_ANN):
                hl, ff, pgt, pgf, fpt, hlf, vf, SF, thf, icon, hlc, vc, pgg, pga = _saflow(
                    d, ed, ang, vsl, vsg, denl, deng, visl, visg, surl, p_pa, fpt
                )
                return hl, pgt / 101325.0, pgf / 101325.0, pgg / 101325.0, pga / 101325.0, fpt
            return hl, pgt / 101325.0, pgf / 101325.0, pgg / 101325.0, pga / 101325.0, fpt
    else:
        van = _anslug(d, ed, ang, vsl, denl, deng, visl, visg, surl)
        if vsg > van:
            hl, ff, pgt, pgf, fpt, hlf, vf, SF, thf, icon, hlc, vc, pgg, pga = _saflow(
                d, ed, ang, vsl, vsg, denl, deng, visl, visg, surl, p_pa, FPT_ANN
            )
            return hl, pgt / 101325.0, pgf / 101325.0, pgg / 101325.0, pga / 101325.0, fpt

        ckd = (denl * denl * G * d / ((denl - deng) * surl)) ** 0.25 if (denl - deng) * surl > 0 else 0.0
        if ckd <= 4.37:
            hl, ff, pgt, pgf, fpt, cu, hlf, vf, fqn, rsu, hls, icon, vc, cs, cf, pgg, pga = _itflow(
                d, ed, ang, vsl, vsg, denl, deng, visl, visg, surl
            )
            if fpt == FPT_DB:
                hl, fm, pgt, pgf, pge, pga = _dbflow(d, ed, ang, vsl, vsg, denl, deng, visl)
                return hl, pgt / 101325.0, pgf / 101325.0, pge / 101325.0, pga / 101325.0, FPT_DB
            if fpt in (FPT_STR, FPT_ANN):
                hl, ff, pgt, pgf, fpt, hlf, vf, SF, thf, icon, hlc, vc, pgg, pga = _saflow(
                    d, ed, ang, vsl, vsg, denl, deng, visl, visg, surl, p_pa, fpt
                )
                return hl, pgt / 101325.0, pgf / 101325.0, pgg / 101325.0, pga / 101325.0, fpt
            return hl, pgt / 101325.0, pgf / 101325.0, pgg / 101325.0, pga / 101325.0, fpt

        vbu = _buslug(d, vsl)
        if vsg < vbu and ang > 60.0:
            hl, fm, pgt, pgf, pge, pga = _buflow(d, ed, ang, vsl, vsg, denl, deng, visl, surl)
            return hl, pgt / 101325.0, pgf / 101325.0, pge / 101325.0, pga / 101325.0, FPT_BUB
        else:
            hl, ff, pgt, pgf, fpt, cu, hlf, vf, fqn, rsu, hls, icon, vc, cs, cf, pgg, pga = _itflow(
                d, ed, ang, vsl, vsg, denl, deng, visl, visg, surl
            )
            if fpt == FPT_DB:
                hl, fm, pgt, pgf, pge, pga = _dbflow(d, ed, ang, vsl, vsg, denl, deng, visl)
                return hl, pgt / 101325.0, pgf / 101325.0, pge / 101325.0, pga / 101325.0, FPT_DB
            if fpt in (FPT_STR, FPT_ANN):
                hl, ff, pgt, pgf, fpt, hlf, vf, SF, thf, icon, hlc, vc, pgg, pga = _saflow(
                    d, ed, ang, vsl, vsg, denl, deng, visl, visg, surl, p_pa, fpt
                )
                return hl, pgt / 101325.0, pgf / 101325.0, pgg / 101325.0, pga / 101325.0, fpt
            return hl, pgt / 101325.0, pgf / 101325.0, pgg / 101325.0, pga / 101325.0, fpt


def unified_tuffp_gradient(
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
    Градиент давления TUFFP Unified для двухфазного течения в трубе (Zhang et al. 2001-2003).

    :param d_m: внутренний диаметр трубы, м. Type: float
    :param theta_deg: угол наклона от горизонтали, градусы. Type: float
    :param eps_m: шероховатость стенки трубы, м. Type: float
    :param ql_rcm3day: расход жидкости при пластовых условиях, м3/сут. Type: float
    :param qg_rcm3day: расход газа при пластовых условиях, м3/сут. Type: float
    :param mu_liq_cp: вязкость жидкости, сП. Type: float
    :param mu_gas_cp: вязкость газа, сП. Type: float
    :param sigma_l_Nm: поверхностное натяжение жидкость-газ, Н/м. Type: float
    :param rho_liq_kgm3: плотность жидкости, кг/м3. Type: float
    :param rho_gas_kgm3: плотность газа, кг/м3. Type: float
    :param p_atma: давление, атм. Type: float
    :param calibr_grav: калибровочный коэффициент гравитационного градиента. Type: float
    :param calibr_fric: калибровочный коэффициент фрикционного градиента. Type: float
    :return: (dpdl_total, dpdl_grav, dpdl_fric, dpdl_acc, vsl, vsg, hl, fpat) в атм/м. Type: tuple
    """
    area = PI * d_m**2 / 4.0
    ed = eps_m / d_m if d_m > 0 else 0.0
    vsl = CONVERT_SEC_DAY * ql_rcm3day / area if area > 0 else 0.0
    vsg = CONVERT_SEC_DAY * qg_rcm3day / area if area > 0 else 0.0

    try:
        hl, pgt, pgf, pgg, pga, fpt_int = _zhangmodel(
            d_m, ed, theta_deg, vsl, vsg, rho_liq_kgm3, rho_gas_kgm3, mu_liq_cp, mu_gas_cp, sigma_l_Nm, p_atma
        )
        # VBA-обёртка инвертирует знаки градиентов: dPdL = -pgt и т.д.
        dpdl_grav = -pgg
        dpdl_fric = -pgf
        dpdl_acc = -pga
    except Exception:
        lam_l = ql_rcm3day / (ql_rcm3day + qg_rcm3day) if (ql_rcm3day + qg_rcm3day) > 0 else 1.0
        rho_n = rho_liq_kgm3 * lam_l + rho_gas_kgm3 * (1.0 - lam_l)
        dpdl_grav = CONVERT_PA_ATMA * rho_n * G * math.sin(math.radians(theta_deg))
        dpdl_fric = 0.0
        dpdl_acc = 0.0
        hl = lam_l
        fpt_int = FPT_NA

    return (
        dpdl_grav * calibr_grav + dpdl_fric * calibr_fric,
        dpdl_grav * calibr_grav,
        dpdl_fric * calibr_fric,
        dpdl_acc,
        vsl,
        vsg,
        hl,
        float(fpt_int),
    )
