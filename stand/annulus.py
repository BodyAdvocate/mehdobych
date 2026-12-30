"""Затруб скважины с ЭЦН: динамический уровень.

Три модели (Case.ann_model):
  0. Простая оценка, как было в стенде: над уровнем газ по барометрической формуле (z = 1), под уровнем
     мертвая нефть с плотностью в стандартных условиях.
  1. Схема Unifloc VBA (CWellESP.calc_from_pwf, шаг 4):
       а) флюид затруба (CWellSeparation.calc_separation): нефть, дегазированная на 99% при затрубном давлении,
          без воды; через нее идет весь отсепарированный газ (естественная сепарация + газосепаратор);
       б) «только газ»: газовый столб от приема вверх до устья. Давление на устье в этом расчете = предельное
          затрубное давление: при большем уровень отжимается до приема;
       в) «жидкость с барботажем»: тот же газ всплывает через неподвижную нефть (расход жидкости 0,1 м3/сут,
          корреляция Ансари), расчет от приема вверх. Столб легче мертвой нефти;
       г) заданное затрубное давление выше предельного: срезается до предельного, уровень на приеме.
          Столб с барботажем доходит до устья с давлением не ниже заданного: затруб залит.
          Иначе газ считается от устья вниз, уровень = пересечение двух кривых давления.
     Затруб в VBA заменяется трубой диаметром «колонна минус НКТ минус две стенки» (pipe_diam_subtract).
     Сечение такой трубы в несколько раз меньше настоящего кольца, скорость газа завышена.
  2. То же, что 1, но диаметр трубы подобран так, чтобы ее сечение равнялось площади кольца.

Температура в затрубе: линейно от устьевой до температуры на глубине приема (в VBA своя тепловая модель).
Сверить числа с VBA нечем: в примерах Unifloc нет тетрадки со скважиной с ЭЦН. Сверен только градиент Ансари (ex055).
"""
from __future__ import annotations

import math

import numpy as np

from stand import engine as E
from unfpy.pvt.model import feed_mod_after_separation

WALL_MM = 5.0  # толщина стенки НКТ, мм (значение по умолчанию в VBA)
ZNLF_RATE = 0.1  # расход жидкости при барботаже, м3/сут (const_ZNLF_rate)
K_DEGAS = 0.99  # доля газа, отделенная от нефти затруба при затрубном давлении
CORR_GAS, CORR_ANSARI = 10, 1
N_PTS = 61
Q_GAS_MIN = 0.01  # ст. м3/сут: чтобы расчет «только газ» не делил на ноль, когда свободного газа нет


def d_tub_out(c) -> float:
    return c.d_tub + 2.0 * WALL_MM


def d_pipe(c, model: int) -> float:
    """Диаметр трубы, которой заменяется затруб, мм.

    Модель 1 (умолчание, как в VBA): pipe_diam_subtract = колонна минус НКТ минус две стенки. Это гидравлический диаметр
    кольца; площадь по нему в (D + d)/(D - d) раз меньше площади кольца (130 и 62 мм: 26 против 92 см2), скорость газа
    и доля газа в столбе завышены, уровень выше. Модель 2: труба с площадью кольца. Умолчание оставлено за VBA до сверки
    с замерами уровня (решение от 30.12.2026), разбор в NOTES_unfpy.md, раздел «Затруб».
    """
    if model == 2:
        return math.sqrt(max(c.d_cas ** 2 - d_tub_out(c) ** 2, 100.0))
    return max(c.d_cas - d_tub_out(c), 10.0)


def area_cm2(d_mm: float) -> float:
    return math.pi * d_mm ** 2 / 4.0 / 100.0


def point(c, q: float, p_int: float, t_int: float) -> dict:
    """Что приходит на прием и сколько газа уходит в затруб, ст. м3/сут (свободный газ до сепарации минус после)."""
    feed = E.make_feed(c, q)
    sep = E._separation(c, feed, q, p_int, t_int)
    a, b = feed.clone(), sep['feed'].clone()
    a.calc(p_int, t_int)
    b.calc(p_int, t_int)
    q_gas = max(float(a.q_gas_insitu_sm3day) - float(b.q_gas_insitu_sm3day), 0.0)
    return {'feed': feed, 'q': q, 't_int': t_int, 'q_gas': q_gas, 'k_tot': sep['k_tot'], 'gas_before': sep['gas_before']}


def cas_feeds(feed, t_int: float, q_gas: float, p_cas: float):
    """Флюид затруба: (только газ, нефть с барботажем)."""
    base = feed_mod_after_separation(feed, max(p_cas, 1.0), t_int, K_DEGAS, 0.0)
    base.fw_fr = 0.0
    base.q_gas_free_sm3day = max(q_gas, Q_GAS_MIN)
    gas = base.clone()
    gas.q_liq_sm3day = 0.0
    gas.gas_only = True
    liq = base.clone()
    liq.q_liq_sm3day = ZNLF_RATE
    liq.gas_only = False
    return gas, liq


def _temp(c):
    t_bot = c.t_at(c.h_pump)
    return lambda h: c.t_top + (t_bot - c.t_top) * h / c.h_pump


def _curve(feed, c, d_mm: float, p0: float, h0: float, h1: float, corr: int, n: int = N_PTS):
    """Давление вдоль затруба от глубины h0 (давление p0) до h1: (глубины, давления, труба)."""
    hs = np.linspace(h0, h1, n)
    pipe = E._make_pipe(feed, c.h_pump, d_mm, c.t_top, c.t_at(c.h_pump), corr)
    if abs(h1 - h0) < 0.5:
        return hs, np.full(n, float(p0)), pipe
    t = _temp(c)

    def rhs(h, y):
        if y[0] < 0.95:  # как в CPipe.calc_grad: ниже 0,95 атм градиент не считается
            return [0.0]
        g = pipe.calc_grad(float(h), float(y[0]), t(h)).dp_dl
        return [g if math.isfinite(g) else 0.0]

    sol = E.solve_ivp(rhs, (h0, h1), [p0], method='RK23', rtol=1e-3, atol=0.02, max_step=150.0, t_eval=hs)
    ps = np.array(sol.y[0], dtype=float)
    if len(ps) < n:
        ps = np.concatenate([ps, np.full(n - len(ps), ps[-1] if len(ps) else p0)])
    return hs, ps, pipe


def _cross(h_a, p_a, h_b, p_b) -> float | None:
    """Глубина пересечения двух кривых давления (кусочно-линейных, как CInterpolation в VBA)."""
    hs = np.linspace(min(h_a.min(), h_b.min()), max(h_a.max(), h_b.max()), 600)
    oa, ob = np.argsort(h_a), np.argsort(h_b)
    d = np.interp(hs, h_a[oa], p_a[oa]) - np.interp(hs, h_b[ob], p_b[ob])
    for i in range(len(hs) - 1):
        if d[i] == 0.0:
            return float(hs[i])
        if d[i] * d[i + 1] < 0:
            return float(hs[i] - d[i] * (hs[i + 1] - hs[i]) / (d[i + 1] - d[i]))
    return None


def _fl(a) -> list:
    return [float(v) for v in a]


def level_vba(c, model: int, pt: dict, p_int: float, p_cas: float | None = None, detail: bool = False) -> dict:
    """Динамический уровень по схеме VBA (model 1) или с площадью кольца (model 2)."""
    p_cas = c.p_cas if p_cas is None else p_cas
    hp, d = c.h_pump, d_pipe(c, model)
    f_gas, f_liq = cas_feeds(pt['feed'], pt['t_int'], pt['q_gas'], p_cas)
    h_up, p_gas_up, _ = _curve(f_gas, c, d, p_int, hp, 0.0, CORR_GAS)
    p_limit = float(p_gas_up[-1])
    h_l, p_liq, pipe_liq = _curve(f_liq, c, d, p_int, hp, 0.0, CORR_ANSARI)
    p_liq_top = float(p_liq[-1])
    out = {'p_limit': p_limit, 'p_liq_top': p_liq_top, 'p_cas_set': p_cas, 'model': model}
    if p_liq_top >= p_cas:  # столб с барботажем доходит до устья
        out.update(h_dyn=0.0, state='full', p_cas=p_liq_top, p_level=p_liq_top, h=_fl(h_l[::-1]), p=_fl(p_liq[::-1]))
    elif p_limit < p_cas:  # заданное затрубное выше предельного: срезаем
        out.update(h_dyn=hp, state='blown', p_cas=p_limit, p_level=p_int, h=_fl(h_up[::-1]), p=_fl(p_gas_up[::-1]))
    else:
        h_d, p_gas_dn, _ = _curve(f_gas, c, d, p_cas, 0.0, hp, CORR_GAS)
        h = _cross(h_l, p_liq, h_d, p_gas_dn)
        h = hp if h is None else min(max(h, 0.0), hp)
        p_lv = float(np.interp(h, h_d, p_gas_dn))
        hl_r, pl_r = h_l[::-1], p_liq[::-1]
        out.update(h_dyn=h, state='ok', p_cas=p_cas, p_level=p_lv,
                   h=_fl(h_d[h_d < h]) + [h] + _fl(hl_r[hl_r > h]), p=_fl(p_gas_dn[h_d < h]) + [p_lv] + _fl(pl_r[hl_r > h]))
        if detail:
            out['gas_down'] = {'h': _fl(h_d), 'p': _fl(p_gas_dn)}
    if detail:
        out['gas_up'] = {'h': _fl(h_up[::-1]), 'p': _fl(p_gas_up[::-1])}
        out['liq_up'] = {'h': _fl(h_l[::-1]), 'p': _fl(p_liq[::-1])}
        out['column'] = _column(c, pipe_liq, f_liq, h_l[::-1], p_liq[::-1], out['h_dyn'])
    return out


def _column(c, pipe, f_liq, hs, ps, h_dyn: float) -> dict:
    """Столб под уровнем: плотность (по градиенту давления) и доля газа по глубине."""
    t = _temp(c)
    h_out, rho, void = [], [], []
    for h, p in zip(hs, ps):
        if h < h_dyn - 1e-6 or p < 1.0:
            continue
        g = pipe.calc_grad(float(h), float(p), t(h))
        if not math.isfinite(g.dp_dl):
            continue
        h_out.append(float(h))
        rho.append(float(g.dp_dl) * E.ATM / E.G)
        void.append(1.0 - float(g.h_l_d))
    f_liq.calc(float(ps[-1]), t(hs[-1]))
    return {'h': h_out, 'rho': rho, 'void': void, 'rho_oil_rc': float(f_liq.rho_oil_rc_kgm3),
            'rho_avg': float(np.mean(rho)) if rho else None, 'void_avg': float(np.mean(void)) if void else None}


def level(c, model: int, pt: dict, p_int: float, p_cas: float | None = None, detail: bool = False) -> dict:
    """Уровень по любой из трех моделей, результат в одном виде."""
    if model == 0:
        r = E.annulus_simple(c, p_int, p_cas)
        pc = c.p_cas if p_cas is None else p_cas
        r.update(p_limit=None, p_cas=r['p'][0] if r['state'] == 'full' else pc, p_cas_set=pc, model=0)
        return r
    return level_vba(c, model, pt, p_int, p_cas, detail)


def p_int_by_level(c, model: int, pt: dict, hs, p_cas: float | None = None) -> list:
    """Обратная задача (эхолот): давление на приеме по замеренному уровню и затрубному давлению."""
    p_cas = c.p_cas if p_cas is None else p_cas
    hp = c.h_pump
    if model == 0:
        grad = c.rho_oil * E.G / E.ATM
        return [float(p_cas * math.exp(0.03415 * c.gamma_gas * h / (273.15 + 0.5 * (c.t_top + c.t_at(h)))) + grad * (hp - h)) for h in hs]
    d = d_pipe(c, model)
    f_gas, f_liq = cas_feeds(pt['feed'], pt['t_int'], pt['q_gas'], p_cas)
    h_d, p_gas_dn, _ = _curve(f_gas, c, d, p_cas, 0.0, hp, CORR_GAS)
    out = []
    for h in hs:
        p_lv = float(np.interp(h, h_d, p_gas_dn))
        _, ps, _ = _curve(f_liq, c, d, p_lv, float(h), hp, CORR_ANSARI, n=2)
        out.append(float(ps[-1]))
    return out


# --------------------------------------------------------------------------------------
# Вкладка «Затруб»
# --------------------------------------------------------------------------------------
def _brief(lv: dict, hp: float) -> dict:
    return {'h_dyn': lv['h_dyn'], 'sub': hp - lv['h_dyn'], 'state': lv['state'], 'p_cas': lv['p_cas'], 'p_level': lv['p_level'],
            'p_limit': lv['p_limit'], 'h': lv['h'], 'p': lv['p']}


def calc_annulus(c) -> dict:
    """Три модели затруба рядом при одних условиях на приеме, плюс зависимости от затрубного давления, дебита и уровня."""
    cond = E.bench_conditions(c)
    p_int, t_int, q0 = cond['p_int'], cond['t_int'], cond['q']
    hp = c.h_pump
    pt = point(c, q0, p_int, t_int)
    lv = {m: level(c, m, pt, p_int, detail=True) for m in E.ANN_MODELS}
    cur = lv[c.ann_model]
    show = c.ann_model if c.ann_model else 1  # какую модель с барботажем раскладывать на кривые, если выбрана простая
    det = lv[show]
    models = []
    for m, name in E.ANN_MODELS.items():
        b = _brief(lv[m], hp)
        b.update(id=m, name=name, d=None if m == 0 else d_pipe(c, m), area=None if m == 0 else area_cm2(d_pipe(c, m)),
                 rho=c.rho_oil if m == 0 else lv[m]['column']['rho_avg'], void=0.0 if m == 0 else lv[m]['column']['void_avg'])
        models.append(b)

    # уровень от затрубного давления
    p_lim = lv[1]['p_limit']
    p_top = float(min(max(p_lim * 1.12, c.p_cas + 5.0, 20.0), 100.0))
    pcs = sorted(set(np.round(np.linspace(1.0, p_top, 15), 2).tolist() + [float(c.p_cas)]))
    by_pcas = {'p': pcs}
    for m in E.ANN_MODELS:
        by_pcas[f'h{m}'] = [level(c, m, pt, p_int, p_cas=p)['h_dyn'] for p in pcs]

    # уровень от дебита: приток по IPR, давление на приеме по трубе под насосом, газ в затруб по сепарации
    pb = E.bubble_point(c)
    q_aof = E.ipr_q(0.0, c.p_res, pb, c.pi, c.fw)
    t_pump = c.t_at(hp)
    qs = sorted(set(np.round(np.linspace(0.08, 0.97, 11) * q_aof, 2).tolist() + ([round(q0, 2)] if cond['linked'] and q0 < q_aof else [])))
    by_q = {'q': [], 'p_int': [], 'q_gas': [], 'h0': [], 'h1': [], 'h2': []}
    for q in qs:
        p_wf = E.ipr_pwf(q, c.p_res, pb, c.pi, c.fw)
        pi_q = E.pipe_up(E.make_feed(c, q), c.h_perf - hp, c.d_cas, p_wf, t_pump, c.t_res, c.corr)
        if pi_q <= E.P_MIN + 0.5:
            continue
        ptq = point(c, q, pi_q, t_pump)
        by_q['q'].append(q)
        by_q['p_int'].append(pi_q)
        by_q['q_gas'].append(ptq['q_gas'])
        for m in E.ANN_MODELS:
            by_q[f'h{m}'].append(level(c, m, ptq, pi_q)['h_dyn'])

    # эхолот: давление на приеме по уровню
    hs = np.linspace(0.0, hp, 13).tolist()
    echo = {'h': hs}
    for m in E.ANN_MODELS:
        echo[f'p{m}'] = p_int_by_level(c, m, pt, hs)
    # сколько ошибемся, если уровень (с барботажем) пересчитать в давление по мертвой нефти
    p_dead = p_int_by_level(c, 0, pt, [det['h_dyn']])[0] if det['state'] == 'ok' else None

    d1, d2 = d_pipe(c, 1), d_pipe(c, 2)
    op = {
        'q': q0, 'p_int': p_int, 't_int': t_int, 'q_gas': pt['q_gas'], 'k_tot': pt['k_tot'], 'gas_before': pt['gas_before'],
        'h_pump': hp, 'p_cas': c.p_cas, 'model': c.ann_model, 'show': show,
        'h_dyn': cur['h_dyn'], 'sub': hp - cur['h_dyn'], 'state': cur['state'], 'p_cas_eff': cur['p_cas'], 'p_level': cur['p_level'],
        'p_limit': p_lim, 'h_simple': lv[0]['h_dyn'],
        'rho': models[c.ann_model]['rho'], 'void': models[c.ann_model]['void'], 'rho_oil': c.rho_oil,
        'rho_oil_rc': det['column']['rho_oil_rc'], 'p_dead': p_dead,
        'd_vba': d1, 'd_ring': d2, 'area_vba': area_cm2(d1), 'area_ring': area_cm2(d2), 'd_tub_out': d_tub_out(c),
    }
    res = {
        'case': c.to_dict(), 'cond': cond, 'op': op, 'models': models,
        'build': {'model': show, 'gas_up': det['gas_up'], 'liq_up': det['liq_up'], 'gas_down': det.get('gas_down'),
                  'h_dyn': det['h_dyn'], 'p_level': det['p_level'], 'state': det['state']},
        'column': {str(m): lv[m]['column'] for m in (1, 2)},
        'by_pcas': by_pcas, 'by_q': by_q, 'echo': echo, 'q_aof': q_aof,
    }
    res['messages'] = _messages(c, res)
    return res


def _messages(c, res: dict) -> list:
    op, cond, ms = res['op'], res['cond'], res['models']
    m = []
    add = lambda level, text: m.append({'level': level, 'text': text})  # noqa: E731
    name = E.ANN_MODELS[c.ann_model]
    if not cond['from_well'] and not (cond['p_int_user'] and cond['q_user']):
        add('warn', 'Скважина с этим насосом не работает: давление на приеме и дебит взяты по умолчанию. Задайте их слева или поправьте скважину.')
    if op['state'] == 'full':
        add('warn', f'{name}: столб в затрубе доходит до устья с давлением {op["p_cas_eff"]:.0f} атм, это выше заданных {c.p_cas:.0f} атм. '
                    'Уровня нет: затруб залит, при открытой задвижке скважина перельет через затруб.')
    elif op['state'] == 'blown':
        lim = f'предельного {op["p_limit"]:.0f} атм' if c.ann_model else f'давления на приеме {op["p_int"]:.0f} атм'
        add('warn', f'{name}: затрубное давление {c.p_cas:.0f} атм выше {lim}. Уровень отжат до приема, газ из затруба идет в насос.')
    else:
        add('ok', f'{name}: динамический уровень {op["h_dyn"]:.0f} м, насос под уровнем на {op["sub"]:.0f} м. '
                  f'Над уровнем газ, на уровне {op["p_level"]:.1f} атм.')
        if op['sub'] < 100:
            add('warn', f'Погружение под уровень всего {op["sub"]:.0f} м. Запаса почти нет.')
    h0, h1, h2 = ms[0]['h_dyn'], ms[1]['h_dyn'], ms[2]['h_dyn']
    add('info', f'Три модели при одних условиях: простая оценка {h0:.0f} м, как в Unifloc VBA {h1:.0f} м, с площадью кольца {h2:.0f} м. '
                f'В затруб уходит {op["q_gas"]:.0f} м³/сут газа, он всплывает через нефть и делает столб легче: '
                f'{ms[1]["rho"]:.0f} и {ms[2]["rho"]:.0f} кг/м³ против {op["rho_oil"]:.0f} у мертвой нефти.')
    add('info', f'Unifloc заменяет затруб трубой диаметром {op["d_vba"]:.0f} мм (колонна {c.d_cas:.0f} минус НКТ снаружи {op["d_tub_out"]:.0f}), '
                f'ее сечение {op["area_vba"]:.0f} см². Настоящее кольцо {op["area_ring"]:.0f} см², в {op["area_ring"] / op["area_vba"]:.1f} раза больше: '
                'в модели Unifloc скорость газа завышена во столько же раз, столб получается легче, а уровень выше.')
    if op['p_dead'] is not None and res['build']['state'] == 'ok':
        add('info', f'Эхолот показал бы {res["build"]["h_dyn"]:.0f} м. Если пересчитать этот уровень в давление на приеме по мертвой нефти, '
                    f'получится {op["p_dead"]:.0f} атм вместо {op["p_int"]:.0f}: ошибка {op["p_dead"] - op["p_int"]:+.0f} атм.')
    add('info', f'Предельное затрубное давление {op["p_limit"]:.0f} атм: столько держит затруб, целиком заполненный газом, при {op["p_int"]:.0f} атм на приеме. '
                'В Unifloc заданное затрубное давление выше этого срезается.')
    if op['q_gas'] < 1.0:
        add('info', 'Свободного газа на приеме нет, барботажа нет. Модели расходятся только из-за плотности нефти: в простой оценке она взята '
                    'в стандартных условиях, в Unifloc в условиях затруба.')
    add('info', 'Затруб считается «после»: давление на приеме приходит из расчета скважины, уровень под него подбирается. На дебит модель затруба не влияет. '
                'Сверить числа с Unifloc VBA нечем (в примерах нет скважины с ЭЦН), перенесен алгоритм.')
    return m
