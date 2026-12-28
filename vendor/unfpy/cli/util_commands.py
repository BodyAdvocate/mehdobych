"""Utility CLI commands for units, hydrates, IPR, pipe, and other utilities."""

import json

import click


@click.command()
@click.option('-p', '--pressure', type=float, required=True, help='Pressure, atma')
@click.option('-t', '--temperature', type=float, required=True, help='Temperature, C')
@click.option('--gamma-oil', type=float, default=0.86)
@click.option('--gamma-gas', type=float, default=0.6)
@click.option('--rsb_m3m3', type=float, default=100.0, help='GOR at bubble point, m3/m3')
@click.option('--rp_m3m3', type=float, default=100.0, help='Producing GOR, m3/m3')
@click.option('--fw', type=float, default=0.0, help='Water cut fraction')
@click.option('--q-liq', type=float, default=100.0, help='Liquid rate, m3/day')
@click.option('--length', type=float, default=1500, help='Pipe length, m')
@click.option('--diam', type=float, default=62, help='Pipe diameter, mm')
@click.option('--t-end', type=float, default=None, help='Temperature at pipe end, C')
def pipe(gamma_oil, gamma_gas, rsb_m3m3, rp_m3m3, pressure, temperature, fw, q_liq, length, diam, t_end):
    """
    Calculate pressure drop in pipe.

    :param gamma_oil: Oil specific gravity. Type: float
    :param gamma_gas: Gas specific gravity. Type: float
    :param rsb_m3m3: GOR at bubble point, m3/m3. Type: float
    :param rp_m3m3: Producing GOR, m3/m3. Type: float
    :param pressure: Inlet pressure, atma. Type: float
    :param temperature: Inlet temperature, C. Type: float
    :param fw: Water cut fraction. Type: float
    :param q_liq: Liquid rate, m3/day. Type: float
    :param length: Pipe length, m. Type: float
    :param diam: Pipe inner diameter, mm. Type: float
    :param t_end: Temperature at pipe end, C. Type: float
    """
    from unfpy.pipe.pipe import Pipe
    from unfpy.pvt.feed import Feed

    fluid = Feed()
    fluid.gamma_oil = gamma_oil
    fluid.gamma_gas = gamma_gas
    fluid.rsb_m3m3 = rsb_m3m3
    fluid.rp_m3m3 = rp_m3m3
    fluid.fw_fr = fw
    fluid.q_liq_sm3day = q_liq

    p = Pipe()
    p.fluid = fluid
    t_e = t_end if t_end is not None else temperature
    p.init_simple(length, diam, temperature, t_e)
    p.param.calc_along_coord = True
    p.param.flow_along_coord = True

    result_pt = p.calc_pipe(pressure, temperature)
    click.echo(
        json.dumps(
            {
                'p_in_atma': pressure,
                'p_out_atma': round(result_pt.p_atma, 2),
                'dp_atma': round(result_pt.p_atma - pressure, 2),
                't_in_C': temperature,
                't_out_C': round(result_pt.t_C, 2),
            },
            indent=2,
        )
    )


@click.command()
@click.option('-p', '--pressure', type=float, required=True, help='Pressure, atma')
@click.option('-t', '--temperature', type=float, required=True, help='Temperature, C')
@click.option('--gamma-gas', type=float, default=0.6)
@click.option('--method', type=click.Choice(['kareem', 'dranchuk', 'bb']), default='kareem')
def zfactor(pressure, temperature, gamma_gas, method):
    """
    Calculate gas z-factor.

    :param pressure: Pressure, atma. Type: float
    :param temperature: Temperature, C. Type: float
    :param gamma_gas: Gas specific gravity. Type: float
    :param method: Z-factor correlation name. Type: str
    """
    from unfpy.core.constants import CONVERT_ATMA_MPA, T_K_ZERO_C
    from unfpy.pvt.correlations.gas import z_gas

    t_K = temperature + T_K_ZERO_C
    p_MPa = pressure * CONVERT_ATMA_MPA
    z_cor = {'kareem': 2, 'dranchuk': 1, 'bb': 0}[method]
    z = z_gas(t_K, p_MPa, gamma_gas, z_cor)
    click.echo(json.dumps({'z_factor': round(z, 6), 'method': method}, indent=2))


@click.command()
@click.option('--p-res', type=float, required=True, help='Reservoir pressure, atma')
@click.option('--q-test', type=float, required=True, help='Test rate, m3/day')
@click.option('--p-test', type=float, required=True, help='Test pressure, atma')
@click.option('--fw', type=float, default=0.0, help='Water cut, percent')
@click.option('--p-wf', type=float, default=None, help='Calculate q at this p_wf')
@click.option('--q-liq', type=float, default=None, help='Calculate p_wf at this q')
def ipr(p_res, q_test, p_test, fw, p_wf, q_liq):
    """
    Calculate IPR (Vogel).

    :param p_res: Reservoir pressure, atma. Type: float
    :param q_test: Test liquid rate, m3/day. Type: float
    :param p_test: Test bottomhole pressure, atma. Type: float
    :param fw: Water cut, percent. Type: float
    :param p_wf: Query bottomhole pressure, atma. Type: float
    :param q_liq: Query liquid rate, m3/day. Type: float
    """
    from unfpy.reservoir.ipr import IPRVogel

    v = IPRVogel()
    v.p_res_atma = p_res
    v.q_test_sm3day = q_test
    v.p_test_atma = p_test
    v.fw_perc = fw

    result = {'p_res_atma': p_res, 'q_test_sm3day': q_test, 'p_test_atma': p_test}
    if p_wf is not None:
        result['p_wf_atma'] = p_wf
        result['q_liq_sm3day'] = round(v.calc_q_liq_sm3day(p_wf), 2)
    if q_liq is not None:
        result['q_liq_sm3day'] = q_liq
        result['p_wf_atma'] = round(v.calc_p_wf_atma(q_liq), 2)
    click.echo(json.dumps(result, indent=2))


@click.command()
@click.option('-t', '--temperature', type=float, required=True, help='Temperature, C')
@click.option('--gamma-gas', type=float, default=0.7)
def hydrate(temperature, gamma_gas):
    """
    Calculate hydrate formation pressure.

    :param temperature: Temperature, C. Type: float
    :param gamma_gas: Gas specific gravity. Type: float
    """
    from unfpy.pvt.correlations.hydrates import hydrate_p_Makogon_atma

    p = hydrate_p_Makogon_atma(temperature, gamma_gas)
    click.echo(
        json.dumps(
            {
                't_C': temperature,
                'gamma_gas': gamma_gas,
                'p_hydrate_Makogon_atma': round(p, 2),
            },
            indent=2,
        )
    )


@click.command('units-convert')
@click.option('--value', type=float, required=True, help='Value to convert')
@click.option(
    '--from-unit', type=str, required=True, help='Source unit (atma/mpa/psi/pa/c/k/f/m3day/bbl/m/mm/ft/w/kw/hp)'
)
@click.option('--to-unit', type=str, required=True, help='Target unit')
def units_convert(value, from_unit, to_unit):
    """
    Convert between engineering units.

    :param value: Numeric value to convert. Type: float
    :param from_unit: Source unit string. Type: str
    :param to_unit: Target unit string. Type: str
    """
    from unfpy.core import units as u

    fu = from_unit.lower().replace('/', '').replace('day', 'day')
    tu = to_unit.lower().replace('/', '').replace('day', 'day')

    conversions = {
        ('atma', 'mpa'): lambda v: u.atma_to_MPa(v),
        ('mpa', 'atma'): lambda v: u.MPa_to_atma(v),
        ('atma', 'psi'): lambda v: u.atma_to_psi(v),
        ('psi', 'atma'): lambda v: u.psi_to_atma(v),
        ('atma', 'pa'): lambda v: u.atma_to_Pa(v),
        ('pa', 'atma'): lambda v: u.Pa_to_atma(v),
        ('mpa', 'psi'): lambda v: u.atma_to_psi(u.MPa_to_atma(v)),
        ('psi', 'mpa'): lambda v: u.atma_to_MPa(u.psi_to_atma(v)),
        ('c', 'k'): lambda v: u.C_to_K(v),
        ('k', 'c'): lambda v: u.K_to_C(v),
        ('c', 'f'): lambda v: u.C_to_F(v),
        ('f', 'c'): lambda v: u.F_to_C(v),
        ('k', 'f'): lambda v: u.C_to_F(u.K_to_C(v)),
        ('f', 'k'): lambda v: u.C_to_K(u.F_to_C(v)),
        ('m3day', 'bbl'): lambda v: u.m3day_to_bbl(v),
        ('bbl', 'm3day'): lambda v: u.bbl_to_m3day(v),
        ('m', 'mm'): lambda v: u.m_to_mm(v),
        ('mm', 'm'): lambda v: u.mm_to_m(v),
        ('m', 'ft'): lambda v: u.m_to_ft(v),
        ('ft', 'm'): lambda v: u.ft_to_m(v),
        ('mm', 'ft'): lambda v: u.m_to_ft(u.mm_to_m(v)),
        ('ft', 'mm'): lambda v: u.m_to_mm(u.ft_to_m(v)),
        ('w', 'hp'): lambda v: u.W_to_hp(v),
        ('hp', 'w'): lambda v: u.hp_to_W(v),
        ('kw', 'hp'): lambda v: u.W_to_hp(v * 1000.0),
        ('hp', 'kw'): lambda v: u.hp_to_W(v) / 1000.0,
        ('w', 'kw'): lambda v: v / 1000.0,
        ('kw', 'w'): lambda v: v * 1000.0,
    }

    if fu == tu:
        converted = value
    elif (fu, tu) in conversions:
        converted = conversions[(fu, tu)](value)
    else:
        raise click.ClickException(
            f'Unsupported conversion: {from_unit} -> {to_unit}. '
            f'Supported units: atma, mpa, psi, pa, c, k, f, m3day, bbl, m, mm, ft, w, kw, hp'
        )

    click.echo(
        json.dumps(
            {
                'value': value,
                'from_unit': from_unit,
                'to_unit': to_unit,
                'converted': round(converted, 6),
            },
            indent=2,
        )
    )


@click.command('hydrate-temp')
@click.option('-p', '--pressure', type=float, required=True, help='Pressure, atma')
@click.option('--gamma-gas', type=float, default=0.7, help='Gas specific gravity')
@click.option(
    '--method',
    type=click.Choice(['moitee', 'sun', 'makogon']),
    default='moitee',
    help='Hydrate temperature correlation',
)
def hydrate_temp(pressure, gamma_gas, method):
    """
    Calculate hydrate formation temperature at given pressure.

    :param pressure: Pressure, atma. Type: float
    :param gamma_gas: Gas specific gravity. Type: float
    :param method: Correlation name. Type: str
    """
    from unfpy.pvt.correlations.hydrates import hydrate_p_Makogon_atma, hydrate_t_Moitee_C, hydrate_t_Sun_C

    if method == 'moitee':
        t_C = hydrate_t_Moitee_C(pressure, gamma_gas)
    elif method == 'sun':
        t_C = hydrate_t_Sun_C(pressure, gamma_gas)
    else:
        from typing import cast

        from scipy.optimize import brentq

        try:
            t_C = cast(float, brentq(lambda t: hydrate_p_Makogon_atma(t, gamma_gas) - pressure, -20.0, 40.0))
        except ValueError as err:
            raise click.ClickException('Cannot find hydrate temperature for given P with Makogon.') from err

    click.echo(
        json.dumps(
            {
                'p_atma': pressure,
                'gamma_gas': gamma_gas,
                't_hydrate_C': round(t_C, 2),
                'method': method,
            },
            indent=2,
        )
    )
