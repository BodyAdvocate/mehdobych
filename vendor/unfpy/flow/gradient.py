"""Multiphase pressure gradient dispatcher — Strategy pattern."""

from typing import NamedTuple, Protocol, runtime_checkable

from unfpy.core.enums import HCorrelation


class GradientResult(NamedTuple):
    """
    Eight-element result of a pressure gradient calculation.

    Fields: dp_dl, dp_dl_grav, dp_dl_fric, dp_dl_acc, v_sl, v_sg, holdup, flow_pattern.
    As a NamedTuple it is index- and unpack-compatible with the previous plain tuple API.
    """

    dp_dl: float
    dp_dl_grav: float
    dp_dl_fric: float
    dp_dl_acc: float
    v_sl: float
    v_sg: float
    holdup: float
    flow_pattern: float


@runtime_checkable
class FlowCorrelation(Protocol):
    """Protocol for multiphase flow gradient strategies."""

    def calc_gradient(
        self,
        d_m: float,
        theta_deg: float,
        eps_m: float,
        ql_rcm3day: float,
        qg_rcm3day: float,
        mu_liq_cp: float,
        mu_gas_cp: float,
        sigma_l_Nm: float,
        rho_liq_kgm3: float,
        rho_gas_kgm3: float,
        p_atma: float,
        calibr_grav: float = 1.0,
        calibr_fric: float = 1.0,
    ) -> GradientResult:
        """
        Calculate multiphase pressure gradient.

        :param d_m: pipe inner diameter, m. Type: float
        :param theta_deg: inclination from horizontal, degrees. Type: float
        :param eps_m: pipe wall roughness, m. Type: float
        :param ql_rcm3day: liquid rate at reservoir conditions, m3/day. Type: float
        :param qg_rcm3day: gas rate at reservoir conditions, m3/day. Type: float
        :param mu_liq_cp: liquid viscosity, cP. Type: float
        :param mu_gas_cp: gas viscosity, cP. Type: float
        :param sigma_l_Nm: liquid surface tension, N/m. Type: float
        :param rho_liq_kgm3: liquid density, kg/m3. Type: float
        :param rho_gas_kgm3: gas density, kg/m3. Type: float
        :param p_atma: pressure, atma. Type: float
        :param calibr_grav: gravity calibration factor. Type: float
        :param calibr_fric: friction calibration factor. Type: float
        :return: GradientResult namedtuple (8 fields). Type: GradientResult
        """
        ...


class BeggsBrillStrategy:
    """Strategy wrapping beggs_brill_gradient."""

    def calc_gradient(self, **kwargs) -> GradientResult:
        """
        Delegate to beggs_brill_gradient (numba or original based on mode).

        :param kwargs: full two-phase gradient parameters.
        :return: GradientResult. Type: GradientResult
        """
        from unfpy.flow.correlations.beggs_brill import beggs_brill_gradient

        return GradientResult(*beggs_brill_gradient(**kwargs))


class AnsariStrategy:
    """Strategy wrapping ansari_gradient."""

    def calc_gradient(self, **kwargs) -> GradientResult:
        """
        Delegate to ansari_gradient (single-file @njit pattern).

        :param kwargs: full two-phase gradient parameters.
        :return: GradientResult. Type: GradientResult
        """
        from unfpy.flow.correlations.ansari import ansari_gradient

        return GradientResult(*ansari_gradient(**kwargs))


class UnifiedTUFFPStrategy:
    """Strategy wrapping unified_tuffp_gradient."""

    def calc_gradient(self, **kwargs) -> GradientResult:
        """
        Delegate to unified_tuffp_gradient (single-file @njit pattern).

        :param kwargs: full two-phase gradient parameters.
        :return: GradientResult. Type: GradientResult
        """
        from unfpy.flow.correlations.unified_tuffp import unified_tuffp_gradient

        return GradientResult(*unified_tuffp_gradient(**kwargs))


class GrayStrategy:
    """Strategy wrapping gray_gradient."""

    def calc_gradient(self, **kwargs) -> GradientResult:
        """
        Delegate to gray_gradient (single-file @njit pattern).

        :param kwargs: full two-phase gradient parameters.
        :return: GradientResult. Type: GradientResult
        """
        from unfpy.flow.correlations.gray import gray_gradient

        return GradientResult(*gray_gradient(**kwargs))


class HagedornBrownStrategy:
    """Strategy wrapping hagedorn_brown_gradient."""

    def calc_gradient(self, **kwargs) -> GradientResult:
        """
        Delegate to hagedorn_brown_gradient (single-file @njit).

        :param kwargs: full two-phase gradient parameters.
        :return: GradientResult. Type: GradientResult
        """
        from unfpy.flow.correlations.hagedorn_brown import hagedorn_brown_gradient

        return GradientResult(*hagedorn_brown_gradient(**kwargs))


class SakharovMokhovStrategy:
    """Strategy wrapping sakharov_mokhov_gradient."""

    def calc_gradient(self, **kwargs) -> GradientResult:
        """
        Delegate to sakharov_mokhov_gradient (single-file @njit pattern).

        :param kwargs: full two-phase gradient parameters.
        :return: GradientResult. Type: GradientResult
        """
        from unfpy.flow.correlations.sakharov_mokhov import sakharov_mokhov_gradient

        return GradientResult(*sakharov_mokhov_gradient(**kwargs))


# Gas strategy filters out liquid params not accepted by gas_gradient
_GAS_PARAMS = frozenset(
    {
        'd_m',
        'theta_deg',
        'eps_m',
        'qg_rcm3day',
        'mu_gas_cp',
        'rho_gas_kgm3',
        'p_atma',
        'calibr_grav',
        'calibr_fric',
    }
)


class GronStrategy:
    """Strategy wrapping gron_gradient."""

    def calc_gradient(self, **kwargs) -> GradientResult:
        """
        Delegate to gron_gradient (single-file @njit pattern).

        :param kwargs: full two-phase gradient parameters.
        :return: GradientResult. Type: GradientResult
        """
        from unfpy.flow.correlations.gron import gron_gradient

        return GradientResult(*gron_gradient(**kwargs))


class KrilovLutoshkinStrategy:
    """Strategy wrapping krilov_lutoshkin_gradient."""

    def calc_gradient(self, **kwargs) -> GradientResult:
        """
        Delegate to krilov_lutoshkin_gradient (single-file @njit pattern).

        :param kwargs: full two-phase gradient parameters.
        :return: GradientResult. Type: GradientResult
        """
        from unfpy.flow.correlations.krilov_lutoshkin import krilov_lutoshkin_gradient

        return GradientResult(*krilov_lutoshkin_gradient(**kwargs))


class GasStrategy:
    """Strategy wrapping gas_gradient (single-phase gas, no liquid params)."""

    def calc_gradient(self, **kwargs) -> GradientResult:
        """
        Delegate to gas_gradient (numba or original), stripping unsupported liquid kwargs.

        :param kwargs: gradient parameters; liquid-only keys are silently dropped.
        :return: GradientResult. Type: GradientResult
        """
        from unfpy.flow.correlations.gas import gas_gradient

        gas_kwargs = {k: v for k, v in kwargs.items() if k in _GAS_PARAMS}
        return GradientResult(*gas_gradient(**gas_kwargs))


STRATEGIES: dict = {
    HCorrelation.BEGGS_BRILL: BeggsBrillStrategy,
    HCorrelation.ANSARI: AnsariStrategy,
    HCorrelation.UNIFIED: UnifiedTUFFPStrategy,
    HCorrelation.GRAY: GrayStrategy,
    HCorrelation.HAGEDORN_BROWN: HagedornBrownStrategy,
    HCorrelation.SAKHAROV_MOKHOV: SakharovMokhovStrategy,
    HCorrelation.GRON: GronStrategy,
    HCorrelation.KRILOV_LUTOSHKIN: KrilovLutoshkinStrategy,
    HCorrelation.GAS: GasStrategy,
}


def get_flow_strategy(correlation: int) -> FlowCorrelation:
    """
    Return a FlowCorrelation strategy instance for the given correlation code.

    :param correlation: HCorrelation enum value or equivalent int. Type: int
    :return: concrete strategy instance. Type: FlowCorrelation
    :raises ValueError: if correlation code is unknown.
    """
    cls = STRATEGIES.get(correlation)
    if cls is None:
        raise ValueError(f'Unknown correlation: {correlation}')
    return cls()


def calc_gradient(correlation: int, **kwargs) -> GradientResult:
    """
    Select and calculate pressure gradient for two-phase pipe flow.

    Backward-compatible dispatcher. Internally uses Strategy pattern.
    For GAS correlation, liquid-only parameters are silently ignored.

    :param correlation: correlation code from HCorrelation enum. Type: int
    :param kwargs: keyword arguments passed to the selected correlation function.
    :return: GradientResult namedtuple — (dp_dl, dp_dl_grav, dp_dl_fric, dp_dl_acc,
             v_sl, v_sg, holdup, flow_pattern). Gradients in atm/m. Type: GradientResult
    :raises ValueError: if correlation code is not supported.
    """
    return get_flow_strategy(correlation).calc_gradient(**kwargs)
