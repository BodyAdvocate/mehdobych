"""PVT-related CLI commands."""

import json

import click


@click.command()
@click.option('--gamma-oil', type=float, default=0.86)
@click.option('--gamma-gas', type=float, default=0.6)
@click.option('--gamma-wat', type=float, default=1.0)
@click.option('--rsb_m3m3', type=float, default=100.0, help='GOR at bubble point, m3/m3')
@click.option('--rp_m3m3', type=float, default=100.0, help='Producing GOR, m3/m3')
@click.option('-p', '--pressure', type=float, required=True, help='Pressure, atma')
@click.option('-t', '--temperature', type=float, required=True, help='Temperature, C')
@click.option('--fw', type=float, default=0.0, help='Water cut fraction')
@click.option('--q-liq', type=float, default=100.0, help='Liquid rate, m3/day')
@click.option('--correlation', type=click.Choice(['standing', 'mccain']), default='standing')
@click.option('--numba', 'numba_mode', type=click.Choice(['jit', 'off', 'parallel']), default='jit', help='Numba mode')
@click.option('--no-numba-cache', is_flag=True, default=False, help='Отключить кэш Numba JIT')
def pvt(
    gamma_oil,
    gamma_gas,
    gamma_wat,
    rsb_m3m3,
    rp_m3m3,
    pressure,
    temperature,
    fw,
    q_liq,
    correlation,
    numba_mode,
    no_numba_cache,
):
    """
    Calculate PVT properties at given P and T.

    :param gamma_oil: Oil specific gravity. Type: float
    :param gamma_gas: Gas specific gravity. Type: float
    :param gamma_wat: Water specific gravity. Type: float
    :param rsb_m3m3: GOR at bubble point, m3/m3. Type: float
    :param rp_m3m3: Producing GOR, m3/m3. Type: float
    :param pressure: Pressure, atma. Type: float
    :param temperature: Temperature, C. Type: float
    :param fw: Water cut fraction. Type: float
    :param q_liq: Liquid rate, m3/day. Type: float
    :param correlation: PVT correlation name. Type: str
    :param numba_mode: Numba JIT mode ('jit', 'off', 'parallel'). Type: str
    """
    from unfpy.core.numba_utils import set_numba_cache, set_numba_mode

    if no_numba_cache:
        set_numba_cache(False)
    set_numba_mode(numba_mode)
    from unfpy.core.enums import PVTCorrelation
    from unfpy.pvt.feed import Feed

    fluid = Feed()
    fluid.gamma_oil = gamma_oil
    fluid.gamma_gas = gamma_gas
    fluid.gamma_wat = gamma_wat
    fluid.rsb_m3m3 = rsb_m3m3
    fluid.rp_m3m3 = rp_m3m3
    fluid.fw_fr = fw
    fluid.q_liq_sm3day = q_liq
    if correlation == 'mccain':
        fluid.pvt_correlation = PVTCorrelation.MCCAIN

    fluid.calc(pressure, temperature)

    result = {
        'p_atma': pressure,
        't_C': temperature,
        'rs_m3m3': round(fluid.rs_m3m3, 4),
        'b_oil_m3m3': round(fluid.b_oil_m3m3, 4),
        'b_gas_m3m3': round(fluid.b_gas_m3m3, 6),
        'b_wat_m3m3': round(fluid.b_wat_m3m3, 4),
        'mu_oil_cP': round(fluid.mu_oil_cP, 4),
        'mu_gas_cP': round(fluid.mu_gas_cP, 6),
        'mu_wat_cP': round(fluid.mu_wat_cP, 4),
        'rho_oil_kgm3': round(fluid.rho_oil_rc_kgm3, 2),
        'rho_gas_kgm3': round(fluid.rho_gas_rc_kgm3, 2),
        'rho_wat_kgm3': round(fluid.rho_wat_rc_kgm3, 2),
        'pb_atma': round(fluid.pb_calc_atma, 2),
        'gas_fraction': round(fluid.gas_fraction_d, 4),
    }
    click.echo(json.dumps(result, indent=2))


@click.command('pvt-pb')
@click.option('--gamma-gas', type=float, default=0.6, help='Gas specific gravity')
@click.option('--gamma-oil', type=float, default=0.86, help='Oil specific gravity')
@click.option('--rsb_m3m3', type=float, required=True, help='GOR at bubble point, m3/m3')
@click.option('-t', '--temperature', type=float, required=True, help='Temperature, C')
@click.option('--correlation', type=click.Choice(['standing', 'mccain']), default='standing')
def pvt_pb(gamma_gas, gamma_oil, rsb_m3m3, temperature, correlation):
    """
    Calculate bubble point pressure.

    :param gamma_gas: Gas specific gravity. Type: float
    :param gamma_oil: Oil specific gravity. Type: float
    :param rsb_m3m3: GOR at bubble point, m3/m3. Type: float
    :param temperature: Temperature, C. Type: float
    :param correlation: Correlation name. Type: str
    """
    from unfpy.core.constants import CONVERT_MPA_ATMA, T_K_ZERO_C

    t_K = temperature + T_K_ZERO_C
    if correlation == 'standing':
        from unfpy.pvt.correlations.oil import pb_Standing_MPa

        pb_MPa = pb_Standing_MPa(rsb_m3m3, gamma_gas, t_K, gamma_oil)
    else:
        from unfpy.pvt.correlations.oil_mccain import pb_Valko_McCain_MPa

        pb_MPa = pb_Valko_McCain_MPa(rsb_m3m3, gamma_gas, t_K, gamma_oil)

    click.echo(
        json.dumps(
            {
                'pb_atma': round(pb_MPa * CONVERT_MPA_ATMA, 2),
                'pb_MPa': round(pb_MPa, 4),
                'correlation': correlation,
            },
            indent=2,
        )
    )


@click.command('pvt-rs_m3m3')
@click.option('--gamma-gas', type=float, default=0.6)
@click.option('--gamma-oil', type=float, default=0.86)
@click.option('--rsb_m3m3', type=float, default=100.0, help='GOR at bubble point, m3/m3')
@click.option('-p', '--pressure', type=float, required=True, help='Pressure, atma')
@click.option('-t', '--temperature', type=float, required=True, help='Temperature, C')
@click.option('--correlation', type=click.Choice(['standing', 'mccain']), default='standing')
def pvt_rs(gamma_gas, gamma_oil, rsb_m3m3, pressure, temperature, correlation):
    """
    Calculate solution gas-oil ratio at given P, T.

    :param gamma_gas: Gas specific gravity. Type: float
    :param gamma_oil: Oil specific gravity. Type: float
    :param rsb_m3m3: GOR at bubble point, m3/m3. Type: float
    :param pressure: Pressure, atma. Type: float
    :param temperature: Temperature, C. Type: float
    :param correlation: Correlation name. Type: str
    """
    from unfpy.core.enums import PVTCorrelation
    from unfpy.pvt.feed import Feed

    fluid = Feed()
    fluid.gamma_gas = gamma_gas
    fluid.gamma_oil = gamma_oil
    fluid.rsb_m3m3 = rsb_m3m3
    if correlation == 'mccain':
        fluid.pvt_correlation = PVTCorrelation.MCCAIN
    fluid.calc(pressure, temperature)

    click.echo(
        json.dumps(
            {
                'p_atma': pressure,
                't_C': temperature,
                'rs_m3m3': round(fluid.rs_m3m3, 4),
                'pb_atma': round(fluid.pb_calc_atma, 2),
            },
            indent=2,
        )
    )


@click.command('pvt-z')
@click.option('--gamma-gas', type=float, default=0.6)
@click.option('-p', '--pressure', type=float, required=True, help='Pressure, atma')
@click.option('-t', '--temperature', type=float, required=True, help='Temperature, C')
@click.option('--method', type=click.Choice(['kareem', 'dranchuk', 'bb']), default='kareem')
def pvt_z(gamma_gas, pressure, temperature, method):
    """
    Calculate gas z-factor (alias with extended output).

    :param gamma_gas: Gas specific gravity. Type: float
    :param pressure: Pressure, atma. Type: float
    :param temperature: Temperature, C. Type: float
    :param method: Z-factor correlation. Type: str
    """
    from unfpy.core.constants import CONVERT_ATMA_MPA, T_K_ZERO_C
    from unfpy.pvt.correlations.gas import b_gas_m3m3, z_gas

    t_K = temperature + T_K_ZERO_C
    p_MPa = pressure * CONVERT_ATMA_MPA
    z_cor = {'kareem': 2, 'dranchuk': 1, 'bb': 0}[method]
    z = z_gas(t_K, p_MPa, gamma_gas, z_cor)
    b_gas_m3m3 = b_gas_m3m3(t_K, p_MPa, z)

    click.echo(
        json.dumps(
            {
                'z_factor': round(z, 6),
                'b_gas_m3m3': round(b_gas_m3m3, 6),
                'method': method,
            },
            indent=2,
        )
    )
