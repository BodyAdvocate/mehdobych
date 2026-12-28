"""AmbientFormation — linear geothermal gradient + Hasan-Kabir wellbore heat transfer."""

from unfpy.core.constants import G
from unfpy.pipe.ambient_njit import (
    hk_amb_temp_C,
    hk_amb_temp_grad_Cm,
    hk_dtdl_Cm,
    hk_f_td,
    hk_Lr,
    hk_td_d,
    hk_Uto_cas,
    hk_Uto_tub_gascas,
    hk_Uto_tub_liqcas,
)


class AmbientFormation:
    """
    Ambient temperature model for well/pipe.

    Supports linear gradient (simple) and Hasan-Kabir (1994) wellbore heat transfer
    model accounting for conduction, convection, and Joule-Thomson effects.
    """

    # VBA defaults
    _THERM_COND_FORM = 2.4252  # W/(m·C) formation
    _THERM_COND_CEM = 6.965  # W/(m·C) cement
    _THERM_COND_TUB = 32.0  # W/(m·C) tubing
    _THERM_COND_CAS = 32.0  # W/(m·C) casing
    _HT_CAS_LIQ = 200.0  # W/(m2·C) convective, casing-liquid
    _HT_CAS_GAS = 10.0  # W/(m2·C) convective, casing-gas
    _HT_FLUID = 200.0  # W/(m2·C) convective, fluid inside tubing
    _T_CALC_HR = 240.0  # production time, hr (10 days)

    def __init__(self) -> None:
        """Initialize with default surface-to-bottom temperature profile."""
        # Linear profile
        self.t_surface_C: float = 25.0
        self.t_bottom_C: float = 95.0
        self.h_surface_m: float = 0.0
        self.h_bottom_m: float = 2500.0
        self.geo_grad_Cm: float = 0.028  # C/m — (95-25)/2500

        # Hasan-Kabir geometry (radii in m)
        self.therm_cond_form_WmC: float = self._THERM_COND_FORM
        self.sp_heat_form_JkgC: float = 200.0
        self.density_form_kgm3: float = 4000.0
        self.therm_cond_cement_WmC: float = self._THERM_COND_CEM
        self.therm_cond_tubing_WmC: float = self._THERM_COND_TUB
        self.therm_cond_casing_WmC: float = self._THERM_COND_CAS
        self.ht_casing_liquid_Wm2C: float = self._HT_CAS_LIQ
        self.ht_casing_gas_Wm2C: float = self._HT_CAS_GAS
        self.ht_fluid_Wm2C: float = self._HT_FLUID
        self.rti_m: float = 0.06  # tubing inner radius
        self.rto_m: float = 0.07  # tubing outer radius
        self.rci_m: float = 0.124  # casing inner radius
        self.rco_m: float = 0.134  # casing outer radius
        self.rcem_m: float = 0.3  # cement outer radius
        self.rwb_m: float = 0.3  # wellbore radius
        self.t_calc_hr: float = self._T_CALC_HR
        # depths used for Uto zone selection
        self.h_pump_m: float = -1.0
        self.h_dyn_m: float = -1.0

    # ------------------------------------------------------------------
    # Linear ambient profile
    # ------------------------------------------------------------------
    def amb_temp_C(self, h_vert_m: float) -> float:
        """
        Температура формации на заданной глубине (линейная интерполяция).

        :param h_vert_m: Вертикальная глубина, м. Type: float
        :return: Температура, C. Type: float
        """
        return hk_amb_temp_C(self.t_surface_C, self.t_bottom_C, self.h_surface_m, self.h_bottom_m, h_vert_m)

    def amb_temp_grad_Cm(self, h_vert_m: float) -> float:
        """
        Градиент температуры формации dT/dz, C/м.

        :param h_vert_m: Вертикальная глубина, м (не используется для линейной модели). Type: float
        :return: dT/dz, C/м. Type: float
        """
        return hk_amb_temp_grad_Cm(self.t_surface_C, self.t_bottom_C, self.h_surface_m, self.h_bottom_m)

    def set_linear(self, t_top_C: float, t_bot_C: float, h_top_m: float, h_bot_m: float) -> None:
        """
        Set linear temperature profile from top to bottom.

        :param t_top_C: Temperature at top, C. Type: float
        :param t_bot_C: Temperature at bottom, C. Type: float
        :param h_top_m: Depth at top, m. Type: float
        :param h_bot_m: Depth at bottom, m. Type: float
        :return: None
        """
        self.t_surface_C = t_top_C
        self.t_bottom_C = t_bot_C
        self.h_surface_m = h_top_m
        self.h_bottom_m = h_bot_m

    # ------------------------------------------------------------------
    # Hasan-Kabir dimensionless time and overall heat transfer coefficient
    # ------------------------------------------------------------------
    @property
    def _td_d(self) -> float:
        """Безразмерное время (Hasan-Kabir 1994)."""
        return hk_td_d(
            self.therm_cond_form_WmC, self.density_form_kgm3,
            self.sp_heat_form_JkgC, self.rwb_m, self.t_calc_hr,
        )

    @property
    def _td(self) -> float:
        """Безразмерная функция времени f(td)."""
        return hk_f_td(self._td_d)

    @property
    def Uto_cas_Jm2secC(self) -> float:
        """
        Общий коэффициент теплопередачи — зона обсадной колонны (ниже насоса).

        :return: Uto, Вт/(м2·C). Type: float
        """
        return hk_Uto_cas(
            self.rwb_m, self.rco_m, self.rci_m,
            self.therm_cond_cement_WmC, self.therm_cond_casing_WmC, self.ht_fluid_Wm2C,
        )

    @property
    def Uto_tub_liqcas_Jm2secC(self) -> float:
        """
        Общий коэффициент теплопередачи — зона НКТ, жидкость в затрубе.

        :return: Uto, Вт/(м2·C). Type: float
        """
        return hk_Uto_tub_liqcas(
            self.rwb_m, self.rco_m, self.rci_m, self.rto_m, self.rti_m,
            self.therm_cond_cement_WmC, self.therm_cond_casing_WmC,
            self.ht_casing_liquid_Wm2C, self.ht_casing_gas_Wm2C,
            self.therm_cond_tubing_WmC, self.ht_fluid_Wm2C,
        )

    @property
    def Uto_tub_gascas_Jm2secC(self) -> float:
        """
        Общий коэффициент теплопередачи — зона НКТ, газ в затрубе.

        :return: Uto, Вт/(м2·C). Type: float
        """
        return hk_Uto_tub_gascas(
            self.rwb_m, self.rco_m, self.rci_m, self.rto_m, self.rti_m,
            self.therm_cond_cement_WmC, self.therm_cond_casing_WmC,
            self.ht_casing_gas_Wm2C, self.therm_cond_tubing_WmC, self.ht_fluid_Wm2C,
        )

    def _Lr_1m(self, w_kgsec: float, Uto: float, cp_JkgC: float) -> float:
        """
        Параметр релаксации Lr [1/м].

        :param w_kgsec: Массовый расход, кг/с. Type: float
        :param Uto: Общий коэффициент теплопередачи, Вт/(м2·C). Type: float
        :param cp_JkgC: Удельная теплоёмкость, Дж/(кг·C). Type: float
        :return: Lr, 1/м. Type: float
        """
        return hk_Lr(w_kgsec, Uto, cp_JkgC, self._td, self.therm_cond_form_WmC)

    def calc_dtdl_Cm(
        self,
        h_vert_m: float,
        sin_theta: float,
        t_C: float,
        w_kgsec: float,
        cp_JkgC: float,
        dPdL_atmm: float = 0.0,
        v_ms: float = 0.0,
        dvdL_msm: float = 0.0,
        Cj_Catm: float = 0.0,
        flow_along_coord: bool = True,
    ) -> float:
        """
        Temperature gradient dT/dl from Hasan-Kabir wellbore heat transfer model.

        Accounts for conduction to formation, Joule-Thomson, and inertia effects.

        :param h_vert_m: Vertical depth, m. Type: float
        :param sin_theta: sin(inclination angle from horizontal). Type: float
        :param t_C: Fluid temperature at this point, C. Type: float
        :param w_kgsec: Mass flow rate, kg/s. Type: float
        :param cp_JkgC: Fluid heat capacity, J/(kg·C). Type: float
        :param dPdL_atmm: Pressure gradient, atma/m. Type: float
        :param v_ms: Mixture velocity, m/s. Type: float
        :param dvdL_msm: Velocity gradient, (m/s)/m. Type: float
        :param Cj_Catm: Joule-Thomson coefficient, C/atma. Type: float
        :param flow_along_coord: True if flow is along increasing coordinate. Type: bool
        :return: dT/dl, C/m. Type: float
        """
        if w_kgsec == 0:
            return self.amb_temp_grad_Cm(h_vert_m)

        # Select Uto based on zone relative to pump and dynamic level
        if h_vert_m > self.h_pump_m and self.h_pump_m > 0:
            Uto = self.Uto_cas_Jm2secC
        elif h_vert_m > self.h_dyn_m and self.h_dyn_m > 0:
            Uto = self.Uto_tub_liqcas_Jm2secC
        else:
            Uto = self.Uto_tub_gascas_Jm2secC

        sign = -1 if flow_along_coord else 1
        Lr = self._Lr_1m(w_kgsec, Uto, cp_JkgC)

        return hk_dtdl_Cm(
            t_C, self.amb_temp_C(h_vert_m), Lr, sin_theta, cp_JkgC,
            v_ms, dvdL_msm, Cj_Catm, dPdL_atmm, G, sign,
        )
