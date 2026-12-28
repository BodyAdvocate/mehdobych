"""Модуль штуцера — класс Choke (оркестратор).

Класс Choke связывает PVT (Feed), геометрию штуцера и расчётную методику
(Strategy pattern). Делегирует чистую математику корреляции стратегии,
а сам отвечает за извлечение свойств флюида и итеративные процедуры.
"""

import math

from unfpy.choke.strategies import get_choke_strategy
from unfpy.core.enums import ChokeMethod
from unfpy.pvt.feed import Feed


class Choke:
    """
    Штуцер: расчёт параметров потока через сужение (Perkins и др.).

    Класс обеспечивает связку PVT (Feed), геометрии штуцера и расчётной
    методики (Strategy). Для расширения новыми методиками — добавить
    стратегию в ``choke/strategies.py`` и значение в ``ChokeMethod``.

    :param method: Методика расчёта (ChokeMethod). По умолчанию PERKINS.
    """

    def __init__(self, method: int = ChokeMethod.PERKINS) -> None:
        self.fluid: Feed = Feed()
        self.d_up_m: float = 0.1
        self.d_down_m: float = 0.1
        self.d_choke_m: float = 0.01
        self.p_in_atma: float = 0.0
        self.p_out_atma: float = 0.0
        self.t_choke_C: float = 30.0
        self.p_crit_atma: float = 0.0
        self.calibr_fr: float = 1.0
        self.k: float = 0.826
        self.sonic_vel_msec: float = 0.0
        self.q_liq_max_sm3day: float = 0.0
        self._strategy = get_choke_strategy(method)

    @property
    def d_choke_mm(self) -> float:
        """
        Диаметр штуцера, мм.

        :return: Диаметр штуцера, мм
        """
        return self.d_choke_m * 1000.0

    @d_choke_mm.setter
    def d_choke_mm(self, val: float) -> None:
        """
        Установить диаметр штуцера, мм.

        :param val: Диаметр, мм
        """
        self.d_choke_m = val / 1000.0

    @property
    def area_up_m2(self) -> float:
        """
        Площадь сечения трубы вверх по потоку, м².

        :return: Площадь, м²
        """
        return math.pi * self.d_up_m**2 / 4.0

    @property
    def area_throat_m2(self) -> float:
        """
        Площадь сечения горловины штуцера, м².

        :return: Площадь, м²
        """
        return math.pi * self.d_choke_m**2 / 4.0

    @property
    def area_ratio(self) -> float:
        """
        Отношение площадей: штуцер / труба.

        :return: Безразмерное отношение площадей
        """
        if self.area_up_m2 <= 0:
            return 0.0
        return self.area_throat_m2 / self.area_up_m2

    def _avg_conditions(self, p_r: float, p_u: float, t_u: float) -> tuple[float, float]:
        """
        Средние давление и температура между входом и горловиной.

        :param p_r: Отношение давлений p_down/p_up
        :param p_u: Давление вверх по потоку, атм
        :param t_u: Температура вверх по потоку, °C
        :return: (p_avg_atma, t_avg_C)
        """
        pvt = self.fluid
        n = max(pvt.k_gas, 1.01)
        p_av = p_u * (1.0 + p_r) / 2.0
        t_u_K = t_u + 273.0
        pr_clamp = max(p_r, 1e-6)
        t_throat = t_u_K * (pr_clamp ** (1.0 - 1.0 / n)) - 273.0
        t_av = max((t_u + t_throat) / 2.0, 0.1)
        p_av = min(p_av, 490.0)
        return p_av, t_av

    def _extract_flow_kwargs(self, p_r: float, p_u: float, t_u: float) -> dict:
        """
        Извлечь параметры потока для передачи стратегии.

        Вызывает PVT при средних условиях и формирует словарь аргументов.

        :param p_r: Отношение давлений p_down/p_up
        :param p_u: Давление вверх по потоку, атм
        :param t_u: Температура вверх по потоку, °C
        :return: Словарь аргументов для calc_mass_flow_kgsec
        """
        pvt = self.fluid
        p_av, t_av = self._avg_conditions(p_r, p_u, t_u)
        pvt.calc(p_av, t_av)

        fm_oil = pvt.fm_oil_sc_fr
        fm_wat = pvt.fm_wat_sc_fr
        fm_gas = pvt.fm_gas_sc_fr

        return {
            'p_r': p_r,
            'p_up_atma': p_u,
            't_up_C': t_u,
            'rho_gas_kgm3': pvt.rho_gas_rc_kgm3,
            'rho_oil_kgm3': pvt.rho_oil_rc_kgm3,
            'rho_wat_kgm3': pvt.rho_wat_rc_kgm3,
            'fm_gas': fm_gas,
            'fm_oil': fm_oil,
            'fm_wat': fm_wat,
            'cv_gas_JkgC': pvt.cv_gas_JkgC,
            'cv_oil_JkgC': pvt.cp_oil_JkgC,
            'cv_wat_JkgC': pvt.cp_wat_JkgC,
            'k_gas': pvt.k_gas,
            'd_choke_m': self.d_choke_m,
            'd_pipe_m': self.d_up_m,
            'c_discharge': self.k,
        }

    def _wi_calc(self, p_r: float, p_u: float, t_u: float) -> tuple[float, float]:
        """
        Массовый расход (кг/день) и производная по отношению давлений.

        Извлекает PVT при средних условиях и делегирует расчёт стратегии.

        :param p_r: Отношение давлений p_down/p_up
        :param p_u: Давление вверх по потоку, атм
        :param t_u: Температура вверх по потоку, °C
        :return: (wi_kgday, wi_deriv)
        """
        kwargs = self._extract_flow_kwargs(p_r, p_u, t_u)
        wi_kgsec, wi_deriv = self._strategy.calc_mass_flow_kgsec(**kwargs)
        wi_kgday = wi_kgsec * 86400.0
        return wi_kgday, wi_deriv

    def _find_critical_ratio(self, p_u: float, t_u: float) -> float:
        """
        Найти критическое отношение давлений (максимум расхода).

        Бисекция по производной dWi/dPr = 0 с перерасчётом PVT на каждой итерации.

        :param p_u: Давление вверх по потоку, атм
        :param t_u: Температура вверх по потоку, °C
        :return: Критическое отношение p_crit/p_up, безразмерное
        """
        _, d_lo = self._wi_calc(0.05, p_u, t_u)
        _, d_hi = self._wi_calc(0.95, p_u, t_u)

        if d_lo <= 0:
            return 0.05
        if d_hi >= 0:
            return 0.95

        p_lo, p_hi = 0.05, 0.95
        for _ in range(50):
            p_mid = (p_lo + p_hi) / 2.0
            _, d_mid = self._wi_calc(p_mid, p_u, t_u)
            if d_mid > 0:
                p_lo = p_mid
            else:
                p_hi = p_mid
            if (p_hi - p_lo) < 1e-5:
                break
        return (p_lo + p_hi) / 2.0

    def calc_choke_q_liq_sm3day(self, p_u: float, p_d: float, t_u: float) -> float:
        """
        Рассчитать дебит жидкости через штуцер, ст. м³/сут.

        :param p_u: Давление вверх по потоку, атм
        :param p_d: Давление вниз по потоку, атм
        :param t_u: Температура вверх по потоку, °C
        :return: Дебит жидкости, ст. м³/сут
        """
        if self.d_choke_m >= self.d_up_m:
            return self.fluid.q_liq_sm3day

        if p_u <= 0 or p_d <= 0:
            return 0.0

        p_r_actual = p_d / p_u
        p_r_crit = self._find_critical_ratio(p_u, t_u)
        self.p_crit_atma = p_r_crit * p_u

        p_r = max(p_r_actual, p_r_crit)

        wi_kgday, _ = self._wi_calc(p_r, p_u, t_u)

        fm_oil = self.fluid.fm_oil_sc_fr
        fm_wat = self.fluid.fm_wat_sc_fr
        rho_oil_sc = self.fluid.rho_oil_sc_kgm3
        rho_wat_sc = self.fluid.rho_wat_sc_kgm3

        if rho_oil_sc <= 0 or rho_wat_sc <= 0:
            return 0.0

        q_liq = wi_kgday * (fm_oil / rho_oil_sc + fm_wat / rho_wat_sc) * self.calibr_fr
        self.q_liq_max_sm3day = q_liq
        return q_liq

    def calc_choke_p_buf(self, p_line_atma: float, t_C: float) -> tuple[float, float]:
        """
        Рассчитать давление до штуцера (буферное) по давлению после (линейному).

        Бисекция: найти p_buf при котором calc_choke_q_liq = fluid.q_liq_sm3day.

        :param p_line_atma: Линейное давление, атм
        :param t_C: Температура, °C
        :return: (p_buf_atma, t_C)
        """
        q_target = self.fluid.q_liq_sm3day

        def f(p_up):
            return self.calc_choke_q_liq_sm3day(p_up, p_line_atma, t_C) - q_target

        p_lo = p_line_atma * 1.001
        p_hi = min(p_line_atma * 20.0, 490.0)

        for _ in range(5):
            if f(p_hi) > 0:
                break
            p_hi = min(p_hi * 3.0, 490.0)
        if f(p_lo) * f(p_hi) > 0:
            return p_hi, t_C

        for _ in range(60):
            p_mid = (p_lo + p_hi) / 2.0
            if f(p_mid) < 0:
                p_lo = p_mid
            else:
                p_hi = p_mid
            if (p_hi - p_lo) < 0.001:
                break

        return (p_lo + p_hi) / 2.0, t_C

    def calc_choke_p_lin(self, p_buf_atma: float, t_C: float) -> tuple[float, float]:
        """
        Рассчитать давление после штуцера (линейное) по давлению до (буферному).

        Бисекция: найти p_down при котором calc_choke_q_liq = fluid.q_liq_sm3day.

        :param p_buf_atma: Буферное давление, атм
        :param t_C: Температура, °C
        :return: (p_line_atma, t_C)
        """
        q_target = self.fluid.q_liq_sm3day

        def f(p_dn):
            return self.calc_choke_q_liq_sm3day(p_buf_atma, p_dn, t_C) - q_target

        p_lo = 1.0
        p_hi = p_buf_atma

        if f(p_lo) * f(p_hi) > 0:
            return p_lo, t_C

        for _ in range(60):
            p_mid = (p_lo + p_hi) / 2.0
            if f(p_mid) > 0:
                p_lo = p_mid
            else:
                p_hi = p_mid
            if (p_hi - p_lo) < 0.001:
                break

        return (p_lo + p_hi) / 2.0, t_C

    def calc_choke_q_liqmax_m3day(self, p_sn: float, t_u: float, calc_p_down: int = 0) -> float:
        """
        Оценка максимального дебита жидкости через штуцер.

        При calc_p_down=0 — эвристическая оценка по округлению текущего дебита.
        При calc_p_down=1 — расчёт критического расхода при минимальном давлении на выходе.

        :param p_sn: Давление на узле (вход или выход), атм
        :param t_u: Температура, °C
        :param calc_p_down: 0 — оценка, 1 — расчёт критического расхода
        :return: Максимальный дебит жидкости, м³/сут
        """
        if calc_p_down == 0:
            q = self.fluid.q_liq_sm3day
            i = 0
            while q >= 10**i:
                i += 1
            if q < 0.5 * 10**i:
                max_ql = 0.5 * 10**i
            else:
                max_ql = float(10**i)
            max_ql = max(50.0, min(1500.0, max_ql))
            return max_ql
        return self.calc_choke_q_liq_sm3day(p_sn, 0.01, t_u)

    def calc_choke_rp_max_m3m3(self, p_sn: float, t_u: float, calc_p_down: int = 0) -> float:
        """
        Оценка максимального газового фактора для прохождения потока через штуцер.

        При calc_p_down=0 — эвристическая оценка по округлению текущего ГФ.
        При calc_p_down=1 — бисекция по ГФ до достижения критического режима.

        :param p_sn: Давление на узле, атм
        :param t_u: Температура, °C
        :param calc_p_down: 0 — оценка, 1 — расчёт через бисекцию
        :return: Максимальный газовый фактор, м³/м³
        """
        if calc_p_down == 0:
            rp_m3m3 = self.fluid.rp_m3m3
            i = 0
            while rp_m3m3 >= 10**i:
                i += 1
            if rp_m3m3 < 0.5 * 10**i:
                max_rp = 0.5 * 10**i
            else:
                max_rp = float(10**i)
            return max(50.0, min(800.0, max_rp))
        rp_orig = self.fluid.rp_m3m3
        p_d, _ = self.calc_choke_p_lin(p_sn, t_u)
        if p_d < 0:
            self.fluid.rp_m3m3 = rp_orig
            return 0.0
        i = 1
        b = rp_orig
        for _ in range(20):
            i *= 2
            b = rp_orig * i
            self.fluid.rp_m3m3 = b
            p_d, _ = self.calc_choke_p_lin(p_sn, t_u)
            if p_d < 0:
                break
        else:
            self.fluid.rp_m3m3 = rp_orig
            return b
        a = rp_orig * i / 2
        eps = p_sn * 0.001
        for _ in range(20):
            mid = (a + b) / 2.0
            self.fluid.rp_m3m3 = mid
            p_d, _ = self.calc_choke_p_lin(p_sn, t_u)
            if p_d > 0:
                a = mid
            else:
                b = mid
            if abs(p_d) < eps:
                break
        self.fluid.rp_m3m3 = rp_orig
        return (a + b) / 2.0

    def calc_choke_calibration(self, p_in: float, p_out: float, t_C: float) -> float:
        """
        Рассчитать калибровочный коэффициент по известному дебиту.

        :param p_in: Давление до штуцера, атм
        :param p_out: Давление после штуцера, атм
        :param t_C: Температура, °C
        :return: Калибровочный коэффициент (обновляет self.calibr_fr)
        """
        old_calibr = self.calibr_fr
        self.calibr_fr = 1.0
        q_calc = self.calc_choke_q_liq_sm3day(p_in, p_out, t_C)
        if q_calc <= 0:
            self.calibr_fr = old_calibr
            return old_calibr
        self.calibr_fr = self.fluid.q_liq_sm3day / q_calc
        return self.calibr_fr
