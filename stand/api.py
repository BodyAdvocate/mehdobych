"""Расчетные методы стенда без сети: по пути метода и телу запроса возвращают ответ.

Этим модулем пользуются и локальный сервер (stand/server.py), и версия для браузера (Pyodide, папка site/):
там нет ни сокетов, ни потоков, поэтому здесь только стандартные json, math и блокировка."""

from __future__ import annotations

import json
import math
import threading
import time
import traceback
from collections import OrderedDict

from stand import engine
from stand import motor
from stand import annulus

_lock = threading.Lock()  # расчеты идут по одному: ядро однопоточное
_tl = threading.local()  # на поток запроса: был ли в вызове настоящий расчет, а не ответ из кэша
_cache: 'OrderedDict[str, dict]' = OrderedDict()
CACHE_SIZE = 128


def clean(o):
    """Готовим результат к JSON: убираем служебные поля, NaN и типы numpy."""
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items() if not str(k).startswith('_')}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, bool) or o is None or isinstance(o, str):
        return o
    if isinstance(o, int):
        return o
    try:
        f = float(o)
    except (TypeError, ValueError):
        return str(o)
    return f if math.isfinite(f) else None


def _cached(kind: str, payload: dict, fn):
    key = kind + json.dumps(payload, sort_keys=True)
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
        _tl.miss = True
        res = clean(fn())
        _cache[key] = res
        if len(_cache) > CACHE_SIZE:
            _cache.popitem(last=False)
        return res


def api(path: str, body: dict) -> dict:
    case = engine.Case.from_dict(body.get('case'))
    if path == '/api/calc':
        return _cached('calc', case.to_dict(), lambda: engine.calc(case))
    if path == '/api/pvt':
        if body.get('brief'):  # только сводка: нужна панели параметров на вкладке чувствительности
            return _cached('fluid', case.to_dict(), lambda: {'summary': engine.fluid_summary(case), 'case': case.to_dict()})
        d = case.to_dict()
        for k in engine.NOT_FLUID:  # свойства флюида не зависят от конструкции и насоса: не плодим записи в кэше
            if k != 'gas_model':  # от типа насоса зависят пороги по газу на графике свободного газа
                d.pop(k, None)
        temps = [float(t) for t in (body.get('temps') or [])][:engine.T_CURVE_N] or None
        t2 = float(body['t2']) if body.get('t2') is not None else None   # вторая температура кривых (вид «Две температуры»)
        if body.get('comp'):  # состав после сепарации зависит от всей скважины и насоса: ключ кэша по всем параметрам
            return _cached('pvtc', {'c': case.to_dict(), 't': temps, 't2': t2}, lambda: engine.calc_pvt(case, temps=temps, comp=True, t2=t2))
        return _cached('pvt', {'c': d, 't': temps, 't2': t2}, lambda: engine.calc_pvt(case, temps=temps, t2=t2))
    if path == '/api/bench':
        return _cached('bench', case.to_dict(), lambda: engine.calc_bench(case))
    if path == '/api/motor':
        d = case.to_dict()
        for k in engine.MOTOR_KEYS:  # насос от электрической части не зависит: его расчет берем из кэша
            d.pop(k, None)
        rb = _cached('bench-m', d, lambda: engine.calc_bench(case))
        return _cached('motor', case.to_dict(), lambda: motor.calc_motor(case, rb))
    if path == '/api/ann':
        return _cached('ann', case.to_dict(), lambda: annulus.calc_annulus(case))
    if path == '/api/path':
        return _cached('path', case.to_dict(), lambda: engine.calc_path(case))
    if path == '/api/temp':
        return _cached('temp', case.to_dict(), lambda: engine.calc_temp(case))
    if path == '/api/choke':
        return _cached('choke', case.to_dict(), lambda: engine.calc_choke(case))
    if path == '/api/sep':
        pkv = body.get('pkv')
        pkv = float(pkv) if pkv is not None else None
        return _cached('sep', {'c': case.to_dict(), 'pkv': pkv}, lambda: engine.calc_sep(case, pkv=pkv))
    if path == '/api/sens':
        delta = float(body.get('delta', 0.2))
        return _cached('sens', {'c': case.to_dict(), 'd': delta}, lambda: engine.calc_sensitivity(case, delta))
    if path == '/api/family':
        key = str(body.get('key', 'fw'))
        if key != 'corr' and key not in engine.PARAM_BY_KEY:
            raise ValueError('неизвестный параметр: ' + key)
        values = [float(v) for v in body.get('values', [])][:9]
        if not values:
            raise ValueError('не заданы значения параметра')
        return _cached('fam', {'c': case.to_dict(), 'k': key, 'v': values},
                       lambda: engine.calc_family(case, key, values))
    raise KeyError(path)


def api_timed(path: str, body: dict) -> tuple:
    """Тот же вызов, что api(), плюс был ли ответ целиком из кэша и сколько он шел, мс.
    По этому интерфейс решает, считать ли стенд на ходу ползунка или после того, как его отпустили."""
    _tl.miss = False
    t0 = time.perf_counter()
    data = api(path, body)
    return data, not _tl.miss, (time.perf_counter() - t0) * 1000.0


def call_json(path: str, body: str = '') -> str:
    """Один вызов метода строкой JSON на входе и на выходе: так стенд зовет расчет из браузера."""
    try:
        if path == '/api/meta':
            data = clean(engine.meta())
        else:
            data, cached, ms = api_timed(path, json.loads(body) if body else {})
            return json.dumps({'ok': True, 'data': data, 'cached': cached, 'ms': round(ms, 1)}, ensure_ascii=False)
        return json.dumps({'ok': True, 'data': data}, ensure_ascii=False)
    except KeyError:
        return json.dumps({'ok': False, 'error': 'нет такого метода'}, ensure_ascii=False)
    except Exception as e:  # расчет не должен ронять страницу
        return json.dumps({'ok': False, 'error': f'{type(e).__name__}: {e}', 'trace': traceback.format_exc()}, ensure_ascii=False)
