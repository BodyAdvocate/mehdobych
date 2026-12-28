"""PVT и Feed API-функции — расчёт свойств флюидов и потока.

Функции с префиксом ``pvt_`` позволяют рассчитывать PVT-свойства
(газосодержание, объёмные коэффициенты, вязкости, плотности, z-фактор и др.)
по давлению и температуре без явного создания объекта Feed.

Функции с префиксом ``feed_`` позволяют рассчитывать свойства потока
(плотность смеси, вязкость, расходы, массовые доли, доля газа и др.)
и модифицировать поток (сепарация, разделение, смешивание).

Порядок аргументов pvt_*:

1. Давление и температура (p_atma, t_C) — обязательные расчётные условия.
   Для pvt_pb_atma вместо p_atma указывается rsb_m3m3.
   Для pvt_rs_at_pb_m3m3 вместо p_atma указывается pb_atma.
2. pvt — объект Feed или JSON-строка с параметрами флюида.
3. Параметры флюида (gamma_gas, gamma_oil, gamma_wat, rsb_m3m3).
4. Калибровочные параметры (pb_atma, t_res_C, b_oilb_m3m3, mu_oilb_cP).
5. pvt_correlation — тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия).

Порядок аргументов feed_*:

1. Давление и температура (p_atma, t_C).
2. feed — объект Feed, JSON-строка или словарь с параметрами флюида.
3. Параметры флюида (gamma_gas, gamma_oil, gamma_wat, rsb_m3m3).
4. Калибровочные параметры (pb_atma, t_res_C, b_oilb_m3m3, mu_oilb_cP).
5. Параметры потока (q_liq_sm3day, fw_fr, rp_m3m3, q_gas_free_sm3day).
6. pvt_correlation — тип PVT-корреляции.

Приоритет инициализации флюида:

1. Если заданы положительные gamma_gas, gamma_oil, gamma_wat, rsb_m3m3
   — создаётся новый Feed с этими параметрами (приоритетный способ).
2. Иначе если задан pvt/feed — используется он: JSON-строка парсится,
   объект Feed используется напрямую.
3. Иначе — флюид инициализируется значениями по умолчанию.
"""

from __future__ import annotations

import json
from typing import cast

import numpy as np

from unfpy.pvt.feed import Feed
from unfpy.pvt.io import (
    FeedInput,
    _resolve_feed,
    _resolve_feed_input,
    _resolve_feed_object,
    _to_feed_dict,
    encode_feed,  # noqa: F401 — re-exported
)
from unfpy.pvt.model import (
    feed_mod_after_separation,
    feed_mod_mix,
    feed_mod_split,
)

# ---------------------------------------------------------------------------
# Базовые PVT-функции (12)
# ---------------------------------------------------------------------------


@np.vectorize
def pvt_rs_m3m3(
    p_atma: float,
    t_C: float,
    pvt: str | Feed | None = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    pvt_correlation: int | None = None,
):
    """
    Рассчитать газосодержание (газовый фактор) rs для заданных давления и температуры.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param pvt: Объект Feed или JSON-строка с параметрами флюида. Type: Union[str, Feed]. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1 (не задан)
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1 (не задан)
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1 (не задан)
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float. Default: -1 (не задан)
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None (не задано)
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None (не задано)
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Газосодержание rs, м3/м3. Type: float
    """
    pvt_obj = _resolve_feed_object(
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        pvt,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        pvt_correlation,
    )
    pvt_obj.calc(p_atma, t_C, apply_rp_limit=False)
    return pvt_obj.rs_m3m3


@np.vectorize
def pvt_b_oil_m3m3(
    p_atma: float,
    t_C: float,
    pvt: str | Feed | None = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    pvt_correlation: int | None = None,
):
    """
    Рассчитать объёмный коэффициент нефти для заданных давления и температуры.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param pvt: Объект Feed или JSON-строка с параметрами флюида. Type: Union[str, Feed]. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1 (не задан)
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1 (не задан)
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1 (не задан)
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float. Default: -1 (не задан)
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None (не задано)
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None (не задано)
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Объёмный коэффициент нефти, м3/м3. Type: float
    """
    pvt_obj = _resolve_feed_object(
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        pvt,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        pvt_correlation,
    )
    pvt_obj.calc(p_atma, t_C, apply_rp_limit=False)
    return pvt_obj.b_oil_m3m3


@np.vectorize
def pvt_mu_oil_cP(
    p_atma: float,
    t_C: float,
    pvt: str | Feed | None = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    pvt_correlation: int | None = None,
):
    """
    Рассчитать вязкость нефти для заданных давления и температуры.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param pvt: Объект Feed или JSON-строка с параметрами флюида. Type: Union[str, Feed]. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1 (не задан)
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1 (не задан)
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1 (не задан)
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float. Default: -1 (не задан)
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None (не задано)
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None (не задано)
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Вязкость нефти, сП. Type: float
    """
    pvt_obj = _resolve_feed_object(
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        pvt,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        pvt_correlation,
    )
    pvt_obj.calc(p_atma, t_C, apply_rp_limit=False)
    return pvt_obj.mu_oil_cP


@np.vectorize
def pvt_pb_atma(
    rsb_m3m3: float,
    t_C: float,
    pvt: str | Feed | None = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    pvt_correlation: int | None = None,
):
    """
    Рассчитать давление насыщения (bubble point) для заданного газосодержания и температуры.

    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float
    :param t_C: Температура, °C. Type: float
    :param pvt: Объект Feed или JSON-строка с параметрами флюида. Type: Union[str, Feed]. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1 (не задан)
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1 (не задан)
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1 (не задан)
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None (не задано)
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None (не задано)
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Давление насыщения, атм. Type: float
    """
    pvt_obj = _resolve_feed_object(
        gamma_gas,
        gamma_oil,
        gamma_wat,
        -1,  # rsb_m3m3 не участвует в приоритетах — устанавливается ниже
        pvt,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        pvt_correlation,
    )
    pvt_obj.rsb_m3m3 = rsb_m3m3
    pvt_obj.rp_m3m3 = rsb_m3m3
    pvt_obj.calc(1.0, t_C)
    return pvt_obj.pb_calc_atma


@np.vectorize
def pvt_b_gas_m3m3(
    p_atma: float,
    t_C: float,
    pvt: str | Feed | None = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    pvt_correlation: int | None = None,
):
    """
    Рассчитать объёмный коэффициент газа для заданных давления и температуры.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param pvt: Объект Feed или JSON-строка с параметрами флюида. Type: Union[str, Feed]. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1 (не задан)
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1 (не задан)
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1 (не задан)
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float. Default: -1 (не задан)
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None (не задано)
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None (не задано)
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Объёмный коэффициент газа, м3/м3. Type: float
    """
    pvt_obj = _resolve_feed_object(
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        pvt,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        pvt_correlation,
    )
    pvt_obj.calc(p_atma, t_C, apply_rp_limit=False)
    return pvt_obj.b_gas_m3m3


@np.vectorize
def pvt_b_wat_m3m3(
    p_atma: float,
    t_C: float,
    pvt: str | Feed | None = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    pvt_correlation: int | None = None,
):
    """
    Рассчитать объёмный коэффициент воды для заданных давления и температуры.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param pvt: Объект Feed или JSON-строка с параметрами флюида. Type: Union[str, Feed]. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1 (не задан)
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1 (не задан)
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1 (не задан)
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float. Default: -1 (не задан)
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None (не задано)
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None (не задано)
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Объёмный коэффициент воды, м3/м3. Type: float
    """
    pvt_obj = _resolve_feed_object(
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        pvt,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        pvt_correlation,
    )
    pvt_obj.calc(p_atma, t_C, apply_rp_limit=False)
    return pvt_obj.b_wat_m3m3


@np.vectorize
def pvt_mu_gas_cP(
    p_atma: float,
    t_C: float,
    pvt: str | Feed | None = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    pvt_correlation: int | None = None,
):
    """
    Рассчитать вязкость газа для заданных давления и температуры.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param pvt: Объект Feed или JSON-строка с параметрами флюида. Type: Union[str, Feed]. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1 (не задан)
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1 (не задан)
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1 (не задан)
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float. Default: -1 (не задан)
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None (не задано)
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None (не задано)
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Вязкость газа, сП. Type: float
    """
    pvt_obj = _resolve_feed_object(
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        pvt,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        pvt_correlation,
    )
    pvt_obj.calc(p_atma, t_C, apply_rp_limit=False)
    return pvt_obj.mu_gas_cP


@np.vectorize
def pvt_mu_wat_cP(
    p_atma: float,
    t_C: float,
    pvt: str | Feed | None = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    pvt_correlation: int | None = None,
):
    """
    Рассчитать вязкость воды для заданных давления и температуры.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param pvt: Объект Feed или JSON-строка с параметрами флюида. Type: Union[str, Feed]. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1 (не задан)
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1 (не задан)
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1 (не задан)
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float. Default: -1 (не задан)
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None (не задано)
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None (не задано)
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Вязкость воды, сП. Type: float
    """
    pvt_obj = _resolve_feed_object(
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        pvt,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        pvt_correlation,
    )
    pvt_obj.calc(p_atma, t_C, apply_rp_limit=False)
    return pvt_obj.mu_wat_cP


@np.vectorize
def pvt_z(
    p_atma: float,
    t_C: float,
    pvt: str | Feed | None = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    pvt_correlation: int | None = None,
):
    """
    Рассчитать z-фактор газа для заданных давления и температуры.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param pvt: Объект Feed или JSON-строка с параметрами флюида. Type: Union[str, Feed]. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1 (не задан)
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1 (не задан)
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1 (не задан)
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float. Default: -1 (не задан)
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None (не задано)
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None (не задано)
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Z-фактор газа, безразмерный. Type: float
    """
    pvt_obj = _resolve_feed_object(
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        pvt,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        pvt_correlation,
    )
    pvt_obj.calc(p_atma, t_C, apply_rp_limit=False)
    return pvt_obj.z


@np.vectorize
def pvt_rho_oil_kgm3(
    p_atma: float,
    t_C: float,
    pvt: str | Feed | None = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    pvt_correlation: int | None = None,
):
    """
    Рассчитать плотность нефти в пластовых условиях для заданных давления и температуры.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param pvt: Объект Feed или JSON-строка с параметрами флюида. Type: Union[str, Feed]. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1 (не задан)
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1 (не задан)
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1 (не задан)
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float. Default: -1 (не задан)
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None (не задано)
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None (не задано)
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Плотность нефти в пластовых условиях, кг/м3. Type: float
    """
    pvt_obj = _resolve_feed_object(
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        pvt,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        pvt_correlation,
    )
    pvt_obj.calc(p_atma, t_C, apply_rp_limit=False)
    return pvt_obj.rho_oil_rc_kgm3


@np.vectorize
def pvt_rho_gas_kgm3(
    p_atma: float,
    t_C: float,
    pvt: str | Feed | None = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    pvt_correlation: int | None = None,
):
    """
    Рассчитать плотность газа в пластовых условиях для заданных давления и температуры.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param pvt: Объект Feed или JSON-строка с параметрами флюида. Type: Union[str, Feed]. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1 (не задан)
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1 (не задан)
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1 (не задан)
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float. Default: -1 (не задан)
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None (не задано)
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None (не задано)
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Плотность газа в пластовых условиях, кг/м3. Type: float
    """
    pvt_obj = _resolve_feed_object(
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        pvt,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        pvt_correlation,
    )
    pvt_obj.calc(p_atma, t_C, apply_rp_limit=False)
    return pvt_obj.rho_gas_rc_kgm3


@np.vectorize
def pvt_rho_wat_kgm3(
    p_atma: float,
    t_C: float,
    pvt: str | Feed | None = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    pvt_correlation: int | None = None,
):
    """
    Рассчитать плотность воды в пластовых условиях для заданных давления и температуры.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param pvt: Объект Feed или JSON-строка с параметрами флюида. Type: Union[str, Feed]. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1 (не задан)
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1 (не задан)
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1 (не задан)
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float. Default: -1 (не задан)
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None (не задано)
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None (не задано)
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Плотность воды в пластовых условиях, кг/м3. Type: float
    """
    pvt_obj = _resolve_feed_object(
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        pvt,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        pvt_correlation,
    )
    pvt_obj.calc(p_atma, t_C, apply_rp_limit=False)
    return pvt_obj.rho_wat_rc_kgm3


# ---------------------------------------------------------------------------
# Расширенные PVT-функции (14)
# ---------------------------------------------------------------------------


@np.vectorize
def pvt_rs_at_pb_m3m3(
    pb_atma: float,
    t_C: float,
    pvt: str | Feed | None = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    pvt_correlation: int | None = None,
):
    """
    Обратная функция к ``pvt_pb_atma``: по давлению насыщения найти газосодержание.

    Находит такое значение rsb, при котором ``pvt_pb_atma(rsb, t_C) = pb_atma``.
    Переданное значение ``rsb_m3m3`` игнорируется.

    :param pb_atma: Давление насыщения, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param pvt: Объект Feed или JSON-строка с параметрами флюида. Type: Union[str, Feed]. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1 (не задан)
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1 (не задан)
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1 (не задан)
    :param rsb_m3m3: Игнорируется. Type: float. Default: -1
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Газосодержание rsb, м3/м3. Type: float
    """
    pvt_obj = _resolve_feed_object(
        gamma_gas,
        gamma_oil,
        gamma_wat,
        -1,
        pvt,
        None,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        pvt_correlation,
    )
    return pvt_obj.calc_rsb_from_pb_m3m3(pb_atma, t_C)


# Обратная совместимость
pvt_rsb_m3m3 = pvt_rs_at_pb_m3m3


@np.vectorize
def pvt_compressibility_oil_1atm(
    p_atma: float,
    t_C: float,
    pvt: str | Feed | None = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    pvt_correlation: int | None = None,
):
    """
    Рассчитать сжимаемость нефти для заданных давления и температуры.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param pvt: Объект Feed или JSON-строка с параметрами флюида. Type: Union[str, Feed]. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1 (не задан)
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1 (не задан)
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1 (не задан)
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float. Default: -1 (не задан)
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None (не задано)
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None (не задано)
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Сжимаемость нефти, 1/атм. Type: float
    """
    pvt_obj = _resolve_feed_object(
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        pvt,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        pvt_correlation,
    )
    pvt_obj.calc(p_atma, t_C, apply_rp_limit=False)
    return pvt_obj.compressibility_oil_1atma


@np.vectorize
def pvt_salinity_ppm(
    p_atma: float,
    t_C: float,
    pvt: str | Feed | None = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    pvt_correlation: int | None = None,
):
    """
    Рассчитать солёность воды по удельному весу воды (gamma_wat).

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param pvt: Объект Feed или JSON-строка с параметрами флюида. Type: Union[str, Feed]. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1 (не задан)
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1 (не задан)
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1 (не задан)
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float. Default: -1 (не задан)
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None (не задано)
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None (не задано)
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Солёность воды, ppm. Type: float
    """
    pvt_obj = _resolve_feed_object(
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        pvt,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        pvt_correlation,
    )
    pvt_obj.calc(p_atma, t_C, apply_rp_limit=False)
    return pvt_obj.sal_ppm


@np.vectorize
def pvt_st_oilgas_Nm(
    p_atma: float,
    t_C: float,
    pvt: str | Feed | None = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    pvt_correlation: int | None = None,
):
    """
    Поверхностное натяжение на границе нефть/газ.

    Рассчитывается по корреляции Baker & Swerdloff.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param pvt: Объект Feed или JSON-строка с параметрами флюида. Type: Union[str, Feed]. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1 (не задан)
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1 (не задан)
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1 (не задан)
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float. Default: -1 (не задан)
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None (не задано)
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None (не задано)
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Поверхностное натяжение нефть/газ, Н/м. Type: float
    """
    pvt_obj = _resolve_feed_object(
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        pvt,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        pvt_correlation,
    )
    pvt_obj.calc(p_atma, t_C, apply_rp_limit=False)
    return pvt_obj.sigma_oil_gas_Nm


@np.vectorize
def pvt_st_watgas_Nm(
    p_atma: float,
    t_C: float,
    pvt: str | Feed | None = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    pvt_correlation: int | None = None,
):
    """
    Поверхностное натяжение на границе вода/газ.

    Рассчитывается по корреляции.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param pvt: Объект Feed или JSON-строка с параметрами флюида. Type: Union[str, Feed]. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1 (не задан)
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1 (не задан)
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1 (не задан)
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float. Default: -1 (не задан)
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None (не задано)
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None (не задано)
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Поверхностное натяжение вода/газ, Н/м. Type: float
    """
    pvt_obj = _resolve_feed_object(
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        pvt,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        pvt_correlation,
    )
    pvt_obj.calc(p_atma, t_C, apply_rp_limit=False)
    return pvt_obj.sigma_wat_gas_Nm


@np.vectorize
def pvt_cp_oil_jkgc(
    p_atma: float,
    t_C: float,
    pvt: str | Feed | None = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    pvt_correlation: int | None = None,
):
    """
    Изобарная теплоёмкость нефти.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param pvt: Объект Feed или JSON-строка с параметрами флюида. Type: Union[str, Feed]. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1 (не задан)
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1 (не задан)
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1 (не задан)
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float. Default: -1 (не задан)
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None (не задано)
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None (не задано)
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Теплоёмкость нефти Cp, Дж/(кг·°C). Type: float
    """
    pvt_obj = _resolve_feed_object(
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        pvt,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        pvt_correlation,
    )
    pvt_obj.calc(p_atma, t_C, apply_rp_limit=False)
    return pvt_obj.cp_oil_JkgC


@np.vectorize
def pvt_cv_gas_jkgc(
    p_atma: float,
    t_C: float,
    pvt: str | Feed | None = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    pvt_correlation: int | None = None,
):
    """
    Изохорная теплоёмкость газа.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param pvt: Объект Feed или JSON-строка с параметрами флюида. Type: Union[str, Feed]. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1 (не задан)
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1 (не задан)
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1 (не задан)
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float. Default: -1 (не задан)
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None (не задано)
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None (не задано)
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Изохорная теплоёмкость газа Cv, Дж/(кг·°C). Type: float
    """
    pvt_obj = _resolve_feed_object(
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        pvt,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        pvt_correlation,
    )
    pvt_obj.calc(p_atma, t_C, apply_rp_limit=False)
    return pvt_obj.cv_gas_JkgC


@np.vectorize
def pvt_cp_gas_jkgc(
    p_atma: float,
    t_C: float,
    pvt: str | Feed | None = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    pvt_correlation: int | None = None,
):
    """
    Изохорная теплоёмкость газа.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param pvt: Объект Feed или JSON-строка с параметрами флюида. Type: Union[str, Feed]. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1 (не задан)
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1 (не задан)
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1 (не задан)
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float. Default: -1 (не задан)
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None (не задано)
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None (не задано)
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Изохорная теплоёмкость газа Cv, Дж/(кг·°C). Type: float
    """
    pvt_obj = _resolve_feed_object(
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        pvt,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        pvt_correlation,
    )
    pvt_obj.calc(p_atma, t_C, apply_rp_limit=False)
    return pvt_obj.cp_gas_JkgC


@np.vectorize
def pvt_cp_wat_jkgc(
    p_atma: float,
    t_C: float,
    pvt: str | Feed | None = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    pvt_correlation: int | None = None,
):
    """
    Изобарная теплоёмкость воды.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param pvt: Объект Feed или JSON-строка с параметрами флюида. Type: Union[str, Feed]. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1 (не задан)
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1 (не задан)
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1 (не задан)
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float. Default: -1 (не задан)
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None (не задано)
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None (не задано)
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Теплоёмкость воды Cp, Дж/(кг·°C). Type: float
    """
    pvt_obj = _resolve_feed_object(
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        pvt,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        pvt_correlation,
    )
    pvt_obj.calc(p_atma, t_C, apply_rp_limit=False)
    return pvt_obj.cp_wat_JkgC


@np.vectorize
def pvt_compressibility_wat_1atm(
    p_atma: float,
    t_C: float,
    pvt: str | Feed | None = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    pvt_correlation: int | None = None,
):
    """
    Рассчитать сжимаемость воды для заданных давления и температуры.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param pvt: Объект Feed или JSON-строка с параметрами флюида. Type: Union[str, Feed]. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1 (не задан)
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1 (не задан)
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1 (не задан)
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float. Default: -1 (не задан)
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None (не задано)
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None (не задано)
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Сжимаемость воды, 1/атм. Type: float
    """
    pvt_obj = _resolve_feed_object(
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        pvt,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        pvt_correlation,
    )
    pvt_obj.calc(p_atma, t_C, apply_rp_limit=False)
    return pvt_obj.compressibility_wat_1atma


@np.vectorize
def pvt_compressibility_gas_1atm(
    p_atma: float,
    t_C: float,
    pvt: str | Feed | None = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    pvt_correlation: int | None = None,
):
    """
    Рассчитать сжимаемость газа для заданных давления и температуры.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param pvt: Объект Feed или JSON-строка с параметрами флюида. Type: Union[str, Feed]. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1 (не задан)
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1 (не задан)
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1 (не задан)
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float. Default: -1 (не задан)
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None (не задано)
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None (не задано)
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Сжимаемость газа, 1/атм. Type: float
    """
    pvt_obj = _resolve_feed_object(
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        pvt,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        pvt_correlation,
    )
    pvt_obj.calc(p_atma, t_C, apply_rp_limit=False)
    return pvt_obj.compressibility_gas_1atma


@np.vectorize
def pvt_mu_deadoil_cp(
    p_atma: float,
    t_C: float,
    pvt: str | Feed | None = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    pvt_correlation: int | None = None,
):
    """
    Рассчитать вязкость дегазированной нефти для заданных давления и температуры.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param pvt: Объект Feed или JSON-строка с параметрами флюида. Type: Union[str, Feed]. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1 (не задан)
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1 (не задан)
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1 (не задан)
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float. Default: -1 (не задан)
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None (не задано)
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None (не задано)
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Вязкость дегазированной нефти, сП. Type: float
    """
    pvt_obj = _resolve_feed_object(
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        pvt,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        pvt_correlation,
    )
    pvt_obj.calc(p_atma, t_C, apply_rp_limit=False)
    return pvt_obj.mu_deadoil_cP


@np.vectorize
def pvt_mu_liq_cp(
    p_atma: float,
    t_C: float,
    pvt: str | Feed | None = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    pvt_correlation: int | None = None,
):
    """
    Рассчитать вязкость жидкости (нефть+вода) для заданных давления и температуры.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param pvt: Объект Feed или JSON-строка с параметрами флюида. Type: Union[str, Feed]. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1 (не задан)
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1 (не задан)
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1 (не задан)
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float. Default: -1 (не задан)
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None (не задано)
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None (не задано)
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Вязкость жидкости (нефть+вода), сП. Type: float
    """
    pvt_obj = _resolve_feed_object(
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        pvt,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        pvt_correlation,
    )
    pvt_obj.calc(p_atma, t_C, apply_rp_limit=False)
    return pvt_obj.mu_liq_cP


@np.vectorize
def pvt_cp_liq_jkgc(
    p_atma: float,
    t_C: float,
    pvt: str | Feed | None = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    pvt_correlation: int | None = None,
):
    """
    Рассчитать теплоёмкость жидкости (нефть+вода) для заданных давления и температуры.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param pvt: Объект Feed или JSON-строка с параметрами флюида. Type: Union[str, Feed]. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1 (не задан)
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1 (не задан)
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1 (не задан)
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float. Default: -1 (не задан)
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None (не задано)
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None (не задано)
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Теплоёмкость жидкости, Дж/(кг·°C). Type: float
    """
    pvt_obj = _resolve_feed_object(
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        pvt,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        pvt_correlation,
    )
    pvt_obj.calc(p_atma, t_C, apply_rp_limit=False)
    return pvt_obj.cliq_JkgC


# ---------------------------------------------------------------------------
# Модификация потока (feed_mod_*)
# ---------------------------------------------------------------------------


def feed_mod_after_separation_json(
    feed: FeedInput,
    p_atma: float,
    t_C: float,
    ksep: float,
    gas_goes_into_solution: float = 1.0,
) -> str:
    """
    Рассчитать PVT-свойства после сепарации части свободного газа из потока (JSON-вариант).

    Принимает JSON-строку, словарь или объект PVT и возвращает JSON-строку
    с скорректированными свойствами.

    :param feed: JSON-строка, словарь или объект Feed с параметрами флюида. Type: FeedInput
    :param p_atma: Давление сепарации, атм. Type: float
    :param t_C: Температура сепарации, °C. Type: float
    :param ksep: Эффективность сепарации газа [0,1]. Type: float
    :param gas_goes_into_solution: Доля отделённого газа, переходящего обратно в раствор [0,1].
        Type: float
    :return: JSON-строка с скорректированными свойствами флюида. Type: str
    """
    pvt_obj = _resolve_feed_input(feed)
    result = feed_mod_after_separation(pvt_obj, p_atma, t_C, ksep, gas_goes_into_solution)
    return json.dumps(_to_feed_dict(result), ensure_ascii=False)


def feed_mod_split_json(
    feed_in: FeedInput,
    k_sep_gas: float,
    k_sep_oil: float,
    k_sep_wat: float,
    p_atma: float,
    t_C: float,
    p_cas_atma: float = 10.0,
    gas_goes_into_solution: float = 0.0,
) -> tuple[str, str]:
    """
    Разделение потока флюида на два по фазовой сепарации (JSON-вариант).

    Принимает JSON-строку, словарь или объект PVT и возвращает кортеж
    (feed1_json, feed2_json) JSON-строк: feed1 — оставшийся поток,
    feed2 — отделённый поток.

    :param feed_in: JSON-строка, словарь или объект Feed с параметрами флюида. Type: FeedInput
    :param k_sep_gas: Доля сепарации газа [0,1]. Type: float
    :param k_sep_oil: Доля сепарации нефти [0,1]. Type: float
    :param k_sep_wat: Доля сепарации воды [0,1]. Type: float
    :param p_atma: Давление сепарации, атм. Type: float
    :param t_C: Температура сепарации, °C. Type: float
    :param p_cas_atma: Давление на выходе (обсадная колонна) для feed2, атм. Type: float
    :param gas_goes_into_solution: Доля отделённого газа, переходящего в раствор [0,1]. Type: float
    :return: Кортеж (feed1_json, feed2_json) JSON-строк. Type: tuple[str, str]
    """
    pvt_obj = _resolve_feed_input(feed_in)
    feed1, feed2 = feed_mod_split(
        pvt_obj, k_sep_gas, k_sep_oil, k_sep_wat, p_atma, t_C, p_cas_atma, gas_goes_into_solution
    )
    return (
        json.dumps(_to_feed_dict(feed1), ensure_ascii=False),
        json.dumps(_to_feed_dict(feed2), ensure_ascii=False),
    )


def feed_mod_split_main_json(
    feed: FeedInput,
    k_sep_gas: float = 1.0,
    k_sep_oil: float = 0.0,
    k_sep_wat: float = 0.0,
    p_atma: float = 5.0,
    t_C: float = 20.0,
) -> str:
    """
    Разделить поток на два и вернуть JSON основного потока.

    :param feed: JSON-строка, словарь или объект Feed с параметрами флюида. Type: FeedInput
    :param k_sep_gas: Доля газа в сепарат, д.ед. [0, 1]. Type: float. Default: 1.0
    :param k_sep_oil: Доля нефти в сепарат, д.ед. [0, 1]. Type: float. Default: 0.0
    :param k_sep_wat: Доля воды в сепарат, д.ед. [0, 1]. Type: float. Default: 0.0
    :param p_atma: Давление разделения, атм. Type: float. Default: 5.0
    :param t_C: Температура разделения, °C. Type: float. Default: 20.0
    :return: JSON-строка с параметрами основного потока. Type: str
    """
    pvt_obj = _resolve_feed_input(feed)
    feed1, _feed2 = feed_mod_split(
        pvt_obj,
        k_sep_gas,
        k_sep_oil,
        k_sep_wat,
        p_atma,
        t_C,
    )
    return json.dumps(_to_feed_dict(feed1), ensure_ascii=False)


def feed_mod_mix_json(feed1: FeedInput, feed2: FeedInput) -> str:
    """
    Смешать два потока флюида.

    Дебиты фаз складываются. Калибровочные параметры (rsb, pb, bob, muob, t_res)
    — средневзвешенные по нефтяному дебиту. Плотности фаз (gamma_oil, gamma_gas,
    gamma_wat) — средневзвешенные по дебиту соответствующей фазы.
    Корреляция выбирается по потоку с бóльшим дебитом жидкости.

    :param feed1: JSON-строка, словарь или объект Feed первого потока. Type: FeedInput
    :param feed2: JSON-строка, словарь или объект Feed второго потока. Type: FeedInput
    :return: JSON-строка смешанного потока. Type: str
    """
    pvt1 = _resolve_feed_input(feed1)
    pvt2 = _resolve_feed_input(feed2)
    result = feed_mod_mix(pvt1, pvt2)
    return json.dumps(_to_feed_dict(result), ensure_ascii=False)


# ---------------------------------------------------------------------------
# Feed-функции: доля газа и обратные задачи
# ---------------------------------------------------------------------------


@np.vectorize
def feed_gas_fraction_d(
    p_atma: float,
    t_C: float,
    feed: FeedInput = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    q_liq_sm3day: float | None = None,
    fw_fr: float | None = None,
    rp_m3m3: float | None = None,
    pvt_correlation: int | None = None,
) -> float:
    """
    Рассчитать объёмную долю газа (газосодержание) в потоке
    для заданных давления и температуры на основе метода gas_fraction_d.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param feed: Объект PVT, JSON-строка или словарь с параметрами флюида. Type: FeedInput. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1 (не задан)
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1 (не задан)
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float. Default: -1
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param q_liq_sm3day: Дебит жидкости, м3/сут. Type: Optional[float]. Default: None
    :param fw_fr: Обводнённость, д.ед. [0, 1]. Type: Optional[float]. Default: None
    :param rp_m3m3: Рабочий газовый фактор, м3/м3. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Объёмная доля газа, безразмерная [0, 1]. Type: float | np.ndarray
    """
    pvt_obj = _resolve_feed(
        p_atma,
        t_C,
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        feed,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        q_liq_sm3day,
        fw_fr,
        rp_m3m3,
        pvt_correlation=pvt_correlation,
    )
    return pvt_obj.gas_fraction_d


def feed_p_gas_fraction_atma(
    gas_fraction_target: float | np.ndarray,
    t_C: float,
    feed: FeedInput = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    q_liq_sm3day: float | None = None,
    fw_fr: float | None = None,
    rp_m3m3: float | None = None,
    ksep: float = 0.0,
    p_init_atma: float = 300.0,
    pvt_correlation: int | None = None,
) -> float | np.ndarray:
    """
    Найти давление, при котором объёмная доля газа достигает целевого значения.

    Использует метод бисекции (Brent) для поиска давления в диапазоне
    от 1 до p_init_atma атм, при котором gas_fraction_with_sep(ksep)
    равна gas_fraction_target.

    :param gas_fraction_target: Целевая доля газа [0, 1] (скаляр или массив). Type: float | np.ndarray
    :param t_C: Температура, °C. Type: float
    :param feed: Объект PVT, JSON-строка или словарь с параметрами флюида. Type: FeedInput. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1 (не задан)
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1 (не задан)
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1 (не задан)
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float. Default: -1
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param q_liq_sm3day: Дебит жидкости, м3/сут. Type: Optional[float]. Default: None
    :param fw_fr: Обводнённость, д.ед. [0, 1]. Type: Optional[float]. Default: None
    :param rp_m3m3: Рабочий газовый фактор, м3/м3. Type: Optional[float]. Default: None
    :param ksep: Эффективность сепарации газа [0, 1]. Type: float. Default: 0.0
    :param p_init_atma: Верхняя граница поиска давления, атм. Type: float. Default: 300.0
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Давление, атм, или 0 при неудаче. Type: float | np.ndarray
    """
    from scipy.optimize import brentq

    pvt_obj = _resolve_feed_object(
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
    from unfpy.pvt.io import _apply_feed_params

    _apply_feed_params(pvt_obj, q_liq_sm3day, fw_fr, rp_m3m3)

    def _solve_scalar(target: float) -> float:
        pvt_local = pvt_obj.clone()

        def _f(p: float) -> float:
            pvt_local.calc(p, t_C)
            return pvt_local.gas_fraction_with_sep(ksep) - target

        try:
            p_lo, p_hi = 1.0, p_init_atma
            f_lo, f_hi = _f(p_lo), _f(p_hi)
            if f_lo * f_hi > 0:
                return 0.0
            return cast(float, brentq(_f, p_lo, p_hi, xtol=np.float64(0.01), rtol=np.float64(1e-4), maxiter=100))
        except Exception:
            return 0.0

    if isinstance(gas_fraction_target, np.ndarray):
        return np.array([_solve_scalar(float(t)) for t in gas_fraction_target])
    return _solve_scalar(float(gas_fraction_target))


def feed_rp_gas_fraction_m3m3(
    gas_fraction_target: float | np.ndarray,
    p_atma: float,
    t_C: float,
    feed: FeedInput = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    q_liq_sm3day: float | None = None,
    fw_fr: float | None = None,
    rp_m3m3: float | None = None,
    ksep: float = 0.0,
    rp_init_m3m3: float = 500.0,
    pvt_correlation: int | None = None,
) -> float | np.ndarray:
    """
    Найти рабочий газовый фактор (GOR), при котором объёмная доля газа
    достигает целевого значения при заданном давлении.

    Использует метод бисекции (Brent) для поиска GOR в диапазоне
    от 0 до rp_init_m3m3 м3/м3, при котором gas_fraction_with_sep(ksep)
    равна gas_fraction_target.

    :param gas_fraction_target: Целевая доля газа [0, 1] (скаляр или массив). Type: float | np.ndarray
    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param feed: Объект PVT, JSON-строка или словарь с параметрами флюида. Type: FeedInput. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1
    :param rsb_m3m3: Газосодержание при давлении насыщения, м3/м3. Type: float. Default: -1
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м3/м3. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param q_liq_sm3day: Дебит жидкости, м3/сут. Type: Optional[float]. Default: None
    :param fw_fr: Обводнённость, д.ед. [0, 1]. Type: Optional[float]. Default: None
    :param rp_m3m3: Начальный рабочий газовый фактор, м3/м3. Type: Optional[float]. Default: None
    :param ksep: Эффективность сепарации газа [0, 1]. Type: float. Default: 0.0
    :param rp_init_m3m3: Верхняя граница поиска GOR, м3/м3. Type: float. Default: 500.0
    :param pvt_correlation: Тип PVT-корреляции (0=Standing, 1=McCain, 2=прямая линия). Type: Optional[int]
    :return: Рабочий газовый фактор, м3/м3, или 0 при неудаче. Type: float | np.ndarray
    """
    from scipy.optimize import brentq

    pvt_obj = _resolve_feed_object(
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
    from unfpy.pvt.io import _apply_feed_params

    _apply_feed_params(pvt_obj, q_liq_sm3day, fw_fr, rp_m3m3)
    rsb_back = pvt_obj.rsb_m3m3

    def _solve_scalar(target: float) -> float:
        pvt_local = pvt_obj.clone()

        def _f(g: float) -> float:
            pvt_local.set_rp_rsb(g, rsb_back)
            pvt_local.calc(p_atma, t_C)
            return pvt_local.gas_fraction_with_sep(ksep) - target

        try:
            g_lo, g_hi = 0.0, rp_init_m3m3
            f_lo, f_hi = _f(g_lo), _f(g_hi)
            if f_lo * f_hi > 0:
                return 0.0
            return cast(float, brentq(_f, g_lo, g_hi, xtol=np.float64(0.01), rtol=np.float64(1e-4), maxiter=100))
        except Exception:
            return 0.0

    if isinstance(gas_fraction_target, np.ndarray):
        return np.array([_solve_scalar(float(t)) for t in gas_fraction_target])
    return _solve_scalar(float(gas_fraction_target))


# ---------------------------------------------------------------------------
# Feed-функции: свойства потока
# ---------------------------------------------------------------------------


@np.vectorize
def feed_rho_mix_kgm3(
    p_atma: float,
    t_C: float,
    feed: FeedInput = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    q_liq_sm3day: float | None = None,
    fw_fr: float | None = None,
    rp_m3m3: float | None = None,
    q_gas_free_sm3day: float | None = None,
    pvt_correlation: int | None = None,
) -> float:
    """
    Плотность газожидкостной смеси в пластовых условиях.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param feed: Объект PVT, JSON-строка или словарь с параметрами флюида. Type: FeedInput. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1
    :param rsb_m3m3: Газосодержание при давлении насыщения, м³/м³. Type: float. Default: -1
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м³/м³. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param q_liq_sm3day: Дебит жидкости, м³/сут. Type: Optional[float]. Default: None
    :param fw_fr: Обводнённость, д.ед. [0, 1]. Type: Optional[float]. Default: None
    :param rp_m3m3: Рабочий газовый фактор, м³/м³. Type: Optional[float]. Default: None
    :param q_gas_free_sm3day: Расход свободного газа, ст. м³/сут. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции. Type: Optional[int]. Default: None
    :return: Плотность смеси, кг/м³. Type: float
    """
    pvt_obj = _resolve_feed(
        p_atma,
        t_C,
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        feed,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        q_liq_sm3day,
        fw_fr,
        rp_m3m3,
        q_gas_free_sm3day,
        pvt_correlation=pvt_correlation,
    )
    return pvt_obj.rho_mix_rc_kgm3


@np.vectorize
def feed_rho_liq_kgm3(
    p_atma: float,
    t_C: float,
    feed: FeedInput = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    q_liq_sm3day: float | None = None,
    fw_fr: float | None = None,
    rp_m3m3: float | None = None,
    q_gas_free_sm3day: float | None = None,
    pvt_correlation: int | None = None,
) -> float:
    """
    Плотность жидкости (нефть+вода) в пластовых условиях.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param feed: Объект PVT, JSON-строка или словарь с параметрами флюида. Type: FeedInput. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1
    :param rsb_m3m3: Газосодержание при давлении насыщения, м³/м³. Type: float. Default: -1
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м³/м³. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param q_liq_sm3day: Дебит жидкости, м³/сут. Type: Optional[float]. Default: None
    :param fw_fr: Обводнённость, д.ед. [0, 1]. Type: Optional[float]. Default: None
    :param rp_m3m3: Рабочий газовый фактор, м³/м³. Type: Optional[float]. Default: None
    :param q_gas_free_sm3day: Расход свободного газа, ст. м³/сут. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции. Type: Optional[int]. Default: None
    :return: Плотность жидкости, кг/м³. Type: float
    """
    pvt_obj = _resolve_feed(
        p_atma,
        t_C,
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        feed,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        q_liq_sm3day,
        fw_fr,
        rp_m3m3,
        q_gas_free_sm3day,
        pvt_correlation=pvt_correlation,
    )
    return pvt_obj.rho_liq_rc_kgm3


@np.vectorize
def feed_mu_mix_cp(
    p_atma: float,
    t_C: float,
    feed: FeedInput = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    q_liq_sm3day: float | None = None,
    fw_fr: float | None = None,
    rp_m3m3: float | None = None,
    q_gas_free_sm3day: float | None = None,
    pvt_correlation: int | None = None,
) -> float:
    """
    Вязкость газожидкостной смеси в пластовых условиях.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param feed: Объект PVT, JSON-строка или словарь с параметрами флюида. Type: FeedInput. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1
    :param rsb_m3m3: Газосодержание при давлении насыщения, м³/м³. Type: float. Default: -1
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м³/м³. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param q_liq_sm3day: Дебит жидкости, м³/сут. Type: Optional[float]. Default: None
    :param fw_fr: Обводнённость, д.ед. [0, 1]. Type: Optional[float]. Default: None
    :param rp_m3m3: Рабочий газовый фактор, м³/м³. Type: Optional[float]. Default: None
    :param q_gas_free_sm3day: Расход свободного газа, ст. м³/сут. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции. Type: Optional[int]. Default: None
    :return: Вязкость смеси, сП. Type: float
    """
    pvt_obj = _resolve_feed(
        p_atma,
        t_C,
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        feed,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        q_liq_sm3day,
        fw_fr,
        rp_m3m3,
        q_gas_free_sm3day,
        pvt_correlation=pvt_correlation,
    )
    return pvt_obj.mu_mix_cP


@np.vectorize
def feed_mu_liq_cp(
    p_atma: float,
    t_C: float,
    feed: FeedInput = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    q_liq_sm3day: float | None = None,
    fw_fr: float | None = None,
    rp_m3m3: float | None = None,
    q_gas_free_sm3day: float | None = None,
    pvt_correlation: int | None = None,
) -> float:
    """
    Вязкость жидкости (нефть+вода) в пластовых условиях.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param feed: Объект PVT, JSON-строка или словарь с параметрами флюида. Type: FeedInput. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1
    :param rsb_m3m3: Газосодержание при давлении насыщения, м³/м³. Type: float. Default: -1
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м³/м³. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param q_liq_sm3day: Дебит жидкости, м³/сут. Type: Optional[float]. Default: None
    :param fw_fr: Обводнённость, д.ед. [0, 1]. Type: Optional[float]. Default: None
    :param rp_m3m3: Рабочий газовый фактор, м³/м³. Type: Optional[float]. Default: None
    :param q_gas_free_sm3day: Расход свободного газа, ст. м³/сут. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции. Type: Optional[int]. Default: None
    :return: Вязкость жидкости, сП. Type: float
    """
    pvt_obj = _resolve_feed(
        p_atma,
        t_C,
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        feed,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        q_liq_sm3day,
        fw_fr,
        rp_m3m3,
        q_gas_free_sm3day,
        pvt_correlation=pvt_correlation,
    )
    return pvt_obj.mu_liq_cP


@np.vectorize
def feed_q_mix_rcm3day(
    p_atma: float,
    t_C: float,
    feed: FeedInput = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    q_liq_sm3day: float | None = None,
    fw_fr: float | None = None,
    rp_m3m3: float | None = None,
    q_gas_free_sm3day: float | None = None,
    pvt_correlation: int | None = None,
) -> float:
    """
    Расход газожидкостной смеси в пластовых условиях.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param feed: Объект PVT, JSON-строка или словарь с параметрами флюида. Type: FeedInput. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1
    :param rsb_m3m3: Газосодержание при давлении насыщения, м³/м³. Type: float. Default: -1
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м³/м³. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param q_liq_sm3day: Дебит жидкости, м³/сут. Type: Optional[float]. Default: None
    :param fw_fr: Обводнённость, д.ед. [0, 1]. Type: Optional[float]. Default: None
    :param rp_m3m3: Рабочий газовый фактор, м³/м³. Type: Optional[float]. Default: None
    :param q_gas_free_sm3day: Расход свободного газа, ст. м³/сут. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции. Type: Optional[int]. Default: None
    :return: Расход смеси, м³/сут. Type: float
    """
    pvt_obj = _resolve_feed(
        p_atma,
        t_C,
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        feed,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        q_liq_sm3day,
        fw_fr,
        rp_m3m3,
        q_gas_free_sm3day,
        pvt_correlation=pvt_correlation,
    )
    return pvt_obj.q_mix_rcm3day


@np.vectorize
def feed_q_liq_rcm3day(
    p_atma: float,
    t_C: float,
    feed: FeedInput = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    q_liq_sm3day: float | None = None,
    fw_fr: float | None = None,
    rp_m3m3: float | None = None,
    q_gas_free_sm3day: float | None = None,
    pvt_correlation: int | None = None,
) -> float:
    """
    Расход жидкости в пластовых условиях.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param feed: Объект PVT, JSON-строка или словарь с параметрами флюида. Type: FeedInput. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1
    :param rsb_m3m3: Газосодержание при давлении насыщения, м³/м³. Type: float. Default: -1
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м³/м³. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param q_liq_sm3day: Дебит жидкости, м³/сут. Type: Optional[float]. Default: None
    :param fw_fr: Обводнённость, д.ед. [0, 1]. Type: Optional[float]. Default: None
    :param rp_m3m3: Рабочий газовый фактор, м³/м³. Type: Optional[float]. Default: None
    :param q_gas_free_sm3day: Расход свободного газа, ст. м³/сут. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции. Type: Optional[int]. Default: None
    :return: Расход жидкости, м³/сут. Type: float
    """
    pvt_obj = _resolve_feed(
        p_atma,
        t_C,
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        feed,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        q_liq_sm3day,
        fw_fr,
        rp_m3m3,
        q_gas_free_sm3day,
        pvt_correlation=pvt_correlation,
    )
    return pvt_obj.q_liq_rcm3day


@np.vectorize
def feed_q_gas_rcm3day(
    p_atma: float,
    t_C: float,
    feed: FeedInput = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    q_liq_sm3day: float | None = None,
    fw_fr: float | None = None,
    rp_m3m3: float | None = None,
    q_gas_free_sm3day: float | None = None,
    pvt_correlation: int | None = None,
) -> float:
    """
    Расход свободного газа в пластовых условиях.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param feed: Объект PVT, JSON-строка или словарь с параметрами флюида. Type: FeedInput. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1
    :param rsb_m3m3: Газосодержание при давлении насыщения, м³/м³. Type: float. Default: -1
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м³/м³. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param q_liq_sm3day: Дебит жидкости, м³/сут. Type: Optional[float]. Default: None
    :param fw_fr: Обводнённость, д.ед. [0, 1]. Type: Optional[float]. Default: None
    :param rp_m3m3: Рабочий газовый фактор, м³/м³. Type: Optional[float]. Default: None
    :param q_gas_free_sm3day: Расход свободного газа, ст. м³/сут. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции. Type: Optional[int]. Default: None
    :return: Расход газа, м³/сут. Type: float
    """
    pvt_obj = _resolve_feed(
        p_atma,
        t_C,
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        feed,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        q_liq_sm3day,
        fw_fr,
        rp_m3m3,
        q_gas_free_sm3day,
        pvt_correlation=pvt_correlation,
    )
    return pvt_obj.q_gas_rcm3day


@np.vectorize
def feed_m_oil_kgsec(
    p_atma: float,
    t_C: float,
    feed: FeedInput = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    q_liq_sm3day: float | None = None,
    fw_fr: float | None = None,
    rp_m3m3: float | None = None,
    q_gas_free_sm3day: float | None = None,
    pvt_correlation: int | None = None,
) -> float:
    """
    Массовый расход нефти.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param feed: Объект PVT, JSON-строка или словарь с параметрами флюида. Type: FeedInput. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1
    :param rsb_m3m3: Газосодержание при давлении насыщения, м³/м³. Type: float. Default: -1
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м³/м³. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param q_liq_sm3day: Дебит жидкости, м³/сут. Type: Optional[float]. Default: None
    :param fw_fr: Обводнённость, д.ед. [0, 1]. Type: Optional[float]. Default: None
    :param rp_m3m3: Рабочий газовый фактор, м³/м³. Type: Optional[float]. Default: None
    :param q_gas_free_sm3day: Расход свободного газа, ст. м³/сут. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции. Type: Optional[int]. Default: None
    :return: Массовый расход нефти, кг/с. Type: float
    """
    pvt_obj = _resolve_feed(
        p_atma,
        t_C,
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        feed,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        q_liq_sm3day,
        fw_fr,
        rp_m3m3,
        q_gas_free_sm3day,
        pvt_correlation=pvt_correlation,
    )
    return pvt_obj.mo_kgsec


@np.vectorize
def feed_m_gas_kgsec(
    p_atma: float,
    t_C: float,
    feed: FeedInput = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    q_liq_sm3day: float | None = None,
    fw_fr: float | None = None,
    rp_m3m3: float | None = None,
    q_gas_free_sm3day: float | None = None,
    pvt_correlation: int | None = None,
) -> float:
    """
    Массовый расход газа.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param feed: Объект PVT, JSON-строка или словарь с параметрами флюида. Type: FeedInput. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1
    :param rsb_m3m3: Газосодержание при давлении насыщения, м³/м³. Type: float. Default: -1
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м³/м³. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param q_liq_sm3day: Дебит жидкости, м³/сут. Type: Optional[float]. Default: None
    :param fw_fr: Обводнённость, д.ед. [0, 1]. Type: Optional[float]. Default: None
    :param rp_m3m3: Рабочий газовый фактор, м³/м³. Type: Optional[float]. Default: None
    :param q_gas_free_sm3day: Расход свободного газа, ст. м³/сут. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции. Type: Optional[int]. Default: None
    :return: Массовый расход газа, кг/с. Type: float
    """
    pvt_obj = _resolve_feed(
        p_atma,
        t_C,
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        feed,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        q_liq_sm3day,
        fw_fr,
        rp_m3m3,
        q_gas_free_sm3day,
        pvt_correlation=pvt_correlation,
    )
    return pvt_obj.mg_kgsec


@np.vectorize
def feed_m_wat_kgsec(
    p_atma: float,
    t_C: float,
    feed: FeedInput = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    q_liq_sm3day: float | None = None,
    fw_fr: float | None = None,
    rp_m3m3: float | None = None,
    q_gas_free_sm3day: float | None = None,
    pvt_correlation: int | None = None,
) -> float:
    """
    Массовый расход воды.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param feed: Объект PVT, JSON-строка или словарь с параметрами флюида. Type: FeedInput. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1
    :param rsb_m3m3: Газосодержание при давлении насыщения, м³/м³. Type: float. Default: -1
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м³/м³. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param q_liq_sm3day: Дебит жидкости, м³/сут. Type: Optional[float]. Default: None
    :param fw_fr: Обводнённость, д.ед. [0, 1]. Type: Optional[float]. Default: None
    :param rp_m3m3: Рабочий газовый фактор, м³/м³. Type: Optional[float]. Default: None
    :param q_gas_free_sm3day: Расход свободного газа, ст. м³/сут. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции. Type: Optional[int]. Default: None
    :return: Массовый расход воды, кг/с. Type: float
    """
    pvt_obj = _resolve_feed(
        p_atma,
        t_C,
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        feed,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        q_liq_sm3day,
        fw_fr,
        rp_m3m3,
        q_gas_free_sm3day,
        pvt_correlation=pvt_correlation,
    )
    return pvt_obj.mw_kgsec


@np.vectorize
def feed_cliq_jkgc(
    p_atma: float,
    t_C: float,
    feed: FeedInput = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    q_liq_sm3day: float | None = None,
    fw_fr: float | None = None,
    rp_m3m3: float | None = None,
    q_gas_free_sm3day: float | None = None,
    pvt_correlation: int | None = None,
) -> float:
    """
    Теплоёмкость жидкости (нефть+вода) в потоке.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param feed: Объект PVT, JSON-строка или словарь с параметрами флюида. Type: FeedInput. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1
    :param rsb_m3m3: Газосодержание при давлении насыщения, м³/м³. Type: float. Default: -1
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м³/м³. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param q_liq_sm3day: Дебит жидкости, м³/сут. Type: Optional[float]. Default: None
    :param fw_fr: Обводнённость, д.ед. [0, 1]. Type: Optional[float]. Default: None
    :param rp_m3m3: Рабочий газовый фактор, м³/м³. Type: Optional[float]. Default: None
    :param q_gas_free_sm3day: Расход свободного газа, ст. м³/сут. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции. Type: Optional[int]. Default: None
    :return: Теплоёмкость жидкости, Дж/(кг·°C). Type: float
    """
    pvt_obj = _resolve_feed(
        p_atma,
        t_C,
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        feed,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        q_liq_sm3day,
        fw_fr,
        rp_m3m3,
        q_gas_free_sm3day,
        pvt_correlation=pvt_correlation,
    )
    return pvt_obj.cliq_JkgC


@np.vectorize
def feed_fm_oil_fr(
    p_atma: float,
    t_C: float,
    feed: FeedInput = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    q_liq_sm3day: float | None = None,
    fw_fr: float | None = None,
    rp_m3m3: float | None = None,
    q_gas_free_sm3day: float | None = None,
    pvt_correlation: int | None = None,
) -> float:
    """
    Массовая доля нефти в потоке.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param feed: Объект PVT, JSON-строка или словарь с параметрами флюида. Type: FeedInput. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1
    :param rsb_m3m3: Газосодержание при давлении насыщения, м³/м³. Type: float. Default: -1
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м³/м³. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param q_liq_sm3day: Дебит жидкости, м³/сут. Type: Optional[float]. Default: None
    :param fw_fr: Обводнённость, д.ед. [0, 1]. Type: Optional[float]. Default: None
    :param rp_m3m3: Рабочий газовый фактор, м³/м³. Type: Optional[float]. Default: None
    :param q_gas_free_sm3day: Расход свободного газа, ст. м³/сут. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции. Type: Optional[int]. Default: None
    :return: Массовая доля нефти, безразмерная [0, 1]. Type: float
    """
    pvt_obj = _resolve_feed(
        p_atma,
        t_C,
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        feed,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        q_liq_sm3day,
        fw_fr,
        rp_m3m3,
        q_gas_free_sm3day,
        pvt_correlation=pvt_correlation,
    )
    return pvt_obj.fm_oil_fr


@np.vectorize
def feed_fm_gas_fr(
    p_atma: float,
    t_C: float,
    feed: FeedInput = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    q_liq_sm3day: float | None = None,
    fw_fr: float | None = None,
    rp_m3m3: float | None = None,
    q_gas_free_sm3day: float | None = None,
    pvt_correlation: int | None = None,
) -> float:
    """
    Массовая доля газа в потоке.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param feed: Объект PVT, JSON-строка или словарь с параметрами флюида. Type: FeedInput. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1
    :param rsb_m3m3: Газосодержание при давлении насыщения, м³/м³. Type: float. Default: -1
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м³/м³. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param q_liq_sm3day: Дебит жидкости, м³/сут. Type: Optional[float]. Default: None
    :param fw_fr: Обводнённость, д.ед. [0, 1]. Type: Optional[float]. Default: None
    :param rp_m3m3: Рабочий газовый фактор, м³/м³. Type: Optional[float]. Default: None
    :param q_gas_free_sm3day: Расход свободного газа, ст. м³/сут. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции. Type: Optional[int]. Default: None
    :return: Массовая доля газа, безразмерная [0, 1]. Type: float
    """
    pvt_obj = _resolve_feed(
        p_atma,
        t_C,
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        feed,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        q_liq_sm3day,
        fw_fr,
        rp_m3m3,
        q_gas_free_sm3day,
        pvt_correlation=pvt_correlation,
    )
    return pvt_obj.fm_gas_fr


@np.vectorize
def feed_fm_wat_fr(
    p_atma: float,
    t_C: float,
    feed: FeedInput = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    q_liq_sm3day: float | None = None,
    fw_fr: float | None = None,
    rp_m3m3: float | None = None,
    q_gas_free_sm3day: float | None = None,
    pvt_correlation: int | None = None,
) -> float:
    """
    Массовая доля воды в потоке.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param feed: Объект PVT, JSON-строка или словарь с параметрами флюида. Type: FeedInput. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1
    :param rsb_m3m3: Газосодержание при давлении насыщения, м³/м³. Type: float. Default: -1
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м³/м³. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param q_liq_sm3day: Дебит жидкости, м³/сут. Type: Optional[float]. Default: None
    :param fw_fr: Обводнённость, д.ед. [0, 1]. Type: Optional[float]. Default: None
    :param rp_m3m3: Рабочий газовый фактор, м³/м³. Type: Optional[float]. Default: None
    :param q_gas_free_sm3day: Расход свободного газа, ст. м³/сут. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции. Type: Optional[int]. Default: None
    :return: Массовая доля воды, безразмерная [0, 1]. Type: float
    """
    pvt_obj = _resolve_feed(
        p_atma,
        t_C,
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        feed,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        q_liq_sm3day,
        fw_fr,
        rp_m3m3,
        q_gas_free_sm3day,
        pvt_correlation=pvt_correlation,
    )
    return pvt_obj.fm_wat_fr


@np.vectorize
def feed_st_liqgas_Nm(
    p_atma: float,
    t_C: float,
    feed: FeedInput = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    q_liq_sm3day: float | None = None,
    fw_fr: float | None = None,
    rp_m3m3: float | None = None,
    q_gas_free_sm3day: float | None = None,
    pvt_correlation: int | None = None,
) -> float:
    """
    Поверхностное натяжение на границе жидкость/газ — приближённая константа.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param feed: Объект PVT, JSON-строка или словарь с параметрами флюида. Type: FeedInput. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1
    :param rsb_m3m3: Газосодержание при давлении насыщения, м³/м³. Type: float. Default: -1
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м³/м³. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param q_liq_sm3day: Дебит жидкости, м³/сут. Type: Optional[float]. Default: None
    :param fw_fr: Обводнённость, д.ед. [0, 1]. Type: Optional[float]. Default: None
    :param rp_m3m3: Рабочий газовый фактор, м³/м³. Type: Optional[float]. Default: None
    :param q_gas_free_sm3day: Расход свободного газа, ст. м³/сут. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции. Type: Optional[int]. Default: None
    :return: Поверхностное натяжение, Н/м. Type: float
    """
    pvt_obj = _resolve_feed_object(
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
    pvt_obj.calc(p_atma, t_C, apply_rp_limit=False)
    return pvt_obj.sigma_oil_gas_Nm


def feed_cjt_katm(
    p_atma: float,
    t_C: float,
    feed: FeedInput = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    q_liq_sm3day: float | None = None,
    fw_fr: float | None = None,
    rp_m3m3: float | None = None,
    q_gas_free_sm3day: float | None = None,
    pvt_correlation: int | None = None,
) -> float:
    """
    Коэффициент Джоуля-Томсона — приближённая константа для нефти.

    Типичное значение для нефти ~0.03 К/атм.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param feed: Объект PVT, JSON-строка или словарь с параметрами флюида. Type: FeedInput. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1
    :param rsb_m3m3: Газосодержание при давлении насыщения, м³/м³. Type: float. Default: -1
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м³/м³. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param q_liq_sm3day: Дебит жидкости, м³/сут. Type: Optional[float]. Default: None
    :param fw_fr: Обводнённость, д.ед. [0, 1]. Type: Optional[float]. Default: None
    :param rp_m3m3: Рабочий газовый фактор, м³/м³. Type: Optional[float]. Default: None
    :param q_gas_free_sm3day: Расход свободного газа, ст. м³/сут. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции. Type: Optional[int]. Default: None
    :return: Коэффициент Джоуля-Томсона, К/атм. Type: float
    """
    return 0.03


@np.vectorize
def feed_gas_fraction_with_sep(
    p_atma: float,
    t_C: float,
    ksep_fr: float = 0,
    feed: FeedInput = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    q_liq_sm3day: float | None = None,
    fw_fr: float | None = None,
    rp_m3m3: float | None = None,
    q_gas_free_sm3day: float | None = None,
    pvt_correlation: int | None = None,
) -> float:
    """
    Объёмная доля газа в потоке с учётом эффективности газосепаратора.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param ksep_fr: Эффективность газосепаратора, д.ед. [0, 1]. Type: float. Default: 0
    :param feed: Объект PVT, JSON-строка или словарь с параметрами флюида. Type: FeedInput. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1
    :param rsb_m3m3: Газосодержание при давлении насыщения, м³/м³. Type: float. Default: -1
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м³/м³. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param q_liq_sm3day: Дебит жидкости, м³/сут. Type: Optional[float]. Default: None
    :param fw_fr: Обводнённость, д.ед. [0, 1]. Type: Optional[float]. Default: None
    :param rp_m3m3: Рабочий газовый фактор, м³/м³. Type: Optional[float]. Default: None
    :param q_gas_free_sm3day: Расход свободного газа, ст. м³/сут. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции. Type: Optional[int]. Default: None
    :return: Объёмная доля газа с учётом сепарации, безразмерная [0, 1]. Type: float
    """
    pvt_obj = _resolve_feed(
        p_atma,
        t_C,
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        feed,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        q_liq_sm3day,
        fw_fr,
        rp_m3m3,
        q_gas_free_sm3day,
        pvt_correlation=pvt_correlation,
    )
    return pvt_obj.gas_fraction_with_sep(ksep_fr)


# ---------------------------------------------------------------------------
# Feed-функции с FeedInput на входе (без стандартной сигнатуры)
# ---------------------------------------------------------------------------


def feed_q_gas_free_sm3day(feed: FeedInput) -> float:
    """
    Расход свободного газа в стандартных условиях из параметров потока.

    Возвращает значение ``q_gas_free_sm3day`` из разобранного объекта Feed
    без выполнения расчёта ``calc``.

    :param feed: JSON-строка, словарь или объект Feed с параметрами флюида. Type: FeedInput
    :return: Расход свободного газа, ст. м³/сут. Type: float
    """
    pvt_obj = _resolve_feed_input(feed)
    return pvt_obj.q_gas_free_sm3day


@np.vectorize
def feed_calc(
    p_atma: float,
    t_C: float,
    feed: FeedInput = None,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
    q_liq_sm3day: float | None = None,
    fw_fr: float | None = None,
    rp_m3m3: float | None = None,
    q_gas_free_sm3day: float | None = None,
    pvt_correlation: int | None = None,
) -> str:
    """
    Рассчитать свойства потока и вернуть JSON с результатами.

    Выполняет ``calc(p_atma, t_C)`` и возвращает сериализованный
    словарь с входными и рассчитанными параметрами.

    :param p_atma: Давление, атм. Type: float
    :param t_C: Температура, °C. Type: float
    :param feed: Объект PVT, JSON-строка или словарь с параметрами флюида. Type: FeedInput. Default: None
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1
    :param rsb_m3m3: Газосодержание при давлении насыщения, м³/м³. Type: float. Default: -1
    :param pb_atma: Давление насыщения, атм. Type: Optional[float]. Default: None
    :param t_res_C: Пластовая температура, °C. Type: Optional[float]. Default: None
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м³/м³. Type: Optional[float]. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: Optional[float]. Default: None
    :param q_liq_sm3day: Дебит жидкости, м³/сут. Type: Optional[float]. Default: None
    :param fw_fr: Обводнённость, д.ед. [0, 1]. Type: Optional[float]. Default: None
    :param rp_m3m3: Рабочий газовый фактор, м³/м³. Type: Optional[float]. Default: None
    :param q_gas_free_sm3day: Расход свободного газа, ст. м³/сут. Type: Optional[float]. Default: None
    :param pvt_correlation: Тип PVT-корреляции. Type: Optional[int]. Default: None
    :return: JSON-строка с результатами расчёта. Type: str
    """
    pvt_obj = _resolve_feed(
        p_atma,
        t_C,
        gamma_gas,
        gamma_oil,
        gamma_wat,
        rsb_m3m3,
        feed,
        pb_atma,
        t_res_C,
        b_oilb_m3m3,
        mu_oilb_cP,
        q_liq_sm3day,
        fw_fr,
        rp_m3m3,
        q_gas_free_sm3day,
        pvt_correlation=pvt_correlation,
    )
    return json.dumps(pvt_obj.to_dict(), ensure_ascii=False)
