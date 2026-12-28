"""Класс Feed — единый объект PVT-свойств флюида и свойств потока.

Feed хранит PVT-параметры (gamma, rsb, pb, ...), параметры потока (дебиты, обводнённость,
газовый фактор) и вычисляемые свойства. Метод calc() делегирует расчёт njit-функциям
из :mod:`unfpy.pvt.feed_njit`.

Для обратной совместимости свойство ``fluid`` возвращает ``self``, поэтому код,
обращающийся к ``feed.fluid.*``, продолжает работать.
"""

import copy
import json

import numpy as np
from scipy.optimize import brentq

from unfpy.core.constants import (
    CONVERT_ATMA_MPA,
    CONVERT_ATMA_PA,
    CONVERT_DAY_SEC,
    CONVERT_MPA_ATMA,
    M_AIR_KGMOL,
    R_UNIVERSAL,
    RHO_AIR,
    RHO_REF,
    T_K_ZERO_C,
)
from unfpy.pvt.correlations.gas import dz_dp, dz_dt, gas_heat_capacity_ratio
from unfpy.pvt.correlations.oil import pb_Standing_MPa, rs_Standing_m3m3
from unfpy.pvt.correlations.oil_mccain import pb_Valko_McCain_MPa
from unfpy.pvt.correlations.surface_tension import sigma_liq_gas_Nm
from unfpy.pvt.correlations.water import cp_wat_JkgC as _cp_wat_JkgC
from unfpy.pvt.correlations.water import cw_1atma
from unfpy.pvt.correlations.water import salinity_ppm as _sal_ppm
from unfpy.pvt.feed_njit import feed_calc_McCain, feed_calc_Simple, feed_calc_Standing


class Feed:
    """Поток флюидов: PVT-свойства, дебиты, обводнённость, газовый фактор.

    :param fluid: Объект Feed (для обратной совместимости). Если задан,
        параметры копируются из него.
    :param gamma_gas: Удельный вес газа (воздух=1).
    :param gamma_oil: Удельный вес нефти (вода=1).
    :param gamma_wat: Удельный вес воды (вода=1).
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3.
    :param rp_m3m3: Рабочий газовый фактор, м3/м3.
    :param q_liq_sm3day: Дебит жидкости в стандартных условиях, ст.м3/сут.
    :param fw_fr: Доля воды (обводнённость), 0..1.
    :param q_gas_free_sm3day: Свободный газ (не из растворённого), ст.м3/сут.
    :param pb_atma: Давление насыщения пользователя, атм (<=0 — расчётное).
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3 (<=0 — расчётный).
    :param mu_oilb_cP: Вязкость нефти при pb, сП (<=0 — расчётная).
    :param t_res_C: Пластовая температура, °C.
    :param pvt_correlation: Тип корреляции: 0=Standing, 1=McCain, 2=Simple.
    :param z_correlation: Метод z-фактора: 1=Dranchuk, 2=Kareem, 3=Brill-Beggs.
    :param gas_only: Признак чисто газового потока.
    :param k_oil: Показатель адиабаты нефти.
    :param k_wat: Показатель адиабаты воды.
    """

    def __init__(
        self,
        fluid=None,
        gamma_gas: float = 0.8,
        gamma_oil: float = 0.86,
        gamma_wat: float = 1.0,
        rsb_m3m3: float = 100.0,
        rp_m3m3: float = 100.0,
        q_liq_sm3day: float = 100.0,
        fw_fr: float = 0.0,
        q_gas_free_sm3day: float = 0.0,
        pb_atma: float = -1.0,
        b_oilb_m3m3: float = -1.0,
        mu_oilb_cP: float = -1.0,
        t_res_C: float = 80.0,
        pvt_correlation: int = 0,
        z_correlation: int = 2,
        gas_only: bool = False,
        k_oil: float = 1.05,
        k_wat: float = 1.0,
    ) -> None:
        if fluid is not None:
            self.gamma_gas: float = fluid.gamma_gas
            self.gamma_oil: float = fluid.gamma_oil
            self.gamma_wat: float = fluid.gamma_wat
            self.rsb_m3m3: float = fluid.rsb_m3m3
            self.pb_atma: float = fluid.pb_atma
            self.b_oilb_m3m3: float = fluid.b_oilb_m3m3
            self.mu_oilb_cP: float = fluid.mu_oilb_cP
            self.t_res_C: float = fluid.t_res_C
            self._pvt_correlation: int = fluid.pvt_correlation
            self.z_correlation: int = fluid.z_correlation
            self.gas_only: bool = fluid.gas_only
            self.k_oil: float = fluid.k_oil
            self.k_wat: float = fluid.k_wat
        else:
            self.gamma_gas = gamma_gas
            self.gamma_oil = gamma_oil
            self.gamma_wat = gamma_wat
            self.rsb_m3m3 = rsb_m3m3
            self.pb_atma = pb_atma
            self.b_oilb_m3m3 = b_oilb_m3m3
            self.mu_oilb_cP = mu_oilb_cP
            self.t_res_C = t_res_C
            self._pvt_correlation = pvt_correlation
            self.z_correlation = z_correlation
            self.gas_only = gas_only
            self.k_oil = k_oil
            self.k_wat = k_wat

        self.rp_m3m3: float = rp_m3m3
        self.q_liq_sm3day: float = q_liq_sm3day
        self.q_gas_free_sm3day: float = q_gas_free_sm3day

        self._fw_fr: float = 0.0
        self.fw_fr = fw_fr

        self._p_calc_MPa: float = 0.0
        self._t_calc_K: float = 0.0
        self._rs_m3m3: float = 0.0
        self._b_oil_m3m3: float = 0.0
        self._b_gas_m3m3: float = 0.0
        self._b_wat_m3m3: float = 0.0
        self._z: float = 0.0
        self._mu_oil_cP: float = 0.0
        self._mu_gas_cP: float = 0.0
        self._mu_wat_cP: float = 0.0
        self._mu_deadoil_cP: float = 0.0
        self._rho_oil_rc_kgm3: float = 0.0
        self._rho_gas_rc_kgm3: float = 0.0
        self._rho_wat_rc_kgm3: float = 0.0
        self._sigma_oil_gas_Nm: float = 0.0
        self._sigma_wat_gas_Nm: float = 0.0
        self._co_1MPa: float = 0.0
        self._k_gas: float = 1.3
        self._cv_gas_JkgC: float = 0.0
        self._cp_oil_JkgC: float = 0.0
        self._cp_wat_JkgC: float = 0.0
        self._pb_calc_atma: float = 0.0

        self._q_oil_rc: float = 0.0
        self._q_wat_rc: float = 0.0
        self._q_gas_rc: float = 0.0
        self._q_liq_rc: float = 0.0
        self._q_mix_rc: float = 0.0
        self._q_gas_insitu_sm3day: float = 0.0
        self._gas_fraction_d: float = 0.0
        self._mu_liq_cP: float = 0.0
        self._mu_mix_cP: float = 0.0
        self._rho_liq_rc: float = 0.0
        self._rho_mix_rc: float = 0.0

    # ------------------------------------------------------------------
    # Обратная совместимость: feed.fluid.*
    # ------------------------------------------------------------------

    @property
    def fluid(self) -> 'Feed':
        """Обратная совместимость: возвращает self."""
        return self

    # ------------------------------------------------------------------
    # pvt_correlation — read-only
    # ------------------------------------------------------------------

    @property
    def pvt_correlation(self) -> int:
        """Тип PVT-корреляции (read-only): 0=Standing, 1=McCain, 2=Simple."""
        return self._pvt_correlation

    @pvt_correlation.setter
    def pvt_correlation(self, value: int) -> None:
        pass

    # ------------------------------------------------------------------
    # fw_fr with clamping
    # ------------------------------------------------------------------

    @property
    def fw_fr(self) -> float:
        """Watercut fraction (clamped 0..1)."""
        return self._fw_fr

    @fw_fr.setter
    def fw_fr(self, value: float) -> None:
        self._fw_fr = max(0.0, min(1.0, value))

    @property
    def fw_perc(self) -> float:
        """Обводнённость в процентах (0..100)."""
        return self._fw_fr * 100.0

    @fw_perc.setter
    def fw_perc(self, value: float) -> None:
        self._fw_fr = max(0.0, min(1.0, value / 100.0))

    def set_rp_rsb(self, rp_m3m3: float, rsb_m3m3: float) -> None:
        """Установить рабочий газовый фактор и газосодержание при pb."""
        self.rp_m3m3 = max(0.0, rp_m3m3)
        self.rsb_m3m3 = max(0.0, rsb_m3m3)

    # ------------------------------------------------------------------
    # Инициализация PVT-параметров
    # ------------------------------------------------------------------

    def init(
        self,
        gamma_gas: float = 0.6,
        gamma_oil: float = 0.86,
        gamma_wat: float = 1.0,
        rsb_m3m3: float = 100.0,
        pb_atma: float = -1.0,
        b_oilb_m3m3: float = -1.0,
        t_res_C: float = 80.0,
        mu_oilb_cP: float = -1.0,
    ) -> None:
        """Инициализация PVT-параметров.

        :param gamma_gas: Относительная плотность газа.
        :param gamma_oil: Относительная плотность нефти.
        :param gamma_wat: Относительная плотность воды.
        :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3.
        :param pb_atma: Давление насыщения, атм (<=0 — расчётное).
        :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3 (<=0 — расчётный).
        :param t_res_C: Пластовая температура, °C.
        :param mu_oilb_cP: Вязкость нефти при pb, сП (<=0 — расчётная).
        """
        self.gamma_gas = gamma_gas
        self.gamma_oil = gamma_oil
        self.gamma_wat = gamma_wat
        if rsb_m3m3 <= 0 and pb_atma > 1:
            t_K = t_res_C + T_K_ZERO_C
            p_MPa = pb_atma * CONVERT_ATMA_MPA
            rsb_m3m3 = rs_Standing_m3m3(p_MPa, gamma_gas, t_K, gamma_oil)
        self.rsb_m3m3 = max(rsb_m3m3, 0.0)
        self.pb_atma = pb_atma
        if t_res_C > 0:
            self.t_res_C = t_res_C
        self.b_oilb_m3m3 = b_oilb_m3m3
        self.mu_oilb_cP = mu_oilb_cP

    # ------------------------------------------------------------------
    # Инициализация из JSON (десериализация)
    # ------------------------------------------------------------------

    def init_feed(
        self,
        json_str: str,
        q_liq: float = -1e10,
        fw: float = -1.0,
        rp_m3m3: float = -1.0,
        q_gas_free: float = -1.0,
    ) -> None:
        """Инициализация из JSON-строки.

        Формат JSON содержит и PVT-параметры, и параметры потока в одном объекте.

        :param json_str: JSON-строка с параметрами.
        :param q_liq: Дебит жидкости (переопределение), ст.м3/сут.
        :param fw: Обводнённость (переопределение), 0..1.
        :param rp_m3m3: Газовый фактор (переопределение), м3/м3.
        :param q_gas_free: Свободный газ (переопределение), ст.м3/сут.
        """
        d = json.loads(json_str)
        gamma_oil = d.get('gamma_oil', self.gamma_oil)
        gamma_gas = d.get('gamma_gas', self.gamma_gas)
        gamma_wat = d.get('gamma_wat', self.gamma_wat)
        rsb_m3m3_val = d.get('rsb_m3m3', self.rsb_m3m3)
        pb = d.get('pb_atma', self.pb_atma)
        t_res_C = d.get('t_res_C', self.t_res_C)
        b_oilb_m3m3 = d.get('b_oilb_m3m3', self.b_oilb_m3m3)
        muob = d.get('mu_oilb_cP', self.mu_oilb_cP)
        gas_only = d.get('gas_only', self.gas_only)

        self.init(gamma_gas, gamma_oil, gamma_wat, rsb_m3m3_val, pb, b_oilb_m3m3, t_res_C, muob)
        self.gas_only = gas_only

        if abs(q_liq) < 1e9:
            self.q_liq_sm3day = q_liq
        elif 'q_liq_sm3day' in d:
            self.q_liq_sm3day = d['q_liq_sm3day']

        if fw >= 0:
            self.fw_fr = min(1.0, max(0.0, fw))
        elif 'fw_perc' in d:
            self.fw_fr = min(1.0, max(0.0, d['fw_perc'] / 100.0))
        else:
            self.fw_fr = 0.0

        if rp_m3m3 > 0:
            self.rp_m3m3 = rp_m3m3
        elif 'rp_m3m3' in d:
            self.rp_m3m3 = d['rp_m3m3']

        if q_gas_free > 0:
            self.q_gas_free_sm3day = q_gas_free
        elif 'q_gas_free_sm3day' in d:
            self.q_gas_free_sm3day = d['q_gas_free_sm3day']

        if self.q_gas_free_sm3day > 0 and self.q_liq_sm3day == 0:
            self.gas_only = True
        if self.q_gas_free_sm3day == 0 and self.q_liq_sm3day == 0 and self.rp_m3m3 > 10000:
            self.gas_only = True

    # ------------------------------------------------------------------
    # Главный расчёт
    # ------------------------------------------------------------------

    def calc(self, p_atma: float, t_C: float, *, apply_rp_limit: bool = True) -> None:
        """Рассчитать все PVT-свойства и свойства потока при заданных давлении и температуре.

        Делегирует расчёт njit-функциям из feed_njit, затем вычисляет
        дополнительные теплофизические свойства.

        :param p_atma: Давление, атм.
        :param t_C: Температура, °C.
        :param apply_rp_limit: Ограничивать rsb рабочим ГФ (rp_m3m3). False для чистых PVT-расчётов.
        """
        if p_atma < 1.0:
            p_atma = 1.0
        t_K = t_C + T_K_ZERO_C
        p_MPa = p_atma * CONVERT_ATMA_MPA
        self._p_calc_MPa = p_MPa
        self._t_calc_K = t_K

        rp_for_calc = self.rp_m3m3 if apply_rp_limit else self.rsb_m3m3

        if self._pvt_correlation == 0:
            result = feed_calc_Standing(
                self.gamma_gas, self.gamma_oil, self.gamma_wat,
                self.rsb_m3m3, rp_for_calc,
                self.pb_atma, self.b_oilb_m3m3, self.mu_oilb_cP,
                self.t_res_C, self.z_correlation,
                self.q_liq_sm3day, self._fw_fr, self.q_gas_free_sm3day,
                p_atma, t_C,
            )
        elif self._pvt_correlation == 1:
            result = feed_calc_McCain(
                self.gamma_gas, self.gamma_oil, self.gamma_wat,
                self.rsb_m3m3, rp_for_calc,
                self.pb_atma, self.b_oilb_m3m3, self.mu_oilb_cP,
                self.t_res_C, self.z_correlation,
                self.q_liq_sm3day, self._fw_fr, self.q_gas_free_sm3day,
                p_atma, t_C,
            )
        else:
            result = feed_calc_Simple(
                self.gamma_gas, self.gamma_oil, self.gamma_wat,
                self.rsb_m3m3, rp_for_calc,
                self.pb_atma, self.b_oilb_m3m3, self.mu_oilb_cP,
                self.t_res_C, self.z_correlation,
                self.q_liq_sm3day, self._fw_fr, self.q_gas_free_sm3day,
                p_atma, t_C,
            )

        self._rs_m3m3 = result[0]
        self._b_oil_m3m3 = result[1]
        self._b_gas_m3m3 = result[2]
        self._b_wat_m3m3 = result[3]
        self._mu_oil_cP = result[4]
        self._mu_gas_cP = result[5]
        self._mu_wat_cP = result[6]
        self._z = result[7]
        self._q_oil_rc = result[8]
        self._q_wat_rc = result[9]
        self._q_gas_rc = result[10]
        self._q_liq_rc = result[11]
        self._q_mix_rc = result[12]
        self._gas_fraction_d = result[13]
        self._mu_liq_cP = result[14]
        self._mu_mix_cP = result[15]
        self._rho_oil_rc_kgm3 = result[16]
        self._rho_wat_rc_kgm3 = result[17]
        self._rho_gas_rc_kgm3 = result[18]
        self._sigma_oil_gas_Nm = result[19]
        self._sigma_wat_gas_Nm = result[20]
        self._co_1MPa = result[21]
        self._mu_deadoil_cP = result[22]
        self._pb_calc_atma = result[23]

        q_oil_sm = self.q_liq_sm3day * (1.0 - self._fw_fr)
        q_gas_insitu = q_oil_sm * self.rp_m3m3 + self.q_gas_free_sm3day - self._rs_m3m3 * q_oil_sm
        self._q_gas_insitu_sm3day = max(0.0, q_gas_insitu)

        sal_ppm = _sal_ppm(self.gamma_wat)
        self._k_gas = gas_heat_capacity_ratio(self.gamma_gas, t_K)
        mg = M_AIR_KGMOL * self.gamma_gas
        k_m1 = self._k_gas - 1.0
        self._cv_gas_JkgC = self._z * R_UNIVERSAL / (mg * k_m1) if k_m1 > 0 else 0.0
        t_C_calc = t_K - T_K_ZERO_C
        self._cp_oil_JkgC = ((0.002 * t_C_calc - 1.429) * self.gamma_oil + 0.00267 * t_C_calc + 3.49) * 1000.0
        self._cp_wat_JkgC = _cp_wat_JkgC(t_K, sal_ppm)

        self._rho_liq_rc = 0.0
        self._rho_mix_rc = 0.0

    # ------------------------------------------------------------------
    # PVT-свойства: давление насыщения
    # ------------------------------------------------------------------

    def calc_pb_atma(self, rsb_m3m3: float, t_C: float) -> float:
        """Рассчитать давление насыщения по корреляции.

        :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3.
        :param t_C: Температура, °C.
        :return: Давление насыщения, атм.
        """
        t_K = t_C + T_K_ZERO_C
        if self._pvt_correlation == 0:
            return pb_Standing_MPa(rsb_m3m3, self.gamma_gas, t_K, self.gamma_oil) * CONVERT_MPA_ATMA
        elif self._pvt_correlation == 1:
            return pb_Valko_McCain_MPa(rsb_m3m3, self.gamma_gas, t_K, self.gamma_oil) * CONVERT_MPA_ATMA
        return self.pb_atma if self.pb_atma > 0 else 0.0

    def calc_rsb_from_pb_m3m3(self, pb_atma: float, t_C: float) -> float:
        """Обратная функция: по давлению насыщения найти rsb.

        Standing: прямая формула (rs_Standing_m3m3).
        McCain/Simple: численное обращение через brentq.

        :param pb_atma: Давление насыщения, атм.
        :param t_C: Температура, °C.
        :return: Газосодержание при давлении насыщения, м3/м3.
        """
        if pb_atma <= 0.1:
            return 0.0
        if self._pvt_correlation == 0:
            t_K = t_C + T_K_ZERO_C
            p_MPa = pb_atma * CONVERT_ATMA_MPA
            return rs_Standing_m3m3(p_MPa, self.gamma_gas, t_K, self.gamma_oil)

        def f(rsb):
            return self.calc_pb_atma(rsb, t_C) - pb_atma

        rsb_lo, rsb_hi = 0.0, 3000.0
        f_lo = f(rsb_lo)
        f_hi = f(rsb_hi)
        if f_lo * f_hi > 0:
            return 0.0
        return float(brentq(f, rsb_lo, rsb_hi, xtol=0.01, rtol=np.float64(1e-8), maxiter=100))

    # ------------------------------------------------------------------
    # PVT-свойства (computed, заполняются в calc)
    # ------------------------------------------------------------------

    @property
    def rs_m3m3(self) -> float:
        """Газосодержание (растворённый газ), м3/м3."""
        return self._rs_m3m3

    @property
    def b_oil_m3m3(self) -> float:
        """Объёмный коэффициент нефти, м3/м3."""
        return self._b_oil_m3m3

    @property
    def b_gas_m3m3(self) -> float:
        """Объёмный коэффициент газа, м3/м3."""
        return self._b_gas_m3m3

    @property
    def b_wat_m3m3(self) -> float:
        """Объёмный коэффициент воды, м3/м3."""
        return self._b_wat_m3m3

    @property
    def mu_oil_cP(self) -> float:
        """Вязкость нефти, сП."""
        return self._mu_oil_cP

    @property
    def mu_gas_cP(self) -> float:
        """Вязкость газа, сП."""
        return self._mu_gas_cP

    @property
    def mu_wat_cP(self) -> float:
        """Вязкость воды, сП."""
        return self._mu_wat_cP

    @property
    def mu_deadoil_cP(self) -> float:
        """Вязкость мёртвой нефти, сП."""
        return self._mu_deadoil_cP

    @property
    def z(self) -> float:
        """Z-фактор газа."""
        return self._z

    @property
    def pb_calc_atma(self) -> float:
        """Расчётное давление насыщения, атм."""
        if self._pb_calc_atma > 0:
            return self._pb_calc_atma
        return self.calc_pb_atma(self.rsb_m3m3, self.t_res_C)

    @property
    def p_calc_MPa(self) -> float:
        """Давление последней точки расчёта, МПа."""
        return self._p_calc_MPa

    @property
    def t_calc_K(self) -> float:
        """Температура последней точки расчёта, К."""
        return self._t_calc_K

    # ------------------------------------------------------------------
    # PVT-свойства: плотности в пластовых условиях
    # ------------------------------------------------------------------

    @property
    def rho_oil_rc_kgm3(self) -> float:
        """Плотность нефти в пластовых условиях, кг/м3."""
        if self._b_oil_m3m3 > 0:
            return (
                1000.0 * (self.gamma_oil + self._rs_m3m3 * self.gamma_gas * RHO_AIR / 1000.0)
                / self._b_oil_m3m3
            )
        return 1000.0 * (self.gamma_oil + self._rs_m3m3 * self.gamma_gas * RHO_AIR / 1000.0)

    @property
    def rho_wat_rc_kgm3(self) -> float:
        """Плотность воды в пластовых условиях, кг/м3."""
        b_wat = self._b_wat_m3m3
        if b_wat > 0:
            return 1000.0 * self.gamma_wat / b_wat
        return 1000.0 * self.gamma_wat

    @property
    def rho_gas_rc_kgm3(self) -> float:
        """Плотность газа в пластовых условиях, кг/м3."""
        b_gas = self._b_gas_m3m3
        if b_gas > 0:
            return self.gamma_gas * RHO_AIR / b_gas
        return self.gamma_gas * RHO_AIR

    # ------------------------------------------------------------------
    # PVT-свойства: плотности в стандартных условиях
    # ------------------------------------------------------------------

    @property
    def rho_oil_sc_kgm3(self) -> float:
        """Плотность нефти в стандартных условиях, кг/м3."""
        return self.gamma_oil * 1000.0

    @property
    def rho_gas_sc_kgm3(self) -> float:
        """Плотность газа в стандартных условиях, кг/м3."""
        return self.gamma_gas * RHO_AIR

    @property
    def rho_wat_sc_kgm3(self) -> float:
        """Плотность воды в стандартных условиях, кг/м3."""
        return self.gamma_wat * 1000.0

    # ------------------------------------------------------------------
    # PVT-свойства: поверхностное натяжение
    # ------------------------------------------------------------------

    @property
    def sigma_oil_gas_Nm(self) -> float:
        """Поверхностное натяжение нефть-газ, Н/м."""
        return self._sigma_oil_gas_Nm

    @property
    def sigma_wat_gas_Nm(self) -> float:
        """Поверхностное натяжение вода-газ, Н/м."""
        return self._sigma_wat_gas_Nm

    # ------------------------------------------------------------------
    # PVT-свойства: теплоёмкости
    # ------------------------------------------------------------------

    @property
    def k_gas(self) -> float:
        """Показатель адиабаты газа."""
        return self._k_gas

    @property
    def cv_gas_JkgC(self) -> float:
        """Изохорная теплоёмкость газа, Дж/(кг·°C)."""
        return self._cv_gas_JkgC

    @property
    def cp_gas_JkgC(self) -> float:
        """Изобарная теплоёмкость газа, Дж/(кг·°C)."""
        return self._cv_gas_JkgC * self._k_gas

    @property
    def cp_oil_JkgC(self) -> float:
        """Изобарная теплоёмкость нефти, Дж/(кг·°C)."""
        return self._cp_oil_JkgC

    @property
    def cp_wat_JkgC(self) -> float:
        """Изобарная теплоёмкость воды, Дж/(кг·°C)."""
        return self._cp_wat_JkgC

    @property
    def cv_oil_JkgC(self) -> float:
        """Изохорная теплоёмкость нефти, Дж/(кг*°C)."""
        return self._cp_oil_JkgC / self.k_oil

    @property
    def cv_wat_JkgC(self) -> float:
        """Изохорная теплоёмкость воды, Дж/(кг*°C)."""
        return self._cp_wat_JkgC / self.k_wat

    @property
    def co_JkgC(self) -> float:
        """Псевдоним для cp_oil_JkgC."""
        return self.cp_oil_JkgC

    @property
    def cw_JkgC(self) -> float:
        """Псевдоним для cp_wat_JkgC."""
        return self.cp_wat_JkgC

    @property
    def cg_JkgC(self) -> float:
        """Псевдоним для cp_gas_JkgC."""
        return self.cp_gas_JkgC

    # ------------------------------------------------------------------
    # PVT-свойства: сжимаемость
    # ------------------------------------------------------------------

    @property
    def compressibility_oil_1MPa(self) -> float:
        """Сжимаемость нефти, 1/МПа."""
        return self._co_1MPa

    @property
    def compressibility_oil_1atma(self) -> float:
        """Сжимаемость нефти, 1/атм."""
        return self._co_1MPa * CONVERT_ATMA_MPA

    @property
    def compressibility_wat_1atma(self) -> float:
        """Сжимаемость воды, 1/атм."""
        return cw_1atma(self._p_calc_MPa, self._t_calc_K, self.sal_ppm)

    @property
    def compressibility_gas_1atma(self) -> float:
        """Сжимаемость газа, 1/атм."""
        p_MPa = self._p_calc_MPa
        z = self._z
        dzdp = dz_dp(self._t_calc_K, p_MPa, self.gamma_gas, self.z_correlation)
        cg_1MPa = 1.0 / p_MPa - dzdp / z if z > 0 and p_MPa > 0 else 0.0
        return cg_1MPa * CONVERT_ATMA_MPA

    # ------------------------------------------------------------------
    # PVT-свойства: производные
    # ------------------------------------------------------------------

    @property
    def sal_ppm(self) -> float:
        """Солёность воды, ppm."""
        return _sal_ppm(self.gamma_wat)

    @property
    def oil_API(self) -> float:
        """Плотность нефти в градусах API."""
        return 141.5 / self.gamma_oil - 131.5

    @property
    def mg_kgmol(self) -> float:
        """Молекулярная масса газа, кг/моль."""
        return M_AIR_KGMOL * self.gamma_gas

    # ------------------------------------------------------------------
    # Feed-свойства: расходы в пластовых условиях
    # ------------------------------------------------------------------

    @property
    def q_oil_rcm3day(self) -> float:
        """Расход нефти в пластовых условиях, м3/сут."""
        return self._q_oil_rc

    @property
    def q_wat_rcm3day(self) -> float:
        """Расход воды в пластовых условиях, м3/сут."""
        return self._q_wat_rc

    @property
    def q_gas_rcm3day(self) -> float:
        """Расход газа в пластовых условиях, м3/сут."""
        return self._q_gas_rc

    @property
    def q_liq_rcm3day(self) -> float:
        """Расход жидкости в пластовых условиях, м3/сут."""
        return self._q_liq_rc

    @property
    def q_mix_rcm3day(self) -> float:
        """Расход смеси в пластовых условиях, м3/сут."""
        return self._q_mix_rc

    @property
    def gas_fraction_d(self) -> float:
        """Объёмная доля газа."""
        return self._gas_fraction_d

    @property
    def q_gas_insitu_sm3day(self) -> float:
        """Свободный газ в стандартных условиях, ст.м3/сут."""
        return self._q_gas_insitu_sm3day

    def gas_fraction_with_sep(self, ksep: float = 0.0) -> float:
        """Объёмная доля газа с учётом сепарации.

        :param ksep: Коэффициент сепарации (0..1).
        :return: Доля газа после сепарации.
        """
        q_mix = self._q_mix_rc
        if q_mix > 0 and 0 <= ksep < 1:
            q_gas_eff = self._q_gas_rc * (1.0 - ksep)
            q_liq = self._q_wat_rc + self._q_oil_rc
            return q_gas_eff / (q_liq + q_gas_eff)
        return 0.0

    # ------------------------------------------------------------------
    # Feed-свойства: вязкость смеси
    # ------------------------------------------------------------------

    @property
    def mu_liq_cP(self) -> float:
        """Вязкость жидкости (нефть+вода) в пластовых условиях, сП."""
        return self._mu_liq_cP

    @property
    def mu_mix_cP(self) -> float:
        """Вязкость смеси в пластовых условиях, сП."""
        return self._mu_mix_cP

    @property
    def mu_mix_cSt(self) -> float:
        """Кинематическая вязкость смеси, сСт."""
        rho = self.rho_mix_rc_kgm3
        if rho <= 0:
            return 0.0
        return self._mu_mix_cP * 1000 / rho

    # ------------------------------------------------------------------
    # Feed-свойства: плотности смеси
    # ------------------------------------------------------------------

    @property
    def rho_liq_rc_kgm3(self) -> float:
        """Плотность жидкости (нефть+вода) в пластовых условиях, кг/м3."""
        if self._rho_liq_rc <= 0:
            self._rho_liq_rc = (
                (1.0 - self._fw_fr) * self.rho_oil_rc_kgm3 + self._fw_fr * self.rho_wat_rc_kgm3
            )
        return self._rho_liq_rc

    @property
    def rho_mix_rc_kgm3(self) -> float:
        """Плотность смеси в пластовых условиях, кг/м3."""
        if self._rho_mix_rc <= 0:
            fg = self.gas_fraction_d
            self._rho_mix_rc = self.rho_liq_rc_kgm3 * (1.0 - fg) + self.rho_gas_rc_kgm3 * fg
        return self._rho_mix_rc

    # ------------------------------------------------------------------
    # Feed-свойства: поверхностное натяжение жидкости
    # ------------------------------------------------------------------

    @property
    def sigma_liq_Nm(self) -> float:
        """Поверхностное натяжение жидкости (нефть+вода), Н/м."""
        return sigma_liq_gas_Nm(self._sigma_oil_gas_Nm, self._sigma_wat_gas_Nm, self._fw_fr)

    # ------------------------------------------------------------------
    # Массовые расходы
    # ------------------------------------------------------------------

    def _mo_kgsec(self) -> float:
        return self._q_oil_rc * self.rho_oil_rc_kgm3 / CONVERT_DAY_SEC

    def _mw_kgsec(self) -> float:
        return self._q_wat_rc * self.rho_wat_rc_kgm3 / CONVERT_DAY_SEC

    def _mg_kgsec(self) -> float:
        return self._q_gas_rc * self.rho_gas_rc_kgm3 / CONVERT_DAY_SEC

    @property
    def mo_kgsec(self) -> float:
        """Массовый расход нефти, кг/с."""
        return self._mo_kgsec()

    @property
    def mw_kgsec(self) -> float:
        """Массовый расход воды, кг/с."""
        return self._mw_kgsec()

    @property
    def mg_kgsec(self) -> float:
        """Массовый расход газа, кг/с."""
        return self._mg_kgsec()

    # ------------------------------------------------------------------
    # Массовые доли
    # ------------------------------------------------------------------

    @property
    def fm_oil_fr(self) -> float:
        """Массовая доля нефти."""
        mo, mw, mg = self._mo_kgsec(), self._mw_kgsec(), self._mg_kgsec()
        wm = mo + mw + mg
        return mo / wm if wm > 0 else 0.0

    @property
    def fm_wat_fr(self) -> float:
        """Массовая доля воды."""
        mo, mw, mg = self._mo_kgsec(), self._mw_kgsec(), self._mg_kgsec()
        wm = mo + mw + mg
        return mw / wm if wm > 0 else 0.0

    @property
    def fm_gas_fr(self) -> float:
        """Массовая доля газа."""
        mo, mw, mg = self._mo_kgsec(), self._mw_kgsec(), self._mg_kgsec()
        wm = mo + mw + mg
        return mg / wm if wm > 0 else 0.0

    # ------------------------------------------------------------------
    # Массовые доли в стандартных условиях
    # ------------------------------------------------------------------

    def _sc_mass_fractions(self) -> tuple[float, float, float]:
        """Массовые доли нефти, воды, газа в стандартных условиях.

        :return: (fm_oil_sc, fm_wat_sc, fm_gas_sc) — массовые доли
        """
        fw = self.fw_fr
        fo = 1.0 - fw

        rho_o_sc = self.gamma_oil * RHO_REF
        rho_w_sc = self.gamma_wat * RHO_REF
        rho_g_sc = self.gamma_gas * RHO_AIR

        rp = self.rp_m3m3
        m_oil = fo * rho_o_sc
        m_wat = fw * rho_w_sc
        m_gas = rp * fo * rho_g_sc

        m_tot = m_oil + m_wat + m_gas
        if m_tot <= 0:
            return fo, fw, 0.0

        return m_oil / m_tot, m_wat / m_tot, m_gas / m_tot

    @property
    def fm_oil_sc_fr(self) -> float:
        """Массовая доля нефти в стандартных условиях."""
        o, _, _ = self._sc_mass_fractions()
        return o

    @property
    def fm_wat_sc_fr(self) -> float:
        """Массовая доля воды в стандартных условиях."""
        _, w, _ = self._sc_mass_fractions()
        return w

    @property
    def fm_gas_sc_fr(self) -> float:
        """Массовая доля газа в стандартных условиях."""
        _, _, g = self._sc_mass_fractions()
        return g

    # ------------------------------------------------------------------
    # Теплофизика смеси
    # ------------------------------------------------------------------

    @property
    def cliq_JkgC(self) -> float:
        """Удельная теплоёмкость жидкости, Дж/(кг*К)."""
        mo = self._mo_kgsec()
        mw = self._mw_kgsec()
        ml = mo + mw
        if ml <= 0:
            return self._cp_oil_JkgC
        return (self._cp_oil_JkgC * mo + self._cp_wat_JkgC * mw) / ml

    def cmix_JkgC(self) -> float:
        """Удельная теплоёмкость смеси, Дж/(кг*К)."""
        mo = self._mo_kgsec()
        mw = self._mw_kgsec()
        mg = self._mg_kgsec()
        wm = mo + mw + mg
        if wm <= 0:
            return self._cp_oil_JkgC
        cliq = (
            (self._cp_oil_JkgC * mo + self._cp_wat_JkgC * mw) / (mo + mw)
            if (mo + mw) > 0
            else self._cp_oil_JkgC
        )
        return (cliq * (mo + mw) + self.cp_gas_JkgC * mg) / wm

    def cJT_Katm(self) -> float:
        """Коэффициент Джоуля-Томсона, К/атм."""
        wm = self._mo_kgsec() + self._mw_kgsec() + self._mg_kgsec()
        if wm <= 0:
            return 0.0

        dZdT = dz_dt(self._t_calc_K, self._p_calc_MPa, self.gamma_gas, self.z_correlation)
        TZdZdT = self._t_calc_K / self._z * dZdT
        x = self._mg_kgsec() / wm
        cmix = self.cmix_JkgC()
        if cmix <= 0:
            return 0.0
        return (
            1.0
            / cmix
            * (x / self.rho_gas_rc_kgm3 * (-TZdZdT) + (1.0 - x) / self.rho_liq_rc_kgm3)
            * CONVERT_ATMA_PA
        )

    @property
    def polytropic_exponent(self) -> float:
        """Политропный показатель."""
        mo = self._mo_kgsec()
        mw = self._mw_kgsec()
        mg = self._mg_kgsec()
        wm = mo + mw + mg
        if wm <= 0:
            return self._k_gas
        cp_mix = self.cmix_JkgC()
        cv_oil = self._cp_oil_JkgC / self.k_oil if self.k_oil > 0 else self._cp_oil_JkgC
        cv_wat = self._cp_wat_JkgC / self.k_wat if self.k_wat > 0 else self._cp_wat_JkgC
        cv_mix = (cv_oil * mo + cv_wat * mw + self._cv_gas_JkgC * mg) / wm
        if cv_mix <= 0:
            return self._k_gas
        return cp_mix / cv_mix

    @property
    def rp_full_m3m3(self) -> float:
        """Полный газовый фактор (rp + free gas), м3/м3."""
        q_oil = self.q_liq_sm3day * (1.0 - self._fw_fr)
        if q_oil <= 0:
            return self.rp_m3m3
        return self.rp_m3m3 + self.q_gas_free_sm3day / q_oil

    @property
    def t_calc_F(self) -> float:
        """Температура расчётной точки, °F."""
        return (self._t_calc_K - T_K_ZERO_C) * 1.8 + 32.0

    # ------------------------------------------------------------------
    # Convenience methods
    # ------------------------------------------------------------------

    def calc_rs_m3m3(self, p_atma: float, t_C: float) -> float:
        """Рассчитать газосодержание при заданных p и T.

        :param p_atma: Давление, атм.
        :param t_C: Температура, °C.
        :return: Газосодержание, м3/м3.
        """
        self.calc(p_atma, t_C)
        return self._rs_m3m3

    def calc_bo_m3m3(self, p_atma: float, t_C: float) -> float:
        """Рассчитать объёмный коэффициент нефти при заданных p и T.

        :param p_atma: Давление, атм.
        :param t_C: Температура, °C.
        :return: Объёмный коэффициент нефти, м3/м3.
        """
        self.calc(p_atma, t_C)
        return self._b_oil_m3m3

    def calc_mu_oil_cP(self, p_atma: float, t_C: float) -> float:
        """Рассчитать вязкость нефти при заданных p и T.

        :param p_atma: Давление, атм.
        :param t_C: Температура, °C.
        :return: Вязкость нефти, сП.
        """
        self.calc(p_atma, t_C)
        return self._mu_oil_cP

    # ------------------------------------------------------------------
    # Клонирование и сериализация
    # ------------------------------------------------------------------

    def clone(self) -> 'Feed':
        """Глубокая копия потока."""
        return copy.deepcopy(self)

    def to_dict(self) -> dict:
        """Сериализация в словарь."""
        raw = {
            'gamma_oil': self.gamma_oil,
            'gamma_gas': self.gamma_gas,
            'gamma_wat': self.gamma_wat,
            'rsb_m3m3': self.rsb_m3m3,
            'rp_m3m3': self.rp_m3m3,
            'pb_atma': self.pb_atma,
            'b_oilb_m3m3': self.b_oilb_m3m3,
            'mu_oilb_cP': self.mu_oilb_cP,
            't_res_C': self.t_res_C,
            'pvt_correlation': self._pvt_correlation,
            'fw_fr': self._fw_fr,
            'q_liq_sm3day': self.q_liq_sm3day,
            'q_gas_free_sm3day': self.q_gas_free_sm3day,
            'rs_m3m3': self._rs_m3m3,
            'b_oil_m3m3': self._b_oil_m3m3,
            'b_gas_m3m3': self._b_gas_m3m3,
            'b_wat_m3m3': self._b_wat_m3m3,
            'mu_oil_cP': self._mu_oil_cP,
            'mu_gas_cP': self._mu_gas_cP,
            'mu_wat_cP': self._mu_wat_cP,
            'z': self._z,
            'compressibility_oil_1MPa': self._co_1MPa,
            'pb_calc_atma': self.pb_calc_atma,
            'gas_fraction_d': self._gas_fraction_d,
        }
        return {k: float(v) if v is not None else v for k, v in raw.items()}
