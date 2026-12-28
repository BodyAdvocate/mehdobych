"""ESP pump class: port of VBA CESPpump."""

import numpy as np

from unfpy.core.constants import CONVERT_ATMA_PA, CONVERT_DAY_SEC, CONVERT_M3DAY_GPM, CONVERT_M_FT, PI, G
from unfpy.core.interpolation import Interpolation
from unfpy.core.types import ESPParams
from unfpy.esp.pump_njit import gas_correction_factor, head_dP_atma, stage_dT_C, visc_correction_factors
from unfpy.pvt.feed import Feed


def crv_interpolation(x_points: np.ndarray, y_points: np.ndarray, x_val: float, degree: int = 2) -> float:
    """
    Polynomial interpolation of ESP characteristic curve at x_val.

    :param x_points: X data array. Type: np.ndarray
    :param y_points: Y data array. Type: np.ndarray
    :param x_val: X value to interpolate at. Type: float
    :param degree: Polynomial degree. Type: int
    :return: Interpolated y value. Type: float
    """
    if len(x_points) < 2:
        return float(y_points[0]) if len(y_points) > 0 else 0.0
    deg = min(degree, len(x_points) - 1)
    coeffs = np.polyfit(x_points, y_points, deg)
    return float(np.polyval(coeffs, x_val))


class ESPPump:
    """ESP (Electrical Submersible Pump) — port of VBA CESPpump."""

    def __init__(self):
        self.db = ESPParams()
        self.fluid = Feed()
        self.stage_num = 0
        self.freq_hz = 50.0
        self.calibr_head = 1.0
        self.calibr_rate = 1.0
        self.calibr_power = 1.0
        self.h_mes_top_m = 1000.0
        self.dnum_stages_integrate = 1
        self.gas_correct_model = 1
        self.gas_correct_stage_by_stage = True
        self.correct_visc = True

        self._p_int_atma = 0.0
        self._p_dis_atma = 0.0
        self._t_int_C = 0.0
        self._t_dis_C = 0.0
        self._head_real_m = 0.0
        self._power_fluid_W = 0.0
        self._power_ESP_W = 0.0
        self._eff_ESP_d = 0.0
        self._gas_frac_intake = 0.0
        self._gas_corr = 1.0

        self._corr_visc_h = 1.0
        self._corr_visc_q = 1.0
        self._corr_visc_pow = 1.0
        self._corr_visc_eff = 1.0
        self._h_corr_qd_curve = Interpolation()

    @property
    def p_int_atma(self) -> float:
        return self._p_int_atma

    @property
    def p_dis_atma(self) -> float:
        return self._p_dis_atma

    @property
    def t_int_C(self) -> float:
        return self._t_int_C

    @property
    def t_dis_C(self) -> float:
        return self._t_dis_C

    @property
    def head_m(self) -> float:
        return self._head_real_m

    @property
    def power_fluid_W(self) -> float:
        return self._power_fluid_W

    @property
    def power_ESP_W(self) -> float:
        return self._power_ESP_W

    @property
    def eff_ESP_d(self) -> float:
        return self._eff_ESP_d

    @property
    def length_m(self) -> float:
        return self.db.height_stage_m * self.stage_num

    @property
    def w_radsec(self) -> float:
        return self.freq_hz * 2 * PI

    def _corrections_clear(self) -> None:
        self._corr_visc_h = 1.0
        self._corr_visc_q = 1.0
        self._corr_visc_pow = 1.0
        self._corr_visc_eff = 1.0

    def load_from_repository(self, repo, pump_id: str) -> None:
        """
        Load pump parameters from an EquipmentRepository.

        :param repo: EquipmentRepository instance. Type: EquipmentRepository
        :param pump_id: Pump identifier to load. Type: str
        :raises KeyError: If pump_id not found in repo
        """
        self.db = repo.get_pump(pump_id)

    def _calc_head_nominal_m(self, q_m3day: float, stage_num: int = 1) -> float:
        """
        Nominal head for given flow rate using affinity laws.

        :param q_m3day: Flow rate at current frequency, m3/day. Type: float
        :param stage_num: Number of stages. Type: int
        :return: Head in meters. Type: float
        """
        # b = ratio of nominal to operating frequency; adjust rate to nominal freq
        b = self.db.freq_hz / self.freq_hz
        q_adj = b * q_m3day
        h_one_stage = crv_interpolation(self.db.rate_points, self.db.head_points, q_adj, 2)
        return b ** (-2) * stage_num * h_one_stage

    def get_head_m(self, q_m3day: float, stage_num: int = -1, mu_cSt: float = -1) -> float:
        """
        Get ESP head at given flow rate, with optional viscosity correction.

        :param q_m3day: Flow rate, m3/day. Type: float
        :param stage_num: Number of stages (-1=use self.stage_num). Type: int
        :param mu_cSt: Mixture viscosity, cSt (-1=no correction). Type: float
        :return: Head in meters. Type: float
        """
        self._corrections_clear()
        if q_m3day < 0:
            return 0.0
        sn = stage_num if stage_num > 0 else self.stage_num
        if self.correct_visc and mu_cSt > 0:
            self._calc_correct_visc(q_m3day, mu_cSt)
        q_calc = q_m3day / self._corr_visc_q
        max_q = self.db.rate_max_sm3day * self.freq_hz / self.db.freq_hz
        if q_calc < max_q:
            head = self._calc_head_nominal_m(q_calc, sn)
        else:
            # Linear extrapolation in negative area beyond max rate
            h_95 = self._calc_head_nominal_m(max_q * 0.95, sn)
            head = -h_95 * ((q_calc - max_q) / (max_q * 0.05))
        return head * self._corr_visc_h

    def get_power_W(self, q_m3day: float, stage_num: int = -1, mu_cSt: float = 1.0) -> float:
        """
        Get ESP shaft power at given flow rate.

        :param q_m3day: Flow rate, m3/day. Type: float
        :param stage_num: Number of stages (-1=use self.stage_num). Type: int
        :param mu_cSt: Mixture viscosity, cSt. Type: float
        :return: Power in watts. Type: float
        """
        self._corrections_clear()
        if q_m3day < 0:
            return 0.0
        max_q = self.rate_max_sm3day(mu_cSt)
        if q_m3day > max_q:
            q_m3day = max_q
        sn = stage_num if stage_num > 0 else self.stage_num
        if self.correct_visc and mu_cSt > 0:
            self._calc_correct_visc(q_m3day, mu_cSt)
        q_adj = q_m3day / self._corr_visc_q
        b = self.db.freq_hz / self.freq_hz
        # Power in kW from DB, convert to W (*1000), affinity law b^-3
        power = 1000 * b ** (-3) * sn * crv_interpolation(self.db.rate_points, self.db.power_points, b * q_adj, 2)
        return max(0.0, power * self._corr_visc_pow)

    def get_efficiency(self, q_m3day: float, mu_cSt: float = 1.0) -> float:
        """
        Get ESP hydraulic efficiency at given flow rate.

        :param q_m3day: Flow rate, m3/day. Type: float
        :param mu_cSt: Mixture viscosity, cSt. Type: float
        :return: Efficiency, dimensionless [0, 1]. Type: float
        """
        self._corrections_clear()
        if q_m3day < 0 or q_m3day > self.rate_max_sm3day(mu_cSt):
            return 0.0
        if self.correct_visc and mu_cSt > 0:
            self._calc_correct_visc(q_m3day, mu_cSt)
        b = self.db.freq_hz / self.freq_hz
        q_adj = q_m3day / self._corr_visc_q
        eff = crv_interpolation(self.db.rate_points, self.db.eff_points, b * q_adj, 2)
        return max(0.0, eff * self._corr_visc_eff)

    def rate_max_sm3day(self, mu_cSt: float = -1) -> float:
        """
        Max operating rate adjusted for frequency and viscosity.

        :param mu_cSt: Mixture viscosity for visc correction (-1=skip). Type: float
        :return: Max rate, m3/day. Type: float
        """
        if self.correct_visc and mu_cSt > 0:
            self._calc_correct_visc(0, mu_cSt)
        return self.db.rate_max_sm3day * self.freq_hz / self.db.freq_hz * self._corr_visc_q

    def _calc_correct_visc(self, q_mix: float, nu_cSt: float):
        """
        Вязкостная коррекция характеристик ЭЦН (SPE метод).

        :param q_mix: Текущий расход смеси, м3/сут. Type: float
        :param nu_cSt: Кинематическая вязкость смеси, сСт. Type: float
        """
        self._corr_visc_h = 1.0
        self._corr_visc_q = 1.0
        self._corr_visc_pow = 1.0
        self._corr_visc_eff = 1.0

        if nu_cSt < 5:
            return

        q_BEP_gpm = self.db.rate_nom_sm3day * CONVERT_M3DAY_GPM
        h_BEP_ft = self._calc_head_nominal_m(self.db.rate_nom_sm3day, 1) * CONVERT_M_FT

        cq, q_star, cp, ce = visc_correction_factors(nu_cSt, h_BEP_ft, q_BEP_gpm)
        if cq >= 1.0:
            return

        q_nom = self.db.rate_nom_sm3day * cq
        h1_0 = 1 - 7.00763e-3 * q_star - 1.41e-5 * q_star**2
        h0_8 = 1 - 4.4726e-3 * q_star - 4.18e-5 * q_star**2
        h0_6 = 1 - 3.68e-3 * q_star - 4.36e-5 * q_star**2
        h1_2 = 1 - 9.01e-3 * q_star + 1.31e-5 * q_star**2

        curve = Interpolation()
        curve.add_point(q_nom * 1.2, h1_2)
        curve.add_point(q_nom, h1_0)
        curve.add_point(q_nom * 0.8, h0_8)
        curve.add_point(q_nom * 0.6, h0_6)
        h0 = curve.get_point(0)
        if h0 < 0:
            h0 = h0_6
        curve.add_point(0, h0)

        q_max = self.db.rate_max_sm3day * self.freq_hz / self.db.freq_hz * cq
        if q_mix > q_max:
            q_mix = q_max

        self._corr_visc_h = curve.get_point(q_mix)
        self._corr_visc_q = cq
        self._corr_visc_pow = cp
        self._corr_visc_eff = ce

    def _calc_gas_correction(self, gas_frac: float, q_rel: float = 1.0) -> float:
        """
        Газовая деградация напора ЭЦН.

        :param gas_frac: Объёмная доля газа на приёме. Type: float
        :param q_rel: Относительный расход (actual/max). Type: float
        :return: Коэффициент газовой коррекции. Type: float
        """
        return gas_correction_factor(self.gas_correct_model, gas_frac)

    def calc_ESP(
        self,
        p_atma: float,
        t_intake_C: float,
        t_dis_C: float = 0.0,
        calc_from_dis: bool = False,
        f_hz: float = -1.0,
    ) -> None:
        """
        Calculate ESP performance with stage-by-stage integration.

        :param p_atma: Intake (or discharge if calc_from_dis) pressure, atma. Type: float
        :param t_intake_C: Intake temperature, C. Type: float
        :param t_dis_C: Discharge temperature, C (0=calculate). Type: float
        :param calc_from_dis: If True, p_atma is discharge pressure. Type: bool
        :param f_hz: Frequency, Hz. If > 0, overrides self.freq_hz. Type: float
        """
        if f_hz > 0:
            self.freq_hz = f_hz
        sign_int = -1 if calc_from_dis else 1

        if calc_from_dis:
            t_st = t_dis_C if t_dis_C > 0 else t_intake_C
            self._p_dis_atma = p_atma
        else:
            t_st = t_intake_C
            self._p_int_atma = p_atma

        self._corrections_clear()
        p_st = p_atma
        self._head_real_m = 0.0
        self._t_int_C = t_intake_C
        self._t_dis_C = t_dis_C
        pow_fluid_tot = 0.0
        pow_esp_tot = 0.0
        self._gas_corr = 1.0

        if not calc_from_dis:
            self.fluid.calc(p_st, t_st)
            gas_frac = self.fluid.gas_fraction_d
            self._gas_frac_intake = gas_frac
            max_q = self.rate_max_sm3day(1)
            q_rel = self.fluid.q_mix_rcm3day / max_q if max_q > 0 else 1
            self._gas_corr = self._calc_gas_correction(gas_frac, q_rel)

        dP_avg = 0.0
        dT_avg = 0.0
        n = 0
        dNst = max(1, self.dnum_stages_integrate)

        while n < self.stage_num:
            Nst = dNst if (self.stage_num - n) >= dNst else 1

            if p_st + dP_avg < 1:
                p_st = 0.9
                break

            self.fluid.calc(p_st + dP_avg, t_st + dT_avg)

            if self.gas_correct_stage_by_stage:
                max_q = self.rate_max_sm3day(1)
                q_rel = self.fluid.q_mix_rcm3day / max_q if max_q > 0 else 1
                self._gas_corr = self._calc_gas_correction(self.fluid.gas_fraction_d, q_rel)

            q_mix = self.fluid.q_mix_rcm3day
            q_mix_degr = q_mix / max(self.calibr_rate, 0.01)

            # mu_mix_cSt = mu_mix_cP / rho [g/cm3] = mu_mix_cP / (rho_kgm3 / 1000)
            rho_mix = self.fluid.rho_mix_rc_kgm3
            mu_mix_cSt = self.fluid.mu_mix_cP / (rho_mix / 1000.0) if rho_mix > 0 else 1.0

            head_mix = self.get_head_m(q_mix_degr, Nst, mu_mix_cSt) * self.calibr_head

            if self._gas_corr > 0:
                head_mix *= self._gas_corr
            else:
                head_mix = 20 * self._gas_corr

            self._head_real_m += head_mix

            # dP [atma] = rho [kg/m3] * g [m/s2] * h [m] / 101325
            dP_stage = head_dP_atma(rho_mix, head_mix)
            p_st += sign_int * dP_stage
            dP_avg = sign_int * dP_stage / 2

            if dP_stage > 0:
                pow_fluid = q_mix / CONVERT_DAY_SEC * dP_stage * CONVERT_ATMA_PA
                pow_fluid_tot += pow_fluid
                pow_esp = self.get_power_W(q_mix_degr, Nst, mu_mix_cSt) * rho_mix / 1000 * self.calibr_power
                pow_esp_tot += pow_esp

                eff_stage = pow_fluid / pow_esp if pow_esp > 0 else 0

                if t_dis_C <= 0 and not calc_from_dis:
                    cmix = self.fluid.cmix_JkgC()
                    dT = stage_dT_C(G, head_mix, cmix, eff_stage)
                else:
                    dT = (t_dis_C - t_intake_C) / self.stage_num * Nst

                t_st = min(t_st + sign_int * dT, 299)
                dT_avg = sign_int * dT / 2

            n += Nst

        if calc_from_dis:
            self._p_int_atma = p_st
        else:
            self._p_dis_atma = p_st

        if t_dis_C <= 0 and not calc_from_dis:
            self._t_dis_C = t_st

        self._power_fluid_W = pow_fluid_tot
        self._power_ESP_W = pow_esp_tot
        self._eff_ESP_d = pow_fluid_tot / pow_esp_tot if pow_esp_tot > 0 else 0

    def check_shaft(self, m_Nm: float) -> bool:
        """
        Проверка прочности вала ЭЦН для заданного крутящего момента.

        Вычисляет мощность на валу из момента и угловой скорости,
        сравнивает с пределами прочности из паспорта насоса.

        :param m_Nm: Крутящий момент на валу, Нм. Type: float
        :return: True если вал выдерживает нагрузку. Type: bool
        :rtype: bool
        """
        pow_kw = m_Nm * self.w_radsec / 1000.0
        return pow_kw < self.db.power_limit_shaft_kw
