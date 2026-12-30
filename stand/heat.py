"""Температура потока по стволу: теплообмен с породой по модели Хасана-Кабира, как в Unifloc VBA.

В Unifloc VBA это класс CAmbientFormation и ветка AmbientTemp в CPipe.calc_grad, в unfpy их перенос: AmbientFormation.
Коэффициенты теплопередачи, функция времени и длина релаксации берутся из unfpy (они сверены с VBA), а сам градиент
температуры собран здесь: в VBA 7.6 и в unfpy у слагаемых «подъем» и «расширение» знак записан для координаты
по потоку, а труба считается в координате от устья вниз (см. NOTES_unfpy.md). Для жидкости без газа эти два
слагаемых сокращаются при любом знаке, поэтому разница видна только там, где в потоке много свободного газа.

Координата l идет от устья вниз, поток идет вверх:
    dT/dl = Lr * (T - Tпороды) + g / cp - Cj * dP/dl - v / cp * dv/dl
Lr = 2 * pi / (cp * w) * U * k / (k + U * f(t)): чем больше массовый расход w, тем медленнее поток остывает.
Cj здесь в записи Unifloc (CPVT.cJT_Katm): для жидкости плюс 1 / (rho * cp), то есть с обратным знаком
к привычному коэффициенту Джоуля-Томсона.
"""
from __future__ import annotations

import math

from stand import _unfpy  # noqa: F401  (подключает vendor/unfpy)
from unfpy.pipe.ambient import AmbientFormation

G = 9.81
WALL_TUB_M = 0.005    # стенка НКТ (как в расчете затруба и по умолчанию в VBA)
WALL_CAS_M = 0.008    # стенка эксплуатационной колонны
CEMENT_M = 0.03       # наименьшая толщина цементного кольца
BIT_R_M = 0.108       # радиус ствола под колонну 146-168 мм (долото 215,9 мм)
LR_MAX = 1.0 / 30.0   # 1/м: при почти нулевом расходе поток принимает температуру породы за считаные метры;
                      # ограничиваем длину релаксации 30 м, иначе интегрирование по трубе дробит шаг до сантиметров


class Env:
    """Окружение скважины: геотерма, радиусы, время работы, глубина насоса и уровня в затрубе."""

    def __init__(self, t_surf: float, t_res: float, h_res: float, d_tub_mm: float, d_cas_mm: float,
                 days: float = 10.0, h_pump: float | None = None, h_dyn: float | None = None, unifloc_radii: bool = False,
                 props: dict | None = None):
        a = AmbientFormation()
        a.set_linear(t_surf, t_res, 0.0, h_res)
        if not unifloc_radii:  # в Unifloc радиусы в расчет не передаются: всегда НКТ 120 мм, колонна 248 мм, ствол 600 мм
            a.rti_m = d_tub_mm / 2000.0
            a.rto_m = a.rti_m + WALL_TUB_M
            a.rci_m = d_cas_mm / 2000.0
            a.rco_m = a.rci_m + WALL_CAS_M
            a.rwb_m = max(BIT_R_M, a.rco_m + CEMENT_M)
            a.rcem_m = a.rwb_m
        a.t_calc_hr = max(days, 1e-3) * 24.0
        for k, v in (props or {}).items():  # теплофизика породы, цемента, стали и теплоотдача (как set_props_dict в VBA)
            if v and v > 0 and hasattr(a, k):
                setattr(a, k, float(v))
        self.amb = a
        self.h_res = h_res
        self.t_surf, self.t_res = t_surf, t_res
        self.h_pump = h_res if h_pump is None else h_pump   # ниже этой глубины поток идет по колонне
        self.h_dyn = self.h_pump if h_dyn is None else h_dyn  # выше этой глубины в затрубе газ, ниже жидкость
        self.td = float(a._td)
        self.u_cas = float(a.Uto_cas_Jm2secC)
        self.u_liq = float(a.Uto_tub_liqcas_Jm2secC)
        self.u_gas = float(a.Uto_tub_gascas_Jm2secC)
        self.k_form = float(a.therm_cond_form_WmC)
        self.grad = (t_res - t_surf) / h_res

    def t_rock(self, h: float) -> float:
        return self.t_surf + self.grad * h

    def u(self, h: float) -> float:
        """Коэффициент теплопередачи на глубине h: те же три зоны, что в CAmbientFormation.calc_dtdl_Cm."""
        if h > self.h_pump:
            return self.u_cas
        return self.u_liq if h > self.h_dyn else self.u_gas

    def zone(self, h: float) -> str:
        return 'cas' if h > self.h_pump else ('liq' if h > self.h_dyn else 'gas')

    def lr(self, h: float, w_kgsec: float, cp: float) -> float:
        """Обратная длина релаксации, 1/м."""
        if w_kgsec <= 0 or cp <= 0:
            return LR_MAX
        u = self.u(h)
        return 2.0 * math.pi / (cp * w_kgsec) * (u * self.k_form / (self.k_form + u * self.td))


def dtdl(env: Env, h: float, t: float, w_kgsec: float, cp: float, cj: float = 0.0, dpdl: float = 0.0,
         v: float = 0.0, dvdl: float = 0.0, vba: bool = False, cap: bool = True) -> float:
    """Градиент температуры потока, идущего вверх, по координате от устья вниз, °C/м.

    vba=True: запись Unifloc VBA 7.6 (CAmbientFormation.calc_dtdl_Cm при потоке против координаты), нужна для сверки.
    """
    lr = env.lr(h, w_kgsec, cp)
    if cap:
        lr = min(lr, LR_MAX)
    relax = lr * (t - env.t_rock(h))
    if vba:
        return relax - (G / cp + v / cp * dvdl - cj * dpdl)
    return relax + G / cp - cj * dpdl - v / cp * dvdl


def ramey(env: Env, h_top: float, h_bot: float, t_bot: float, w_kgsec: float, cp: float, n: int = 13) -> tuple:
    """Быстрая оценка температуры на участке (без подъема и расширения, свойства постоянные): затухающая экспонента.

    Отклонение потока от породы th = T - Tпороды при подъеме на x метров: th = G / Lr + (th0 - G / Lr) * exp(-Lr * x),
    где G геотермический градиент. Возвращает глубины (сверху вниз) и температуры.
    """
    hs = [h_top + (h_bot - h_top) * i / (n - 1) for i in range(n)]
    ts = [0.0] * n
    ts[-1] = t_bot
    for i in range(n - 2, -1, -1):
        lr = min(env.lr(0.5 * (hs[i] + hs[i + 1]), w_kgsec, cp), LR_MAX)
        th0 = ts[i + 1] - env.t_rock(hs[i + 1])
        inf = env.grad / lr
        ts[i] = env.t_rock(hs[i]) + inf + (th0 - inf) * math.exp(-lr * (hs[i + 1] - hs[i]))
    return hs, ts
