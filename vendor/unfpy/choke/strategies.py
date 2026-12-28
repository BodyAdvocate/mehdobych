"""Стратегии расчёта штуцера — Protocol + реализации.

По аналогии с flow/gradient.py: Protocol определяет интерфейс корреляции,
каждая методика — отдельный класс-стратегия.
"""

from typing import Protocol, runtime_checkable

from unfpy.choke.correlations.perkins import (
    perkins_critical_ratio,
    perkins_mass_flow_kgsec,
    perkins_q_liq_sm3day,
)
from unfpy.choke.correlations.sachdeva import (
    sachdeva_critical_ratio,
    sachdeva_mass_flow_kgsec,
    sachdeva_q_liq_sm3day,
)
from unfpy.core.enums import ChokeMethod


@runtime_checkable
class ChokeCorrelation(Protocol):
    """Protocol для корреляции расчёта штуцера."""

    def calc_mass_flow_kgsec(
        self,
        p_r: float,
        p_up_atma: float,
        t_up_C: float,
        rho_gas_kgm3: float,
        rho_oil_kgm3: float,
        rho_wat_kgm3: float,
        fm_gas: float,
        fm_oil: float,
        fm_wat: float,
        cv_gas_JkgC: float,
        cv_oil_JkgC: float,
        cv_wat_JkgC: float,
        k_gas: float,
        d_choke_m: float,
        d_pipe_m: float,
        c_discharge: float,
    ) -> tuple[float, float]:
        """
        Массовый расход и производная.

        :return: (mass_flow_kgsec, dWi_dPr)
        """
        ...

    def calc_critical_ratio(
        self,
        p_up_atma: float,
        t_up_C: float,
        rho_gas_kgm3: float,
        rho_oil_kgm3: float,
        rho_wat_kgm3: float,
        fm_gas: float,
        fm_oil: float,
        fm_wat: float,
        cv_gas_JkgC: float,
        cv_oil_JkgC: float,
        cv_wat_JkgC: float,
        k_gas: float,
        d_choke_m: float,
        d_pipe_m: float,
        c_discharge: float,
    ) -> float:
        """
        Критическое отношение давлений.

        :return: p_crit/p_up, безразмерное
        """
        ...

    def calc_q_liq_sm3day(
        self,
        p_up_atma: float,
        p_down_atma: float,
        t_up_C: float,
        rho_gas_kgm3: float,
        rho_oil_kgm3: float,
        rho_wat_kgm3: float,
        fm_gas: float,
        fm_oil: float,
        fm_wat: float,
        cv_gas_JkgC: float,
        cv_oil_JkgC: float,
        cv_wat_JkgC: float,
        k_gas: float,
        rho_oil_sc_kgm3: float,
        rho_wat_sc_kgm3: float,
        d_choke_m: float,
        d_pipe_m: float,
        c_discharge: float,
        calibr_fr: float = 1.0,
    ) -> tuple[float, float]:
        """
        Дебит жидкости через штуцер.

        :return: (q_liq_sm3day, p_crit_atma)
        """
        ...


class PerkinsStrategy:
    """Стратегия — корреляция Perkins (1993)."""

    def calc_mass_flow_kgsec(self, **kwargs) -> tuple[float, float]:
        return perkins_mass_flow_kgsec(**kwargs)

    def calc_critical_ratio(self, **kwargs) -> float:
        return perkins_critical_ratio(**kwargs)

    def calc_q_liq_sm3day(self, **kwargs) -> tuple[float, float]:
        return perkins_q_liq_sm3day(**kwargs)


class SachdevaStrategy:
    """Стратегия — корреляция Sachdeva (1984)."""

    def calc_mass_flow_kgsec(self, **kwargs) -> tuple[float, float]:
        return sachdeva_mass_flow_kgsec(**kwargs)

    def calc_critical_ratio(self, **kwargs) -> float:
        return sachdeva_critical_ratio(**kwargs)

    def calc_q_liq_sm3day(self, **kwargs) -> tuple[float, float]:
        return sachdeva_q_liq_sm3day(**kwargs)


STRATEGIES: dict[int, type] = {
    ChokeMethod.PERKINS: PerkinsStrategy,
    ChokeMethod.SACHDEVA: SachdevaStrategy,
}


def get_choke_strategy(method: int) -> ChokeCorrelation:
    """
    Вернуть экземпляр стратегии расчёта штуцера.

    :param method: ChokeMethod enum или int
    :return: экземпляр стратегии
    :raises ValueError: если метод неизвестен
    """
    cls = STRATEGIES.get(method)
    if cls is None:
        raise ValueError(f"Unknown choke method: {method}")
    return cls()
