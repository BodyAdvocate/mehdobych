"""PVT-модель флюида и вспомогательные функции.

Функции модификации потока (feed): после сепарации, разделение, смешивание.
"""

import numpy as np

from unfpy.pvt.feed import Feed

# ---------------------------------------------------------------------------
# Функции модификации потока (feed)
# ---------------------------------------------------------------------------


def feed_mod_after_separation(
    feed: Feed,
    p_atma: float,
    t_C: float,
    ksep: float,
    gas_goes_into_solution: float = 1.0,
) -> Feed:
    """Модификация потока после сепарации газа.

    :param feed: Исходный поток.
    :param p_atma: Давление, атм.
    :param t_C: Температура, °C.
    :param ksep: Доля отсепарированного газа (0..1).
    :param gas_goes_into_solution: Доля газа, идущая в раствор (0..1).
    :return: Модифицированный поток.
    """
    if ksep < 0 or ksep > 1:
        return feed.clone()
    if gas_goes_into_solution < 0 or gas_goes_into_solution > 1:
        gas_goes_into_solution = 1.0

    result = feed.clone()
    result.calc(p_atma, t_C)
    rs_m3m3 = result.rs_m3m3
    rp_m3m3 = result.rp_m3m3

    rp_new_with_ksep = rp_m3m3 - (rp_m3m3 - rs_m3m3) * ksep
    rp_new = rs_m3m3 + (rp_m3m3 - rs_m3m3) * (1.0 - ksep) * gas_goes_into_solution
    result.q_gas_free_sm3day *= 1.0 - ksep

    if rp_new < result.rsb_m3m3:
        n = 10
        pb_calc = result.pb_calc_atma
        delta = (pb_calc - 1.0) / n
        rs_pts, pb_pts, bo_pts, muo_pts = [], [], [], []
        for i in range(n + 1):
            p_tab = 1.0 + delta * i
            result.calc(p_tab, t_C)
            rs_pts.append(result.rs_m3m3)
            pb_pts.append(p_tab)
            bo_pts.append(result.b_oil_m3m3)
            muo_pts.append(result.mu_oil_cP)

        result.pb_atma = float(np.interp(rp_new, rs_pts, pb_pts))
        result.b_oilb_m3m3 = float(np.interp(rp_new, rs_pts, bo_pts))
        result.mu_oilb_cP = float(np.interp(rp_new, rs_pts, muo_pts))
        result.rsb_m3m3 = rp_new

    result.rp_m3m3 = rp_new_with_ksep
    return result


def feed_mod_split(
    feed_in: Feed,
    k_sep_gas: float,
    k_sep_oil: float,
    k_sep_wat: float,
    p_atma: float,
    t_C: float,
    p_cas_atma: float = 10.0,
    gas_goes_into_solution: float = 0.0,
) -> tuple[Feed, Feed]:
    """Разделение потока на два по коэффициентам сепарации.

    :param feed_in: Входной поток.
    :param k_sep_gas: Доля отсепарированного газа.
    :param k_sep_oil: Доля нефти во второй поток.
    :param k_sep_wat: Доля воды во второй поток.
    :param p_atma: Давление, атм.
    :param t_C: Температура, °C.
    :param p_cas_atma: Давление в затрубье, атм.
    :param gas_goes_into_solution: Доля газа, идущая в раствор.
    :return: Кортеж (поток1, поток2).
    """
    feed_in.calc(p_atma, t_C)

    feed1 = feed_mod_after_separation(feed_in, p_atma, t_C, k_sep_gas, gas_goes_into_solution)
    feed2 = feed_mod_after_separation(feed1, p_cas_atma, t_C, 0.99, gas_goes_into_solution)

    qo1 = feed1.q_liq_sm3day * (1.0 - feed1.fw_fr)
    qw1 = feed1.q_liq_sm3day * feed1.fw_fr

    feed2.q_liq_sm3day = qo1 * k_sep_oil + qw1 * k_sep_wat
    if (qo1 * k_sep_oil + qw1 * k_sep_wat) > 0:
        feed2.fw_fr = qw1 * k_sep_wat / (qo1 * k_sep_oil + qw1 * k_sep_wat)

    feed1.q_liq_sm3day = qo1 * (1.0 - k_sep_oil) + qw1 * (1.0 - k_sep_wat)
    if (qo1 * (1.0 - k_sep_oil) + qw1 * (1.0 - k_sep_wat)) > 0:
        feed1.fw_fr = qw1 * (1.0 - k_sep_wat) / (qo1 * (1.0 - k_sep_oil) + qw1 * (1.0 - k_sep_wat))

    feed2.q_gas_free_sm3day = (
        feed_in.q_gas_free_sm3day
        - feed1.q_gas_free_sm3day
        + (feed_in.rp_m3m3 - feed1.rp_m3m3) * feed_in.q_liq_sm3day * (1.0 - feed_in.fw_fr)
    )

    return feed1, feed2


def feed_mod_mix(feed1: Feed, feed2: Feed) -> Feed:
    """Смешивание двух потоков в один.

    :param feed1: Первый поток.
    :param feed2: Второй поток.
    :return: Результирующий смешанный поток.
    """
    qo1 = feed1.q_liq_sm3day * (1.0 - feed1.fw_fr)
    qw1 = feed1.q_liq_sm3day * feed1.fw_fr
    qo2 = feed2.q_liq_sm3day * (1.0 - feed2.fw_fr)
    qw2 = feed2.q_liq_sm3day * feed2.fw_fr

    qg_dissolved1 = qo1 * feed1.rp_m3m3
    qg_dissolved2 = qo2 * feed2.rp_m3m3

    qo_mix = qo1 + qo2
    qw_mix = qw1 + qw2
    ql_mix = qo_mix + qw_mix
    qg_mix_dissolved = qg_dissolved1 + qg_dissolved2
    qgas_free_mix = feed1.q_gas_free_sm3day + feed2.q_gas_free_sm3day

    fo1 = qo1 / qo_mix if qo_mix > 0 else 1.0
    fw1 = qw1 / qw_mix if qw_mix > 0 else 1.0
    fg1 = qg_dissolved1 / qg_mix_dissolved if qg_mix_dissolved > 0 else 1.0

    gg_mix = feed1.gamma_gas * fg1 + feed2.gamma_gas * (1.0 - fg1)
    go_mix = feed1.gamma_oil * fo1 + feed2.gamma_oil * (1.0 - fo1)
    gw_mix = feed1.gamma_wat * fw1 + feed2.gamma_wat * (1.0 - fw1)

    gor_mix = qg_mix_dissolved / qo_mix if qo_mix > 0 else 0.0
    fw_mix_fr = qw_mix / ql_mix if ql_mix > 0 else fo1

    rsb_mix = feed1.rsb_m3m3 * fo1 + feed2.rsb_m3m3 * (1.0 - fo1)
    pb_mix = feed1.pb_atma * fo1 + feed2.pb_atma * (1.0 - fo1)
    bob_mix = feed1.b_oilb_m3m3 * fo1 + feed2.b_oilb_m3m3 * (1.0 - fo1)
    muob_mix = feed1.mu_oilb_cP * fo1 + feed2.mu_oilb_cP * (1.0 - fo1)
    tres_mix = feed1.t_res_C * fo1 + feed2.t_res_C * (1.0 - fo1)

    corr_mix = feed1.pvt_correlation if feed1.q_liq_sm3day >= feed2.q_liq_sm3day else feed2.pvt_correlation

    from unfpy.pvt.io import create_feed as _create

    out = _create(
        gamma_gas=gg_mix,
        gamma_oil=go_mix,
        gamma_wat=gw_mix,
        rsb_m3m3=rsb_mix,
        pvt_correlation=corr_mix,
    )
    out.gamma_gas = gg_mix
    out.gamma_oil = go_mix
    out.gamma_wat = gw_mix
    out.rsb_m3m3 = rsb_mix
    out.pb_atma = pb_mix if pb_mix > 0 else -1.0
    out.b_oilb_m3m3 = bob_mix if bob_mix > 0 else -1.0
    out.t_res_C = tres_mix
    out.mu_oilb_cP = muob_mix if muob_mix > 0 else -1.0
    out.q_liq_sm3day = ql_mix
    out.fw_fr = fw_mix_fr
    out.rp_m3m3 = gor_mix
    out.q_gas_free_sm3day = qgas_free_mix
    return out
