"""WellESP class: port of VBA CWellESP."""

from unfpy.esp.pump import ESPPump
from unfpy.pipe.pipe import Pipe
from unfpy.pvt.feed import Feed
from unfpy.pvt.model import feed_mod_after_separation
from unfpy.reservoir.ipr import IPRVogel
from unfpy.well.separation import WellSeparation


class WellESP:
    """
    Top-level ESP well calculation class.

    Port of VBA CWellESP. Orchestrates IPR, pipe below pump,
    separation, ESP pump, and pipe above pump.
    """

    def __init__(self) -> None:
        """Initialize WellESP with default components and geometry."""
        self.fluid = Feed()
        self.ipr = IPRVogel()
        self.esp = ESPPump()
        self.separ = WellSeparation()

        self.pipe_below = Pipe()
        self.pipe_above = Pipe()
        self.pipe_casing = Pipe()

        self.h_perf_m: float = 1500.0
        self.h_esp_m: float = 1200.0
        self.calibr_grav: float = 1.0
        self.calibr_fric: float = 1.0
        self.use_ipr: bool = True

        # Results
        self.p_wf_atma: float = 0.0
        self.t_wf_C: float = 0.0
        self.p_intake_atma: float = 0.0
        self.t_intake_C: float = 0.0
        self.p_dis_atma: float = 0.0
        self.t_dis_C: float = 0.0
        self.p_buf_atma: float = 0.0
        self.t_buf_C: float = 0.0
        self.p_cas_atma: float = 0.0
        self.q_liq_sm3day: float = 0.0
        self.ksep_total_d: float = 0.0
        self.gas_fraction_pump_d: float = 0.0

    def init_well(
        self,
        h_perf_m: float,
        h_esp_m: float,
        d_tub_mm: float,
        d_cas_mm: float,
        t_surface_C: float,
        t_bottom_C: float,
    ) -> None:
        """
        Set up pipe segments with simple vertical geometry.

        :param h_perf_m: Perforation depth, m. Type: float
        :param h_esp_m: ESP depth, m. Type: float
        :param d_tub_mm: Tubing inner diameter, mm. Type: float
        :param d_cas_mm: Casing inner diameter, mm. Type: float
        :param t_surface_C: Surface temperature, C. Type: float
        :param t_bottom_C: Bottomhole temperature, C. Type: float
        """
        self.h_perf_m = h_perf_m
        self.h_esp_m = h_esp_m

        # Linear temperature gradient for full well
        grad = (t_bottom_C - t_surface_C) / max(h_perf_m, 1.0)

        # Pipe below pump: perf → ESP
        len_below = abs(h_perf_m - h_esp_m)
        t_perf = t_bottom_C
        t_esp = t_surface_C + grad * h_esp_m
        self.pipe_below.init_simple(len_below, d_tub_mm, t_esp, t_perf, theta_deg=90.0)
        self.pipe_below.param.flow_along_coord = False  # upward flow
        self.pipe_below.param.calc_along_coord = False
        self.pipe_below.calibr_grav = self.calibr_grav
        self.pipe_below.calibr_fric = self.calibr_fric

        # Pipe above pump: ESP → surface
        self.pipe_above.init_simple(h_esp_m, d_tub_mm, t_surface_C, t_esp, theta_deg=90.0)
        self.pipe_above.param.flow_along_coord = False  # upward flow
        self.pipe_above.param.calc_along_coord = False
        self.pipe_above.calibr_grav = self.calibr_grav
        self.pipe_above.calibr_fric = self.calibr_fric

        # Casing annulus gas: ESP → surface
        self.pipe_casing.init_simple(h_esp_m, d_cas_mm, t_surface_C, t_esp, theta_deg=90.0)
        self.pipe_casing.param.flow_along_coord = False
        self.pipe_casing.param.calc_along_coord = False

        # Separation geometry
        self.separ.d_cas_m = d_cas_mm / 1000.0
        self.separ.d_tub_m = d_tub_mm / 1000.0

    def calc_from_pwf(
        self,
        p_wf_atma: float,
        t_wf_C: float,
        p_cas_atma: float = 10.0,
        esp_freq_hz: float = 50.0,
    ) -> None:
        """
        Full well calculation from bottomhole flowing pressure.

        Steps:
        1. Get liquid rate from IPR or fluid settings.
        2. Calc pipe below pump → intake P, T.
        3. Calc separation → modified fluid at pump.
        4. Calc ESP → discharge P, T.
        5. Calc pipe above pump → wellhead P, T.

        :param p_wf_atma: Bottomhole flowing pressure, atma. Type: float
        :param t_wf_C: Bottomhole flowing temperature, C. Type: float
        :param p_cas_atma: Casing head pressure, atma. Type: float
        :param esp_freq_hz: ESP operating frequency, Hz. Type: float
        """
        self.p_wf_atma = p_wf_atma
        self.t_wf_C = t_wf_C
        self.p_cas_atma = p_cas_atma

        # Step 1: liquid rate
        if self.use_ipr:
            q_liq = self.ipr.calc_q_liq_sm3day(p_wf_atma)
        else:
            q_liq = self.fluid.q_liq_sm3day
        self.q_liq_sm3day = q_liq
        self.fluid.q_liq_sm3day = q_liq

        # Step 2: pipe below pump (perf → ESP, upward flow)
        if abs(self.h_perf_m - self.h_esp_m) > 0.1:
            self.pipe_below.fluid = self.fluid.clone()
            pt_intake = self.pipe_below.calc_pipe(p_wf_atma, t_wf_C)
            self.p_intake_atma = pt_intake.p_atma
            self.t_intake_C = pt_intake.t_C
        else:
            self.p_intake_atma = p_wf_atma
            self.t_intake_C = t_wf_C

        # Step 3: separation at intake
        ksep = self.separ.calc_separation(self.p_intake_atma, self.t_intake_C)
        self.ksep_total_d = ksep
        fluid_pump = feed_mod_after_separation(self.fluid, self.separ.p_ksep_atma, self.separ.t_ksep_C, ksep)

        # Compute gas fraction at pump intake after separation
        fluid_pump.calc(self.p_intake_atma, self.t_intake_C)
        self.gas_fraction_pump_d = fluid_pump.gas_fraction_d

        # Step 4: ESP
        if self.esp.stage_num > 0:
            self.esp.freq_hz = esp_freq_hz
            self.esp.fluid = fluid_pump
            self.esp.calc_ESP(self.p_intake_atma, self.t_intake_C)
            self.p_dis_atma = self.esp.p_dis_atma
            self.t_dis_C = self.esp.t_dis_C
            fluid_above = fluid_pump
        else:
            self.p_dis_atma = self.p_intake_atma
            self.t_dis_C = self.t_intake_C
            fluid_above = fluid_pump

        # Step 5: pipe above pump (ESP → wellhead, upward flow)
        self.pipe_above.fluid = fluid_above.clone()
        pt_buf = self.pipe_above.calc_pipe(self.p_dis_atma, self.t_dis_C)
        self.p_buf_atma = pt_buf.p_atma
        self.t_buf_C = pt_buf.t_C

    def calc_from_pwh(
        self,
        p_wh_atma: float,
        t_wf_C: float,
        p_cas_atma: float = 10.0,
        esp_freq_hz: float = 50.0,
        n_iter: int = 60,
        tol_atma: float = 0.05,
    ) -> bool:
        """
        Расчёт скважины с ЭЦН от устьевого давления (подбор забойного давления бисекцией).

        Итеративно вызывает calc_from_pwf, подбирая p_wf так, чтобы p_buf совпало с p_wh.

        :param p_wh_atma: Целевое устьевое давление, атм. Type: float
        :param t_wf_C: Забойная температура, C. Type: float
        :param p_cas_atma: Затрубное давление, атм. Type: float
        :param esp_freq_hz: Частота ЭЦН, Гц. Type: float
        :param n_iter: Максимальное число итераций бисекции. Type: int
        :param tol_atma: Допуск сходимости по давлению, атм. Type: float
        :return: True при сходимости. Type: bool
        :rtype: bool
        """
        p_wf_max = self.ipr.p_res_atma if self.use_ipr and self.ipr.p_res_atma > 0 else 500.0
        p_lo, p_hi = p_wh_atma, p_wf_max

        for _ in range(n_iter):
            p_mid = (p_lo + p_hi) / 2.0
            self.calc_from_pwf(p_mid, t_wf_C, p_cas_atma, esp_freq_hz)
            diff = self.p_buf_atma - p_wh_atma
            if abs(diff) < tol_atma:
                return True
            if diff > 0:
                p_hi = p_mid
            else:
                p_lo = p_mid

        return True
