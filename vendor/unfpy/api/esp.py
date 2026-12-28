"""ESP API-функции — расчёт электроцентробежных насосов, двигателей и газосепараторов.

Функции с префиксом ``esp_`` позволяют:

- кодировать параметры ЭЦН, двигателя, кабеля и газосепаратора в словари
  (``encode_esp_pump``, ``encode_esp_motor``, ``encode_esp_cable``, ``encode_esp_separation``)
- рассчитывать напор, мощность и КПД насоса (``esp_head_m``, ``esp_power_w``, ``esp_eff_fr``)
- определять максимальный и оптимальный расход (``esp_rate_max_sm3day``, ``esp_opt_rate_m3day``)
- получать наименования насосов и газосепараторов по ID (``esp_name``, ``esp_gassep_name``)
- рассчитывать число ступеней и подбирать насос по расходу
  (``esp_calc_stages_num``, ``esp_id_by_rate``)
- выполнять полный расчёт давления ЭЦН с учётом PVT (``esp_p_atma``)
- рассчитывать параметры двигателя по моменту, скольжению и номиналу
  (``esp_motor_calc_mom``, ``esp_motor_calc_slip``, ``esp_motor_nameplate``)
- рассчитывать коэффициент сепарации газосепаратора (``esp_gassep_ksep_d``)
- выполнять полный расчёт системы ЭЦН — насос + двигатель + кабель (``esp_system_calc``)

Параметры оборудования можно задать двумя способами:

1. Через словарь, созданный функциями ``encode_esp_*``
2. Значениями по умолчанию
"""

from __future__ import annotations

import contextlib
import os

from unfpy.core.constants import PI, ROOT3
from unfpy.esp.database import EquipmentRepository
from unfpy.esp.gas_separator import GasSeparator
from unfpy.esp.motor import ESPMotor
from unfpy.esp.pump import ESPPump
from unfpy.esp.system import ESPSystem
from unfpy.pvt.feed import Feed
from unfpy.pvt.io import _parse_pvt_json, _resolve_feed_object

# ---------------------------------------------------------------------------
# Репозиторий оборудования (синглтон)
# ---------------------------------------------------------------------------

_DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'data', 'esp_db.json')
_DB_PATH = os.path.normpath(_DB_PATH)

_repo: EquipmentRepository | None = None


def _get_repo() -> EquipmentRepository:
    """
    Получить синглтон репозитория насосов.

    :return: Загруженный EquipmentRepository
    """
    global _repo
    if _repo is None:
        _repo = EquipmentRepository(_DB_PATH)
    return _repo


# ---------------------------------------------------------------------------
# Внутренние хелперы
# ---------------------------------------------------------------------------


def _make_pump(params: dict) -> ESPPump:
    """
    Создать ESPPump из словаря параметров.

    Поддерживает ключи ``ESP_ID`` (VBA-совместимый) и ``esp_id`` (новый API).

    :param params: Словарь параметров ЭЦН
    :return: Настроенный ESPPump
    """
    pump = ESPPump()
    pump_id = params.get('ESP_ID', params.get('esp_id', -1))
    if pump_id is not None and float(pump_id) > 0:
        with contextlib.suppress(Exception):
            pump.load_from_repository(_get_repo(), str(int(float(pump_id))))
    pump.stage_num = int(params.get('num_stages', 1))
    pump.freq_hz = float(params.get('ESPfreq_Hz', params.get('freq_nom_Hz', 50.0)))
    pump.calibr_head = float(params.get('calibr_head', params.get('c_calibr_head', 1.0)))
    pump.calibr_rate = float(params.get('calibr_rate', 1.0))
    pump.calibr_power = float(params.get('calibr_power', 1.0))
    pump.gas_correct_model = int(params.get('gas_correct_model', params.get('ESP_gas_degradation_type', 0)))
    pump.gas_correct_stage_by_stage = int(params.get('gas_correct_stage_by_stage', 0)) > 0
    dnum = int(params.get('dnum_stages_integrate', 10))
    if dnum > 0:
        pump.dnum_stages_integrate = dnum
    return pump


def _make_motor(params: dict) -> ESPMotor:
    """
    Создать ESPMotor из словаря параметров.

    Поддерживает ключи ``motor_ID`` / ``motor_id`` (VBA-совместимые и новые).

    :param params: Словарь параметров двигателя и кабеля
    :return: Настроенный ESPMotor
    """
    motor = ESPMotor()
    motor.set_motor(
        u_nom_lin_v=float(params.get('U_nom_lin_V', params.get('u_nom_lin_v', 1000.0))),
        p_nom_kw=float(params.get('P_nom_kW', params.get('p_nom_kw', 30.0))),
        f_nom_hz=float(params.get('f_nom_Hz', params.get('f_nom_hz', 50.0))),
        eff_nom_fr=float(params.get('eff_nom_fr', 0.82)),
        cosphi_nom_fr=float(params.get('cosphi_nom_fr', 0.88)),
        slip_nom_fr=float(params.get('slip_nom_fr', 0.053)),
        motor_id=int(params.get('motor_ID', params.get('motor_id', 2))),
    )
    cable_type = int(params.get('cable_type', 1))
    motor.set_cable(cable_type)
    length_m = float(params.get('cable_length_m', 1000.0))
    motor.length_m = length_m
    return motor


def _resolve_feed(
    feed: dict | str | None,
    q_liq_sm3day: float = -1,
    fw_perc: float = -1,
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
) -> Feed:
    """
    Создать объект Feed из feed-параметров для ESP-расчётов.

    Приоритет:

    1. Явно заданные gamma_gas, gamma_oil, gamma_wat, rsb_m3m3
    2. feed как словарь или JSON-строка
    3. Значения по умолчанию

    :param feed: Словарь или JSON-строка с параметрами флюида
    :return: Инициализированный объект Feed
    """
    # Определяем gamma_* и rsb из явных аргументов
    has_explicit = gamma_gas >= 0 or gamma_oil >= 0 or gamma_wat >= 0 or rsb_m3m3 >= 0

    if has_explicit:
        pvt = _resolve_feed_object(
            gamma_gas,
            gamma_oil,
            gamma_wat,
            rsb_m3m3,
            None,
            pb_atma,
            t_res_C,
            b_oilb_m3m3,
            mu_oilb_cP,
        )
    elif feed is not None:
        if isinstance(feed, dict):
            pvt = _resolve_feed_object(
                feed.get('gamma_gas', -1),
                feed.get('gamma_oil', -1),
                feed.get('gamma_wat', -1),
                feed.get('rsb_m3m3', -1),
                None,
                pb_atma,
                t_res_C,
                b_oilb_m3m3,
                mu_oilb_cP,
            )
        else:
            pvt = _resolve_feed_object(
                -1,
                -1,
                -1,
                -1,
                feed,
                pb_atma,
                t_res_C,
                b_oilb_m3m3,
                mu_oilb_cP,
            )
    else:
        pvt = _resolve_feed_object(
            -1,
            -1,
            -1,
            -1,
            None,
            pb_atma,
            t_res_C,
            b_oilb_m3m3,
            mu_oilb_cP,
        )

    # Применяем параметры потока
    if q_liq_sm3day > 0:
        pvt.q_liq_sm3day = q_liq_sm3day
    if fw_perc >= 0:
        pvt.fw_fr = fw_perc / 100.0
    if rp_m3m3 >= 0:
        pvt.rp_m3m3 = rp_m3m3
    if q_gas_free_sm3day >= 0:
        pvt.q_gas_free_sm3day = q_gas_free_sm3day

    return pvt


def _parse_feed_dict(feed: dict | str | None) -> dict:
    """
    Разобрать feed в словарь.

    :param feed: Словарь или JSON-строка
    :return: Словарь параметров флюида
    """
    if feed is None:
        return {}
    if isinstance(feed, dict):
        return dict(feed)
    import json

    feed_str = feed.strip()
    if not feed_str:
        return {}
    try:
        return json.loads(feed_str)
    except json.JSONDecodeError:
        return _parse_pvt_json(feed_str).to_dict() if feed_str else {}


# ---------------------------------------------------------------------------
# Функции кодирования параметров
# ---------------------------------------------------------------------------


def encode_esp_pump(
    q_nom_sm3day: float = 50,
    head_nom_m: float = 2000,
    freq_nom_hz: float = 50,
    esp_id: int = -1,
    num_stages: int = -1,
    calibr_head: float = 1,
    calibr_rate: float = 1,
    calibr_power: float = 1,
    gas_correct_model: int = 0,
    gas_correct_stage_by_stage: int = 0,
    dnum_stages_integrate: int = 10,
) -> dict:
    """
    Создать словарь параметров ЭЦН.

    Если ``num_stages < 0`` и ``esp_id > 0``, число ступеней рассчитывается
    автоматически по номинальному напору. Если ``num_stages < 0`` и ``esp_id <= 0``,
    используется ``max(1, head_nom_m // 10)``.

    :param q_nom_sm3day: Номинальный дебит, ст. м3/сут
    :param head_nom_m: Номинальный напор, м
    :param freq_nom_hz: Номинальная частота, Гц
    :param esp_id: ID насоса из БД (-1 = не используется)
    :param num_stages: Число ступеней (-1 = авто)
    :param calibr_head: Калибровочный коэффициент напора
    :param calibr_rate: Калибровочный коэффициент расхода
    :param calibr_power: Калибровочный коэффициент мощности
    :param gas_correct_model: Модель газовой деградации (0-4)
    :param gas_correct_stage_by_stage: Поступенчатый расчёт газа (0/1)
    :param dnum_stages_integrate: Шаг интегрирования по ступеням
    :return: Словарь параметров ЭЦН
    """
    stages = num_stages
    if stages < 0 and esp_id > 0:
        stages = esp_calc_stages_num(
            pump_id=esp_id,
            head_m=head_nom_m,
            q_nom_sm3day=q_nom_sm3day,
        )
        stages = max(1, int(stages))
    if stages < 0:
        stages = max(1, int(head_nom_m / 10))

    return {
        'ESP_ID': esp_id,
        'esp_id': esp_id,
        'num_stages': stages,
        'freq_nom_Hz': freq_nom_hz,
        'ESPfreq_Hz': freq_nom_hz,
        'q_nom_sm3day': q_nom_sm3day,
        'head_nom_m': head_nom_m,
        'calibr_head': calibr_head,
        'calibr_rate': calibr_rate,
        'calibr_power': calibr_power,
        'gas_correct_model': gas_correct_model,
        'gas_correct_stage_by_stage': gas_correct_stage_by_stage,
        'dnum_stages_integrate': dnum_stages_integrate,
    }


def encode_esp_motor(
    motor_id: int = 0,
    p_nom_kw: float = 30,
    u_nom_lin_v: float = 1000,
    f_nom_hz: float = 50,
    eff_nom_fr: float = 0.82,
    cosphi_nom_fr: float = 0.88,
    slip_nom_fr: float = 0.053,
) -> dict:
    """
    Создать словарь параметров двигателя ЭЦН.

    :param motor_id: Тип модели двигателя (0=простой, 2=Гридин)
    :param p_nom_kw: Номинальная мощность, кВт
    :param u_nom_lin_v: Номинальное линейное напряжение, В
    :param f_nom_hz: Номинальная частота, Гц
    :param eff_nom_fr: Номинальный КПД [0, 1]
    :param cosphi_nom_fr: Номинальный коэффициент мощности [0, 1]
    :param slip_nom_fr: Номинальное скольжение [0, 1]
    :return: Словарь параметров двигателя
    """
    return {
        'motor_ID': motor_id,
        'motor_id': motor_id,
        'P_nom_kW': p_nom_kw,
        'p_nom_kw': p_nom_kw,
        'U_nom_lin_V': u_nom_lin_v,
        'u_nom_lin_v': u_nom_lin_v,
        'f_nom_Hz': f_nom_hz,
        'f_nom_hz': f_nom_hz,
        'eff_nom_fr': eff_nom_fr,
        'cosphi_nom_fr': cosphi_nom_fr,
        'slip_nom_fr': slip_nom_fr,
    }


def encode_esp_cable(
    length_m: float = 1000,
    cable_r_omkm: float = 1.18,
    cable_type: int = 1,
) -> dict:
    """
    Создать словарь параметров кабеля ЭЦН.

    :param length_m: Длина кабеля, м
    :param cable_r_omkm: Сопротивление кабеля, Ом/км
    :param cable_type: Тип кабеля (0=нет, 1=3x16 мм²)
    :return: Словарь параметров кабеля
    """
    return {
        'cable_length_m': length_m,
        'cable_R_Omkm': cable_r_omkm,
        'cable_type': cable_type,
    }


def encode_esp_separation(
    calc_mode: int = 0,
    sep_type: int = 0,
    freq_hz: float = 50,
) -> dict:
    """
    Создать словарь параметров газосепаратора ЭЦН.

    :param calc_mode: Режим расчёта сепарации (0 = без сепаратора)
    :param sep_type: Тип газосепаратора (0-29)
    :param freq_hz: Рабочая частота газосепаратора, Гц
    :return: Словарь параметров газосепаратора
    """
    return {
        'sep_calc_mode': calc_mode,
        'gsep_type': sep_type,
        'gsep_freq_Hz': freq_hz,
    }


# ---------------------------------------------------------------------------
# Расчёт параметров насоса
# ---------------------------------------------------------------------------


def esp_head_m(
    qliq_m3day: float,
    esp: dict | None = None,
    freq_hz: float = 50,
    mu_cst: float = -1,
) -> float:
    """
    Напор ЭЦН при заданном расходе, м.

    :param qliq_m3day: Расход жидкости, м³/сут
    :param esp: Словарь параметров ЭЦН (от ``encode_esp_pump``)
    :param freq_hz: Частота вращения, Гц
    :param mu_cst: Вязкость смеси, сСт (-1 = без коррекции)
    :return: Напор ЭЦН, м
    """
    params = esp if esp else {}
    pump = _make_pump(params)
    pump.freq_hz = freq_hz
    return pump.get_head_m(qliq_m3day, mu_cSt=mu_cst)


def esp_power_w(
    qliq_m3day: float,
    esp: dict | None = None,
    freq_hz: float = 50,
    mu_cst: float = -1,
) -> float:
    """
    Потребляемая мощность ЭЦН, Вт.

    :param qliq_m3day: Расход жидкости, м³/сут
    :param esp: Словарь параметров ЭЦН (от ``encode_esp_pump``)
    :param freq_hz: Частота вращения, Гц
    :param mu_cst: Вязкость смеси, сСт (-1 = 1 сСт)
    :return: Мощность, Вт
    """
    params = esp if esp else {}
    pump = _make_pump(params)
    pump.freq_hz = freq_hz
    mu = max(1.0, mu_cst) if mu_cst > 0 else 1.0
    return pump.get_power_W(qliq_m3day, mu_cSt=mu)


def esp_eff_fr(
    qliq_m3day: float,
    esp: dict | None = None,
    freq_hz: float = 50,
    mu_cst: float = -1,
) -> float:
    """
    КПД ЭЦН, б/р [0, 1].

    :param qliq_m3day: Расход жидкости, м³/сут
    :param esp: Словарь параметров ЭЦН (от ``encode_esp_pump``)
    :param freq_hz: Частота вращения, Гц
    :param mu_cst: Вязкость смеси, сСт (-1 = 1 сСт)
    :return: КПД, б/р [0, 1]
    """
    params = esp if esp else {}
    pump = _make_pump(params)
    pump.freq_hz = freq_hz
    mu = max(1.0, mu_cst) if mu_cst > 0 else 1.0
    return pump.get_efficiency(qliq_m3day, mu_cSt=mu)


def esp_rate_max_sm3day(
    esp: dict | None = None,
    freq_hz: float = 50,
    mu_cst: float = -1,
) -> float:
    """
    Максимальный расход ЭЦН, ст. м³/сут.

    :param esp: Словарь параметров ЭЦН (от ``encode_esp_pump``)
    :param freq_hz: Частота вращения, Гц
    :param mu_cst: Вязкость смеси, сСт (-1 = без коррекции)
    :return: Максимальный расход, ст. м³/сут
    """
    params = esp if esp else {}
    pump = _make_pump(params)
    pump.freq_hz = freq_hz
    return pump.rate_max_sm3day(mu_cSt=mu_cst)


def esp_opt_rate_m3day(
    esp: dict | None = None,
    freq_hz: float = 50,
    mu_cst: float = -1,
) -> float:
    """
    Оптимальный расход ЭЦН (максимум КПД), м³/сут.

    Определяется поиском максимального КПД на сетке 20 точек
    от 0 до максимального расхода.

    :param esp: Словарь параметров ЭЦН (от ``encode_esp_pump``)
    :param freq_hz: Частота вращения, Гц
    :param mu_cst: Вязкость смеси, сСт (-1 = без коррекции)
    :return: Оптимальный расход, м³/сут
    """
    params = esp if esp else {}
    pump = _make_pump(params)
    pump.freq_hz = freq_hz
    q_max = pump.rate_max_sm3day(mu_cSt=mu_cst)
    mu = max(1.0, mu_cst) if mu_cst > 0 else 1.0
    best_q, best_eff = q_max * 0.75, 0.0
    for i in range(1, 20):
        q = q_max * i / 20.0
        eff = pump.get_efficiency(q, mu_cSt=mu)
        if eff > best_eff:
            best_eff, best_q = eff, q
    return best_q


def esp_name(pump_id: int) -> str:
    """
    Наименование насоса по ID из БД.

    :param pump_id: ID насоса
    :return: Наименование насоса или строковое представление ID
    """
    try:
        repo = _get_repo()
        p = repo.get_pump(str(int(float(pump_id))))
        return p.name
    except Exception:
        return str(pump_id)


def esp_calc_stages_num(
    pump_id: int = 1006,
    head_m: float = 1000,
    f_nom_hz: float = 0,
    q_nom_sm3day: float = -1,
) -> int:
    """
    Рассчитать число ступеней ЭЦН для заданного напора.

    Загружает насос из БД по ID, вычисляет напор одной ступени при заданном
    расходе и частоте, затем определяет число ступеней как ``head / h_one``.

    :param pump_id: ID насоса из БД
    :param head_m: Требуемый напор, м
    :param f_nom_hz: Частота (0 = номинальная из БД)
    :param q_nom_sm3day: Расход для расчёта напора одной ступени (-1 = из БД)
    :return: Число ступеней
    """
    try:
        repo = _get_repo()
        pump = ESPPump()
        pump.load_from_repository(repo, str(int(pump_id)))
        pump.stage_num = 1
        freq = float(f_nom_hz) if f_nom_hz > 0 else pump.db.freq_hz
        pump.freq_hz = freq
        q = float(q_nom_sm3day) if q_nom_sm3day > 0 else pump.db.rate_nom_sm3day
        h_one = pump.get_head_m(q, stage_num=1)
        if h_one <= 0:
            return max(1, int(head_m / 5))
        return max(1, int(round(head_m / h_one)))
    except Exception:
        return max(1, int(head_m / 5))


def esp_id_by_rate(q_m3day: float) -> int:
    """
    Подобрать ID насоса по расходу.

    Ищет насос в БД с номинальным расходом, ближайшим к заданному.

    :param q_m3day: Требуемый расход, м³/сут
    :return: ID насоса из БД или -1 при ошибке
    """
    try:
        repo = _get_repo()
        best_id, best_diff = -1, float('inf')
        for pid in repo.list_pumps():
            p = repo.get_pump(pid)
            diff = abs(p.rate_nom_sm3day - q_m3day)
            if diff < best_diff:
                best_diff, best_id = diff, int(pid)
        return best_id
    except Exception:
        return -1


# ---------------------------------------------------------------------------
# Расчёт давления ЭЦН с PVT
# ---------------------------------------------------------------------------


def esp_p_atma(
    p_calc_atma: float,
    t_intake_C: float = 50,
    t_dis_C: float = 50,
    esp: dict | None = None,
    feed: dict | str | None = None,
    freq_hz: float = 50,
    calc_along_flow: bool = True,
    param: str = '',
    h_mes_top: float = 1000,
    q_liq_sm3day: float = -1,
    fw_perc: float = -1,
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
    Расчёт давления ЭЦН (на приёме или на выкиде), атм.

    Если ``calc_along_flow=True``: ``p_calc_atma`` — давление на приёме,
    возвращает давление на выкиде.
    Если ``calc_along_flow=False``: ``p_calc_atma`` — давление на выкиде,
    возвращает давление на приёме.

    При ``param='p_int'`` всегда возвращает давление на приёме.

    :param p_calc_atma: Входное давление, атм
    :param t_intake_C: Температура на приёме, °C
    :param t_dis_C: Температура на выкиде, °C
    :param esp: Словарь параметров ЭЦН (от ``encode_esp_pump``)
    :param feed: Словарь или JSON-строка параметров потока
    :param freq_hz: Частота вращения, Гц
    :param calc_along_flow: Направление расчёта (True = по потоку)
    :param param: Запрашиваемый параметр (''=p_dis, 'p_int'=p_int)
    :param h_mes_top: Глубина установки насоса, м
    :param q_liq_sm3day: Дебит жидкости, ст. м³/сут (-1 = из feed)
    :param fw_perc: Обводнённость, % (-1 = из feed)
    :param rp_m3m3: Рабочий ГФ, м³/м³ (-1 = из feed)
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
    esp_params = esp if esp else {}

    try:
        pvt = _resolve_feed(
            feed,
            q_liq_sm3day=q_liq_sm3day,
            fw_perc=fw_perc,
            rp_m3m3=rp_m3m3,
            q_gas_free_sm3day=q_gas_free_sm3day,
            gamma_gas=gamma_gas,
            gamma_oil=gamma_oil,
            gamma_wat=gamma_wat,
            rsb_m3m3=rsb_m3m3,
            pb_atma=pb_atma,
            t_res_C=t_res_C,
            b_oilb_m3m3=b_oilb_m3m3,
            mu_oilb_cP=mu_oilb_cP,
        )
        pump = _make_pump(esp_params)
        pump.freq_hz = freq_hz
        pump.fluid = pvt
        pump.h_mes_top_m = float(h_mes_top)
        t_dis = t_dis_C if t_dis_C > 0 else 0.0
        pump.calc_ESP(p_calc_atma, t_intake_C, t_dis, calc_from_dis=not calc_along_flow)
        if param == 'p_int':
            return pump.p_int_atma
        return pump.p_dis_atma
    except Exception:
        return p_calc_atma


# ---------------------------------------------------------------------------
# Расчёт двигателя
# ---------------------------------------------------------------------------


def esp_motor_calc_mom(
    mom_Nm: float,
    freq_hz: float = 50,
    u_v: float = -1,
    motor: dict | None = None,
    cable: dict | None = None,
    param: str = '',
) -> float:
    """
    Расчёт двигателя по крутящему моменту.

    Вычисляет мощность на валу по моменту и частоте: P = M × ω,
    затем вызывает модель двигателя.

    :param mom_Nm: Крутящий момент на валу, Н·м
    :param freq_hz: Частота питающего напряжения, Гц
    :param u_v: Линейное напряжение, В (-1 = номинальное)
    :param motor: Словарь параметров двигателя (от ``encode_esp_motor``)
    :param cable: Словарь параметров кабеля (от ``encode_esp_cable``)
    :param param: Параметр результата: 'p_shaft_kw', 'eff_d', 'i_a',
        'cosphi', 's_d', '' = p_elec_kw
    :return: Запрошенный параметр двигателя
    """
    motor_params = motor if motor else {}
    cable_params = cable if cable else {}
    m = _make_motor({**motor_params, **cable_params})
    u_lin = u_v if u_v > 0 else m.nom.u_lin_v
    # Крутящий момент → мощность на валу: P = M × ω;  ω = 2π × f × (1 - s_nom)
    omega = 2 * PI * freq_hz * (1.0 - m.nom.s_d)
    p_kw = mom_Nm * omega / 1000.0
    with contextlib.suppress(Exception):
        m.calc_motor(p_kw, freq_hz, u_lin)
    _attrs = {
        'p_shaft_kw': 'p_shaft_kw',
        'eff_d': 'eff_d',
        'i_a': 'i_lin_a',
        'cosphi': 'cosphi',
        's_d': 's_d',
    }
    if param in _attrs:
        return getattr(m.data, _attrs[param])
    return m.data.p_electr_kw


def esp_motor_nameplate(
    motor: dict | None = None,
    cable: dict | None = None,
    freq_hz: float = 50,
    param: str = '',
) -> float:
    """
    Номинальные параметры двигателя (паспортные данные).

    :param motor: Словарь параметров двигателя (от ``encode_esp_motor``)
    :param cable: Словарь параметров кабеля (от ``encode_esp_cable``)
    :param freq_hz: Частота, Гц
    :param param: Параметр результата: 'p_nom_kw', 'u_nom_v', 'eff_nom',
        'cosphi_nom', 'slip_nom', '' = p_nom_kw
    :return: Запрошенный номинальный параметр
    """
    motor_params = motor if motor else {}
    cable_params = cable if cable else {}
    m = _make_motor({**motor_params, **cable_params})
    _attrs = {
        'u_nom_v': 'u_lin_v',
        'eff_nom': 'eff_d',
        'cosphi_nom': 'cosphi',
        'slip_nom': 's_d',
    }
    if param in _attrs:
        return getattr(m.nom, _attrs[param])
    return m.nom.p_shaft_kw


def esp_motor_calc_slip(
    s: float,
    freq_hz: float = 50,
    u_v: float = -1,
    motor: dict | None = None,
    cable: dict | None = None,
    param: str = '',
) -> float:
    """
    Расчёт двигателя по заданному скольжению.

    :param s: Скольжение ротора [0, 1)
    :param freq_hz: Частота питающего напряжения, Гц
    :param u_v: Линейное напряжение, В (-1 = номинальное)
    :param motor: Словарь параметров двигателя (от ``encode_esp_motor``)
    :param cable: Словарь параметров кабеля (от ``encode_esp_cable``)
    :param param: Параметр результата: 'p_shaft_kw', 'eff_d', 'i_a',
        'cosphi', '' = p_elec_kw
    :return: Запрошенный параметр двигателя
    """
    motor_params = motor if motor else {}
    cable_params = cable if cable else {}
    m = _make_motor({**motor_params, **cable_params})
    u_lin = u_v if u_v > 0 else m.nom.u_lin_v
    u_phase = u_lin / ROOT3
    with contextlib.suppress(Exception):
        m._calc_at_slip(max(1e-6, s), u_phase, freq_hz)
    _attrs = {
        'p_shaft_kw': 'p_shaft_kw',
        'eff_d': 'eff_d',
        'i_a': 'i_lin_a',
        'cosphi': 'cosphi',
    }
    if param in _attrs:
        return getattr(m.data, _attrs[param])
    return m.data.p_electr_kw


# ---------------------------------------------------------------------------
# Газосепаратор
# ---------------------------------------------------------------------------


def esp_gassep_name(gsep_type: int) -> str:
    """
    Наименование газосепаратора по типу.

    :param gsep_type: Тип газосепаратора 0-29 (0 = без сепаратора)
    :return: Наименование газосепаратора
    """
    sep_type = int(gsep_type)
    if sep_type <= 0:
        return 'Без газосепаратора'
    gs = GasSeparator(sep_type=sep_type)
    return gs.name


def esp_gassep_ksep_d(
    gsep_type: int,
    gas_frac_d: float,
    qliq_sm3day: float,
    freq_hz: float = 50,
) -> float:
    """
    Коэффициент сепарации [0, 1].

    :param gsep_type: Тип газосепаратора 1-29
    :param gas_frac_d: Объёмная доля газа [0, 1] или %
    :param qliq_sm3day: Расход жидкости, ст. м³/сут
    :param freq_hz: Частота вращения, Гц
    :return: Коэффициент сепарации [0, 1]
    """
    sep_type = int(gsep_type)
    if sep_type <= 0:
        return 0.0
    gs = GasSeparator(sep_type=sep_type, freq_hz=freq_hz)
    # gas_frac_d может быть долей [0,1] или % [0,100] — GasSeparator ожидает %
    gas_pct = gas_frac_d * 100.0 if gas_frac_d <= 1.0 else gas_frac_d
    ksep_pct = gs.calc_separation_factor(gas_pct, qliq_sm3day, freq_hz)
    return ksep_pct / 100.0


# ---------------------------------------------------------------------------
# Полный расчёт системы ЭЦН
# ---------------------------------------------------------------------------


def esp_system_calc(
    p_intake_atma: float = 100,
    t_intake_C: float = 50,
    feed: dict | str | None = None,
    esp: dict | None = None,
    motor: dict | None = None,
    cable: dict | None = None,
    freq_hz: float = 50,
    u_surf_v: float = 0,
    param: str = '',
    q_liq_sm3day: float = -1,
    fw_perc: float = -1,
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
    Полный расчёт системы ЭЦН (насос + двигатель + кабель).

    Выполняет итеративный расчёт: насос → мощность → двигатель → скольжение →
    корректировка частоты → насос (до сходимости).

    :param p_intake_atma: Давление на приёме насоса, атм
    :param t_intake_C: Температура на приёме, °C
    :param feed: Словарь или JSON-строка параметров потока
    :param esp: Словарь параметров ЭЦН (от ``encode_esp_pump``)
    :param motor: Словарь параметров двигателя (от ``encode_esp_motor``)
    :param cable: Словарь параметров кабеля (от ``encode_esp_cable``)
    :param freq_hz: Частота поверхностная, Гц
    :param u_surf_v: Напряжение поверхностное, В (0 = номинальное)
    :param param: Запрашиваемый параметр: 'p_dis', 't_dis', 'power_W',
        'eff_d', 'p_int', '' = p_dis
    :param q_liq_sm3day: Дебит жидкости, ст. м³/сут (-1 = из feed)
    :param fw_perc: Обводнённость, % (-1 = из feed)
    :param rp_m3m3: Рабочий ГФ, м³/м³ (-1 = из feed)
    :param q_gas_free_sm3day: Свободный газ, ст. м³/сут (-1 = нет)
    :param gamma_gas: Удельный вес газа (-1 = из feed)
    :param gamma_oil: Удельный вес нефти (-1 = из feed)
    :param gamma_wat: Удельный вес воды (-1 = из feed)
    :param rsb_m3m3: Газосодержание при pb, м³/м³ (-1 = из feed)
    :param pb_atma: Давление насыщения, атм
    :param t_res_C: Пластовая температура, °C
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb
    :param mu_oilb_cP: Вязкость нефти при pb, сП
    :return: Запрошенный параметр системы ЭЦН
    """
    esp_params = esp if esp else {}
    motor_params = motor if motor else {}
    cable_params = cable if cable else {}

    try:
        pvt = _resolve_feed(
            feed,
            q_liq_sm3day=q_liq_sm3day,
            fw_perc=fw_perc,
            rp_m3m3=rp_m3m3,
            q_gas_free_sm3day=q_gas_free_sm3day,
            gamma_gas=gamma_gas,
            gamma_oil=gamma_oil,
            gamma_wat=gamma_wat,
            rsb_m3m3=rsb_m3m3,
            pb_atma=pb_atma,
            t_res_C=t_res_C,
            b_oilb_m3m3=b_oilb_m3m3,
            mu_oilb_cP=mu_oilb_cP,
        )
        system = ESPSystem()
        system.pump = _make_pump(esp_params)
        system.fluid = pvt

        if motor_params or cable_params:
            system.motor = _make_motor({**motor_params, **cable_params})

        system.calc_esp_system(
            p_intake_atma,
            t_intake_C,
            f_surf_hz=freq_hz,
            u_surf_v=u_surf_v,
        )

        _attrs = {
            'p_int': system.p_int_atma,
            't_dis': system.t_dis_C,
            'power_W': system.power_shaft_W,
            'eff_d': system.eff_d,
        }
        return _attrs.get(param, system.p_dis_atma)
    except Exception:
        return p_intake_atma
