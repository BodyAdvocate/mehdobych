"""Natural separation model: port of VBA CWellNaturalSeparation."""

import math
from typing import TYPE_CHECKING

from unfpy.core.numba_utils import njit
from unfpy.well.natural_separation_njit import calc_r_trajectory_pkv_jit

if TYPE_CHECKING:
    from unfpy.pvt.feed import Feed

_G = 9.81  # m/s^2
_DAY_SEC = 1.0 / 86400.0  # convert m3/day -> m3/s


@njit
def _friction_annulus_jit(nre, d_intake_m, d_cas_m):
    """
    Фактор трения Дарси для затрубья (JIT-ядро).

    :param nre: число Рейнольдса. Type: float
    :param d_intake_m: наружный диаметр приёмного модуля, м. Type: float
    :param d_cas_m: внутренний диаметр обсадной колонны, м. Type: float
    :return: фактор трения Дарси. Type: float
    """
    k = d_intake_m / max(1e-9, d_cas_m)
    k4 = k**4
    k2 = k**2
    log_inv_k = math.log(1.0 / max(1e-9, k))
    denom = (1.0 - k4) / (1.0 - k2) - (1.0 - k2) / max(1e-9, log_inv_k)
    f_ca = 16.0 * (1.0 - k) ** 2 / max(1e-9, denom)
    if nre <= 3000:
        return f_ca / max(1.0, nre)
    a_f, b_f = 1e-8, 1.0
    for _ in range(100):
        f_mid = (a_f + b_f) / 2.0
        factor = (16.0 / f_ca) ** (0.45 * math.exp(-(nre - 3000.0) / 1e6))
        sqrt_ff = (f_mid * factor) ** 0.5
        lhs = 1.0 / sqrt_ff
        rhs = 4.0 * math.log10(max(1e-9, nre * sqrt_ff)) - 0.4
        if abs(lhs - rhs) < 1e-4:
            break
        if lhs > rhs:
            a_f = f_mid
        else:
            b_f = f_mid
    return (a_f + b_f) / 2.0


@njit
def _dr_dz_jit(r_i, h_i, r_pump, r_cas, h_p, l_i, vr_sl, rho_liq, rho_gas_kgm3, mu_liq_cP):
    """
    Радиальное смещение пузырька на единицу высоты (правая часть ОДУ, JIT-ядро).

    :param r_i: текущая радиальная позиция пузырька, м. Type: float
    :param h_i: текущая высота пузырька, м. Type: float
    :param r_pump: радиус приёмного модуля, м. Type: float
    :param r_cas: радиус обсадной колонны, м. Type: float
    :param h_p: опорная высота, м. Type: float
    :param l_i: масштаб длины межфазной границы, м. Type: float
    :param vr_sl: радиальная скорость жидкости, м/с. Type: float
    :param rho_liq: плотность жидкости, кг/м3. Type: float
    :param rho_gas_kgm3: плотность газа, кг/м3. Type: float
    :param mu_liq_cP: вязкость жидкости, сП. Type: float
    :return: dr/dz. Type: float
    """
    if l_i <= 0 or r_i <= 0:
        return 0.0
    drho = rho_liq - rho_gas_kgm3
    mu_l = mu_liq_cP * 0.001
    a_i = 54.0 * mu_l / (l_i**2 * drho * 9.81)
    b_i = (r_pump + (h_i / h_p) * (r_cas - r_pump)) * vr_sl
    c_i = (2.0 * l_i**2 * rho_liq) / (9.0 * mu_l * r_i**3) * b_i + 1.0 / r_i
    return -a_i * b_i * c_i


@njit
def _calc_r_trajectory_jit(
    h_start, r_start, h_intake_m, d_cas_m, d_intake_m, l_i, vsl_msec, r_cas, r_pump, rho_liq, rho_gas_kgm3, mu_liq_cP
):
    """
    Интегрирование траектории пузырька (Euler, JIT-ядро).

    :param h_start: начальная высота, м. Type: float
    :param r_start: начальная радиальная позиция, м. Type: float
    :param h_intake_m: высота зоны приёма, м. Type: float
    :param d_cas_m: внутренний диаметр обсадной колонны, м. Type: float
    :param d_intake_m: наружный диаметр приёмного модуля, м. Type: float
    :param l_i: масштаб длины межфазной границы, м. Type: float
    :param vsl_msec: скорость жидкости, м/с. Type: float
    :param r_cas: радиус обсадной колонны, м. Type: float
    :param r_pump: радиус приёмного модуля, м. Type: float
    :param rho_liq: плотность жидкости, кг/м3. Type: float
    :param rho_gas_kgm3: плотность газа, кг/м3. Type: float
    :param mu_liq_cP: вязкость жидкости, сП. Type: float
    :return: конечная радиальная позиция, м. Type: float
    """
    h_i = min(h_start, h_intake_m)
    r_i = r_start
    dh = h_intake_m / 20.0
    dr = (r_cas - r_pump) / 100.0
    tan_b = (r_cas - r_pump) / max(1e-9, h_intake_m)
    vr_sl = tan_b * vsl_msec

    for _ in range(1000):
        dr_dz_i = _dr_dz_jit(r_i, h_i, r_pump, r_cas, h_intake_m, l_i, vr_sl, rho_liq, rho_gas_kgm3, mu_liq_cP)
        if abs(dr_dz_i * dh) < dr:
            h_i -= dh
            r_i -= dr_dz_i * dh
        else:
            if abs(dr_dz_i) > 1e-9:
                h_i += dr / dr_dz_i
            r_i += dr
        ri_wall = r_cas - (h_intake_m - h_i) * tan_b
        if r_i - ri_wall >= 0:
            r_i = ri_wall
            break
        if ri_wall > r_cas:
            break
        if h_i <= 0:
            break
    return max(r_pump, min(r_cas, r_i))


@njit
def _ksep_simplified_marquez_jit(vsl_msec, v_inf_msec):
    """
    Упрощённая модель Marquez Eq.5.42 (JIT-ядро).

    :param vsl_msec: скорость жидкости, м/с. Type: float
    :param v_inf_msec: терминальная скорость пузырька, м/с. Type: float
    :return: коэффициент естественной сепарации [0, 1]. Type: float
    """
    if v_inf_msec <= 0.0:
        return 0.0
    m = vsl_msec / v_inf_msec
    if m > 13.0:
        return 0.0
    a = -0.0093
    b = 57.758
    c = 34.4
    d = 1.308
    ST = 272
    backst = 1.0 / 272.0
    md = m**d
    bd = b + md
    inner = 1.0 + (a * b + c * md) / bd
    ksep = (inner**ST + m**ST) ** backst - m
    return max(0.0, min(1.0, ksep))


class NaturalSeparation:
    """
    Mechanistic natural gas separation model in well annulus.

    Port of VBA CWellNaturalSeparation. Implements the Marquez (2001)
    model for bubble rise and separation in the annulus between casing
    and intake/tubing.
    """

    def __init__(self) -> None:
        """Initialize geometry and calibration with VBA Class_Initialize defaults."""
        # Geometry (VBA: NOT initialized in Class_Initialize, defaults to 0.0)
        self.d_tub_m: float = 0.0
        self.d_intake_m: float = 0.0
        self.d_cas_m: float = 0.0
        self.h_perf_m: float = 0.0
        self.h_intake_m: float = 0.0

        # PVT state (set via init_pvt or calc_natural_separation)
        self.qliq_rcm3day: float = 0.0
        self.q_gas_rcm3day: float = 0.0
        self.sigma_liq_Nm: float = 0.0
        self.rho_liq_rc_kgm3: float = 0.0
        self.rho_gas_rc_kgm3: float = 0.0
        self.mu_liq_cP: float = 0.0
        self.mu_gas_cP: float = 0.0

        # Calibration
        self.calibr_li: float = 2.0  # default from VBA Class_Initialize
        self.calibr_st: float = 0.0

        # PKV model
        self.pkv_ratio: float = 0.0

        # Results
        self.ksep_work: float = 0.0
        self.ksep_average_cycle: float = 0.0

    # ------------------------------------------------------------------
    # Geometry properties
    # ------------------------------------------------------------------

    @property
    def area_annulus_intake_m2(self) -> float:
        """
        Cross-sectional area between casing and intake OD.

        :return: Area, m2. Type: float
        """
        return math.pi * (self.d_cas_m**2 - self.d_intake_m**2) / 4.0

    @property
    def area_annulus_tubing_m2(self) -> float:
        """
        Cross-sectional area between casing and tubing OD.

        :return: Area, m2. Type: float
        """
        return math.pi * (self.d_cas_m**2 - self.d_tub_m**2) / 4.0

    @property
    def d_h(self) -> float:
        """
        Hydraulic diameter: casing - intake OD.

        :return: Hydraulic diameter, m. Type: float
        """
        return self.d_cas_m - self.d_intake_m

    # ------------------------------------------------------------------
    # Fluid properties
    # ------------------------------------------------------------------

    @property
    def lambda_liq(self) -> float:
        """
        No-slip liquid volume fraction.

        :return: Liquid fraction, dimensionless. Type: float
        """
        q_tot = self.qliq_rcm3day + self.q_gas_rcm3day
        if q_tot <= 0:
            return 1.0
        return self.qliq_rcm3day / q_tot

    @property
    def rho_mix_kgm3(self) -> float:
        """
        No-slip mixture density.

        :return: Mixture density, kg/m3. Type: float
        """
        lam = self.lambda_liq
        return self.rho_liq_rc_kgm3 * lam + self.rho_gas_rc_kgm3 * (1.0 - lam)

    @property
    def mu_mix_cP(self) -> float:
        """
        No-slip mixture viscosity.

        :return: Mixture viscosity, cP. Type: float
        """
        lam = self.lambda_liq
        return self.mu_liq_cP * lam + self.mu_gas_cP * (1.0 - lam)

    # ------------------------------------------------------------------
    # Velocities
    # ------------------------------------------------------------------

    @property
    def vsl_msec(self) -> float:
        """
        Liquid superficial velocity in annulus at intake.

        :return: Liquid superficial velocity, m/s. Type: float
        """
        area = self.area_annulus_intake_m2
        if area <= 0:
            return 0.0
        return _DAY_SEC * self.qliq_rcm3day / area

    @property
    def vsg_msec(self) -> float:
        """
        Gas superficial velocity in annulus at intake.

        :return: Gas superficial velocity, m/s. Type: float
        """
        area = self.area_annulus_intake_m2
        if area <= 0:
            return 0.0
        return _DAY_SEC * self.q_gas_rcm3day / area

    @property
    def vsmix_msec(self) -> float:
        """
        Mixture superficial velocity in annulus.

        :return: Mixture superficial velocity, m/s. Type: float
        """
        return self.vsl_msec + self.vsg_msec

    @property
    def vsl_tub_msec(self) -> float:
        """
        Liquid superficial velocity in tubing annulus.

        :return: Liquid superficial velocity, m/s. Type: float
        """
        area = self.area_annulus_tubing_m2
        if area <= 0:
            return 0.0
        return _DAY_SEC * self.qliq_rcm3day / area

    @property
    def vsg_tub_msec(self) -> float:
        """
        Gas superficial velocity in tubing annulus.

        :return: Gas superficial velocity, m/s. Type: float
        """
        area = self.area_annulus_tubing_m2
        if area <= 0:
            return 0.0
        return _DAY_SEC * self.q_gas_rcm3day / area

    # ------------------------------------------------------------------
    # Flow pattern (Beggs-Brill, used in v_inf selection)
    # ------------------------------------------------------------------

    @property
    def n_Fr(self) -> float:
        """
        Froude number based on hydraulic diameter.

        :return: Froude number, dimensionless. Type: float
        """
        dh = self.d_h
        if dh <= 0:
            return 0.0
        return self.vsmix_msec**2 / (_G * dh)

    @property
    def flow_pattern(self) -> int:
        """
        Flow pattern using Beggs-Brill map (0=segregated,1=transition,2=distributed,3=intermittent).

        :return: Flow pattern index. Type: int
        """
        nfr = self.n_Fr
        lam = self.lambda_liq
        if lam <= 0:
            lam = 1e-9
        if nfr >= 316.0 * lam**0.302 or nfr >= 0.5 * lam ** (-6.738):
            return 2
        if nfr <= 0.000925 * lam ** (-2.468):
            return 0
        if nfr <= 0.1 * lam ** (-1.452):
            return 3
        return 1

    # ------------------------------------------------------------------
    # Terminal rise velocity
    # ------------------------------------------------------------------

    def v_inf_msec(self, submodel: int = 0) -> float:
        """
        Terminal bubble rise velocity (Zuber-Findlay correlation).

        Uses c=1.53 for segregated/transition flow (fp 0,1), c=1.41 for distributed.
        submodel=1 uses flow_pattern_1 (Barnea-based) for pattern selection.

        :param submodel: 0=Beggs-Brill flow pattern, 1=Barnea-based. Type: int
        :return: Terminal velocity, m/s. Type: float
        """
        drho = self.rho_liq_rc_kgm3 - self.rho_gas_rc_kgm3
        if drho <= 0 or self.sigma_liq_Nm <= 0:
            return 0.0
        base = (_G * self.sigma_liq_Nm * drho / self.rho_liq_rc_kgm3**2) ** 0.25

        if submodel == 0:
            fp = self.flow_pattern
            c = 1.53 if fp in (0, 1) else 1.41
        else:
            fp = self._flow_pattern_1()
            c = 1.53 if fp in (1, 2) else 1.41
        return c * base

    def _flow_pattern_1(self) -> int:
        """
        Barnea (1985) flow pattern for annulus, used in mechanistic model.

        :return: Flow pattern: 1=bubble, 2=slug, 3=churn, 4=annular. Type: int
        """
        nre = self.rho_mix_kgm3 * self.vsmix_msec * self.d_h / max(1e-9, self.mu_mix_cP * 0.001)
        f_dh = self._friction_annulus(nre)

        drho = self.rho_liq_rc_kgm3 - self.rho_gas_rc_kgm3
        # critical bubble diameter (Brodkey 1967)
        d_crit = (0.4 * self.sigma_liq_Nm / (_G * drho)) ** 0.5

        vm = self.vsmix_msec
        vsg = self.vsg_msec
        vsl = self.vsl_msec
        sig = self.sigma_liq_Nm
        rho_l = self.rho_liq_rc_kgm3
        rho_g = self.rho_gas_rc_kgm3
        dh = self.d_h

        diss = 2.0 * vm**3 * f_dh / max(1e-9, dh)
        d_max = (0.725 + 4.15 * (vsg / max(1e-9, vm)) ** 0.5) * (sig / rho_l) ** 0.6 * diss ** (-0.4)

        if d_crit > d_max:
            return 2  # slug

        v_sg_bubble = vsl / 4.0 + 0.306 * (_G * drho * sig / rho_l**2) ** 0.25
        if vsg < v_sg_bubble:
            return 1  # bubble

        v_sg_annular = 3.1 * (sig * _G * drho / rho_g**2) ** 0.25
        if vsg > v_sg_annular:
            return 4  # annular

        v_sg_slug = 1.083 * vsl + 0.796 * (_G * drho * sig / rho_l**2) ** 0.25
        if vsg < v_sg_slug:
            return 2  # slug
        return 3  # churn

    def _friction_annulus(self, nre: float) -> float:
        """
        Darcy friction factor for annulus (laminar/turbulent, annular correction).

        :param nre: Reynolds number, dimensionless. Type: float
        :return: Darcy friction factor. Type: float
        """
        return _friction_annulus_jit(nre, self.d_intake_m, self.d_cas_m)

    # ------------------------------------------------------------------
    # Downflow velocity (used in pkv model and annulus flow check)
    # ------------------------------------------------------------------

    @property
    def vg_downflow_msec(self) -> float:
        """
        Gas velocity in downflow in the annulus at intake level.

        :return: Downflow gas velocity, m/s. Type: float
        """
        return 1.3 * (-self.vsl_msec) + self.v_inf_msec(1)

    @property
    def vg_downflow_tub_msec(self) -> float:
        """
        Gas velocity in downflow in the tubing annulus.

        :return: Downflow gas velocity in tub annulus, m/s. Type: float
        """
        area_t = self.area_annulus_tubing_m2
        if area_t <= 0:
            return 0.0
        return 1.3 * (-self.vsl_tub_msec) + self.v_inf_msec(1)

    # ------------------------------------------------------------------
    # Interface length scale (Marquez eq. 5.45)
    # ------------------------------------------------------------------

    def calc_li(self, submodel: int = 0) -> float:
        """
        Interface characteristic length scale for bubble trajectory model.

        :param submodel: 0=TUALP correlation, 1=flow-pattern-based. Type: int
        :return: Interface length, m. Type: float
        """
        v_inf = self.v_inf_msec(submodel)
        vsg = self.vsg_msec

        if submodel == 0:
            # eq (5.45) from Marquez dissertation, calibrated by calibr_li
            v_sg_ft = vsg / 0.3048
            alpha_g = vsg / max(1e-9, vsg + v_inf)
            l_i = 3.0 * alpha_g / (71.617 * (1.0 - math.exp(-2.364 * v_sg_ft))) * 0.0254
            return l_i * self.calibr_li
        else:
            fp = self._flow_pattern_1()
            if fp == 1:
                v_sl_ft = self.vsl_msec / 0.3048
                return -0.1653 * (-0.0492 - math.exp(-1.0476 * v_sl_ft)) * 0.0254
            else:
                v_sg_ft = vsg / 0.3048
                return 0.036 * (2.364**v_sg_ft) * v_sg_ft**0.72 * 0.0254

    # ------------------------------------------------------------------
    # Simplified Marquez model (natsep_type=0, primary model)
    # ------------------------------------------------------------------

    def ksep_simplified_Marquez(self, qliq_rcm3day: float, q_gas_rcm3day: float) -> float:
        """
        Natural separation by simplified Marquez model.

        Correlation based on ratio of liquid velocity to terminal bubble rise velocity.
        Primary model (natsep_type=0) in VBA.

        :param qliq_rcm3day: Liquid rate at reservoir conditions, m3/day. Type: float
        :param q_gas_rcm3day: Gas rate at reservoir conditions, m3/day. Type: float
        :return: Natural separation fraction [0, 1]. Type: float
        """
        self.qliq_rcm3day = qliq_rcm3day
        self.q_gas_rcm3day = q_gas_rcm3day

        if qliq_rcm3day <= 0.0 or self.d_intake_m >= self.d_cas_m:
            self.ksep_work = 1.0
            self.ksep_average_cycle = 1.0
            return 1.0

        v_inf = self.v_inf_msec(0)
        if v_inf <= 0:
            self.ksep_work = 0.0
            self.ksep_average_cycle = 0.0
            return 0.0

        ksep = _ksep_simplified_marquez_jit(self.vsl_msec, v_inf)
        self.ksep_work = ksep
        self.ksep_average_cycle = ksep
        return ksep

    # ------------------------------------------------------------------
    # Mechanistic Marquez model (natsep_type=1): bubble trajectory in annulus
    # ------------------------------------------------------------------

    def _dr_dz(
        self, r_i: float, h_i: float, r_pump: float, r_cas: float, h_p: float, l_i: float, vr_sl: float
    ) -> float:
        """
        Radial bubble displacement per unit height (ODE RHS from VBA dr_dz_).

        :param r_i: Current bubble radial position, m. Type: float
        :param h_i: Current bubble height, m. Type: float
        :param r_pump: Pump intake radius, m. Type: float
        :param r_cas: Casing radius, m. Type: float
        :param h_p: Reference height (h_intake or h_perf), m. Type: float
        :param l_i: Interface length scale, m. Type: float
        :param vr_sl: Liquid radial velocity scale, m/s. Type: float
        :return: dr/dz, dimensionless. Type: float
        """
        return _dr_dz_jit(
            r_i, h_i, r_pump, r_cas, h_p, l_i, vr_sl, self.rho_liq_rc_kgm3, self.rho_gas_rc_kgm3, self.mu_liq_cP
        )

    def ksep_mechanistic_Marquez(self, qliq_rcm3day: float, q_gas_rcm3day: float) -> float:
        """
        Natural separation by mechanistic Marquez bubble trajectory model.

        Tracks bubble radial position as it rises through intake height,
        computes separation as area fraction between final radius and casing.

        :param qliq_rcm3day: Liquid rate at reservoir conditions, m3/day. Type: float
        :param q_gas_rcm3day: Gas rate at reservoir conditions, m3/day. Type: float
        :return: Natural separation fraction [0, 1]. Type: float
        """
        self.qliq_rcm3day = qliq_rcm3day
        self.q_gas_rcm3day = q_gas_rcm3day

        if q_gas_rcm3day < 0.001:
            self.ksep_work = 0.0
            self.ksep_average_cycle = 0.0
            return 0.0

        r_cas = self.d_cas_m / 2.0
        r_pump = self.d_intake_m / 2.0
        ri = self._calc_r_bubble_trajectory(self.h_intake_m, r_pump)

        ksep = (r_cas**2 - ri**2) / max(1e-12, r_cas**2 - r_pump**2)
        ksep = max(0.0, min(1.0, ksep))
        self.ksep_work = ksep
        self.ksep_average_cycle = ksep
        return ksep

    def _calc_r_bubble_trajectory(self, h_start: float, r_start: float) -> float:
        """
        Integrate bubble radial position from h_start down to intake plane.

        Uses forward Euler with adaptive step selection matching VBA logic.

        :param h_start: Starting height above intake, m. Type: float
        :param r_start: Starting radial position, m. Type: float
        :return: Final radial position at intake plane, m. Type: float
        """
        r_cas = self.d_cas_m / 2.0
        r_pump = self.d_intake_m / 2.0
        l_i = self.calc_li(submodel=1)
        return _calc_r_trajectory_jit(
            h_start,
            r_start,
            self.h_intake_m,
            self.d_cas_m,
            self.d_intake_m,
            l_i,
            self.vsl_msec,
            r_cas,
            r_pump,
            self.rho_liq_rc_kgm3,
            self.rho_gas_rc_kgm3,
            self.mu_liq_cP,
        )

    # ------------------------------------------------------------------
    # Init from PVT object (matches VBA init_pvt)
    # ------------------------------------------------------------------

    def init_pvt(self, pvt: 'Feed', p_atma: float, t_C: float) -> None:
        """
        Load fluid properties from Feed object at given conditions.

        :param pvt: Feed object (after calc). Type: Feed
        :param p_atma: Pressure, atma. Type: float
        :param t_C: Temperature, C. Type: float
        :return: None
        """
        pvt.calc(p_atma, t_C)
        self.sigma_liq_Nm = pvt.sigma_liq_Nm * self.calibr_st
        self.rho_liq_rc_kgm3 = pvt.rho_liq_rc_kgm3
        self.rho_gas_rc_kgm3 = pvt.rho_gas_rc_kgm3
        self.mu_gas_cP = pvt.mu_gas_cP
        # Compute liquid viscosity (oil + water weighted by watercut)
        fw = pvt.fw_fr
        self.mu_liq_cP = pvt.mu_oil_cP * (1.0 - fw) + pvt.mu_wat_cP * fw
        self.qliq_rcm3day = pvt.q_liq_rcm3day
        self.q_gas_rcm3day = pvt.q_gas_rcm3day

    def calc_natural_separation(
        self, p_atma: float, t_C: float, pvt: 'Feed', q_liq_sm3day: float, fw: float, model: int = 0
    ) -> float:
        """
        Calculate natural separation fraction at given conditions.

        Sets fluid rates on pvt, runs calc, then applies selected model.

        :param p_atma: Pressure at separation point, atma. Type: float
        :param t_C: Temperature at separation point, C. Type: float
        :param pvt: Feed object to use for fluid properties. Type: Feed
        :param q_liq_sm3day: Liquid rate at surface conditions, m3/day. Type: float
        :param fw: Watercut fraction [0, 1]. Type: float
        :param model: 0=simplified Marquez, 1=mechanistic Marquez. Type: int
        :return: Natural separation fraction [0, 1]. Type: float
        """
        pvt.q_liq_sm3day = q_liq_sm3day
        pvt.fw_fr = fw
        self.init_pvt(pvt, p_atma, t_C)

        if model == 0:
            return self.ksep_simplified_Marquez(self.qliq_rcm3day, self.q_gas_rcm3day)
        if model == 2:
            ksep_w, ksep_avg = self.ksep_mechanistic_pkv(self.qliq_rcm3day, self.q_gas_rcm3day)
            return ksep_avg
        return self.ksep_mechanistic_Marquez(self.qliq_rcm3day, self.q_gas_rcm3day)

    # ------------------------------------------------------------------
    # PKV mechanistic model (natsep_type=2): cyclic pumping
    # ------------------------------------------------------------------

    def _calc_r_bubble_trajectory_pkv(self, h_start: float, r_start: float, sign: int = 1) -> float:
        """
        Траектория пузырька в затрубье для модели ПКВ (периодически-качающий ввод).

        :param h_start: начальная высота, м. Type: float
        :param r_start: начальная радиальная позиция, м. Type: float
        :param sign: направление интегрирования (+1 вверх, -1 вниз). Type: int
        :return: конечная радиальная позиция, м. Type: float
        """
        r_cas = self.d_cas_m / 2.0
        r_pump = self.d_intake_m / 2.0
        l_i = self.calc_li(submodel=1)

        return calc_r_trajectory_pkv_jit(
            h_start, r_start, self.h_intake_m, self.d_cas_m, self.d_intake_m,
            self.pkv_ratio, l_i, self.vsl_msec,
            self.rho_liq_rc_kgm3, self.rho_gas_rc_kgm3, self.mu_liq_cP,
            sign, r_cas, r_pump,
        )

    def ksep_mechanistic_pkv(self, qliq_rcm3day: float, q_gas_rcm3day: float) -> tuple[float, float]:
        """
        Естественная сепарация по механистической модели ПКВ.

        Возвращает кортеж (ksep_work, ksep_average_cycle). ksep_work — коэффициент
        сепарации за рабочий полупериод, ksep_average_cycle — средний за цикл.

        :param qliq_rcm3day: дебит жидкости в пластовых условиях, м3/сут. Type: float
        :param q_gas_rcm3day: дебит газа в пластовых условиях, м3/сут. Type: float
        :return: (ksep_work, ksep_average_cycle). Type: tuple[float, float]
        :rtype: tuple[float, float]
        """
        self.qliq_rcm3day = qliq_rcm3day
        self.q_gas_rcm3day = q_gas_rcm3day

        if q_gas_rcm3day < 0.001:
            self.ksep_work = 0.0
            self.ksep_average_cycle = 0.0
            return 0.0, 0.0

        r_cas = self.d_cas_m / 2.0
        r_pump = self.d_intake_m / 2.0
        ri = self._calc_r_bubble_trajectory_pkv(self.h_intake_m, r_pump)

        area_ann = r_cas**2 - r_pump**2
        if area_ann <= 0:
            self.ksep_work = 0.0
            self.ksep_average_cycle = 0.0
            return 0.0, 0.0

        pkv = max(1e-9, self.pkv_ratio)
        if self.vg_downflow_msec > 0:
            self.ksep_work = (r_cas**2 - ri**2) / area_ann
            self.ksep_average_cycle = self.ksep_work * pkv + 1.0 - pkv
        else:
            self.ksep_work = 0.0
            if self.vg_downflow_tub_msec > 0:
                self.ksep_average_cycle = self.ksep_work * pkv + 1.0 - pkv
            else:
                self.ksep_average_cycle = 0.05

        self.ksep_work = max(0.0, min(1.0, self.ksep_work))
        self.ksep_average_cycle = max(0.0, min(1.0, self.ksep_average_cycle))
        return self.ksep_work, self.ksep_average_cycle

    # ------------------------------------------------------------------
    # Bubble tracks for visualization
    # ------------------------------------------------------------------

    def _collect_trajectory_points(self, h_start: float, r_start: float) -> list[tuple[float, float]]:
        """
        Собрать точки траектории пузырька (Marquez) для визуализации.

        :param h_start: начальная высота, м. Type: float
        :param r_start: начальная радиальная позиция, м. Type: float
        :return: список точек (h, r). Type: list[tuple[float, float]]
        """
        r_cas = self.d_cas_m / 2.0
        r_pump = self.d_intake_m / 2.0
        h_int = self.h_intake_m
        l_i = self.calc_li(submodel=1)
        tan_b = (r_cas - r_pump) / max(1e-9, h_int)
        vr_sl = tan_b * self.vsl_msec

        dh = h_int / 20.0
        dr = (r_cas - r_pump) / 100.0

        h_i = min(h_start, h_int)
        r_i = r_start
        pts: list[tuple[float, float]] = [(h_i, r_i)]

        for _ in range(1000):
            dr_dz_i = self._dr_dz(r_i, h_i, r_pump, r_cas, h_int, l_i, vr_sl)
            if abs(dr_dz_i * dh) < dr:
                h_i -= dh
                r_i -= dr_dz_i * dh
            else:
                if abs(dr_dz_i) > 1e-9:
                    h_i += dr / dr_dz_i
                r_i += dr
            ri_wall = r_cas - (h_int - h_i) * tan_b
            pts.append((h_i, r_i))
            if r_i - ri_wall >= 0:
                break
            if ri_wall > r_cas or h_i <= 0:
                break
        return pts

    def build_bubble_tracks_mechanistic_Marquez(
        self, qliq_rcm3day: float, q_gas_rcm3day: float
    ) -> dict[str, list[tuple[float, float]]]:
        """
        Построить набор траекторий пузырьков для модели Marquez.

        Возвращает словарь из 8 траекторий для визуализации сепарации в затрубье:
        4 траектории с разными начальными радиусами и 4 с разными начальными высотами.

        :param qliq_rcm3day: дебит жидкости в пластовых условиях, м3/сут. Type: float
        :param q_gas_rcm3day: дебит газа в пластовых условиях, м3/сут. Type: float
        :return: словарь {имя: список точек (h, r)}. Type: dict
        :rtype: dict[str, list[tuple[float, float]]]
        """
        self.qliq_rcm3day = qliq_rcm3day
        self.q_gas_rcm3day = q_gas_rcm3day

        r_pump = self.d_intake_m / 2.0
        dr_ann = (self.d_cas_m - self.d_intake_m) / 2.0
        h_int = self.h_intake_m
        tracks: dict[str, list[tuple[float, float]]] = {}

        for i in range(1, 5):
            r0 = r_pump + dr_ann * i / 5.0
            pts = self._collect_trajectory_points(h_int * 1.2, r0)
            tracks[f'n{i}'] = pts

        for i in range(1, 5):
            h0 = h_int * i / 4.0
            pts = self._collect_trajectory_points(h0, r_pump)
            tracks[f'n{i + 4}'] = pts

        return tracks

    def build_bubble_tracks_mechanistic_pkv(
        self, qliq_rcm3day: float, q_gas_rcm3day: float
    ) -> dict[str, list[tuple[float, float]]]:
        """
        Построить набор траекторий пузырьков для модели ПКВ.

        Возвращает словарь из 8 траекторий для визуализации ПКВ-сепарации.

        :param qliq_rcm3day: дебит жидкости в пластовых условиях, м3/сут. Type: float
        :param q_gas_rcm3day: дебит газа в пластовых условиях, м3/сут. Type: float
        :return: словарь {имя: список точек (h, r)}. Type: dict
        :rtype: dict[str, list[tuple[float, float]]]
        """
        self.qliq_rcm3day = qliq_rcm3day
        self.q_gas_rcm3day = q_gas_rcm3day

        r_pump = self.d_intake_m / 2.0
        dr_ann = (self.d_cas_m - self.d_intake_m) / 2.0
        h_int = self.h_intake_m
        tracks: dict[str, list[tuple[float, float]]] = {}

        for i in range(1, 9):
            r0 = r_pump + dr_ann * i / 9.0
            ri = self._calc_r_bubble_trajectory_pkv(-h_int * 0.2, r0, sign=-1)
            # Collect points by re-running; for simplicity store start/end
            tracks[f'n{i}'] = [(-h_int * 0.2, r0), (h_int, ri)]

        return tracks
