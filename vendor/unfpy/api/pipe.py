"""API-функции для расчёта трубопровода — кодирование и расчёт давления.

Шесть функций:

- ``encode_pipe_construction`` — кодирование параметров конструкции трубы в словарь;
- ``encode_pipe_trajectory`` — кодирование параметров траектории трубы в словарь;
- ``encode_pipe_object`` — кодирование полного объекта трубопровода из траектории
  и диаметра в словарь;
- ``encode_pipe`` — упрощённое кодирование трубопровода из конструкции в словарь;
- ``pipe_p_atma`` — расчёт давления на выходе трубопровода;
- ``pipe_dpdl_atmm`` — низкоуровневый расчёт градиента давления в точке потока.
"""

from __future__ import annotations

import json

from unfpy.flow.gradient import calc_gradient
from unfpy.pipe.pipe import Pipe
from unfpy.pvt.feed import Feed
from unfpy.pvt.io import _resolve_feed_object

# ---------------------------------------------------------------------------
# Кодирование параметров трубы
# ---------------------------------------------------------------------------


def encode_pipe_construction(
    h_list_m: float = 1000,
    diam_list_mm: float = 62,
    roughness_m: float = 0,
    h_vert_m: float = -1,
) -> dict:
    """Кодировать параметры конструкции трубы в словарь.

    Если ``h_vert_m < 0``, вертикальная высота полагается равной длине трубы
    (вертикальная труба).

    :param h_list_m: Длина трубы, м. Type: float. Default: 1000
    :param diam_list_mm: Внутренний диаметр, мм. Type: float. Default: 62
    :param roughness_m: Шероховатость стенки, м. Type: float. Default: 0
    :param h_vert_m: Вертикальная высота, м (<0=совпадает с длиной). Type: float. Default: -1
    :return: Словарь с параметрами конструкции. Type: dict
    """
    length = float(h_list_m)
    diam = float(diam_list_mm)
    rough = float(roughness_m)
    hv = float(h_vert_m)
    h_vert = hv if hv > 0 else -length

    return {
        'h_list_m': length,
        'diam_list_mm': diam,
        'roughness_m': rough,
        'h_vert_m': h_vert,
    }


def encode_pipe_trajectory(
    h_list_m: float = 1000,
    h_vert_m: float = -1,
) -> dict:
    """Кодировать параметры траектории трубы в словарь.

    Если ``h_vert_m < 0``, вертикальная высота полагается равной длине трубы.

    :param h_list_m: Длина трубы, м. Type: float. Default: 1000
    :param h_vert_m: Вертикальная высота, м (<0=совпадает с длиной). Type: float. Default: -1
    :return: Словарь с параметрами траектории. Type: dict
    """
    length = float(h_list_m)
    hv = float(h_vert_m)
    h_vert = hv if hv > 0 else -length

    return {
        'h_list_m': length,
        'h_vert_m': h_vert,
    }


def encode_pipe_object(
    trajectory: dict | None = None,
    diam: dict | None = None,
    flow_correlation: int = 0,
    flow_along_coord: bool = True,
    calibr_grav: float = 1,
    calibr_fric: float = 1,
    h_start_m: float = -1e10,
    h_end_m: float = 1e10,
    znlf: bool = False,
) -> dict:
    """Кодировать параметры объекта трубопровода в словарь.

    Объединяет траекторию и диаметр в единый словарь с параметрами потока.

    :param trajectory: Словарь траектории (от ``encode_pipe_trajectory``). Type: dict. Default: None
    :param diam: Словарь конструкции/диаметра (от ``encode_pipe_construction``). Type: dict. Default: None
    :param flow_correlation: Код корреляции потока (0=BB, 1=Ansari и т.д.). Type: int. Default: 0
    :param flow_along_coord: Поток по направлению координаты. Type: bool. Default: True
    :param calibr_grav: Калибровочный коэффициент гравитации. Type: float. Default: 1
    :param calibr_fric: Калибровочный коэффициент трения. Type: float. Default: 1
    :param h_start_m: Начальная глубина, м. Type: float. Default: -1e10
    :param h_end_m: Конечная глубина, м. Type: float. Default: 1e10
    :param znlf: Игнорировать неньютоновские эффекты. Type: bool. Default: False
    :return: Словарь с параметрами трубопровода. Type: dict
    """
    traj = trajectory if trajectory is not None else {}
    diam_d = diam if diam is not None else {}

    length = float(traj.get('h_list_m', 1000.0))
    h_vert = float(traj.get('h_vert_m', -length))
    pipe_diam = float(diam_d.get('diam_list_mm', 62.0))
    roughness = float(diam_d.get('roughness_m', 0.0))

    return {
        'h_list_m': length,
        'h_vert_m': h_vert,
        'diam_list_mm': pipe_diam,
        'roughness_m': roughness,
        'flow_correlation': int(flow_correlation),
        'flow_along_coord': flow_along_coord,
        'calibr_grav': float(calibr_grav),
        'calibr_fric': float(calibr_fric),
        'h_start_m': float(h_start_m),
        'h_end_m': float(h_end_m),
        'znlf': znlf,
    }


def encode_pipe(
    construction: dict | None = None,
    flow_correlation: int = 0,
    flow_along_coord: bool = True,
    calibr_grav: float = 1,
    calibr_fric: float = 1,
    h_start_m: float = -1e10,
    h_end_m: float = 1e10,
    znlf: bool = False,
) -> dict:
    """Кодировать параметры трубопровода из конструкции в словарь.

    Упрощённый вариант ``encode_pipe_object`` — принимает конструкцию
    вместо раздельных ``trajectory`` + ``diam``.

    :param construction: Словарь конструкции (от ``encode_pipe_construction``). Type: dict. Default: None
    :param flow_correlation: Код корреляции потока. Type: int. Default: 0
    :param flow_along_coord: Поток по направлению координаты. Type: bool. Default: True
    :param calibr_grav: Калибровочный коэффициент гравитации. Type: float. Default: 1
    :param calibr_fric: Калибровочный коэффициент трения. Type: float. Default: 1
    :param h_start_m: Начальная глубина, м. Type: float. Default: -1e10
    :param h_end_m: Конечная глубина, м. Type: float. Default: 1e10
    :param znlf: Игнорировать неньютоновские эффекты. Type: bool. Default: False
    :return: Словарь с параметрами трубопровода. Type: dict
    """
    c = construction if construction is not None else {}
    length = float(c.get('h_list_m', 1000.0))
    h_vert = float(c.get('h_vert_m', -length))
    pipe_diam = float(c.get('diam_list_mm', 62.0))
    roughness = float(c.get('roughness_m', 0.0))

    return {
        'h_list_m': length,
        'h_vert_m': h_vert,
        'diam_list_mm': pipe_diam,
        'roughness_m': roughness,
        'flow_correlation': int(flow_correlation),
        'flow_along_coord': flow_along_coord,
        'calibr_grav': float(calibr_grav),
        'calibr_fric': float(calibr_fric),
        'h_start_m': float(h_start_m),
        'h_end_m': float(h_end_m),
        'znlf': znlf,
    }


# ---------------------------------------------------------------------------
# Внутренние хелперы
# ---------------------------------------------------------------------------


def _parse_pipe_dict(pipe_input: dict | str | None) -> dict:
    """Разобрать параметры трубы в словарь.

    :param pipe_input: Словарь, JSON-строка или None.
    :return: Словарь параметров трубы. Type: dict
    """
    if pipe_input is None:
        return {}
    if isinstance(pipe_input, dict):
        return dict(pipe_input)
    s = str(pipe_input).strip()
    if not s:
        return {}
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        return {}


def _parse_feed_dict(feed: dict | str | Feed | None) -> dict | str | Feed | None:
    """Разобрать feed-параметры.

    :param feed: Словарь, JSON-строка, объект Feed или None.
    :return: Словарь, JSON-строка, объект Feed или None.
    """
    if feed is None:
        return None
    if isinstance(feed, (dict, Feed)):
        return feed
    s = str(feed).strip()
    if not s:
        return None
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        # Возможно, это VBA JSON — пробуем передать как строку
        return s


def _make_pipe(pipe_params: dict, t_in_C: float) -> Pipe:
    """Создать и инициализировать объект Pipe из словаря параметров.

    :param pipe_params: Словарь параметров трубопровода. Type: dict
    :param t_in_C: Температура на входе, °C. Type: float
    :return: Инициализированный объект Pipe. Type: Pipe
    """
    length = float(pipe_params.get('h_list_m', 1000.0))
    if length <= 0:
        length = 1000.0
    diam = float(pipe_params.get('diam_list_mm', 62.0))

    # theta=90° для вертикальной трубы
    theta = 90.0

    pipe = Pipe()
    pipe.init_simple(length, diam, t_in_C, t_in_C, theta)

    pipe.param.correlation = int(pipe_params.get('flow_correlation', 0))
    pipe.param.flow_along_coord = bool(pipe_params.get('flow_along_coord', True))
    pipe.param.calc_along_coord = True
    pipe.calibr_grav = float(pipe_params.get('calibr_grav', 1.0))
    pipe.calibr_fric = float(pipe_params.get('calibr_fric', 1.0))

    return pipe


def _make_pvt_from_pipe_args(
    feed: dict | str | Feed | None,
    q_liq_sm3day: float = -1e8,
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
    """Создать объект Feed из feed-параметров для расчёта трубы.

    Приоритет:
    1. Явно заданные gamma_gas, gamma_oil, gamma_wat, rsb_m3m3
    2. feed как словарь, JSON-строка или объект Feed
    3. Значения по умолчанию

    :param feed: Словарь, JSON-строка или объект Feed с параметрами флюида.
    :param q_liq_sm3day: Дебит жидкости, ст. м³/сут.
    :param fw_perc: Обводнённость, %.
    :param rp_m3m3: Газовый фактор, м³/м³.
    :param q_gas_free_sm3day: Свободный газ, ст. м³/сут.
    :param gamma_gas: Удельный вес газа.
    :param gamma_oil: Удельный вес нефти.
    :param gamma_wat: Удельный вес воды.
    :param rsb_m3m3: Газосодержание при давлении насыщения, м³/м³.
    :param pb_atma: Давление насыщения, атм.
    :param t_res_C: Пластовая температура, °C.
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м³/м³.
    :param mu_oilb_cP: Вязкость нефти при pb, сП.
    :return: Инициализированный объект Feed. Type: Feed
    """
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
            # Дебиты из feed, если не заданы явно
            if q_liq_sm3day <= -1e7 and 'q_liq_sm3day' in feed:
                q_liq_sm3day = float(feed['q_liq_sm3day'])
            if fw_perc < 0 and 'fw_perc' in feed:
                fw_perc = float(feed['fw_perc'])
            elif fw_perc < 0 and 'fw_fr' in feed:
                fw_perc = float(feed['fw_fr']) * 100.0
            if rp_m3m3 < 0 and 'rp_m3m3' in feed:
                rp_m3m3 = float(feed['rp_m3m3'])
            if q_gas_free_sm3day < 0 and 'q_gas_free_sm3day' in feed:
                q_gas_free_sm3day = float(feed['q_gas_free_sm3day'])
        elif isinstance(feed, Feed):
            pvt = feed
            _apply_calibration_to_pvt(pvt, pb_atma, t_res_C, b_oilb_m3m3, mu_oilb_cP)
        elif isinstance(feed, str):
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
    if q_liq_sm3day > 0 and q_liq_sm3day < 1e7:
        pvt.q_liq_sm3day = q_liq_sm3day
    if fw_perc >= 0:
        pvt.fw_fr = fw_perc / 100.0
    if rp_m3m3 >= 0:
        pvt.rp_m3m3 = rp_m3m3
    if q_gas_free_sm3day >= 0:
        pvt.q_gas_free_sm3day = q_gas_free_sm3day

    return pvt


def _apply_calibration_to_pvt(
    pvt: Feed,
    pb_atma: float | None,
    t_res_C: float | None,
    b_oilb_m3m3: float | None,
    mu_oilb_cP: float | None,
) -> None:
    """Применить калибровочные параметры к объекту Feed, если заданы.

    :param pvt: Объект Feed.
    :param pb_atma: Давление насыщения, атм.
    :param t_res_C: Пластовая температура, °C.
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м³/м³.
    :param mu_oilb_cP: Вязкость нефти при pb, сП.
    """
    from unfpy.pvt.io import _apply_calibration

    _apply_calibration(pvt, pb_atma, t_res_C, b_oilb_m3m3, mu_oilb_cP)


# ---------------------------------------------------------------------------
# Расчётные функции
# ---------------------------------------------------------------------------


def pipe_p_atma(
    p_calc_from_atma: float,
    t_calc_from_C: float,
    pipe_object: dict | str | None = None,
    feed: dict | str | Feed | None = None,
    calc_along_coord: bool = True,
    q_liq_sm3day: float = -1e8,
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
    """Рассчитать давление на выходе трубопровода.

    Создаёт объект ``Pipe``, настраивает PVT по параметрам флюида
    и интегрирует градиент давления вдоль трубы методом Рунге-Кутты.

    :param p_calc_from_atma: Давление на входе, атма. Type: float
    :param t_calc_from_C: Температура на входе, °C. Type: float
    :param pipe_object: Параметры трубы (словарь или JSON-строка).
        Type: Union[dict, str, None]. Default: None
    :param feed: Параметры флюида (словарь, JSON-строка или объект Feed).
        Type: Union[dict, str, Feed, None]. Default: None
    :param calc_along_coord: Расчёт по направлению координаты. Type: bool. Default: True
    :param q_liq_sm3day: Дебит жидкости, ст. м³/сут (<-1e7=из feed). Type: float. Default: -1e8
    :param fw_perc: Обводнённость, % (<0=из feed). Type: float. Default: -1
    :param rp_m3m3: Газовый фактор, м³/м³ (<0=авто). Type: float. Default: -1
    :param q_gas_free_sm3day: Свободный газ, ст. м³/сут (<0=нет).
        Type: float. Default: -1
    :param gamma_gas: Удельный вес газа (воздух=1). Type: float. Default: -1
    :param gamma_oil: Удельный вес нефти (вода=1). Type: float. Default: -1
    :param gamma_wat: Удельный вес воды (вода=1). Type: float. Default: -1
    :param rsb_m3m3: Газосодержание при давлении насыщения, м³/м³. Type: float. Default: -1
    :param pb_atma: Давление насыщения, атм. Type: float. Default: None
    :param t_res_C: Пластовая температура, °C. Type: float. Default: None
    :param b_oilb_m3m3: Объёмный коэффициент нефти при pb, м³/м³. Type: float. Default: None
    :param mu_oilb_cP: Вязкость нефти при pb, сП. Type: float. Default: None
    :return: Давление на выходе, атма. Type: float
    """
    p_in = float(p_calc_from_atma)
    t_in = float(t_calc_from_C)

    # Разбираем параметры трубы
    pipe_params = _parse_pipe_dict(pipe_object)

    # Создаём и настраиваем объект трубы
    pipe = _make_pipe(pipe_params, t_in)
    pipe.param.calc_along_coord = bool(calc_along_coord)

    # Перекрываем калибровки, если переданы в pipe_params
    if 'calibr_grav' in pipe_params:
        pipe.calibr_grav = float(pipe_params['calibr_grav'])
    if 'calibr_fric' in pipe_params:
        pipe.calibr_fric = float(pipe_params['calibr_fric'])

    # Создаём объект PVT с параметрами флюида
    pvt = _make_pvt_from_pipe_args(
        feed=feed,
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
    pipe.fluid = pvt

    # Рассчитываем давление на выходе
    pt = pipe.calc_pipe(p_in, t_in)
    return pt.p_atma


def pipe_dpdl_atmm(
    d_m: float,
    p_atma: float,
    ql_rcm3day: float,
    qg_rcm3day: float,
    mu_oil_cp: float = 0.7,
    mu_gas_cp: float = 0.0122,
    sigma_oil_gas_Nm: float = 0.025,
    rho_liq_kgm3: float = 860,
    rho_gas_kgm3: float = 0.73,
    eps_m: float = 0.0001,
    theta_deg: float = 90,
    flow_correlation: int = 1,
    calibr_grav: float = 1,
    calibr_fric: float = 1,
    param_out: int = 0,
) -> float:
    """Рассчитать градиент давления в точке многофазного потока.

    Низкоуровневая функция — вызывает корреляцию напрямую без PVT-расчёта.
    Позволяет получить полный градиент, а также его гравитационную
    и friction-составляющие по отдельности.

    :param d_m: Внутренний диаметр трубы, м. Type: float
    :param p_atma: Давление, атма. Type: float
    :param ql_rcm3day: Дебит жидкости в пластовых условиях, м³/сут. Type: float
    :param qg_rcm3day: Дебит газа в пластовых условиях, м³/сут. Type: float
    :param mu_oil_cp: Вязкость нефти, сП. Type: float. Default: 0.7
    :param mu_gas_cp: Вязкость газа, сП. Type: float. Default: 0.0122
    :param sigma_oil_gas_Nm: Поверхностное натяжение нефть/газ, Н/м. Type: float. Default: 0.025
    :param rho_liq_kgm3: Плотность жидкости, кг/м³. Type: float. Default: 860
    :param rho_gas_kgm3: Плотность газа, кг/м³. Type: float. Default: 0.73
    :param eps_m: Шероховатость стенки, м. Type: float. Default: 0.0001
    :param theta_deg: Угол наклона от горизонтали, градусы. Type: float. Default: 90
    :param flow_correlation: Код корреляции (0=BB, 1=Ansari и т.д.). Type: int. Default: 1
    :param calibr_grav: Калибровочный коэффициент гравитации. Type: float. Default: 1
    :param calibr_fric: Калибровочный коэффициент трения. Type: float. Default: 1
    :param param_out: Выходной параметр: 0=полный градиент, 1=гравитация, 2=трение. Type: int. Default: 0
    :return: Градиент давления, атм/м. Type: float
    """
    result = calc_gradient(
        correlation=int(flow_correlation),
        d_m=float(d_m),
        theta_deg=float(theta_deg),
        eps_m=float(eps_m),
        ql_rcm3day=float(ql_rcm3day),
        qg_rcm3day=float(qg_rcm3day),
        mu_liq_cp=float(mu_oil_cp),
        mu_gas_cp=float(mu_gas_cp),
        sigma_l_Nm=float(sigma_oil_gas_Nm),
        rho_liq_kgm3=float(rho_liq_kgm3),
        rho_gas_kgm3=float(rho_gas_kgm3),
        p_atma=float(p_atma),
        calibr_grav=float(calibr_grav),
        calibr_fric=float(calibr_fric),
    )

    if param_out == 1:
        return result.dp_dl_grav
    if param_out == 2:
        return result.dp_dl_fric
    return result.dp_dl
