"""IPR API-функции — расчёт индекса притока по методу Фогеля.

Функции с префиксом ``ipr_`` позволяют:

- кодировать параметры IPR в словарь (``encode_ipr``)
- рассчитывать дебит жидкости по забойному давлению (``ipr_q_liq_sm3day``)
- рассчитывать забойное давление по дебиту (``ipr_pwf_atma``)
- рассчитывать индекс производительности (``ipr_pi_sm3dayatm``)
- строить кривую IPR (``ipr_crv``)

Параметры IPR можно задать двумя способами:

1. Через словарь или JSON-строку в параметре ``ipr``
2. Через отдельные параметры ``p_res_atma``, ``q_test_sm3day``, ``pwf_test_atma``
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from unfpy.reservoir.ipr import IPRVogel

if TYPE_CHECKING:
    pass


# ---------------------------------------------------------------------------
# Вспомогательные функции
# ---------------------------------------------------------------------------


def _resolve_ipr(
    ipr: dict | str | None = None,
    p_res_atma: float = 250,
    q_test_sm3day: float = 50,
    pwf_test_atma: float = 100,
) -> IPRVogel:
    """
    Создать объект IPRVogel из параметров.

    Приоритет:
    1. Если задан ``ipr`` — параметры извлекаются из него:
       dict используется напрямую, JSON-строка парсится.
    2. Иначе — используются отдельные параметры ``p_res_atma``,
       ``q_test_sm3day``, ``pwf_test_atma``.

    :param ipr: Словарь или JSON-строка с параметрами IPR.
        Type: Union[dict, str, None]. Default: None
    :param p_res_atma: Пластовое давление, атма. Type: float. Default: 250
    :param q_test_sm3day: Дебит при испытании, ст. м3/сут. Type: float. Default: 50
    :param pwf_test_atma: Забойное давление при испытании, атма. Type: float. Default: 100
    :return: Объект IPRVogel. Type: IPRVogel
    """
    if ipr is not None:
        if isinstance(ipr, str):
            params = json.loads(ipr)
        else:
            params = ipr
        p_res_atma = float(params.get('p_res_atma', p_res_atma))
        q_test_sm3day = float(params.get('q_test_sm3day', q_test_sm3day))
        pwf_test_atma = float(params.get('pwf_test_atma', pwf_test_atma))

    ipr_obj = IPRVogel()
    ipr_obj.p_res_atma = p_res_atma
    ipr_obj.q_test_sm3day = q_test_sm3day
    ipr_obj.p_test_atma = pwf_test_atma
    return ipr_obj


# ---------------------------------------------------------------------------
# Кодирование IPR
# ---------------------------------------------------------------------------


def encode_ipr(
    p_res_atma: float = 250,
    q_test_sm3day: float = 50,
    pwf_test_atma: float = 100,
) -> dict:
    """
    Создать словарь параметров IPR по методу Фогеля.

    Возвращает словарь с ключами ``p_res_atma``, ``q_test_sm3day``,
    ``pwf_test_atma``, который можно передавать в другие IPR-функции
    или сериализовать в JSON.

    :param p_res_atma: Пластовое давление, атма. Type: float. Default: 250
    :param q_test_sm3day: Дебит при испытании, ст. м3/сут. Type: float. Default: 50
    :param pwf_test_atma: Забойное давление при испытании, атма. Type: float. Default: 100
    :return: Словарь с параметрами IPR. Type: dict
    :rtype: dict
    """
    return {
        'p_res_atma': p_res_atma,
        'q_test_sm3day': q_test_sm3day,
        'pwf_test_atma': pwf_test_atma,
    }


# ---------------------------------------------------------------------------
# Расчётные функции
# ---------------------------------------------------------------------------


def ipr_q_liq_sm3day(
    p_wf_atma: float,
    ipr: dict | str | None = None,
    p_res_atma: float = 250,
    q_test_sm3day: float = 50,
    pwf_test_atma: float = 100,
) -> float:
    """
    Рассчитать дебит жидкости по забойному давлению, ст. м3/сут.

    Использует метод Фогеля для расчёта дебита при заданном
    забойном давлении flowing.

    :param p_wf_atma: Забойное давление, атма. Type: float
    :param ipr: Словарь или JSON-строка с параметрами IPR.
        Type: Union[dict, str, None]. Default: None
    :param p_res_atma: Пластовое давление, атма. Type: float. Default: 250
    :param q_test_sm3day: Дебит при испытании, ст. м3/сут. Type: float. Default: 50
    :param pwf_test_atma: Забойное давление при испытании, атма. Type: float. Default: 100
    :return: Дебит жидкости, ст. м3/сут. Type: float
    :rtype: float
    """
    ipr_obj = _resolve_ipr(
        ipr=ipr,
        p_res_atma=p_res_atma,
        q_test_sm3day=q_test_sm3day,
        pwf_test_atma=pwf_test_atma,
    )
    return ipr_obj.calc_q_liq_sm3day(p_wf_atma)


def ipr_pwf_atma(
    q_liq_sm3day: float = 0,
    ipr: dict | str | None = None,
    p_res_atma: float = 250,
    q_test_sm3day: float = 50,
    pwf_test_atma: float = 100,
) -> float:
    """
    Рассчитать забойное давление по дебиту жидкости, атм.

    Решает обратную задачу: определяет забойное давление,
    соответствующее заданному дебиту жидкости, методом бисекции.

    :param q_liq_sm3day: Дебит жидкости, ст. м3/сут. Type: float. Default: 0
    :param ipr: Словарь или JSON-строка с параметрами IPR.
        Type: Union[dict, str, None]. Default: None
    :param p_res_atma: Пластовое давление, атма. Type: float. Default: 250
    :param q_test_sm3day: Дебит при испытании, ст. м3/сут. Type: float. Default: 50
    :param pwf_test_atma: Забойное давление при испытании, атма. Type: float. Default: 100
    :return: Забойное давление, атм. Type: float
    :rtype: float
    """
    ipr_obj = _resolve_ipr(
        ipr=ipr,
        p_res_atma=p_res_atma,
        q_test_sm3day=q_test_sm3day,
        pwf_test_atma=pwf_test_atma,
    )
    return ipr_obj.calc_p_wf_atma(q_liq_sm3day)


def ipr_pi_sm3dayatm(
    ipr: dict | str | None = None,
    p_res_atma: float = 250,
    q_test_sm3day: float = 50,
    pwf_test_atma: float = 100,
) -> float:
    """
    Рассчитать индекс производительности, ст. м3/(сут·атм).

    Вычисляет PI (Productivity Index) как отношение тестового дебита
    к разности пластового и тестового забойного давлений.

    :param ipr: Словарь или JSON-строка с параметрами IPR.
        Type: Union[dict, str, None]. Default: None
    :param p_res_atma: Пластовое давление, атма. Type: float. Default: 250
    :param q_test_sm3day: Дебит при испытании, ст. м3/сут. Type: float. Default: 50
    :param pwf_test_atma: Забойное давление при испытании, атма. Type: float. Default: 100
    :return: Индекс производительности, ст. м3/(сут·атм). Type: float
    :rtype: float
    """
    ipr_obj = _resolve_ipr(
        ipr=ipr,
        p_res_atma=p_res_atma,
        q_test_sm3day=q_test_sm3day,
        pwf_test_atma=pwf_test_atma,
    )
    return ipr_obj.pi_sm3day_atm


def ipr_crv(
    ipr: dict | str | None = None,
    p_res_atma: float = 250,
    q_test_sm3day: float = 50,
    pwf_test_atma: float = 100,
    num_points: int = 20,
) -> dict:
    """
    Построить кривую IPR и вернуть словарь с массивами x и y.

    Возвращает словарь с ключами:

    - ``x`` — список значений забойного давления, атма
    - ``y`` — список значений дебита жидкости, ст. м3/сут
    - ``x_name`` — имя оси x (``'p_wf_atma'``)
    - ``y_name`` — имя оси y (``'q_liq_sm3day'``)

    :param ipr: Словарь или JSON-строка с параметрами IPR.
        Type: Union[dict, str, None]. Default: None
    :param p_res_atma: Пластовое давление, атма. Type: float. Default: 250
    :param q_test_sm3day: Дебит при испытании, ст. м3/сут. Type: float. Default: 50
    :param pwf_test_atma: Забойное давление при испытании, атма. Type: float. Default: 100
    :param num_points: Количество точек на кривой. Type: int. Default: 20
    :return: Словарь с массивами кривой IPR. Type: dict
    :rtype: dict
    """
    ipr_obj = _resolve_ipr(
        ipr=ipr,
        p_res_atma=p_res_atma,
        q_test_sm3day=q_test_sm3day,
        pwf_test_atma=pwf_test_atma,
    )
    curve = ipr_obj.build_ipr_curve(n_points=num_points)

    return {
        'x': list(curve.x),
        'y': list(curve.y),
        'x_name': curve.x_name,
        'y_name': curve.y_name,
    }
