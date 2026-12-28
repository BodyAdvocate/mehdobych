"""Data types for unifloc calculations (from u7_const.txt v7.58)."""

from dataclasses import dataclass, field

import numpy as np


@dataclass(frozen=True)
class FluidComposition:
    """
    Frozen value object for black-oil fluid composition.

    :param gamma_oil: Oil specific gravity (water=1). Type: float
    :param gamma_gas: Gas specific gravity (air=1). Type: float
    :param gamma_wat: Water specific gravity (water=1). Type: float
    :param rsb_m3m3: Solution GOR at bubble point, m3/m3. Type: float
    :param rp_m3m3: Producing GOR, m3/m3. Type: float
    :param pb_atma: Bubble point pressure, atma (-1=auto). Type: float
    :param t_res_C: Reservoir temperature, C. Type: float
    :param b_oilb_m3m3: Oil FVF at bubble point (-1=auto). Type: float
    :param mu_oilb_cP: Oil viscosity at bubble point, cP (-1=auto). Type: float
    """

    gamma_oil: float = 0.86
    gamma_gas: float = 0.6
    gamma_wat: float = 1.0
    rsb_m3m3: float = 100.0
    rp_m3m3: float = 100.0
    pb_atma: float = -1.0
    t_res_C: float = 90.0  # noqa: N815
    b_oilb_m3m3: float = -1.0
    mu_oilb_cP: float = -1.0  # noqa: N815


@dataclass(frozen=True)
class GradientResult:
    """
    Frozen value object for multiphase pressure gradient calculation output.

    :param dp_dl: Total pressure gradient, atm/m. Type: float
    :param dp_dl_grav: Gravity component, atm/m. Type: float
    :param dp_dl_fric: Friction component, atm/m. Type: float
    :param dp_dl_acc: Acceleration component, atm/m. Type: float
    :param v_sl: Superficial liquid velocity, m/s. Type: float
    :param v_sg: Superficial gas velocity, m/s. Type: float
    :param holdup: Liquid holdup fraction [0,1]. Type: float
    :param flow_pattern: Flow pattern code (correlation-specific). Type: float
    """

    dp_dl: float = 0.0
    dp_dl_grav: float = 0.0
    dp_dl_fric: float = 0.0
    dp_dl_acc: float = 0.0
    v_sl: float = 0.0
    v_sg: float = 0.0
    holdup: float = 0.0
    flow_pattern: float = 0.0


@dataclass(frozen=True)
class CableResult:
    """
    Frozen value object for ESP cable electrical calculation results.

    :param r_cable_Ohmm: Cable resistance per meter, Ohm/m. Type: float
    :param dU_cable_V: Voltage drop across cable, V. Type: float
    :param dP_cable_kW: Power loss in cable, kW. Type: float
    :param U_motor_V: Voltage at motor terminals, V. Type: float
    """

    r_cable_Ohmm: float = 0.0  # noqa: N815
    dU_cable_V: float = 0.0  # noqa: N815
    dP_cable_kW: float = 0.0  # noqa: N815
    U_motor_V: float = 0.0  # noqa: N815


@dataclass
class PTPoint:
    """Thermobaric conditions (pressure-temperature point)."""

    p_atma: float = 0.0
    t_C: float = 0.0  # noqa: N815

    def __add__(self, other: 'PTPoint') -> 'PTPoint':
        return PTPoint(self.p_atma + other.p_atma, self.t_C + other.t_C)

    def __sub__(self, other: 'PTPoint') -> 'PTPoint':
        return PTPoint(self.p_atma - other.p_atma, self.t_C - other.t_C)


@dataclass
class ParamCalc:
    """Multiphase flow calculation parameters."""

    correlation: int = 0
    calc_along_coord: bool = True
    flow_along_coord: bool = True
    temp_method: int = 0
    length_gas_m: float = 0.0
    start_length_gas_m: float = 0.0


@dataclass
class PipeFlowParams:
    """Extended multiphase flow parameters at a pipe point."""

    md_m: float = 0.0
    vd_m: float = 0.0
    diam_mm: float = 0.0
    p_atma: float = 0.0
    t_C: float = 0.0  # noqa: N815
    dp_dl: float = 0.0
    dt_dl: float = 0.0
    dpdl_g_atmm: float = 0.0
    dpdl_f_atmm: float = 0.0
    dpdl_a_atmm: float = 0.0
    v_sl_msec: float = 0.0
    v_sg_msec: float = 0.0
    h_l_d: float = 0.0
    fpat: float = 0.0
    theta_deg: float = 0.0
    roughness_m: float = 0.0
    rs_m3m3: float = 0.0
    gasfrac: float = 0.0
    mu_oil_cp: float = 0.0
    mu_wat_cp: float = 0.0
    mu_gas_cp: float = 0.0
    mu_mix_cp: float = 0.0
    rho_oil_kgm3: float = 0.0
    rho_wat_kgm3: float = 0.0
    rho_liq_kgm3: float = 0.0
    rho_gas_kgm3: float = 0.0
    rho_mix_kgm3: float = 0.0
    q_oil_m3day: float = 0.0
    q_wat_m3day: float = 0.0
    q_gas_m3day: float = 0.0
    mo_kgsec: float = 0.0
    mw_kgsec: float = 0.0
    mg_kgsec: float = 0.0
    vl_msec: float = 0.0
    vg_msec: float = 0.0


@dataclass
class MotorData:
    """Electric motor operating parameters."""

    u_lin_v: float = 0.0
    i_lin_a: float = 0.0
    u_phase_v: float = 0.0
    i_phase_a: float = 0.0
    f_hz: float = 0.0
    eff_d: float = 0.0
    cosphi: float = 0.0
    s_d: float = 0.0
    p_shaft_kw: float = 0.0
    p_electr_kw: float = 0.0
    m_shaft_Nm: float = 0.0  # noqa: N815
    load_d: float = 0.0
    eff_full_d: float = 0.0
    power_fact_kw: float = 0.0
    power_cs_calc_w: float = 0.0
    power_cs_teor_calc_w: float = 0.0


@dataclass
class CableData:
    """Cable parameters."""

    type_num: int = 0
    name: str = ''
    manufacturer: str = ''
    d_mm: float = 0.0
    r_Ohmkm: float = 0.0  # noqa: N815
    x_Ohmkm: float = 0.0  # noqa: N815
    t_max_c: float = 0.0
    du_v: float = 0.0
    d_power_w: float = 0.0
    power_w: float = 0.0


@dataclass
class ESPParams:
    """ESP pump parameters from database."""

    id: str = ''
    source: str = ''
    manufacturer: str = ''
    name: str = ''
    stages_max: int = 0
    rate_max_sm3day: float = 0.0
    rate_nom_sm3day: float = 0.0
    rate_opt_min_sm3day: float = 0.0
    rate_opt_max_sm3day: float = 0.0
    freq_hz: float = 50.0
    head_points: np.ndarray = field(default_factory=lambda: np.array([]))
    rate_points: np.ndarray = field(default_factory=lambda: np.array([]))
    power_points: np.ndarray = field(default_factory=lambda: np.array([]))
    eff_points: np.ndarray = field(default_factory=lambda: np.array([]))
    height_stage_m: float = 0.0
    d_od_m: float = 0.0
    d_motor_od_m: float = 0.0
    d_cas_min_m: float = 0.0
    d_shaft_m: float = 0.0
    area_shaft_m2: float = 0.0
    power_limit_shaft_kw: float = 0.0
    power_limit_shaft_high_kw: float = 0.0
    power_limit_shaft_max_kw: float = 0.0
    pressure_limit_housing_atma: float = 0.0
    slip_nom_rpm: float = 0.0
    eff_max: float = 0.0


@dataclass
class PCasHdynType:
    """Dynamic level data."""

    p_cas_atma: float = 0.0
    hdyn_m: float = 0.0
    self_flow_condition: bool = False
    pump_off_condition: bool = False
    correct: bool = False
