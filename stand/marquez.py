"""Механистическая модель естественной сепарации Маркеса: порт из CWellNaturalSeparation (Unifloc VBA 7.61).

В unfpy эта модель перенесена с двумя отличиями от VBA, из-за которых результат не сходится с надстройкой:
1. В VBA calc_li(correl_type, submodel) в траектории вызывается как calc_li(submodel:=1): характерный размер
   пузырька считается по формуле (5.45) Маркеса, а submodel выбирает только карту режимов для скорости всплытия.
   В unfpy у calc_li один аргумент, и единица переключает саму формулу на другую корреляцию.
2. В VBA точка выхода траектории из зоны поворота потока находится пересечением с границей зоны, в unfpy траектория
   просто прижимается к границе, и коэффициент сепарации меняется ступеньками по 4-5%.

Функции работают с объектом NaturalSeparation из unfpy после init_pvt: берут из него геометрию, расходы и свойства.
Сверка с examples/ex070.MF_Separator.xlsm: tests/check.py.
"""
import math


def li_vba(ns, submodel=1):
    """calc_li(correl_type=0, submodel): формула (5.45) Маркеса; submodel выбирает только карту режимов для v_inf."""
    vsg = ns.vsg_msec
    if vsg <= 0:
        return 0.0
    alpha_g = vsg / (vsg + ns.v_inf_msec(submodel))
    return 3.0 * alpha_g / (71.617 * (1.0 - math.exp(-2.364 * vsg / 0.3048))) * 0.0254 * ns.calibr_li


def _drdz(ns, l_i):
    mu = ns.mu_liq_cP * 0.001
    rho_l, drho = ns.rho_liq_rc_kgm3, ns.rho_liq_rc_kgm3 - ns.rho_gas_rc_kgm3
    a = 54.0 * mu / (l_i ** 2 * drho * 9.81)
    k = 2.0 * l_i ** 2 * rho_l / (9.0 * mu)

    def f(r, h, rp, rc, hp, vr):
        b = (rp + (h / hp) * (rc - rp)) * vr
        return -a * b * (k / r ** 3 * b + 1.0 / r)
    return f


def _cross(p0, p1, line):
    """Высота, на которой отрезок траектории p0-p1 пересекает прямую line(h) (линейная интерполяция, как intersection)."""
    (h0, r0), (h1, r1) = p0, p1
    d0, d1 = r0 - line(h0), r1 - line(h1)
    return h1 if d1 == d0 else h0 + (h1 - h0) * (0.0 - d0) / (d1 - d0)


def track(ns, h_start, r_start):
    """calc_r_bubble_trajectory_annulus: обратная трассировка пузырька от точки (h_start, r_start) до границы зоны поворота."""
    rc, rp, hp = ns.d_cas_m / 2, ns.d_intake_m / 2, ns.h_intake_m
    dh, dr, tan_b = hp / 20.0, (rc - rp) / 100.0, (rc - rp) / hp
    line = lambda h: rc - (hp - h) * tan_b  # noqa: E731
    f = _drdz(ns, li_vba(ns, 1))
    vr = tan_b * ns.vsl_msec
    h, r = h_start, r_start
    pts = [(h, r)]
    if r > rp and h > hp:
        h = hp
        pts.append((h, r))
    for _ in range(1001):
        d = f(r, h, rp, rc, hp, vr)
        if abs(d * dh) < dr:
            h, r = h - dh, r - d * dh
        else:
            h, r = h + dr / d, r + dr
        if r - line(h) < 0:
            if line(h) > rc:
                break
            pts.append((h, r))
        else:
            h = _cross(pts[-1], (h, r), line)
            r = line(h)
            pts.append((h, r))
            break
    else:
        raise RuntimeError('траектория пузырька не сошлась')
    return r, pts


def ksep_mech(ns):
    if ns.q_gas_rcm3day < 0.001:
        return 0.0, []
    rc, rp = ns.d_cas_m / 2, ns.d_intake_m / 2
    ri, pts = track(ns, ns.h_intake_m, rp)
    return (rc ** 2 - ri ** 2) / (rc ** 2 - rp ** 2), pts


def vg_down(ns, tub=False):
    vsl = ns.vsl_tub_msec if tub else ns.vsl_msec
    k = (1.0 / ns.pkv_ratio - 1.0) if ns.pkv_ratio > 0 else 1.0
    return 1.3 * (-vsl) * k + ns.v_inf_msec(1)


def ksep_pkv(ns):
    """ksep_mechanistic_pkv: (сепарация за время работы, средняя за цикл)."""
    if ns.q_gas_rcm3day < 0.001:
        return 0.0, 0.0
    rc, rp, hp, pk = ns.d_cas_m / 2, ns.d_intake_m / 2, ns.h_intake_m, ns.pkv_ratio
    dh, dr = hp / 20.0, (rc - rp) / 100.0
    tan_b1 = (rc - rp) / hp / pk
    line1 = lambda h: rp + (rc - rp) * h / (hp * pk)  # noqa: E731  нижний треугольник: (0, rp) - (hp*pk, rc)
    f = _drdz(ns, li_vba(ns, 1))
    vr = tan_b1 * ns.vsl_msec
    h, r = hp, rp
    prev = (h, r)
    for _ in range(1001):
        he = h if h < hp * pk else (hp - h) * pk / (1.0 - pk)
        d = f(r, he, rp, rc, hp, vr)
        if abs(d * dh) < dr:
            h, r = h - dh, r - d * dh
        else:
            h, r = h + dr / d, r + dr
        if r < line1(h):
            if r > rc:
                r = rc
                break
            prev = (h, r)
        else:
            h = _cross(prev, (h, r), line1)
            r = min(line1(h), rc)
            break
    else:
        raise RuntimeError('траектория пузырька (ПКВ) не сошлась')
    if vg_down(ns) > 0:
        kw = (rc ** 2 - r ** 2) / (rc ** 2 - rp ** 2)
        return kw, kw * pk + 1.0 - pk
    return 0.0, (1.0 - pk) if vg_down(ns, True) > 0 else 0.05


def tracks(ns) -> dict:
    """Траектории пузырьков для картинки, как build_bubble_tracks_mechanistic_Marquez в VBA.

    limit: предельная траектория, приходит в верхнюю точку приёма у корпуса насоса. captured: пузырьки, попадающие
    в приём на разной высоте. escaped: пузырьки, проходящие верх приёма на разных радиусах и уходящие в затруб.
    Точки заданы как (высота над низом приёма, радиус), м, и идут против хода пузырька: от конца пути к началу.

    Как в VBA, у каждой траектории есть путь вне зоны поворота потока. Ниже зоны жидкость идёт строго вверх, и пузырёк
    всплывает вертикально: VBA добавляет точку (-0,2·h, r на границе зоны) «для красивого отображения». Пузырьки,
    уходящие в затруб, VBA начинает с высоты 1,2·h: выше приёма они тоже всплывают вертикально.
    entry: точки входа в зону поворота (высота, радиус) в том же порядке, для подписи предельной траектории.
    """
    rc, rp, hp = ns.d_cas_m / 2, ns.d_intake_m / 2, ns.h_intake_m
    if ns.q_gas_rcm3day < 0.001:
        return {'limit': [], 'captured': [], 'escaped': [], 'ri': rp, 'entry': None}

    def full(h0, r0):
        r, pts = track(ns, h0, r0)
        return r, pts[-1], pts + [(-0.2 * hp, r)]

    ri, entry, lim = full(hp, rp)
    captured = [full(hp * i / 4.0, rp)[2] for i in (1, 2, 3)]
    escaped = [full(hp * 1.2, rp + (rc - rp) * i / 5.0)[2] for i in (1, 2, 3, 4)]
    return {'limit': lim, 'captured': captured, 'escaped': escaped, 'ri': ri, 'entry': entry}
