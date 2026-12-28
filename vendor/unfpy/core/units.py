"""Unit conversion functions for unifloc."""

from unfpy.core.constants import (
    CONVERT_ATMA_MPA,
    CONVERT_ATMA_PA,
    CONVERT_ATMA_PSI,
    CONVERT_BBL_M3DAY,
    CONVERT_CP_PASEC,
    CONVERT_FT_M,
    CONVERT_HP_W,
    CONVERT_M3DAY_BBL,
    CONVERT_M3M3_SCFBBL,
    CONVERT_M_FT,
    CONVERT_M_MM,
    CONVERT_MM_M,
    CONVERT_MPA_ATMA,
    CONVERT_MPA_PSIA,
    CONVERT_PA_ATMA,
    CONVERT_PSI_ATMA,
    CONVERT_SCFBBL_M3M3,
    CONVERT_W_HP,
    T_K_ZERO_C,
)


def atma_to_MPa(p_atma: float) -> float:
    """Convert pressure atma -> MPa."""
    return p_atma * CONVERT_ATMA_MPA


def MPa_to_atma(p_mpa: float) -> float:
    """Convert pressure MPa -> atma."""
    return p_mpa * CONVERT_MPA_ATMA


def atma_to_Pa(p_atma: float) -> float:
    """Convert pressure atma -> Pa."""
    return p_atma * CONVERT_ATMA_PA


def Pa_to_atma(p_pa: float) -> float:
    """Convert pressure Pa -> atma."""
    return p_pa * CONVERT_PA_ATMA


def atma_to_psi(p_atma: float) -> float:
    """Convert pressure atma -> psi."""
    return p_atma * CONVERT_ATMA_PSI


def psi_to_atma(p_psi: float) -> float:
    """Convert pressure psi -> atma."""
    return p_psi * CONVERT_PSI_ATMA


def m3day_to_bbl(q: float) -> float:
    """Convert flow rate m3/day -> bbl/day."""
    return q * CONVERT_M3DAY_BBL


def bbl_to_m3day(q: float) -> float:
    """Convert flow rate bbl/day -> m3/day."""
    return q * CONVERT_BBL_M3DAY


def C_to_K(t_C: float) -> float:
    """Convert temperature Celsius -> Kelvin."""
    return t_C + T_K_ZERO_C


def K_to_C(t_k: float) -> float:
    """Convert temperature Kelvin -> Celsius."""
    return t_k - T_K_ZERO_C


def C_to_F(t_C: float) -> float:
    """Convert temperature Celsius -> Fahrenheit."""
    return t_C * 9.0 / 5.0 + 32.0


def F_to_C(t_f: float) -> float:
    """Convert temperature Fahrenheit -> Celsius."""
    return (t_f - 32.0) * 5.0 / 9.0


def cP_to_Pasec(mu_cp: float) -> float:
    """Convert viscosity cP -> Pa*s."""
    return mu_cp * CONVERT_CP_PASEC


def mm_to_m(d_mm: float) -> float:
    """Convert length mm -> m."""
    return d_mm * CONVERT_MM_M


def m_to_mm(d_m: float) -> float:
    """Convert length m -> mm."""
    return d_m * CONVERT_M_MM


def ft_to_m(d_ft: float) -> float:
    """Convert length ft -> m."""
    return d_ft * CONVERT_FT_M


def m_to_ft(d_m: float) -> float:
    """Convert length m -> ft."""
    return d_m * CONVERT_M_FT


def hp_to_W(p_hp: float) -> float:
    """Convert power HP -> W."""
    return p_hp * CONVERT_HP_W


def W_to_hp(p_w: float) -> float:
    """Convert power W -> HP."""
    return p_w * CONVERT_W_HP


def gamma_oil_to_api(gamma_oil: float) -> float:
    """Convert oil specific gravity -> API gravity."""
    return 141.5 / gamma_oil - 131.5


def K_to_F(t_k: float) -> float:
    """Convert temperature Kelvin -> Fahrenheit."""
    return t_k * 9.0 / 5.0 - 459.67


def rs_m3m3_to_scfbbl(rs_m3m3: float) -> float:
    """Convert gas-oil ratio m3/m3 -> scf/bbl."""
    return rs_m3m3 * CONVERT_M3M3_SCFBBL


def rs_scfbbl_to_m3m3(rs_m3m3: float) -> float:
    """Convert gas-oil ratio scf/bbl -> m3/m3."""
    return rs_m3m3 * CONVERT_SCFBBL_M3M3


def MPa_to_psia(p_mpa: float) -> float:
    """Convert pressure MPa -> psia."""
    return p_mpa * CONVERT_MPA_PSIA


def compressibility_1MPa_to_1psia(c_1mpa: float) -> float:
    """Convert compressibility 1/MPa -> 1/psia."""
    return c_1mpa / CONVERT_MPA_PSIA


def compressibility_1atma_to_1psia(c_1atma: float) -> float:
    """Convert compressibility 1/atma -> 1/psia."""
    return c_1atma / CONVERT_ATMA_PSI


def compressibility_1psia_to_1atma(c_1psia: float) -> float:
    """Convert compressibility 1/psia -> 1/atma."""
    return c_1psia * CONVERT_ATMA_PSI
