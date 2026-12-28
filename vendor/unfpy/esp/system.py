"""ESP system class: port of VBA CESPsystem."""

from unfpy.esp.motor import ESPMotor
from unfpy.esp.pump import ESPPump
from unfpy.pvt.feed import Feed
from unfpy.pvt.model import feed_mod_after_separation
from unfpy.well.separation import WellSeparation


class ESPSystem:
    """
    ESP system combining pump, optional motor, and separator.

    Port of VBA CESPsystem. Iterates pump+motor until motor slip converges.
    """

    def __init__(self) -> None:
        """Initialize ESPSystem with default components."""
        self.pump = ESPPump()
        self.motor: ESPMotor = None
        self.separ = WellSeparation()
        self.fluid = Feed()

        self.d_cas_mm: float = 150.0
        self.angle_deg: float = 90.0

        self.p_int_atma: float = 0.0
        self.t_int_C: float = 0.0
        self.p_dis_atma: float = 0.0
        self.t_dis_C: float = 0.0
        self.power_shaft_W: float = 0.0
        self.eff_d: float = 0.0

    @property
    def calibr_head(self) -> float:
        """
        Pump head calibration factor.

        :return: Calibration factor. Type: float
        """
        return self.pump.calibr_head

    @calibr_head.setter
    def calibr_head(self, v: float) -> None:
        self.pump.calibr_head = v

    @property
    def calibr_power(self) -> float:
        """
        Pump power calibration factor.

        :return: Calibration factor. Type: float
        """
        return self.pump.calibr_power

    @calibr_power.setter
    def calibr_power(self, v: float) -> None:
        self.pump.calibr_power = v

    @property
    def f_shaft_hz(self) -> float:
        """
        Shaft frequency accounting for motor slip.

        :return: Shaft frequency, Hz. Type: float
        """
        if self.motor:
            return self.motor.data.f_hz * (1.0 - self.motor.data.s_d)
        return self.pump.freq_hz

    @property
    def h_mes_top_m(self) -> float:
        """
        Measured depth of pump top.

        :return: Depth, m. Type: float
        """
        return self.pump.h_mes_top_m

    @property
    def h_mes_bottom_m(self) -> float:
        """
        Measured depth of motor bottom.

        :return: Depth, m. Type: float
        """
        ml = self.motor.length_m if self.motor else 5.0
        return self.h_mes_top_m + self.pump.length_m + ml

    @property
    def h_mes_intake_m(self) -> float:
        """
        Measured depth of pump intake.

        :return: Depth, m. Type: float
        """
        return self.h_mes_top_m + self.pump.length_m

    def calc_esp_system(
        self,
        p_atma: float,
        t_int_C: float,
        t_dis_C: float = -1.0,
        u_surf_v: float = 0.0,
        f_surf_hz: float = 50.0,
        calc_along_flow: bool = True,
    ) -> None:
        """
        Calculate ESP system performance iterating motor slip to convergence.

        :param p_atma: Intake pressure, atma. Type: float
        :param t_int_C: Intake temperature, C. Type: float
        :param t_dis_C: Discharge temperature (-1=calculate). Type: float
        :param u_surf_v: Surface line voltage, V. Type: float
        :param f_surf_hz: Surface frequency, Hz. Type: float
        :param calc_along_flow: Calc direction flag. Type: bool
        """
        self.p_int_atma = p_atma
        self.t_int_C = t_int_C

        self.pump.freq_hz = f_surf_hz

        self.separ.p_ksep_atma = p_atma
        self.separ.t_ksep_C = t_int_C
        ksep = self.separ.calc_separation(p_atma, t_int_C)
        fluid_tub = feed_mod_after_separation(self.fluid, p_atma, t_int_C, ksep)
        self.pump.fluid = fluid_tub

        if self.motor:
            # Initial motor calc at nominal to seed slip
            p_nom_kw = self.motor.nom.p_shaft_kw
            self.motor.calc_motor(p_nom_kw, f_surf_hz, u_surf_v if u_surf_v > 0 else self.motor.nom.u_lin_v)

        s_prev = 0.0
        t_dis_calc = t_dis_C if t_dis_C > 0 else 0.0

        for _ in range(10):
            f_shaft = self.f_shaft_hz
            self.pump.freq_hz = f_shaft

            self.pump.calc_ESP(p_atma, t_int_C, t_dis_calc, calc_from_dis=not calc_along_flow)

            if self.motor:
                p_shaft_kw = self.pump.power_ESP_W / 1000.0
                u_v = u_surf_v if u_surf_v > 0 else self.motor.nom.u_lin_v
                try:
                    self.motor.calc_motor(p_shaft_kw, f_surf_hz, u_v)
                except ValueError:
                    break

                s_new = self.motor.data.s_d
                if abs(s_new - s_prev) < 0.001:
                    break
                s_prev = s_new
            else:
                break

        self.p_dis_atma = self.pump.p_dis_atma
        self.t_dis_C = self.pump.t_dis_C

        if self.motor:
            self.power_shaft_W = self.motor.data.p_shaft_kw * 1000.0
            p_cs = self.motor.data.power_cs_calc_w
            if p_cs > 0:
                self.eff_d = self.pump.power_fluid_W / p_cs
        else:
            self.power_shaft_W = self.pump.power_ESP_W
            self.eff_d = self.pump.eff_ESP_d
