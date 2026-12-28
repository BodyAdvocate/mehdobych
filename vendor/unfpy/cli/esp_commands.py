"""ESP-related CLI commands."""

import json

import click


def _default_esp_db():
    """
    Build a synthetic ESPParams matching a typical mid-size pump.

    :return: ESPParams with default curves. Type: ESPParams
    """
    import numpy as np

    from unfpy.core.types import ESPParams

    db = ESPParams()
    db.freq_hz = 50.0
    db.rate_max_sm3day = 200.0
    db.rate_nom_sm3day = 125.0
    db.rate_opt_min_sm3day = 80.0
    db.rate_opt_max_sm3day = 160.0
    db.height_stage_m = 0.05
    db.d_shaft_m = 0.02
    db.rate_points = np.array([0.0, 50.0, 100.0, 125.0, 150.0, 200.0])
    db.head_points = np.array([8.0, 7.5, 6.5, 5.8, 4.5, 0.5])
    db.power_points = np.array([0.3, 0.4, 0.5, 0.55, 0.58, 0.6])
    db.eff_points = np.array([0.0, 0.35, 0.55, 0.60, 0.50, 0.0])
    return db


@click.command('esp-head')
@click.option('--q', type=float, required=True, help='Flow rate, m3/day')
@click.option('--freq', type=float, default=50.0, help='Operating frequency, Hz')
@click.option('--stages', type=int, default=100, help='Number of pump stages')
@click.option('--mu-cst', type=float, default=-1.0, help='Mixture viscosity, cSt (-1=no correction)')
@click.option('--db-json', type=str, default=None, help='ESP curve JSON file path')
def esp_head(q, freq, stages, mu_cst, db_json):
    """
    Calculate ESP head for given flow rate.

    :param q: Flow rate, m3/day. Type: float
    :param freq: Operating frequency, Hz. Type: float
    :param stages: Number of stages. Type: int
    :param mu_cst: Viscosity for correction, cSt. Type: float
    :param db_json: Path to ESP JSON database file. Type: str
    """
    from unfpy.esp.pump import ESPPump

    esp = ESPPump()
    if db_json:
        from unfpy.esp.database import EquipmentRepository

        repo = EquipmentRepository(db_json)
        pump_ids = list(repo._pumps.keys())
        if not pump_ids:
            raise click.ClickException('No pumps found in database file.')
        esp.db = repo.get_pump(pump_ids[0])
    else:
        esp.db = _default_esp_db()

    esp.freq_hz = freq
    esp.stage_num = stages

    head = esp.get_head_m(q, stages, mu_cst)
    power_W = esp.get_power_W(q, stages, mu_cst if mu_cst > 0 else 1.0)
    eff = esp.get_efficiency(q, mu_cst if mu_cst > 0 else 1.0)

    click.echo(
        json.dumps(
            {
                'q_m3day': q,
                'freq_hz': freq,
                'stages': stages,
                'head_m': round(head, 2),
                'power_kW': round(power_W / 1000.0, 3),
                'efficiency': round(eff, 4),
            },
            indent=2,
        )
    )


@click.command('esp-power')
@click.option('--q', type=float, required=True, help='Flow rate, m3/day')
@click.option('--freq', type=float, default=50.0, help='Operating frequency, Hz')
@click.option('--stages', type=int, default=100, help='Number of pump stages')
@click.option('--mu-cst', type=float, default=1.0, help='Mixture viscosity, cSt')
@click.option('--db-json', type=str, default=None, help='ESP curve JSON file path')
def esp_power(q, freq, stages, mu_cst, db_json):
    """
    Calculate ESP shaft power for given flow rate.

    :param q: Flow rate, m3/day. Type: float
    :param freq: Operating frequency, Hz. Type: float
    :param stages: Number of stages. Type: int
    :param mu_cst: Mixture viscosity, cSt. Type: float
    :param db_json: Path to ESP JSON database file. Type: str
    """
    from unfpy.esp.pump import ESPPump

    esp = ESPPump()
    if db_json:
        from unfpy.esp.database import EquipmentRepository

        repo = EquipmentRepository(db_json)
        pump_ids = list(repo._pumps.keys())
        if not pump_ids:
            raise click.ClickException('No pumps found in database file.')
        esp.db = repo.get_pump(pump_ids[0])
    else:
        esp.db = _default_esp_db()

    esp.freq_hz = freq
    esp.stage_num = stages

    power_W = esp.get_power_W(q, stages, mu_cst)
    eff = esp.get_efficiency(q, mu_cst)

    click.echo(
        json.dumps(
            {
                'q_m3day': q,
                'freq_hz': freq,
                'stages': stages,
                'power_kW': round(power_W / 1000.0, 3),
                'efficiency': round(eff, 4),
            },
            indent=2,
        )
    )


@click.command('well-esp-calc')
@click.option('--p-wf', type=float, required=True, help='Bottomhole flowing pressure, atma')
@click.option('--t-wf', type=float, default=90.0, help='Bottomhole temperature, C')
@click.option('--p-res', type=float, required=True, help='Reservoir pressure, atma')
@click.option('--q-test', type=float, required=True, help='Test liquid rate, m3/day')
@click.option('--p-test', type=float, required=True, help='Test BHP, atma')
@click.option('--gamma-oil', type=float, default=0.86)
@click.option('--gamma-gas', type=float, default=0.6)
@click.option('--rsb_m3m3', type=float, default=100.0)
@click.option('--rp_m3m3', type=float, default=100.0)
@click.option('--fw', type=float, default=0.0, help='Water cut fraction')
@click.option('--h-perf', type=float, default=1500.0, help='Perforation depth, m')
@click.option('--h-esp', type=float, default=1200.0, help='ESP depth, m')
@click.option('--d-tub', type=float, default=62.0, help='Tubing ID, mm')
@click.option('--d-cas', type=float, default=150.0, help='Casing ID, mm')
@click.option('--t-surface', type=float, default=20.0, help='Surface temperature, C')
@click.option('--freq', type=float, default=50.0, help='ESP frequency, Hz')
@click.option('--stages', type=int, default=100, help='ESP stages')
def well_esp_calc(
    p_wf,
    t_wf,
    p_res,
    q_test,
    p_test,
    gamma_oil,
    gamma_gas,
    rsb_m3m3,
    rp_m3m3,
    fw,
    h_perf,
    h_esp,
    d_tub,
    d_cas,
    t_surface,
    freq,
    stages,
):
    """
    Calculate ESP well from bottomhole flowing pressure.

    :param p_wf: Bottomhole flowing pressure, atma. Type: float
    :param t_wf: Bottomhole temperature, C. Type: float
    :param p_res: Reservoir pressure, atma. Type: float
    :param q_test: Test liquid rate, m3/day. Type: float
    :param p_test: Test BHP, atma. Type: float
    :param gamma_oil: Oil specific gravity. Type: float
    :param gamma_gas: Gas specific gravity. Type: float
    :param rsb_m3m3: GOR at bubble point, m3/m3. Type: float
    :param rp_m3m3: Producing GOR, m3/m3. Type: float
    :param fw: Water cut fraction. Type: float
    :param h_perf: Perforation depth, m. Type: float
    :param h_esp: ESP depth, m. Type: float
    :param d_tub: Tubing inner diameter, mm. Type: float
    :param d_cas: Casing inner diameter, mm. Type: float
    :param t_surface: Surface temperature, C. Type: float
    :param freq: ESP frequency, Hz. Type: float
    :param stages: Number of ESP stages. Type: int
    """
    from unfpy.well.well_esp import WellESP

    well = WellESP()
    well.fluid.gamma_oil = gamma_oil
    well.fluid.gamma_gas = gamma_gas
    well.fluid.rsb_m3m3 = rsb_m3m3
    well.fluid.rp_m3m3 = rp_m3m3
    well.fluid.fw_fr = fw

    well.ipr.p_res_atma = p_res
    well.ipr.q_test_sm3day = q_test
    well.ipr.p_test_atma = p_test

    well.esp.db = _default_esp_db()
    well.esp.stage_num = stages

    well.init_well(h_perf, h_esp, d_tub, d_cas, t_surface, t_wf)
    well.calc_from_pwf(p_wf, t_wf, esp_freq_hz=freq)

    click.echo(
        json.dumps(
            {
                'p_wf_atma': round(well.p_wf_atma, 2),
                'p_intake_atma': round(well.p_intake_atma, 2),
                'p_dis_atma': round(well.p_dis_atma, 2),
                'p_buf_atma': round(well.p_buf_atma, 2),
                'q_liq_sm3day': round(well.q_liq_sm3day, 2),
                't_intake_C': round(well.t_intake_C, 2),
                'ksep_total': round(well.ksep_total_d, 4),
                'gas_fraction_pump': round(well.gas_fraction_pump_d, 4),
            },
            indent=2,
        )
    )
