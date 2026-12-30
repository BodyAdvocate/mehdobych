"""Штуцер: перенос класса Cchoke из Unifloc VBA 7.61 (модель Перкинса) на поток unfpy.

Версия из unfpy (choke/choke.py) с тетрадкой ex040.MF_choke.xlsm не сходится, поэтому расчет перенесен из VBA построчно.
Сохранены и особенности исходника: поиск критического отношения давлений методом Ньютона по производной расхода
и сдвиг найденного отношения на 0,05.
"""
from __future__ import annotations

import math

K_DISCHARGE = 0.826   # коэффициент расхода (Cchoke.Class_Initialize)
P_TOL = 0.001         # атм
P_MAX = 450.0         # атм: выше давление до штуцера не ищем


def polytropic(f) -> float:
    """Показатель политропы смеси, как CPVT.polytropic_exponent: теплоемкости фаз, взвешенные по массовым долям.
    В unfpy (Feed.polytropic_exponent) формула другая, и с Excel штуцер на ней не сходится."""
    fg, fo, fw = f.fm_gas_fr, f.fm_oil_fr, f.fm_wat_fr
    cg, co, cw = f.cv_gas_JkgC, f.cv_oil_JkgC, f.cv_wat_JkgC
    den = fg * cg + fo * co + fw * cw
    return (fg * f.k_gas * cg + fo * co + fw * cw) / den if den > 0 else 1.0


class Choke:
    def __init__(self, feed, d_choke_mm: float, d_pipe_mm: float = 70.0, k: float = K_DISCHARGE, calibr: float = 1.0):
        self.fluid = feed
        self.d_choke_m = d_choke_mm / 1000.0
        self.d_up_m = self.d_down_m = d_pipe_mm / 1000.0
        self.k = k
        self.calibr_fr = calibr
        self.a_c = math.pi * self.d_choke_m ** 2 / 4.0
        self.a_r = self.a_c / (math.pi * self.d_up_m ** 2 / 4.0)
        self.p_crit_atma = 0.0      # давление в горловине при критическом истечении
        self.p_ratio_crit = 0.0     # критическое отношение P после / P до (с учетом восстановления давления за штуцером)
        self.q_liq_max = 0.0        # дебит при критическом истечении для данного давления до штуцера
        self.sonic_vel_msec = 0.0
        self.t_throat_C = 0.0
        self.critical = False

    # wi_calc_ : массовый расход (кг/сут) и «производная» по отношению давлений
    def _wi(self, p_r: float, p_u: float, t_av: float):
        f = self.fluid
        f.calc((p_u + p_r * p_u) / 2.0, t_av)
        if p_r == 0:
            p_r = 0.000001
        n = polytropic(f)
        fg, fo, fw = f.fm_gas_fr, f.fm_oil_fr, f.fm_wat_fr
        rg = f.rho_gas_rc_kgm3
        alpha = rg * (fo / f.rho_oil_rc_kgm3 + fw / f.rho_wat_rc_kgm3)
        lam = fg + (fg * f.cv_gas_JkgC + fo * f.cv_oil_JkgC + fw * f.cv_wat_JkgC) / (f.cv_gas_JkgC * (f.k_gas - 1.0))
        betta = fg / n * p_r ** (-1.0 - 1.0 / n)
        gamma = fg + alpha
        delta = fg * p_r ** (-1.0 / n) + alpha
        p_r = min(p_r, 1.0)
        core = 2.0 * p_u * rg / delta ** 2 * (lam * (1.0 - p_r ** (1.0 - 1.0 / n)) + alpha * (1.0 - p_r)) / (1.0 - (self.a_r * gamma / delta) ** 2)
        wi = 27500000.0 * self.a_c * math.sqrt(max(core, 0.0))
        deriv = (2.0 * lam * (1.0 - p_r ** (1.0 - 1.0 / n)) + 2.0 * alpha * (1.0 - p_r)) * betta \
            - delta * (1.0 - (self.a_r * gamma / delta) ** 2) * (lam * (1.0 - 1.0 / n) * p_r ** (-1.0 / n) + alpha)
        return wi, deriv, p_r

    # wi_calc : температура в горловине по политропе, средняя температура, расход; при p_r_inc > 0 еще и шаг Ньютона
    def _wi_calc(self, p_r: float, p_u: float, t_u: float, p_r_inc: float = -1.0):
        f = self.fluid
        f.calc(p_u, t_u)
        t_c = (t_u + 273.0) * p_r ** (1.0 - 1.0 / polytropic(f)) - 273.0
        self.t_throat_C = t_c
        t_av = (t_u + t_c) / 2.0
        wi, deriv, p_r = self._wi(p_r, p_u, t_av)
        d_pr = 0.0
        if p_r_inc > 0:
            p_r = p_r + p_r_inc                       # в VBA аргумент передается по ссылке: приращение остается у вызывающего
            _, deriv2, p_r = self._wi(p_r, p_u, t_av)
            d2 = (deriv2 - deriv) / p_r_inc
            d_pr = -deriv / d2 if d2 != 0 else 0.0
        return wi, deriv, p_r, d_pr

    def q_liq(self, p_u: float, p_d: float, t_u: float) -> float:
        """calc_choke_q_liq_sm3day: дебит жидкости (ст. м3/сут) при давлениях до и после штуцера."""
        f = self.fluid
        rec = (self.d_choke_m / self.d_down_m) ** 1.85     # восстановление давления за штуцером
        p_co = p_u - (p_u - p_d) / (1.0 - rec)             # давление в горловине
        f.calc(p_u, t_u)
        if f.fm_gas_fr < 1e-9:
            # свободного газа нет: критического истечения нет. В VBA эта ветка отключена, и поиск делит на ноль (функция возвращает ошибку).
            p_ri = 0.000001
        else:
            _, eps, _, _ = self._wi_calc(0.99, p_u, t_u)
            eps = abs(eps * 0.1)
            p_ri, counter = 0.5, 0
            while True:
                w_i, der, p_ri, d_pr = self._wi_calc(p_ri, p_u, t_u, 0.001)
                d_pr = max(-p_ri / 2.0, min(d_pr, (1.0 - p_ri) / 2.0))
                p_ri += d_pr
                counter += 1
                if abs(der) < eps or counter > 20:
                    break
            p_ri += 0.05
        w_i, der, p_ri, _ = self._wi_calc(p_ri, p_u, t_u)
        n = polytropic(f)
        self.sonic_vel_msec = w_i / self.a_c * (f.fm_oil_fr / f.rho_oil_rc_kgm3 + f.fm_wat_fr / f.rho_wat_rc_kgm3
                                                + f.fm_gas_fr / f.rho_gas_rc_kgm3 * p_ri ** (-1.0 / n)) / 86400.0
        f.calc(p_u, t_u)
        vol = f.fm_oil_fr / f.rho_oil_sc_kgm3 + f.fm_wat_fr / f.rho_wat_sc_kgm3
        self.q_liq_max = self.k * w_i * vol * self.calibr_fr
        self.p_ratio_crit = p_ri * (1.0 - rec) + rec
        self.p_crit_atma = p_ri * p_u
        p_ra = max(p_ri, p_co / p_u)
        self.critical = p_co / p_u <= p_ri
        w_i, _, _, _ = self._wi_calc(p_ra, p_u, t_u)
        w = self.k * w_i * self.calibr_fr
        f.calc(p_u, t_u)
        return w * (f.fm_oil_fr / f.rho_oil_sc_kgm3 + f.fm_wat_fr / f.rho_wat_sc_kgm3)

    def _open(self) -> bool:
        return self.d_choke_m > self.d_up_m - 2.0 * 0.001 or self.d_choke_m < 0.001 or self.fluid.q_liq_sm3day < 0.1

    def p_buf(self, p_line: float, t_C: float) -> float:
        """calc_choke_p_buf: давление до штуцера (буферное) по давлению после него (линейному) для дебита потока."""
        if self._open():
            self.critical = False
            return p_line
        q = self.fluid.q_liq_sm3day
        hi = p_line
        while True:                                         # удваиваем давление, пока штуцер не пропустит заданный дебит
            lo, hi = hi, min(hi * 2.0, P_MAX)
            if self.q_liq(hi, p_line, t_C) > q:
                break
            if hi >= P_MAX:                                 # такой дебит через штуцер не проходит ни при каком разумном давлении
                self.critical = True
                return P_MAX
        for _ in range(60):
            mid = 0.5 * (lo + hi)
            if self.q_liq(mid, p_line, t_C) > q:
                hi = mid
            else:
                lo = mid
            if hi - lo < P_TOL * 0.1:
                break
        p = 0.5 * (lo + hi)
        self.q_liq(p, p_line, t_C)                          # оставляем состояние (критика, горловина) для найденного давления
        return p

    def p_lin(self, p_buf: float, t_C: float) -> float:
        """calc_choke_p_lin: давление после штуцера по давлению до него. -1: такой дебит через штуцер не проходит."""
        if self._open():
            return p_buf
        q = self.fluid.q_liq_sm3day
        if q > self.q_liq(p_buf, 0.0, t_C):
            return -1.0
        lo, hi = 0.0, p_buf                                  # расход падает с ростом давления после штуцера
        for _ in range(60):
            mid = 0.5 * (lo + hi)
            if self.q_liq(p_buf, mid, t_C) > q:
                lo = mid
            else:
                hi = mid
            if hi - lo < P_TOL * 0.1:
                break
        return 0.5 * (lo + hi)
