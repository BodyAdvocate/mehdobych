"""Well separation model: port of VBA CWellSeparation."""

from unfpy.esp.gas_separator import GDNK5, GasSeparator, ksep_total_d
from unfpy.well.natural_separation import NaturalSeparation

# Separation mode constants
BY_CORRELATION = 0
PRESSURE_MANUAL = 1
VALUE_MANUAL = 2
FULLY_MANUAL = 3


class WellSeparation:
    """
    Well-level separation model combining natural and mechanical separation.

    Port of VBA CWellSeparation. Tracks both natural and gas-separator
    fractions and computes total separation for use in ESP models.
    """

    def __init__(self) -> None:
        """Initialize with VBA CWellSeparation Class_Initialize defaults."""
        self.gassep = GasSeparator(sep_type=GDNK5, freq_hz=50.0)
        self.natsep = NaturalSeparation()
        self.separation_mode: int = BY_CORRELATION
        self.gassep_type: int = 0
        self.natsep_type: int = 0

        # Computed separation fractions (VBA: ksep_nat_fr=0.5, ksep_gassep_fr=0.5)
        self.ksep_gassep_fr: float = 0.5
        self.ksep_nat_fr: float = 0.5
        self.ksep_nat_average_fr: float = 0.0

        # Separation conditions
        self.p_ksep_atma: float = 50.0
        self.t_ksep_C: float = 60.0

        # Manual override values (VBA: NOT initialized, defaults to 0.0)
        self.psep_man_atma: float = 0.0
        self.tsep_man_C: float = 0.0
        self.ksep_gassep_man_d: float = 0.0
        self.ksep_nat_man_d: float = 0.0
        self.ksep_liquid_man_d: float = 0.0
        self.ksep_liq_d: float = 0.0

        # Geometry (forwarded to natsep)
        self.d_cas_m: float = 0.148
        self.d_tub_m: float = 0.073
        self.h_intake_m: float = 0.1
        self.h_perf_m: float = 1.0

        # Flow conditions
        self.q_gas_annulus_after_nat_sep_sm3day: float = 0.0
        self.q_gas_annulus_after_full_sep_sm3day: float = 0.0

        # VBA CWellSeparation.Class_Initialize sets natsep calibrations
        self.natsep.calibr_li = 2.0
        self.natsep.calibr_st = 1.0

        # PKV period ratio (forwarded to natsep)
        self.pkv_period_ratio: float = 0.0

        # Sync geometry to natsep
        self._sync_natsep_geometry()

    def _sync_natsep_geometry(self) -> None:
        """
        Copy well geometry attributes to the NaturalSeparation sub-model.

        :return: None
        """
        self.natsep.d_cas_m = self.d_cas_m
        self.natsep.d_tub_m = self.d_tub_m
        self.natsep.h_intake_m = self.h_intake_m
        self.natsep.h_perf_m = self.h_perf_m
        self.natsep.pkv_ratio = self.pkv_period_ratio

    @property
    def ksep_total_fr(self) -> float:
        """
        Total separation fraction combining natural and mechanical.

        :return: Total separation [0, 1]. Type: float
        """
        return ksep_total_d(self.ksep_nat_fr, self.ksep_gassep_fr)

    def _estimate_nat_separation(self, p_atma: float, t_C: float) -> float:
        """
        Estimate natural separation fraction using NaturalSeparation model.

        Uses simplified Marquez (natsep_type=0) or mechanistic (natsep_type=1).
        Falls back to zero separation when no fluid is set.

        :param p_atma: Pressure, atma. Type: float
        :param t_C: Temperature, C. Type: float
        :return: Natural separation fraction [0, 1]. Type: float
        """
        self._sync_natsep_geometry()

        # Without a PVT fluid object we can't run the mechanistic model;
        # use the stored in-situ rates directly if available.
        qliq = self.natsep.qliq_rcm3day
        qgas = self.natsep.q_gas_rcm3day

        if self.natsep_type == -1:
            return 0.0

        if self.natsep_type == 0:
            return self.natsep.ksep_simplified_Marquez(qliq, qgas)
        if self.natsep_type == 1:
            return self.natsep.ksep_mechanistic_Marquez(qliq, qgas)
        if self.natsep_type == 2:
            _, ksep_avg = self.natsep.ksep_mechanistic_pkv(qliq, qgas)
            return ksep_avg

        return self.natsep.ksep_simplified_Marquez(qliq, qgas)

    def calc_separation(self, p_atma: float, t_C: float) -> float:
        """
        Calculate total separation for given pressure and temperature.

        Applies separation mode logic to update ksep_nat_fr and ksep_gassep_fr,
        then returns total separation fraction.

        :param p_atma: Intake pressure, atma. Type: float
        :param t_C: Intake temperature, C. Type: float
        :return: Total separation fraction [0, 1]. Type: float
        """
        if self.separation_mode == BY_CORRELATION:
            self.p_ksep_atma = p_atma
            self.t_ksep_C = t_C
            self.ksep_nat_fr = self._estimate_nat_separation(p_atma, t_C)
            self.ksep_liq_d = 0.0

        elif self.separation_mode == PRESSURE_MANUAL:
            self.p_ksep_atma = self.psep_man_atma
            self.t_ksep_C = self.tsep_man_C
            self.ksep_nat_fr = self._estimate_nat_separation(self.p_ksep_atma, self.t_ksep_C)
            self.ksep_liq_d = 0.0

        elif self.separation_mode == VALUE_MANUAL:
            self.p_ksep_atma = p_atma
            self.t_ksep_C = t_C
            self.ksep_nat_fr = self.ksep_nat_man_d
            self.ksep_liq_d = self.ksep_liquid_man_d

        elif self.separation_mode == FULLY_MANUAL:
            self.p_ksep_atma = self.psep_man_atma
            self.t_ksep_C = self.tsep_man_C
            self.ksep_nat_fr = self.ksep_nat_man_d
            self.ksep_gassep_fr = self.ksep_gassep_man_d
            self.ksep_liq_d = self.ksep_liquid_man_d
            return self.ksep_total_fr

        # For non-fully-manual modes, update gassep if a separator is active
        if self.gassep_type > 0:
            self.gassep.sep_type = self.gassep_type
            g_pct = (1.0 - self.ksep_nat_fr) * 100.0
            q_nom = 150.0
            sf = self.gassep.calc_separation_factor(g_pct, q_nom)
            self.ksep_gassep_fr = sf / 100.0
        elif self.gassep_type == -1:
            self.ksep_gassep_fr = 0.0

        return self.ksep_total_fr
