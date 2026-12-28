"""Choke model — Strategy pattern with Perkins and Sachdeva correlations."""

from unfpy.choke._dispatch import critical_ratio, mass_flow_kgsec, q_liq_sm3day
from unfpy.choke.choke import Choke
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
from unfpy.choke.strategies import get_choke_strategy
