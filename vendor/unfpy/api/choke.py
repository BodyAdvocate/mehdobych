"""Штуцер API-функции — расчёт параметров потока через штуцер (Perkins).

Функции с префиксом ``choke_`` позволяют:

- кодировать параметры штуцера в словарь (``encode_choke``)
- рассчитывать давление на выходе штуцера по входному (``choke_pout_from_pin_atma``)
- рассчитывать давление на входе штуцера по выходному (``choke_pin_from_pout_atma``)
- рассчитывать дебит жидкости по перепаду давления (``choke_q_from_dp_sm3day``)
- рассчитывать диаметр штуцера по перепаду давления и дебиту (``choke_d_from_dp_mm``)
- рассчитывать давление на штуцере (``choke_p_atma``)
- рассчитывать дебит жидкости через штуцер (``choke_q_sm3day``)
- определять калибровочный коэффициент штуцера (``choke_calibr``)

Параметры штуцера можно задать двумя способами:

1. Через словарь, созданный функцией ``encode_choke``
2. Отдельными аргументами ``d_choke_mm``, ``d_pipe_mm``, ``calibr``, ``c_discharge``

Параметры флюида можно задать тремя способами:

1. Явно через ``gamma_gas``, ``gamma_oil``, ``gamma_wat``, ``rsb_m3m3`` и т.д.
2. Через ``feed`` — словарь или JSON-строку с параметрами потока
3. Значениями по умолчанию
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from unfpy.choke.choke import Choke


# ---------------------------------------------------------------------------
# Внутренние хелперы
# ---------------------------------------------------------------------------


def _make_choke(params: dict) -> Choke:
    """
    Создать объект Choke из словаря параметров.

    Поддерживает ключи: ``d_choke_mm``, ``d_pipe_mm``, ``calibr``, ``c_discharge``
    (новый API) и ``CDischarge`` (VBA-совместимый).

    :param params: Словарь параметров штуцера
    :return: Настроенный объект Choke
    """
    from unfpy.choke.choke import Choke

    choke = Choke()
    choke.d_choke_m = float(params.get('d_choke_mm', 10.0)) / 1000.0
    d_pipe_mm = float(params.get('d_pipe_mm', 70.0))
    choke.d_up_m = d_pipe_mm / 1000.0
    choke.d_down_m = d_pipe_mm / 1000.0
    choke.calibr_fr = float(params.get('calibr', 1.0))
    choke.k = float(params.get('c_discharge', params.get('CDischarge', 0.826)))
    return choke


def _setup_choke(
    choke: dict | None,
    feed: dict | str | None,
    q_liq_sm3day: float = -1,
    fw_fr: float = -1,
    rp_m3m3: float = -1,
    q_gas_free_sm3day: float = -1,
    d_choke_mm: float = 10,
    d_pipe_mm: float = 70,
    calibr: float = 1,
    c_discharge: float = 0.826,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
) -> Choke:
    """
    Создать и настроить объект Choke с PVT из параметров потока.

    Если задан словарь ``choke``, параметры штуцера берутся из него.
    Иначе используются отдельные аргументы ``d_choke_mm``, ``d_pipe_mm``,
    ``calibr``, ``c_discharge``.

    :param choke: Словарь параметров штуцера (от ``encode_choke``) или None
    :param feed: Словарь или JSON-строка с параметрами потока
    :param q_liq_sm3day: Дебит жидкости, ст. м³/сут (-1 = по умолчанию)
    :param fw_fr: Обводнённость, доля (-1 = по умолчанию)
    :param rp_m3m3: Рабочий ГФ, м³/м³ (-1 = по умолчанию)
    :param q_gas_free_sm3day: Свободный газ, ст. м³/сут (-1 = нет)
    :param d_choke_mm: Диаметр штуцера, мм (используется при choke=None)
    :param d_pipe_mm: Диаметр трубы, мм (используется при choke=None)
    :param calibr: Калибровочный коэффициент (используется при choke=None)
    :param c_discharge: Коэффициент расхода (используется при choke=None)
    :param gamma_gas: Удельный вес газа (-1 = из feed)
    :param gamma_oil: Удельный вес нефти (-1 = из feed)
    :param gamma_wat: Удельный вес воды (-1 = из feed)
    :param rsb_m3m3: Газосодержание при pb, м³/м³ (-1 = из feed)
    :param pb_atma: Давление насыщения, атм
    :param t_res_C: Пластовая температура, °C
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb
    :param mu_oilb_cP: Вязкость нефти при pb, сП
    :return: Настроенный объект Choke
    """
    from unfpy.pvt.io import _apply_feed_params, _resolve_feed_object

    if choke is not None:
        choke_params = choke
    else:
        choke_params = {
            'd_choke_mm': d_choke_mm,
            'd_pipe_mm': d_pipe_mm,
            'calibr': calibr,
            'c_discharge': c_discharge,
        }

    choke_obj = _make_choke(choke_params)

    pvt = _resolve_feed_object(
        gamma_gas=gamma_gas,
        gamma_oil=gamma_oil,
        gamma_wat=gamma_wat,
        rsb_m3m3=rsb_m3m3,
        feed=feed,
        pb_atma=pb_atma,
        t_res_C=t_res_C,
        b_oilb_m3m3=b_oilb_m3m3,
        mu_oilb_cP=mu_oilb_cP,
    )

    fw_fr_val = fw_fr if fw_fr >= 0 else None
    q_liq_val = q_liq_sm3day if q_liq_sm3day > 0 else None
    rp_val = rp_m3m3 if rp_m3m3 >= 0 else None
    _apply_feed_params(pvt, q_liq_sm3day=q_liq_val, fw_fr=fw_fr_val, rp_m3m3=rp_val)
    if q_gas_free_sm3day >= 0:
        pvt.q_gas_free_sm3day = q_gas_free_sm3day

    choke_obj.fluid = pvt
    return choke_obj


# ---------------------------------------------------------------------------
# Функция кодирования параметров
# ---------------------------------------------------------------------------


def encode_choke(
    d_choke_mm: float = 10,
    d_pipe_mm: float = 70,
    calibr: float = 1,
    c_discharge: float = 0.826,
) -> dict:
    """
    Создать словарь параметров штуцера.

    Используется для передачи параметров в функции ``choke_p_atma``,
    ``choke_q_sm3day`` и ``choke_calibr``.

    :param d_choke_mm: Диаметр штуцера, мм
    :param d_pipe_mm: Диаметр трубы, мм
    :param calibr: Калибровочный коэффициент
    :param c_discharge: Коэффициент расхода Cd
    :return: Словарь параметров штуцера
    """
    return {
        'd_choke_mm': float(d_choke_mm),
        'd_pipe_mm': float(d_pipe_mm),
        'calibr': float(calibr),
        'c_discharge': float(c_discharge),
    }


# ---------------------------------------------------------------------------
# Расчётные функции
# ---------------------------------------------------------------------------


def choke_p_atma(
    choke: dict | None = None,
    feed: dict | str | None = None,
    p_calc_from_atma: float = 100,
    t_choke_C: float = 20,
    calc_along_flow: bool = True,
    d_choke_mm: float = 10,
    d_pipe_mm: float = 70,
    calibr: float = 1,
    c_discharge: float = 0.826,
    q_liq_sm3day: float = -1,
    fw_fr: float = -1,
    rp_m3m3: float = -1,
    q_gas_free_sm3day: float = -1,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
) -> float:
    """
    Рассчитать давление на штуцере, атм.

    Если ``calc_along_flow=True``: ``p_calc_from_atma`` — входное давление
    (буферное), возвращает выходное (линейное).
    Если ``calc_along_flow=False``: ``p_calc_from_atma`` — выходное давление
    (линейное), возвращает входное (буферное).

    :param choke: Словарь параметров штуцера (от ``encode_choke``)
    :param feed: Словарь или JSON-строка параметров потока
    :param p_calc_from_atma: Известное давление, атм
    :param t_choke_C: Температура на штуцере, °C
    :param calc_along_flow: True = расчёт по потоку (вход→выход), False = против
    :param d_choke_mm: Диаметр штуцера, мм (используется при choke=None)
    :param d_pipe_mm: Диаметр трубы, мм (используется при choke=None)
    :param calibr: Калибровочный коэффициент (используется при choke=None)
    :param c_discharge: Коэффициент расхода Cd (используется при choke=None)
    :param q_liq_sm3day: Дебит жидкости, ст. м³/сут (-1 = по умолчанию)
    :param fw_fr: Обводнённость, доля (-1 = по умолчанию)
    :param rp_m3m3: Рабочий ГФ, м³/м³ (-1 = по умолчанию)
    :param q_gas_free_sm3day: Свободный газ, ст. м³/сут (-1 = нет)
    :param gamma_gas: Удельный вес газа (-1 = из feed)
    :param gamma_oil: Удельный вес нефти (-1 = из feed)
    :param gamma_wat: Удельный вес воды (-1 = из feed)
    :param rsb_m3m3: Газосодержание при pb, м³/м³ (-1 = из feed)
    :param pb_atma: Давление насыщения, атм
    :param t_res_C: Пластовая температура, °C
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb
    :param mu_oilb_cP: Вязкость нефти при pb, сП
    :return: Давление, атм
    """
    try:
        choke_obj = _setup_choke(
            choke=choke,
            feed=feed,
            q_liq_sm3day=q_liq_sm3day,
            fw_fr=fw_fr,
            rp_m3m3=rp_m3m3,
            q_gas_free_sm3day=q_gas_free_sm3day,
            d_choke_mm=d_choke_mm,
            d_pipe_mm=d_pipe_mm,
            calibr=calibr,
            c_discharge=c_discharge,
            gamma_gas=gamma_gas,
            gamma_oil=gamma_oil,
            gamma_wat=gamma_wat,
            rsb_m3m3=rsb_m3m3,
            pb_atma=pb_atma,
            t_res_C=t_res_C,
            b_oilb_m3m3=b_oilb_m3m3,
            mu_oilb_cP=mu_oilb_cP,
        )

        if calc_along_flow:
            p_out, _ = choke_obj.calc_choke_p_lin(p_calc_from_atma, t_choke_C)
            return p_out
        else:
            p_buf, _ = choke_obj.calc_choke_p_buf(p_calc_from_atma, t_choke_C)
            return p_buf
    except Exception:
        return p_calc_from_atma


def choke_q_sm3day(
    choke: dict | None = None,
    feed: dict | str | None = None,
    p_in_atma: float = 100,
    p_out_atma: float = 50,
    t_choke_C: float = 20,
    d_choke_mm: float = 10,
    d_pipe_mm: float = 70,
    calibr: float = 1,
    c_discharge: float = 0.826,
    q_liq_sm3day: float = -1,
    fw_fr: float = -1,
    rp_m3m3: float = -1,
    q_gas_free_sm3day: float = -1,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
) -> float:
    """
    Рассчитать дебит жидкости через штуцер, ст. м³/сут.

    :param choke: Словарь параметров штуцера (от ``encode_choke``)
    :param feed: Словарь или JSON-строка параметров потока
    :param p_in_atma: Входное (буферное) давление, атм
    :param p_out_atma: Выходное (линейное) давление, атм
    :param t_choke_C: Температура на штуцере, °C
    :param d_choke_mm: Диаметр штуцера, мм (используется при choke=None)
    :param d_pipe_mm: Диаметр трубы, мм (используется при choke=None)
    :param calibr: Калибровочный коэффициент (используется при choke=None)
    :param c_discharge: Коэффициент расхода Cd (используется при choke=None)
    :param q_liq_sm3day: Дебит жидкости, ст. м³/сут (-1 = по умолчанию)
    :param fw_fr: Обводнённость, доля (-1 = по умолчанию)
    :param rp_m3m3: Рабочий ГФ, м³/м³ (-1 = по умолчанию)
    :param q_gas_free_sm3day: Свободный газ, ст. м³/сут (-1 = нет)
    :param gamma_gas: Удельный вес газа (-1 = из feed)
    :param gamma_oil: Удельный вес нефти (-1 = из feed)
    :param gamma_wat: Удельный вес воды (-1 = из feed)
    :param rsb_m3m3: Газосодержание при pb, м³/м³ (-1 = из feed)
    :param pb_atma: Давление насыщения, атм
    :param t_res_C: Пластовая температура, °C
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb
    :param mu_oilb_cP: Вязкость нефти при pb, сП
    :return: Дебит жидкости, ст. м³/сут
    """
    try:
        choke_obj = _setup_choke(
            choke=choke,
            feed=feed,
            q_liq_sm3day=q_liq_sm3day,
            fw_fr=fw_fr,
            rp_m3m3=rp_m3m3,
            q_gas_free_sm3day=q_gas_free_sm3day,
            d_choke_mm=d_choke_mm,
            d_pipe_mm=d_pipe_mm,
            calibr=calibr,
            c_discharge=c_discharge,
            gamma_gas=gamma_gas,
            gamma_oil=gamma_oil,
            gamma_wat=gamma_wat,
            rsb_m3m3=rsb_m3m3,
            pb_atma=pb_atma,
            t_res_C=t_res_C,
            b_oilb_m3m3=b_oilb_m3m3,
            mu_oilb_cP=mu_oilb_cP,
        )

        return choke_obj.calc_choke_q_liq_sm3day(p_in_atma, p_out_atma, t_choke_C)
    except Exception:
        return 0.0


def choke_calibr(
    choke: dict | None = None,
    feed: dict | str | None = None,
    p_in_atma: float = 100,
    p_out_atma: float = 50,
    t_choke_C: float = 20,
    d_choke_mm: float = 10,
    d_pipe_mm: float = 70,
    c_discharge: float = 0.826,
    q_liq_sm3day: float = -1,
    fw_fr: float = -1,
    rp_m3m3: float = -1,
    q_gas_free_sm3day: float = -1,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
) -> float:
    """
    Рассчитать калибровочный коэффициент штуцера.

    Калибровочный коэффициент определяется как отношение заданного дебита
    жидкости (``q_liq_sm3day``) к расчётному дебиту через штуцер при
    коэффициенте калибровки = 1.

    :param choke: Словарь параметров штуцера (от ``encode_choke``)
    :param feed: Словарь или JSON-строка параметров потока
    :param p_in_atma: Входное (буферное) давление, атм
    :param p_out_atma: Выходное (линейное) давление, атм
    :param t_choke_C: Температура на штуцере, °C
    :param d_choke_mm: Диаметр штуцера, мм (используется при choke=None)
    :param d_pipe_mm: Диаметр трубы, мм (используется при choke=None)
    :param c_discharge: Коэффициент расхода Cd (используется при choke=None)
    :param q_liq_sm3day: Дебит жидкости, ст. м³/сут (-1 = по умолчанию)
    :param fw_fr: Обводнённость, доля (-1 = по умолчанию)
    :param rp_m3m3: Рабочий ГФ, м³/м³ (-1 = по умолчанию)
    :param q_gas_free_sm3day: Свободный газ, ст. м³/сут (-1 = нет)
    :param gamma_gas: Удельный вес газа (-1 = из feed)
    :param gamma_oil: Удельный вес нефти (-1 = из feed)
    :param gamma_wat: Удельный вес воды (-1 = из feed)
    :param rsb_m3m3: Газосодержание при pb, м³/м³ (-1 = из feed)
    :param pb_atma: Давление насыщения, атм
    :param t_res_C: Пластовая температура, °C
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb
    :param mu_oilb_cP: Вязкость нефти при pb, сП
    :return: Калибровочный коэффициент
    """
    try:
        choke_obj = _setup_choke(
            choke=choke,
            feed=feed,
            q_liq_sm3day=q_liq_sm3day,
            fw_fr=fw_fr,
            rp_m3m3=rp_m3m3,
            q_gas_free_sm3day=q_gas_free_sm3day,
            d_choke_mm=d_choke_mm,
            d_pipe_mm=d_pipe_mm,
            calibr=1.0,
            c_discharge=c_discharge,
            gamma_gas=gamma_gas,
            gamma_oil=gamma_oil,
            gamma_wat=gamma_wat,
            rsb_m3m3=rsb_m3m3,
            pb_atma=pb_atma,
            t_res_C=t_res_C,
            b_oilb_m3m3=b_oilb_m3m3,
            mu_oilb_cP=mu_oilb_cP,
        )

        return choke_obj.calc_choke_calibration(p_in_atma, p_out_atma, t_choke_C)
    except Exception:
        return 1.0


# ---------------------------------------------------------------------------
# Явные расчётные функции (новые)
# ---------------------------------------------------------------------------


def choke_pout_from_pin_atma(
    p_in_atma: float = 100,
    t_choke_C: float = 20,
    choke: dict | None = None,
    feed: dict | str | None = None,
    q_liq_sm3day: float = -1,
    fw_fr: float = -1,
    rp_m3m3: float = -1,
    q_gas_free_sm3day: float = -1,
    d_choke_mm: float = 10,
    d_pipe_mm: float = 70,
    calibr: float = 1,
    c_discharge: float = 0.826,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
) -> float:
    """
    Рассчитать давление на выходе штуцера по входному давлению, атм.

    :param p_in_atma: Входное (буферное) давление, атм
    :param t_choke_C: Температура на штуцере, °C
    :param choke: Словарь параметров штуцера (от ``encode_choke``)
    :param feed: Словарь или JSON-строка параметров потока
    :param q_liq_sm3day: Дебит жидкости, ст. м³/сут (-1 = по умолчанию)
    :param fw_fr: Обводнённость, доля (-1 = по умолчанию)
    :param rp_m3m3: Рабочий ГФ, м³/м³ (-1 = по умолчанию)
    :param q_gas_free_sm3day: Свободный газ, ст. м³/сут (-1 = нет)
    :param d_choke_mm: Диаметр штуцера, мм (используется при choke=None)
    :param d_pipe_mm: Диаметр трубы, мм (используется при choke=None)
    :param calibr: Калибровочный коэффициент (используется при choke=None)
    :param c_discharge: Коэффициент расхода Cd (используется при choke=None)
    :param gamma_gas: Удельный вес газа (-1 = из feed)
    :param gamma_oil: Удельный вес нефти (-1 = из feed)
    :param gamma_wat: Удельный вес воды (-1 = из feed)
    :param rsb_m3m3: Газосодержание при pb, м³/м³ (-1 = из feed)
    :param pb_atma: Давление насыщения, атм
    :param t_res_C: Пластовая температура, °C
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb
    :param mu_oilb_cP: Вязкость нефти при pb, сП
    :return: Выходное (линейное) давление, атм
    """
    try:
        choke_obj = _setup_choke(
            choke=choke,
            feed=feed,
            q_liq_sm3day=q_liq_sm3day,
            fw_fr=fw_fr,
            rp_m3m3=rp_m3m3,
            q_gas_free_sm3day=q_gas_free_sm3day,
            d_choke_mm=d_choke_mm,
            d_pipe_mm=d_pipe_mm,
            calibr=calibr,
            c_discharge=c_discharge,
            gamma_gas=gamma_gas,
            gamma_oil=gamma_oil,
            gamma_wat=gamma_wat,
            rsb_m3m3=rsb_m3m3,
            pb_atma=pb_atma,
            t_res_C=t_res_C,
            b_oilb_m3m3=b_oilb_m3m3,
            mu_oilb_cP=mu_oilb_cP,
        )
        p_out, _ = choke_obj.calc_choke_p_lin(p_in_atma, t_choke_C)
        return p_out
    except Exception:
        return p_in_atma


def choke_pin_from_pout_atma(
    p_out_atma: float = 50,
    t_choke_C: float = 20,
    choke: dict | None = None,
    feed: dict | str | None = None,
    q_liq_sm3day: float = -1,
    fw_fr: float = -1,
    rp_m3m3: float = -1,
    q_gas_free_sm3day: float = -1,
    d_choke_mm: float = 10,
    d_pipe_mm: float = 70,
    calibr: float = 1,
    c_discharge: float = 0.826,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
) -> float:
    """
    Рассчитать давление на входе штуцера по выходному давлению, атм.

    :param p_out_atma: Выходное (линейное) давление, атм
    :param t_choke_C: Температура на штуцере, °C
    :param choke: Словарь параметров штуцера (от ``encode_choke``)
    :param feed: Словарь или JSON-строка параметров потока
    :param q_liq_sm3day: Дебит жидкости, ст. м³/сут (-1 = по умолчанию)
    :param fw_fr: Обводнённость, доля (-1 = по умолчанию)
    :param rp_m3m3: Рабочий ГФ, м³/м³ (-1 = по умолчанию)
    :param q_gas_free_sm3day: Свободный газ, ст. м³/сут (-1 = нет)
    :param d_choke_mm: Диаметр штуцера, мм (используется при choke=None)
    :param d_pipe_mm: Диаметр трубы, мм (используется при choke=None)
    :param calibr: Калибровочный коэффициент (используется при choke=None)
    :param c_discharge: Коэффициент расхода Cd (используется при choke=None)
    :param gamma_gas: Удельный вес газа (-1 = из feed)
    :param gamma_oil: Удельный вес нефти (-1 = из feed)
    :param gamma_wat: Удельный вес воды (-1 = из feed)
    :param rsb_m3m3: Газосодержание при pb, м³/м³ (-1 = из feed)
    :param pb_atma: Давление насыщения, атм
    :param t_res_C: Пластовая температура, °C
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb
    :param mu_oilb_cP: Вязкость нефти при pb, сП
    :return: Входное (буферное) давление, атм
    """
    try:
        choke_obj = _setup_choke(
            choke=choke,
            feed=feed,
            q_liq_sm3day=q_liq_sm3day,
            fw_fr=fw_fr,
            rp_m3m3=rp_m3m3,
            q_gas_free_sm3day=q_gas_free_sm3day,
            d_choke_mm=d_choke_mm,
            d_pipe_mm=d_pipe_mm,
            calibr=calibr,
            c_discharge=c_discharge,
            gamma_gas=gamma_gas,
            gamma_oil=gamma_oil,
            gamma_wat=gamma_wat,
            rsb_m3m3=rsb_m3m3,
            pb_atma=pb_atma,
            t_res_C=t_res_C,
            b_oilb_m3m3=b_oilb_m3m3,
            mu_oilb_cP=mu_oilb_cP,
        )
        p_in, _ = choke_obj.calc_choke_p_buf(p_out_atma, t_choke_C)
        return p_in
    except Exception:
        return p_out_atma


def choke_q_from_dp_sm3day(
    p_in_atma: float = 100,
    p_out_atma: float = 50,
    t_choke_C: float = 20,
    choke: dict | None = None,
    feed: dict | str | None = None,
    q_liq_sm3day: float = -1,
    fw_fr: float = -1,
    rp_m3m3: float = -1,
    q_gas_free_sm3day: float = -1,
    d_choke_mm: float = 10,
    d_pipe_mm: float = 70,
    calibr: float = 1,
    c_discharge: float = 0.826,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
) -> float:
    """
    Рассчитать дебит жидкости через штуцер по перепаду давления, ст. м³/сут.

    :param p_in_atma: Входное (буферное) давление, атм
    :param p_out_atma: Выходное (линейное) давление, атм
    :param t_choke_C: Температура на штуцере, °C
    :param choke: Словарь параметров штуцера (от ``encode_choke``)
    :param feed: Словарь или JSON-строка параметров потока
    :param q_liq_sm3day: Дебит жидкости, ст. м³/сут (не используется для расчёта,
        нужен для создания Feed при задании gamma_* параметров)
    :param fw_fr: Обводнённость, доля (-1 = по умолчанию)
    :param rp_m3m3: Рабочий ГФ, м³/м³ (-1 = по умолчанию)
    :param q_gas_free_sm3day: Свободный газ, ст. м³/сут (-1 = нет)
    :param d_choke_mm: Диаметр штуцера, мм (используется при choke=None)
    :param d_pipe_mm: Диаметр трубы, мм (используется при choke=None)
    :param calibr: Калибровочный коэффициент (используется при choke=None)
    :param c_discharge: Коэффициент расхода Cd (используется при choke=None)
    :param gamma_gas: Удельный вес газа (-1 = из feed)
    :param gamma_oil: Удельный вес нефти (-1 = из feed)
    :param gamma_wat: Удельный вес воды (-1 = из feed)
    :param rsb_m3m3: Газосодержание при pb, м³/м³ (-1 = из feed)
    :param pb_atma: Давление насыщения, атм
    :param t_res_C: Пластовая температура, °C
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb
    :param mu_oilb_cP: Вязкость нефти при pb, сП
    :return: Дебит жидкости, ст. м³/сут
    """
    try:
        choke_obj = _setup_choke(
            choke=choke,
            feed=feed,
            q_liq_sm3day=q_liq_sm3day,
            fw_fr=fw_fr,
            rp_m3m3=rp_m3m3,
            q_gas_free_sm3day=q_gas_free_sm3day,
            d_choke_mm=d_choke_mm,
            d_pipe_mm=d_pipe_mm,
            calibr=calibr,
            c_discharge=c_discharge,
            gamma_gas=gamma_gas,
            gamma_oil=gamma_oil,
            gamma_wat=gamma_wat,
            rsb_m3m3=rsb_m3m3,
            pb_atma=pb_atma,
            t_res_C=t_res_C,
            b_oilb_m3m3=b_oilb_m3m3,
            mu_oilb_cP=mu_oilb_cP,
        )
        return choke_obj.calc_choke_q_liq_sm3day(p_in_atma, p_out_atma, t_choke_C)
    except Exception:
        return 0.0


def choke_d_from_dp_mm(
    p_in_atma: float = 100,
    p_out_atma: float = 50,
    t_choke_C: float = 20,
    choke: dict | None = None,
    feed: dict | str | None = None,
    q_liq_sm3day: float = 100,
    fw_fr: float = -1,
    rp_m3m3: float = -1,
    q_gas_free_sm3day: float = -1,
    d_pipe_mm: float = 70,
    calibr: float = 1,
    c_discharge: float = 0.826,
    gamma_gas: float = -1,
    gamma_oil: float = -1,
    gamma_wat: float = -1,
    rsb_m3m3: float = -1,
    pb_atma: float | None = None,
    t_res_C: float | None = None,
    b_oilb_m3m3: float | None = None,
    mu_oilb_cP: float | None = None,
) -> float:
    """
    Рассчитать диаметр штуцера по перепаду давления и дебиту, мм.

    Бисекция по диаметру штуцера: найти d_choke при котором
    calc_choke_q_liq = q_liq_sm3day.

    :param p_in_atma: Входное (буферное) давление, атм
    :param p_out_atma: Выходное (линейное) давление, атм
    :param t_choke_C: Температура на штуцере, °C
    :param choke: Словарь параметров штуцера (от ``encode_choke``) — если задан,
        d_pipe_mm и c_discharge берутся из него
    :param feed: Словарь или JSON-строка параметров потока
    :param q_liq_sm3day: Целевой дебит жидкости, ст. м³/сут
    :param fw_fr: Обводнённость, доля (-1 = по умолчанию)
    :param rp_m3m3: Рабочий ГФ, м³/м³ (-1 = по умолчанию)
    :param q_gas_free_sm3day: Свободный газ, ст. м³/сут (-1 = нет)
    :param d_pipe_mm: Диаметр трубы, мм (используется при choke=None)
    :param calibr: Калибровочный коэффициент (используется при choke=None)
    :param c_discharge: Коэффициент расхода Cd (используется при choke=None)
    :param gamma_gas: Удельный вес газа (-1 = из feed)
    :param gamma_oil: Удельный вес нефти (-1 = из feed)
    :param gamma_wat: Удельный вес воды (-1 = из feed)
    :param rsb_m3m3: Газосодержание при pb, м³/м³ (-1 = из feed)
    :param pb_atma: Давление насыщения, атм
    :param t_res_C: Пластовая температура, °C
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb
    :param mu_oilb_cP: Вязкость нефти при pb, сП
    :return: Диаметр штуцера, мм
    """

    try:
        choke_obj = _setup_choke(
            choke=choke,
            feed=feed,
            q_liq_sm3day=q_liq_sm3day,
            fw_fr=fw_fr,
            rp_m3m3=rp_m3m3,
            q_gas_free_sm3day=q_gas_free_sm3day,
            d_choke_mm=10.0,
            d_pipe_mm=d_pipe_mm,
            calibr=calibr,
            c_discharge=c_discharge,
            gamma_gas=gamma_gas,
            gamma_oil=gamma_oil,
            gamma_wat=gamma_wat,
            rsb_m3m3=rsb_m3m3,
            pb_atma=pb_atma,
            t_res_C=t_res_C,
            b_oilb_m3m3=b_oilb_m3m3,
            mu_oilb_cP=mu_oilb_cP,
        )

        q_target = q_liq_sm3day

        def f(d_mm):
            choke_obj.d_choke_m = d_mm / 1000.0
            return choke_obj.calc_choke_q_liq_sm3day(p_in_atma, p_out_atma, t_choke_C) - q_target

        d_lo = 1.0
        d_hi = choke_obj.d_up_m * 1000.0

        if f(d_lo) < 0:
            return d_lo

        for _ in range(5):
            if f(d_hi) > 0:
                break
            d_hi = min(d_hi * 2.0, 200.0)

        if f(d_lo) * f(d_hi) > 0:
            return (d_lo + d_hi) / 2.0

        for _ in range(60):
            d_mid = (d_lo + d_hi) / 2.0
            if f(d_mid) < 0:
                d_lo = d_mid
            else:
                d_hi = d_mid
            if (d_hi - d_lo) < 0.01:
                break

        return (d_lo + d_hi) / 2.0
    except Exception:
        return 10.0
