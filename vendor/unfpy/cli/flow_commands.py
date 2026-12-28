"""Flow-related CLI commands."""

import json

import click


@click.command('mf-gradient')
@click.option('--d-mm', type=float, default=62.0, help='Pipe inner diameter, mm')
@click.option('--theta-deg', type=float, default=90.0, help='Inclination from horizontal, deg')
@click.option('-p', '--pressure', type=float, required=True, help='Pressure, atma')
@click.option('-t', '--temperature', type=float, required=True, help='Temperature, C')
@click.option('--q-liq', type=float, default=100.0, help='Liquid rate, m3/day')
@click.option('--fw', type=float, default=0.0, help='Water cut fraction')
@click.option('--rp_m3m3', type=float, default=100.0, help='Producing GOR, m3/m3')
@click.option('--rsb_m3m3', type=float, default=100.0, help='GOR at bubble point, m3/m3')
@click.option('--gamma-gas', type=float, default=0.6)
@click.option('--gamma-oil', type=float, default=0.86)
@click.option('--gamma-wat', type=float, default=1.0)
@click.option(
    '--correlation', type=click.Choice(['beggs_brill', 'ansari', 'unified_tuffp', 'gray']), default='beggs_brill'
)
@click.option('--numba', 'numba_mode', type=click.Choice(['jit', 'off', 'parallel']), default='jit', help='Numba mode')
@click.option('--no-numba-cache', is_flag=True, default=False, help='Отключить кэш Numba JIT')
def mf_gradient(
    d_mm,
    theta_deg,
    pressure,
    temperature,
    q_liq,
    fw,
    rp_m3m3,
    rsb_m3m3,
    gamma_gas,
    gamma_oil,
    gamma_wat,
    correlation,
    numba_mode,
    no_numba_cache,
):
    """
    Calculate multiphase flow pressure gradient.

    :param d_mm: Pipe diameter, mm. Type: float
    :param theta_deg: Inclination from horizontal, deg. Type: float
    :param pressure: Pressure, atma. Type: float
    :param temperature: Temperature, C. Type: float
    :param q_liq: Liquid rate at standard conditions, m3/day. Type: float
    :param fw: Water cut fraction. Type: float
    :param rp_m3m3: Producing GOR, m3/m3. Type: float
    :param rsb_m3m3: GOR at bubble point, m3/m3. Type: float
    :param gamma_gas: Gas specific gravity. Type: float
    :param gamma_oil: Oil specific gravity. Type: float
    :param gamma_wat: Water specific gravity. Type: float
    :param correlation: Flow correlation name. Type: str
    :param numba_mode: Numba JIT mode ('jit', 'off', 'parallel'). Type: str
    """
    from unfpy.core.numba_utils import set_numba_cache, set_numba_mode

    if no_numba_cache:
        set_numba_cache(False)
    set_numba_mode(numba_mode)
    from unfpy.core.constants import ROUGHNESS_DEFAULT
    from unfpy.flow.gradient import AnsariStrategy, BeggsBrillStrategy, GrayStrategy, UnifiedTUFFPStrategy
    from unfpy.pvt.feed import Feed

    fluid = Feed()
    fluid.gamma_oil = gamma_oil
    fluid.gamma_gas = gamma_gas
    fluid.gamma_wat = gamma_wat
    fluid.rsb_m3m3 = rsb_m3m3
    fluid.rp_m3m3 = rp_m3m3
    fluid.fw_fr = fw
    fluid.q_liq_sm3day = q_liq
    fluid.calc(pressure, temperature)

    strategy_map = {
        'beggs_brill': BeggsBrillStrategy,
        'ansari': AnsariStrategy,
        'unified_tuffp': UnifiedTUFFPStrategy,
        'gray': GrayStrategy,
    }
    strategy = strategy_map[correlation]()

    kwargs = {
        'd_m': d_mm / 1000.0,
        'theta_deg': theta_deg,
        'eps_m': ROUGHNESS_DEFAULT,
        'ql_rcm3day': fluid.q_liq_rcm3day,
        'qg_rcm3day': fluid.q_gas_rcm3day,
        'mu_liq_cp': fluid.mu_mix_cP,
        'mu_gas_cp': fluid.mu_gas_cP,
        'sigma_l_Nm': fluid.sigma_liq_Nm,
        'rho_liq_kgm3': fluid.rho_liq_rc_kgm3,
        'rho_gas_kgm3': fluid.rho_gas_rc_kgm3,
        'p_atma': pressure,
    }
    gr = strategy.calc_gradient(**kwargs)

    click.echo(
        json.dumps(
            {
                'dp_dl_atma_m': round(gr.dp_dl, 6),
                'dp_dl_grav': round(gr.dp_dl_grav, 6),
                'dp_dl_fric': round(gr.dp_dl_fric, 6),
                'dp_dl_acc': round(gr.dp_dl_acc, 6),
                'holdup': round(gr.holdup, 4),
                'v_sl_ms': round(gr.v_sl, 4),
                'v_sg_ms': round(gr.v_sg, 4),
                'flow_pattern': gr.flow_pattern,
                'correlation': correlation,
            },
            indent=2,
        )
    )
