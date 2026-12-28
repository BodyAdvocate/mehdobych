"""
Утилиты ввода/вывода для PVT: JSON-парсинг, фабрика create_feed, resolve-функции, encode_feed.

Все функции работают с Feed — единым объектом PVT-свойств и свойств потока.
"""

import json

from unfpy.core.enums import PVTCorrelation
from unfpy.pvt.feed import Feed

_PVT_DEFAULTS: dict[str, float] = {
    'gamma_gas': 0.8,
    'gamma_oil': 0.86,
    'gamma_wat': 1.0,
    'rsb_m3m3': 100.0,
    'pb_atma': -1.0,
    't_res_C': 80.0,
    'b_oilb_m3m3': -1.0,
    'mu_oilb_cP': -1.0,
}

FeedInput = str | dict | Feed | None

_FEED_KEYS = (
    'gamma_oil',
    'gamma_gas',
    'gamma_wat',
    'rsb_m3m3',
    'rp_m3m3',
    'pb_atma',
    't_res_C',
    'b_oilb_m3m3',
    'mu_oilb_cP',
    'pvt_correlation',
    'fw_fr',
    'q_liq_sm3day',
    'q_gas_free_sm3day',
)


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------


def create_feed(
    gamma_gas: float = 0.8,
    gamma_oil: float = 0.86,
    gamma_wat: float = 1.0,
    rsb_m3m3: float = 100.0,
    pvt_correlation: int = PVTCorrelation.STANDING,
) -> Feed:
    """
    Фабрика: создаёт Feed с заданной PVT-корреляцией.

    :param gamma_gas: Удельный вес газа (воздух=1). Type: float
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float
    :param gamma_wat: Удельный вес воды (вода=1). Type: float
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float
    :param pvt_correlation: Тип PVT-корреляции. Type: int
    :return: Объект Feed. Type: Feed
    """
    feed = Feed(
        gamma_gas=gamma_gas,
        gamma_oil=gamma_oil,
        gamma_wat=gamma_wat,
        rsb_m3m3=rsb_m3m3,
        pvt_correlation=pvt_correlation,
    )
    feed.rp_m3m3 = feed.rsb_m3m3
    return feed


# ---------------------------------------------------------------------------
# JSON parsing
# ---------------------------------------------------------------------------


def _parse_vba_json(json_str: str) -> dict:
    if not json_str or json_str == '{}' or json_str.strip() == '':
        return {}

    s = json_str.strip()
    if s.startswith('{'):
        s = s[1:]
    if s.endswith('}'):
        s = s[:-1]

    if not s:
        return {}

    result = {}
    pairs = s.split(';')

    for pair in pairs:
        pair = pair.strip()
        if not pair or ':' not in pair:
            continue

        key, value = pair.split(':', 1)
        key = key.strip()
        value = value.strip()

        if not key:
            continue

        try:
            normalized = value.replace(',', '.')
            result[key] = float(normalized)
        except ValueError:
            result[key] = value

    return result


def _parse_pvt_json(json_str: str) -> Feed:
    json_str = json_str.strip()
    try:
        data = json.loads(json_str)
    except json.JSONDecodeError:
        data = _parse_vba_json(json_str)

    pvt_corr = data.get('pvt_correlation', data.get('PVT_corr_set', PVTCorrelation.STANDING))

    feed = Feed(pvt_correlation=int(pvt_corr) if pvt_corr is not None else PVTCorrelation.STANDING)
    feed.init(
        gamma_gas=data.get('gamma_gas', _PVT_DEFAULTS['gamma_gas']),
        gamma_oil=data.get('gamma_oil', _PVT_DEFAULTS['gamma_oil']),
        gamma_wat=data.get('gamma_wat', _PVT_DEFAULTS['gamma_wat']),
        rsb_m3m3=data.get('rsb_m3m3', _PVT_DEFAULTS['rsb_m3m3']),
        pb_atma=data.get('pb_atma', _PVT_DEFAULTS['pb_atma']),
        t_res_C=data.get('t_res_C', _PVT_DEFAULTS['t_res_C']),
        b_oilb_m3m3=data.get('b_oilb_m3m3', _PVT_DEFAULTS['b_oilb_m3m3']),
        mu_oilb_cP=data.get('mu_oilb_cP', _PVT_DEFAULTS['mu_oilb_cP']),
    )

    if 'q_liq_sm3day' in data:
        feed.q_liq_sm3day = float(data['q_liq_sm3day'])
    if 'fw_perc' in data:
        feed.fw_fr = min(1.0, max(0.0, float(data['fw_perc']) / 100.0))
    elif 'fw_fr' in data:
        feed.fw_fr = min(1.0, max(0.0, float(data['fw_fr'])))
    if 'rp_m3m3' in data:
        feed.rp_m3m3 = float(data['rp_m3m3'])
    if 'q_gas_free_sm3day' in data:
        feed.q_gas_free_sm3day = float(data['q_gas_free_sm3day'])
    return feed


# ---------------------------------------------------------------------------
# Calibration & feed params
# ---------------------------------------------------------------------------


def _apply_calibration(
    feed_obj: Feed,
    pb_atma: float | None,
    t_res_C: float | None,
    b_oilb_m3m3: float | None,
    mu_oilb_cP: float | None,
    pvt_correlation: int | None = None,
) -> None:
    if pb_atma is not None:
        feed_obj.pb_atma = pb_atma
    if t_res_C is not None and t_res_C > 0:
        feed_obj.t_res_C = t_res_C
    if b_oilb_m3m3 is not None:
        feed_obj.b_oilb_m3m3 = b_oilb_m3m3
    if mu_oilb_cP is not None:
        feed_obj.mu_oilb_cP = mu_oilb_cP


def _apply_feed_params(
    feed_obj: Feed,
    q_liq_sm3day: float | None,
    fw_fr: float | None,
    rp_m3m3: float | None,
) -> None:
    if q_liq_sm3day is not None:
        feed_obj.q_liq_sm3day = q_liq_sm3day
    if fw_fr is not None:
        feed_obj.fw_fr = fw_fr
    if rp_m3m3 is not None:
        feed_obj.rp_m3m3 = rp_m3m3


# ---------------------------------------------------------------------------
# Resolve functions
# ---------------------------------------------------------------------------


def _resolve_feed_object(
    gamma_gas: float,
    gamma_oil: float,
    gamma_wat: float,
    rsb_m3m3: float,
    feed: FeedInput,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    pvt_correlation: int | None = None,
) -> Feed:
    if gamma_gas >= 0 or gamma_oil >= 0 or gamma_wat >= 0 or rsb_m3m3 >= 0:
        corr = pvt_correlation if pvt_correlation is not None else PVTCorrelation.STANDING
        feed_obj = create_feed(
            gamma_gas=gamma_gas if gamma_gas >= 0 else _PVT_DEFAULTS['gamma_gas'],
            gamma_oil=gamma_oil if gamma_oil >= 0 else _PVT_DEFAULTS['gamma_oil'],
            gamma_wat=gamma_wat if gamma_wat >= 0 else _PVT_DEFAULTS['gamma_wat'],
            rsb_m3m3=rsb_m3m3 if rsb_m3m3 >= 0 else _PVT_DEFAULTS['rsb_m3m3'],
            pvt_correlation=corr,
        )
    elif feed is not None:
        if isinstance(feed, dict):
            feed_obj = _parse_pvt_json(json.dumps(feed))
        elif isinstance(feed, str):
            feed_obj = _parse_pvt_json(feed)
        else:
            feed_obj = feed
    else:
        feed_obj = Feed()

    _apply_calibration(feed_obj, pb_atma, t_res_C, b_oilb_m3m3, mu_oilb_cP, pvt_correlation)
    return feed_obj


def _resolve_feed(
    p_atma: float,
    t_C: float,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    feed: FeedInput = None,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    q_liq_sm3day: float | None = None,
    fw_fr: float | None = None,
    rp_m3m3: float | None = None,
    q_gas_free_sm3day: float | None = None,
    pvt_correlation: int | None = None,
) -> Feed:
    feed_obj = _resolve_feed_object(
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        feed,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        pvt_correlation,
    )
    _apply_feed_params(feed_obj, q_liq_sm3day, fw_fr, rp_m3m3)
    if q_gas_free_sm3day is not None:
        feed_obj.q_gas_free_sm3day = q_gas_free_sm3day
    feed_obj.calc(p_atma, t_C)
    return feed_obj


def _resolve_feed_input(feed: FeedInput) -> Feed:
    if feed is None:
        return Feed()
    if isinstance(feed, Feed):
        return feed
    if isinstance(feed, dict):
        feed_obj = Feed()
        feed_obj.init_feed(json.dumps(feed))
        return feed_obj
    if isinstance(feed, str):
        return _parse_pvt_json(feed)
    return Feed()


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------


def _to_feed_dict(feed_obj: Feed) -> dict:
    return feed_obj.to_dict()


def encode_feed(
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pvt: str | Feed | None = None,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    pvt_correlation: int | None = None,
    fw_fr: float | None = None,
    q_liq_sm3day: float | None = None,
    q_gas_free_sm3day: float | None = None,
    rp_m3m3: float | None = None,
) -> str:
    result = dict(_PVT_DEFAULTS)

    if gamma_gas >= 0 or gamma_oil >= 0 or gamma_wat >= 0 or rsb_m3m3 >= 0:
        if gamma_gas >= 0:
            result['gamma_gas'] = gamma_gas
        if gamma_oil >= 0:
            result['gamma_oil'] = gamma_oil
        if gamma_wat >= 0:
            result['gamma_wat'] = gamma_wat
        if rsb_m3m3 >= 0:
            result['rsb_m3m3'] = rsb_m3m3
    elif pvt is not None:
        if isinstance(pvt, Feed):
            pvt_dict = pvt.to_dict()
            for key in _PVT_DEFAULTS:
                if key in pvt_dict:
                    result[key] = pvt_dict[key]
            for key in _FEED_KEYS:
                if key not in _PVT_DEFAULTS and key in pvt_dict:
                    result[key] = pvt_dict[key]
        elif isinstance(pvt, str):
            pvt_str = pvt.strip()
            try:
                data = json.loads(pvt_str)
            except json.JSONDecodeError:
                data = _parse_vba_json(pvt_str)
            for key in _PVT_DEFAULTS:
                if key in data:
                    result[key] = data[key]
            for key in _FEED_KEYS:
                if key not in _PVT_DEFAULTS and key in data:
                    result[key] = data[key]

    _source_t_res_C = result.get('t_res_C')

    _CAL_KEYS = ('pb_atma', 'b_oilb_m3m3', 'mu_oilb_cP', 't_res_C')
    for key in _CAL_KEYS:
        val = result.get(key)
        if val is not None and val <= 0:
            del result[key]
    if result.get('pb_atma', 0) <= 0:
        result.pop('t_res_C', None)

    if pb_atma is not None and pb_atma > 0:
        result['pb_atma'] = pb_atma
        if t_res_C is not None and t_res_C > 0:
            result['t_res_C'] = t_res_C
        elif _source_t_res_C is not None and _source_t_res_C > 0:
            result['t_res_C'] = _source_t_res_C
    if b_oilb_m3m3 is not None and b_oilb_m3m3 > 0:
        result['b_oilb_m3m3'] = b_oilb_m3m3
    if mu_oilb_cP is not None and mu_oilb_cP > 0:
        result['mu_oilb_cP'] = mu_oilb_cP

    if pvt_correlation is not None:
        result['pvt_correlation'] = pvt_correlation
    if fw_fr is not None:
        result['fw_fr'] = fw_fr
    if q_liq_sm3day is not None:
        result['q_liq_sm3day'] = q_liq_sm3day
    if q_gas_free_sm3day is not None:
        result['q_gas_free_sm3day'] = q_gas_free_sm3day
    if rp_m3m3 is not None:
        result['rp_m3m3'] = rp_m3m3

    return json.dumps(result, ensure_ascii=False)
