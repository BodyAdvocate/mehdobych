"""ESP motor class: port of VBA CESPMotor (equivalent circuit T-model)."""

import math

from unfpy.core.constants import PI, ROOT3
from unfpy.core.types import CableData, MotorData
from unfpy.esp.motor_njit import cable_voltage_drop, gridin_params, gridin_R2p, motor_simple


def _arccos(x: float) -> float:
    """
    Safe arccos clamping input to [-1, 1].

    :param x: Input value. Type: float
    :return: Arccos in radians. Type: float
    """
    return math.acos(max(-1.0, min(1.0, x)))


class ESPMotor:
    """
    Submersible electric motor using Gridin equivalent circuit (T-model).

    Implements equivalent circuit parameters R1, R2', Xk, Xi for an
    induction machine and solves for operating point at given shaft power.
    """

    # Cable presets [r_Ohmkm, x_Ohmkm, name, t_max_c, d_mm]
    _CABLE_PRESETS = {
        0: (0.0, 0.0, 'none', 200, 16),
        1: (1.18, 0.01, 'cable_1_3x16', 120, 16),
    }

    def __init__(self):
        self.nom: MotorData = MotorData()
        self.data: MotorData = MotorData()
        self.cable: CableData = CableData()

        self.length_m: float = 5.0
        self.d_od_mm: float = 117.0
        self.h_mes_top_m: float = 0.0
        self.name: str = ''
        self.source: str = ''
        self.manufacturer: str = 'Generic'

        self._motor_id: int = 2  # 0=simple, 1=catalog, 2=Gridin

        # Gridin circuit parameters
        self._R1: float = 0.0
        self._R2p: float = 0.0  # R2' referred to stator
        self._Xk: float = 0.0  # short-circuit reactance at nom freq
        self._xi: float = 1.06  # xi overload factor (M_max / M_nom)
        self._Ix: float = 0.0  # magnetizing current
        self._cos_phix: float = 0.0
        self._phix: float = 0.0
        self._alpha0: float = 0.4
        self._Ix_cf: float = 0.4

        # efficiency / power system
        self.cs_eff_fr: float = 0.97
        self.transform_eff_fr: float = 0.97
        self.d_power_protector_w: float = 400.0

        self.set_cable(1)

    # ------------------------------------------------------------------
    # Properties — derived quantities
    # ------------------------------------------------------------------
    @property
    def Xk(self) -> float:
        """Short-circuit reactance scaled to current frequency."""
        if self.nom.f_hz > 0:
            return self._Xk * self.data.f_hz / self.nom.f_hz
        return self._Xk

    @property
    def R1(self) -> float:
        """Stator resistance."""
        return self._R1

    @property
    def R2p(self) -> float:
        """Rotor resistance referred to stator."""
        return self._R2p

    @property
    def M0_Nm(self) -> float:
        """No-load torque (friction/windage losses)."""
        return self.nom.m_shaft_Nm * (self._xi - 1)

    @property
    def Ix_a(self) -> float:
        """Magnetizing current corrected for voltage/frequency ratio."""
        if self.nom.u_phase_v <= 0 or self.nom.f_hz <= 0:
            return self._Ix
        UUn_fnf = self.data.u_phase_v / self.nom.u_phase_v * self.nom.f_hz / self.data.f_hz
        a, b, g = 0.229, 0.988, 0.242
        disc = b**2 - 4 * a * (UUn_fnf - g)
        if disc < 0:
            Kn = 1.0
        else:
            Kn = (b - disc**0.5) / (2 * a)
        Kn = Kn + (Kn - 1) * self._Ix_cf
        return Kn * self._Ix * UUn_fnf

    # ------------------------------------------------------------------
    # Setup
    # ------------------------------------------------------------------
    def set_motor(
        self,
        u_nom_lin_v: float = 1000.0,
        p_nom_kw: float = 10.0,
        f_nom_hz: float = 50.0,
        eff_nom_fr: float = 0.82,
        cosphi_nom_fr: float = 0.88,
        slip_nom_fr: float = 0.053,
        d_od_mm: float = 117.0,
        lam: float = 2.8,
        alpha0: float = 0.5,
        xi0: float = 1.05,
        ixcf: float = 0.4,
        motor_id: int = 2,
    ) -> None:
        """
        Set nominal motor parameters and select calculation model.

        ID=0: simple model (no equivalent circuit, use nominal data directly).
        ID=2: Gridin equivalent circuit (T-model). Default.
        ID=1: catalog polynomial model (maps to Gridin internally).

        :param u_nom_lin_v: Nominal line voltage, V. Type: float
        :param p_nom_kw: Nominal shaft power, kW. Type: float
        :param f_nom_hz: Nominal frequency, Hz. Type: float
        :param eff_nom_fr: Nominal efficiency [0,1]. Type: float
        :param cosphi_nom_fr: Nominal power factor [0,1]. Type: float
        :param slip_nom_fr: Nominal slip [0,1]. Type: float
        :param d_od_mm: Motor outer diameter, mm. Type: float
        :param lam: Overload multiplier lambda. Type: float
        :param alpha0: R1/R2' ratio. Type: float
        :param xi0: Xi reactance ratio. Type: float
        :param ixcf: Ix correction factor. Type: float
        :param motor_id: Model ID (0=simple, 1=catalog→Gridin, 2=Gridin). Type: int
        """
        self._motor_id = motor_id
        self._alpha0 = alpha0
        self._xi = xi0
        self._Ix_cf = ixcf
        self.d_od_mm = d_od_mm

        # Build nominal data record
        nom = MotorData()
        nom.f_hz = f_nom_hz
        nom.u_lin_v = u_nom_lin_v
        nom.u_phase_v = u_nom_lin_v / ROOT3
        nom.eff_d = eff_nom_fr
        nom.cosphi = cosphi_nom_fr
        nom.s_d = slip_nom_fr
        nom.p_shaft_kw = p_nom_kw
        nom.p_electr_kw = p_nom_kw / eff_nom_fr if eff_nom_fr > 0 else 0.0
        # I_phase from 3-phase power: P = 3 * Uphase * I * cosphi
        nom.i_phase_a = nom.p_electr_kw * 1000.0 / (3.0 * nom.u_phase_v * cosphi_nom_fr)
        nom.i_lin_a = nom.i_phase_a
        # M = P / omega_rotor;  omega_rotor = 2*pi*f*(1-s)
        nom.m_shaft_Nm = p_nom_kw * 1000.0 / (f_nom_hz * (1.0 - slip_nom_fr) * 2.0 * PI)
        nom.load_d = 1.0
        self.nom = nom

        if motor_id == 0:
            # Simple model: no circuit, direct nominal data scaling
            self.source = 'Unifloc default'
        else:
            # ID=1 catalog or ID=2 Gridin both use equivalent circuit
            self._set_gridin(lam, alpha0, xi0, ixcf)
            self.source = 'Unifloc equivalent circuit' if motor_id == 2 else 'Based on catalog curve'

        # Set initial operating data = nominal
        self.data.f_hz = f_nom_hz
        self.data.u_lin_v = u_nom_lin_v
        self.data.u_phase_v = nom.u_phase_v

        self.name = f'PED {p_nom_kw}-{d_od_mm}-{u_nom_lin_v}'

    def _set_gridin(self, lam: float, alpha: float, xi: float, ixcf: float) -> None:
        """
        Расчёт параметров эквивалентной схемы Gridin по номинальным данным.

        :param lam: Множитель перегрузки lambda. Type: float
        :param alpha: alpha0 = R1/R2'. Type: float
        :param xi: Отношение реактивностей xi. Type: float
        :param ixcf: Коэффициент коррекции Ix. Type: float
        """
        n = self.nom
        Uph = n.u_phase_v
        s = n.s_d
        a = alpha / xi * (1.0 - n.eff_d) / n.eff_d * (1.0 - s) / s - 1.0
        RM = 3.0 * Uph**2 * (1.0 - s) / (2.0 * n.p_shaft_kw * 1000.0 * (lam + xi - 1.0))
        b_g = (lam + xi - 1.0) / xi

        self._R2p = gridin_R2p(RM, s, a, b_g)
        R2s = self._R2p / s
        self._R1 = a * self._R2p
        xk_sq = RM**2 - 2.0 * RM * self._R1
        self._Xk = max(0.0, xk_sq) ** 0.5

        P1n_w = n.p_shaft_kw * 1000.0 / n.eff_d
        I1n = P1n_w / (3.0 * Uph * n.cosphi)
        I2n = Uph / ((self._R1 + R2s) ** 2 + self._Xk**2) ** 0.5
        phinom = _arccos(n.cosphi)
        phi2n = math.atan2(self._Xk, self._R1 + R2s)
        disc = I1n**2 + I2n**2 - 2.0 * I1n * I2n * math.cos(phinom - phi2n)
        self._Ix = max(0.0, disc) ** 0.5
        if self._Ix > 0:
            self._cos_phix = (I1n * n.cosphi - I2n * math.cos(phi2n)) / self._Ix
        else:
            self._cos_phix = 1.0
        self._phix = _arccos(self._cos_phix)

    def set_cable(self, cable_type: int = 1) -> None:
        """
        Set cable parameters by type.

        :param cable_type: Cable preset index (0=none, 1=3x16mm2). Type: int
        """
        preset = self._CABLE_PRESETS.get(cable_type, self._CABLE_PRESETS[0])
        r_okm, x_okm, nm, tmax, d = preset
        self.cable.type_num = cable_type
        self.cable.r_Ohmkm = r_okm
        self.cable.x_Ohmkm = x_okm
        self.cable.name = nm
        self.cable.t_max_c = tmax
        self.cable.d_mm = d

    # ------------------------------------------------------------------
    # Core calculation — given slip
    # ------------------------------------------------------------------
    def _calc_at_slip(self, s: float, u_phase_v: float, f_hz: float) -> None:
        """
        Расчёт параметров двигателя при заданном скольжении.

        :param s: Скольжение ротора [0, 1). Type: float
        :param u_phase_v: Фазное напряжение, В. Type: float
        :param f_hz: Частота питания, Гц. Type: float
        """
        if s < 1e-6:
            s = 1e-6
        d = self.data
        d.s_d = s
        d.f_hz = f_hz
        d.u_phase_v = u_phase_v
        d.u_lin_v = u_phase_v * ROOT3

        m_shaft_Nm, i_phase, cosphi, p_electr_kw, p_shaft_kw, eff = gridin_params(
            self._R2p, self._R1, self.Xk, self.Ix_a, self._phix,
            u_phase_v, s, f_hz, self.M0_Nm,
        )

        d.m_shaft_Nm = m_shaft_Nm
        d.i_phase_a = i_phase
        d.i_lin_a = i_phase
        d.cosphi = cosphi
        d.p_electr_kw = p_electr_kw
        d.p_shaft_kw = p_shaft_kw
        d.eff_d = eff
        d.load_d = d.m_shaft_Nm / self.nom.m_shaft_Nm if self.nom.m_shaft_Nm > 0 else 0.0

    # ------------------------------------------------------------------
    # Critical slip (maximum torque)
    # ------------------------------------------------------------------
    def _s_critical(self, f_hz: float) -> float:
        """
        Slip at maximum (breakdown) torque.

        :param f_hz: Frequency, Hz. Type: float
        :return: Critical slip. Type: float
        """
        self.data.f_hz = f_hz
        Xk = self.Xk
        denom = (Xk**2 + self._R1**2) ** 0.5
        return self._R2p / denom if denom > 0 else 0.05

    # ------------------------------------------------------------------
    # Public calc methods
    # ------------------------------------------------------------------
    def calc_motor(
        self,
        p_shaft_kw: float,
        f_hz: float = 50.0,
        u_lin_v: float = 1000.0,
    ) -> None:
        """
        Calculate motor operating point for given shaft power, freq, voltage.

        Uses bisection on torque to find slip. Updates self.data in place.

        :param p_shaft_kw: Required shaft power, kW. Type: float
        :param f_hz: Supply frequency, Hz. Type: float
        :param u_lin_v: Line voltage, V. Type: float
        :raises ValueError: If required torque exceeds motor capability.
        """
        u_phase = u_lin_v / ROOT3
        self.data.u_lin_v = u_lin_v
        self.data.u_phase_v = u_phase
        self.data.f_hz = f_hz

        if p_shaft_kw <= 0.0:
            if self._motor_id == 0:
                self._calc_simple(0.0, f_hz)
            else:
                self._calc_at_slip(1e-6, u_phase, f_hz)
            self.data.p_shaft_kw = 0.0
            self.data.m_shaft_Nm = 0.0
            return

        # ID=0: simple model — scale nominal data to actual power/frequency
        if self._motor_id == 0:
            self._calc_simple(p_shaft_kw, f_hz)
            self._update_full_efficiency()
            return

        # Required torque: omega_rotor = 2*pi*f*(1-s), approximate with nominal s
        # We iterate via bisection on slip to match M(s) to M_required
        s_crit = self._s_critical(f_hz)
        self._calc_at_slip(s_crit, u_phase, f_hz)
        M_max = self.data.m_shaft_Nm
        omega_approx = f_hz * (1.0 - self.nom.s_d) * 2.0 * PI
        M_required = p_shaft_kw * 1000.0 / omega_approx if omega_approx > 0 else 0.0

        if M_required > M_max:
            raise ValueError(
                f'Required torque {M_required:.1f} Nm exceeds max {M_max:.1f} Nm at U={u_lin_v:.0f}V, f={f_hz:.1f}Hz'
            )

        # Bisection: slip in [0, s_crit], torque is monotone increasing
        s_lo, s_hi = 1e-6, s_crit
        for _ in range(60):
            s_mid = (s_lo + s_hi) / 2.0
            self._calc_at_slip(s_mid, u_phase, f_hz)
            if self.data.m_shaft_Nm < M_required:
                s_lo = s_mid
            else:
                s_hi = s_mid
            if abs(self.data.m_shaft_Nm - M_required) < 0.01:
                break

        # Recalculate full system efficiency including cable
        self._update_full_efficiency()

    def _calc_simple(self, p_shaft_kw: float, f_hz: float) -> None:
        """
        Простая модель двигателя (ID=0): масштабирование номинальных параметров.

        :param p_shaft_kw: Мощность на валу, кВт. Type: float
        :param f_hz: Частота питания, Гц. Type: float
        """
        d = self.data
        d.f_hz = f_hz
        d.p_shaft_kw = p_shaft_kw
        u_phase = d.u_phase_v if d.u_phase_v > 0 else self.nom.u_phase_v

        m_Nm, i_phase, cosphi, p_electr_kw, p_shaft_kw_out, eff = motor_simple(
            p_shaft_kw, f_hz, self.nom.s_d, self.nom.eff_d, self.nom.cosphi, u_phase,
        )

        d.m_shaft_Nm = m_Nm
        d.s_d = self.nom.s_d
        d.eff_d = eff
        d.p_electr_kw = p_electr_kw
        d.cosphi = cosphi
        d.i_phase_a = i_phase
        d.i_lin_a = i_phase
        d.load_d = p_shaft_kw / self.nom.p_shaft_kw if self.nom.p_shaft_kw > 0 else 0.0

    def _update_full_efficiency(self) -> None:
        """Update eff_full_d including cable, transformer, and CS losses."""
        p_cable_w = self.cable.d_power_w
        p_elec_w = self.data.p_electr_kw * 1000.0
        p_surface_w = p_elec_w + p_cable_w
        dp_transform = (1.0 - self.transform_eff_fr) * p_surface_w
        dp_cs = (1.0 - self.cs_eff_fr) * (p_surface_w + dp_transform)
        p_cs_total = p_surface_w + dp_transform + dp_cs
        self.data.power_cs_calc_w = p_cs_total
        self.data.power_cs_teor_calc_w = p_cs_total
        if p_cs_total > 0:
            self.data.eff_full_d = self.data.p_shaft_kw * 1000.0 / p_cs_total
        else:
            self.data.eff_full_d = 0.0

    def calc_cable(
        self,
        length_m: float,
        i_a: float,
        f_hz: float = 50.0,
        t_C: float = 20.0,
    ) -> None:
        """
        Расчёт падения напряжения и потерь мощности в кабеле ПЭД.

        :param length_m: Длина кабеля, м. Type: float
        :param i_a: Линейный ток, А. Type: float
        :param f_hz: Частота (не используется, для совместимости API). Type: float
        :param t_C: Температура кабеля, °C. Type: float
        """
        cos_phi = self.data.cosphi if self.data.cosphi > 0 else 0.85

        du_lin, d_power_w, _ = cable_voltage_drop(
            self.cable.r_Ohmkm, self.cable.x_Ohmkm,
            length_m, i_a, cos_phi, t_C,
        )

        self.cable.du_v = du_lin
        self.cable.d_power_w = d_power_w
        self.cable.power_w = self.data.p_electr_kw * 1000.0 + d_power_w

        self._update_full_efficiency()

    def calc_motor_mom_surf_Nm(
        self,
        m_shaft_Nm: float,
        f_hz: float = -1.0,
        u_lin_surf_v: float = -1.0,
        slip: float = -1.0,
    ) -> None:
        """
        Расчёт двигателя по моменту на валу с учётом падения напряжения в кабеле.

        Итеративно вычисляет напряжение на клеммах двигателя, учитывая
        потери в кабеле от поверхностного напряжения до ПЭД.

        :param m_shaft_Nm: Крутящий момент на валу, Нм. Type: float
        :param f_hz: Частота питания, Гц (-1 = текущая). Type: float
        :param u_lin_surf_v: Линейное напряжение на поверхности, В (-1 = номинальное). Type: float
        :param slip: Скольжение (-1 = определить по моменту). Type: float
        """
        if u_lin_surf_v <= 0:
            u_lin_surf_v = self.nom.u_lin_v
        if f_hz <= 0:
            f_hz = self.data.f_hz if self.data.f_hz > 0 else self.nom.f_hz

        du = 0.0
        for _i in range(10):
            du_prev = du
            u_motor = u_lin_surf_v - du
            # P = M * omega; omega = 2*pi*f*(1-s)
            if slip < 0:
                omega_approx = f_hz * (1.0 - self.nom.s_d) * 2.0 * PI
                p_shaft_kw = m_shaft_Nm * omega_approx / 1000.0 if omega_approx > 0 else 0.0
                self.calc_motor(p_shaft_kw, f_hz, u_motor)
            else:
                u_phase = u_motor / ROOT3
                self._calc_at_slip(slip, u_phase, f_hz)

            i_a = self.data.i_lin_a
            du = i_a * self.cable.r_Ohmkm * self.h_mes_top_m / 1000.0

            if abs(du - du_prev) < 0.1:
                break

        # Ограничение падения напряжения до 80%
        if du / u_lin_surf_v > 0.8:
            du = u_lin_surf_v * 0.8

        self.cable.du_v = du
        self.cable.d_power_w = 3.0 * du * i_a
        self.cable.power_w = self.data.p_electr_kw * 1000.0 + self.cable.d_power_w

        dp_transform = (1.0 - self.cs_eff_fr) * self.cable.power_w
        dp_cs = (1.0 - self.transform_eff_fr) * (self.cable.power_w + dp_transform)
        self.data.power_cs_teor_calc_w = self.cable.power_w + dp_transform + dp_cs
        self.data.power_cs_calc_w = self.data.power_cs_teor_calc_w
        if self.data.power_cs_calc_w > 0:
            self.data.eff_full_d = self.data.p_shaft_kw * 1000.0 / self.data.power_cs_calc_w
        else:
            self.data.eff_full_d = 0.0
