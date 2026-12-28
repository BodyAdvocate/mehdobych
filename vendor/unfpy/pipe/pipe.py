"""Pipe class — pressure/temperature drop calculation along pipe segment."""

import math

from scipy.integrate import solve_ivp

from unfpy.core.constants import MIN_P_PIPE_ATMA, PRESSURE_TOLERANCE
from unfpy.core.enums import TempCalcMethod
from unfpy.core.types import ParamCalc, PipeFlowParams, PTPoint
from unfpy.flow.gradient import calc_gradient
from unfpy.pipe.ambient import AmbientFormation
from unfpy.pipe.trajectory import PipeTrajectory
from unfpy.pvt.feed import Feed


class Pipe:
    """Pipe segment: ODE-based pressure/temperature integration along trajectory."""

    def __init__(self) -> None:
        """Initialize pipe with default fluid, trajectory, and ambient model."""
        self.fluid = Feed()
        self.param = ParamCalc()
        self._trajectory = PipeTrajectory()
        self._ambient = AmbientFormation()
        self.calibr_grav: float = 1.0
        self.calibr_fric: float = 1.0
        self._h_start_m: float = 0.0
        self._h_end_m: float = 0.0

    @property
    def length_mes_m(self) -> float:
        """
        Measured length of the pipe segment.

        :return: Length in m. Type: float
        """
        return abs(self._h_end_m - self._h_start_m)

    def init_simple(
        self,
        length_m: float,
        diam_mm: float,
        t_start_C: float,
        t_end_C: float,
        theta_deg: float = 90.0,
    ) -> None:
        """
        Initialize as simple vertical pipe with constant diameter.

        :param length_m: Pipe length, m. Type: float
        :param diam_mm: Inner diameter, mm. Type: float
        :param t_start_C: Temperature at start, C. Type: float
        :param t_end_C: Temperature at end, C. Type: float
        :param theta_deg: Inclination angle from horizontal, degrees. Type: float
        :return: None
        """
        self._trajectory.init_vertical(length_m, diam_mm)
        self._h_start_m = 0.0
        self._h_end_m = length_m
        self._ambient.set_linear(t_start_C, t_end_C, 0.0, length_m)

    def init_from_trajectory(
        self,
        trajectory: PipeTrajectory,
        h_start_m: float = 0.0,
        h_end_m: float = -1,
    ) -> None:
        """
        Initialize from an existing trajectory object.

        :param trajectory: Well trajectory. Type: PipeTrajectory
        :param h_start_m: Start measured depth, m. Type: float
        :param h_end_m: End measured depth (-1 = full length). Type: float
        :return: None
        """
        self._trajectory = trajectory
        self._h_start_m = h_start_m
        self._h_end_m = h_end_m if h_end_m > 0 else trajectory.length_m

    def set_ambient(self, ambient: AmbientFormation) -> None:
        """
        Set ambient temperature model.

        :param ambient: Ambient formation model. Type: AmbientFormation
        :return: None
        """
        self._ambient = ambient

    def _mu_liq_cP(self) -> float:
        """
        Liquid viscosity from oil/water weighted by watercut.

        :return: Liquid viscosity, cP. Type: float
        """
        fw = self.fluid.fw_fr
        return self.fluid.mu_oil_cP * (1.0 - fw) + self.fluid.mu_wat_cP * fw

    def calc_grad(self, l_m: float, p_atma: float, t_C: float) -> PipeFlowParams:
        """
        Calculate pressure/temperature gradients at measured depth l_m.

        :param l_m: Measured depth along pipe, m. Type: float
        :param p_atma: Pressure at this point, atma. Type: float
        :param t_C: Temperature at this point, C. Type: float
        :return: Flow parameters including dp_dl and dt_dl. Type: PipeFlowParams
        """
        res = PipeFlowParams()
        res.md_m = l_m
        res.p_atma = p_atma
        res.t_C = t_C

        if p_atma < MIN_P_PIPE_ATMA:
            return res

        d_m = self._trajectory.diam_m(l_m)
        theta_deg = self._trajectory.angle_deg(l_m)
        rough_m = self._trajectory.roughness_m
        h_vert_m = self._trajectory.h_abs_m(l_m)

        # Flip angle sign when flow is against coordinate direction
        if not self.param.flow_along_coord:
            theta_deg = -theta_deg

        self.fluid.calc(p_atma, t_C)

        if self.fluid.q_mix_rcm3day <= 0:
            return res

        result = calc_gradient(
            self.param.correlation,
            d_m=d_m,
            theta_deg=theta_deg,
            eps_m=rough_m,
            ql_rcm3day=self.fluid.q_liq_rcm3day,
            qg_rcm3day=self.fluid.q_gas_rcm3day,
            mu_liq_cp=self._mu_liq_cP(),
            mu_gas_cp=self.fluid.mu_gas_cP,
            sigma_l_Nm=self.fluid.sigma_liq_Nm,
            rho_liq_kgm3=self.fluid.rho_liq_rc_kgm3,
            rho_gas_kgm3=self.fluid.rho_gas_rc_kgm3,
            p_atma=p_atma,
            calibr_grav=self.calibr_grav,
            calibr_fric=self.calibr_fric,
        )
        dpdl, dpdlg, dpdlf, dpdla, vsl, vsg, hl, fpat = result

        # Temperature gradient along measured depth
        dh = max(self.length_mes_m, 1.0)
        if self.param.temp_method == TempCalcMethod.AMBIENT:
            # Hasan-Kabir full heat transfer model
            w_kgsec = self.fluid._mo_kgsec() + self.fluid._mw_kgsec() + self.fluid._mg_kgsec()
            v_mix = vsg * (1.0 - hl) + vsl * hl if hl < 1 else vsl
            # Approximate dvdL from pressure gradient (compressible approximation)
            dvdl = -v_mix / p_atma * dpdl if p_atma > 0 else 0.0
            dt_dl = self._ambient.calc_dtdl_Cm(
                h_vert_m=h_vert_m,
                sin_theta=abs(math.sin(math.radians(theta_deg))),
                t_C=t_C,
                w_kgsec=w_kgsec,
                cp_JkgC=self.fluid.cmix_JkgC(),
                dPdL_atmm=dpdl,
                v_ms=v_mix,
                dvdL_msm=dvdl,
                Cj_Catm=self.fluid.cJT_Katm(),
                flow_along_coord=self.param.flow_along_coord,
            )
        elif self.param.temp_method == TempCalcMethod.GEO_GRAD:
            dt_dl = self._ambient.amb_temp_grad_Cm(h_vert_m) * abs(math.sin(math.radians(theta_deg)))
        elif self.param.temp_method == TempCalcMethod.START_END:
            dt_dl = (self._ambient.t_bottom_C - self._ambient.t_surface_C) / dh
        else:
            dt_dl = self._ambient.geo_grad_Cm

        # Sign: flow_along_coord True = downward = pressure increases
        theta_sign = 1 if self.param.flow_along_coord else -1

        res.vd_m = h_vert_m
        res.diam_mm = d_m * 1000.0
        res.dp_dl = theta_sign * dpdl
        res.dt_dl = dt_dl
        res.dpdl_g_atmm = theta_sign * dpdlg
        res.dpdl_f_atmm = theta_sign * dpdlf
        res.dpdl_a_atmm = theta_sign * dpdla
        res.v_sl_msec = vsl
        res.v_sg_msec = vsg
        res.h_l_d = hl
        res.fpat = fpat
        res.theta_deg = theta_deg
        res.roughness_m = rough_m
        return res

    def calc_pipe(self, p_atma: float, t_C: float = None) -> PTPoint:
        """
        Integrate pressure/temperature along the pipe using RK45 ODE solver.

        :param p_atma: Inlet pressure, atma. Type: float
        :param t_C: Inlet temperature, C (defaults to ambient at start). Type: float
        :return: Outlet pressure and temperature. Type: PTPoint
        """
        if t_C is None:
            t_C = self._ambient.amb_temp_C(0.0)

        if self.length_mes_m <= 0:
            return PTPoint(p_atma, t_C)

        def ode_func(dist, y):
            """ODE right-hand side: [dp/dl, dt/dl]."""
            p, t = y[0], y[1]
            if p < MIN_P_PIPE_ATMA:
                return [0.0, 0.0]
            pfp = self.calc_grad(dist, p, t)
            return [pfp.dp_dl, pfp.dt_dl]

        if self.param.calc_along_coord:
            l_span = (self._h_start_m, self._h_end_m)
        else:
            l_span = (self._h_end_m, self._h_start_m)

        sol = solve_ivp(
            ode_func,
            l_span,
            [p_atma, t_C],
            method='RK45',
            max_step=100.0,
            rtol=PRESSURE_TOLERANCE,
        )

        p_out = float(sol.y[0, -1])
        t_out = float(sol.y[1, -1])

        if p_out < MIN_P_PIPE_ATMA:
            p_out = 0.0

        return PTPoint(p_out, t_out)
