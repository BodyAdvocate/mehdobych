"""ПЭД и кабель. Расчёт двигателя: ESPMotor из unfpy (схема замещения по Гридину, то же, что CESPMotor в Unifloc VBA).

Модуль ничего не меняет в расчёте скважины: он берёт мощность на валу насоса из «Анализа ЭЦН» и считает электрическую часть.
"""
from __future__ import annotations

import math
from dataclasses import replace

from unfpy.esp.motor import ESPMotor

from stand import engine as E

# Номинальные данные и параметры схемы замещения: значения по умолчанию CESPMotor (так двигатель задаётся в Unifloc,
# если в json указаны только мощность и напряжение).
NOM_EFF, NOM_COS, NOM_SLIP, NOM_F = 0.82, 0.88, 0.053, 50.0
LAMBDA, ALPHA0, XI0, IX_CF = 2.8, 0.4, 1.06, 0.4
P_SERIES = (8, 12, 16, 22, 28, 32, 40, 45, 50, 56, 63, 70, 80, 90, 100, 125, 140, 160, 180, 200, 250, 300, 400)  # кВт
MOTOR_OD = (96.0, 103.0, 117.0, 130.0)   # габариты ПЭД, мм
OD_GAP = 6.0                             # минимальный зазор до колонны, мм (CESPMotor: d_cas_min = d_od + 6)
# Кабель: 16 мм2 с сопротивлением из Unifloc (1,18 Ом/км), остальные сечения пересчитаны обратно пропорционально площади
CABLE_R16 = 1.18
CABLES = (10, 16, 25, 35)
I_TYPICAL = 26.0     # А: под такой номинальный ток подбирается напряжение двигателя, если оно не задано
LOAD_TARGET = 0.8    # автоподбор мощности: загрузка в рабочей точке не выше 80%
V_COOL_MIN = 0.06    # м/с: минимальная скорость жидкости вдоль двигателя (CESPMotor.v_liq_min_msec)
U_RANGE = (0.6, 1.25)  # доля от напряжения «под двигатель»: границы, в которых считается модель (в CESPMotor предупреждение вне 0,8-1,2)
EFF_CS, EFF_TR = 0.97, 0.97  # КПД станции управления и трансформатора (CESPMotor)


def cable_r(s_mm2: float) -> float:
    return CABLE_R16 * 16.0 / s_mm2


def motor_od(d_cas_mm: float) -> float:
    fit = [d for d in MOTOR_OD if d + OD_GAP <= d_cas_mm]
    return fit[-1] if fit else MOTOR_OD[0]


def auto_p_nom(p_shaft_kw: float, freq: float) -> float:
    """Наименьший двигатель из ряда, у которого загрузка в рабочей точке не выше LOAD_TARGET.
    Момент двигателя от частоты не зависит, поэтому его мощность на частоте f равна паспортной x f / 50."""
    need = max(p_shaft_kw, 0.1) * NOM_F / freq / LOAD_TARGET
    for p in P_SERIES:
        if p >= need:
            return float(p)
    return float(P_SERIES[-1])


def auto_u_nom(p_nom_kw: float) -> float:
    u = p_nom_kw * 1000.0 / (math.sqrt(3.0) * I_TYPICAL * NOM_EFF * NOM_COS)
    return float(min(2500.0, max(400.0, round(u / 50.0) * 50.0)))


def make_motor(p_nom_kw: float, u_nom_v: float, d_od_mm: float, cable_s: float, length_m: float) -> ESPMotor:
    m = ESPMotor()
    m.set_motor(u_nom_v, p_nom_kw, NOM_F, NOM_EFF, NOM_COS, NOM_SLIP, d_od_mm, LAMBDA, ALPHA0, XI0, IX_CF, 2)
    m.cable.r_Ohmkm = cable_r(cable_s)
    m.cable.x_Ohmkm = 0.0
    m.h_mes_top_m = length_m
    return m


def torque(p_shaft_kw: float, freq: float) -> float:
    return max(p_shaft_kw, 0.0) * 1000.0 / (2.0 * math.pi * freq)


def run(m: ESPMotor, m_nm: float, freq: float, u_surf: float) -> dict | None:
    """Режим двигателя при моменте на валу, частоте питания и напряжении на устье. None: момент больше критического."""
    try:
        m.calc_motor_mom_surf_Nm(m_nm, freq, u_surf)
    except (ValueError, ZeroDivisionError, OverflowError):
        return None
    d = m.data
    if not all(math.isfinite(v) for v in (d.i_lin_a, d.cosphi, d.eff_d, d.s_d, d.u_lin_v)) or d.u_lin_v <= 0:
        return None
    return {
        'i': float(d.i_lin_a), 'cos': float(d.cosphi), 'eff': float(d.eff_d), 'slip': float(d.s_d), 'load': float(d.load_d),
        'u_motor': float(d.u_lin_v), 'u_surf': float(u_surf), 'du': float(m.cable.du_v), 'm': float(d.m_shaft_Nm),
        'p_shaft_kw': float(d.p_shaft_kw), 'p_el_kw': float(d.p_electr_kw), 'p_cable_kw': float(m.cable.d_power_w) / 1000.0,
        'p_cs_kw': float(d.power_cs_calc_w) / 1000.0,
    }


def u_rated(m: ESPMotor, freq: float) -> float:
    """Напряжение на двигателе по закону U/f = const."""
    return m.nom.u_lin_v * freq / NOM_F


def u_surf_auto(m: ESPMotor, m_nm: float, freq: float) -> float:
    """Напряжение на устье, при котором на зажимах двигателя получается U ном x f / 50."""
    target = u_rated(m, freq)
    u = target
    for _ in range(12):
        r = run(m, m_nm, freq, u)
        if r is None:
            u *= 1.05
            continue
        step = target - r['u_motor']
        u += step
        if abs(step) < 0.2:
            break
    return float(u)


def calc_motor(c: E.Case, bench: dict | None = None) -> dict:
    """Вкладка «ПЭД и кабель»: электрическая часть установки при тех же условиях, что на вкладке «Анализ ЭЦН»."""
    rb = bench or E.calc_bench(c)
    op, cond = rb['op'], rb['cond']
    f = c.freq
    locked = bool(op.get('locked'))
    p_shaft = 0.0 if locked else max(float(op['power_kw'] or 0.0), 0.0)
    p_nom_auto = auto_p_nom(max(p_shaft, 1.0), f)
    p_nom = c.motor_p if c.motor_p > 0 else p_nom_auto
    u_nom_auto = auto_u_nom(p_nom)
    u_nom = c.motor_u if c.motor_u > 0 else u_nom_auto
    d_od = motor_od(c.d_cas)
    mot = make_motor(p_nom, u_nom, d_od, c.cable_s, c.h_pump)
    m_op = torque(p_shaft, f)
    m_nom = float(mot.nom.m_shaft_Nm)
    u_auto = u_surf_auto(mot, m_op, f)
    u_surf = c.u_surf if c.u_surf > 0 else u_auto
    u_clamped = False
    if not U_RANGE[0] * u_auto <= u_surf <= U_RANGE[1] * u_auto:  # вне этого диапазона кривая намагничивания в модели не определена
        u_surf = min(max(u_surf, U_RANGE[0] * u_auto), U_RANGE[1] * u_auto)
        u_clamped = True
    r = run(mot, m_op, f, u_surf)
    stall = r is None
    if stall:  # двигатель не тянет при таком напряжении: показываем режим при автонапряжении, чтобы было с чем сравнить
        r = run(mot, min(m_op, 0.98 * LAMBDA * m_nom), f, u_auto) or run(mot, m_nom, f, u_auto)
    p_fluid = 0.0 if locked else max(float(op.get('power_fluid_kw') or 0.0), 0.0)
    q = float(op['q'])
    q_oil_t = q * (1.0 - c.fw / 100.0) * c.rho_oil / 1000.0
    loss_tr = (1.0 - EFF_TR) * (r['p_el_kw'] + r['p_cable_kw'])
    loss_cs = r['p_cs_kw'] - r['p_el_kw'] - r['p_cable_kw'] - loss_tr
    q_liq_rc = float(op['q_mix_before']) * (1.0 - float(op['gas_before']))
    area = math.pi / 4.0 * max((c.d_cas / 1000.0) ** 2 - (d_od / 1000.0) ** 2, 1e-6)
    res_op = dict(r)
    res_op.update({
        'stall': stall, 'locked': locked, 'u_clamped': u_clamped, 'q': q, 'freq': f, 'm_op': m_op, 'p_pump_kw': p_shaft, 'p_fluid_kw': p_fluid,
        'eff_total': p_fluid / r['p_cs_kw'] if r['p_cs_kw'] > 0 else 0.0,
        'kwh_m3': r['p_cs_kw'] * 24.0 / q if q > 0 else None,
        'kwh_t': r['p_cs_kw'] * 24.0 / q_oil_t if q_oil_t > 0.01 else None,
        'kwh_day': r['p_cs_kw'] * 24.0,
        'du_rel': r['du'] / r['u_surf'], 'u_rated': u_rated(mot, f), 'u_dev': r['u_motor'] / u_rated(mot, f) - 1.0,
        'f_shaft': f * (1.0 - r['slip']), 'v_cool': q_liq_rc / 86400.0 / area,
        'i_nom': float(mot.nom.i_lin_a), 'i_rel': r['i'] / float(mot.nom.i_lin_a),
        'balance': {'cs': loss_cs, 'tr': loss_tr, 'cable': r['p_cable_kw'], 'motor': r['p_el_kw'] - r['p_shaft_kw'],
                    'pump': max(r['p_shaft_kw'] - p_fluid, 0.0), 'fluid': p_fluid, 'total': r['p_cs_kw']},
    })

    # 1. рабочие характеристики двигателя от загрузки при текущих частоте и напряжении на устье
    by_load = {'load': [], 'i': [], 'cos': [], 'eff': [], 'slip': []}
    u_fix = res_op['u_surf']
    for k in range(1, 33):
        ld = 0.05 * k
        x = run(mot, ld * m_nom, f, u_fix)
        if x is None:
            break
        by_load['load'].append(ld * 100.0)
        for key in ('i', 'cos', 'eff', 'slip'):
            by_load[key].append(x[key])
    # 2. ток от напряжения на устье при моменте рабочей точки
    by_u = {'u': [], 'i': [], 'eff': [], 'u_motor': []}
    m_show = m_op if not stall else res_op['m']
    for k in range(0, 27):
        u = u_auto * (U_RANGE[0] + 0.025 * k)
        x = run(mot, m_show, f, u)
        if x is None:
            continue
        by_u['u'].append(u)
        by_u['i'].append(x['i'])
        by_u['eff'].append(x['eff'])
        by_u['u_motor'].append(x['u_motor'])
    # 3. ток и загрузка от дебита (подача насоса при тех же условиях на приёме)
    by_q = {'q': [], 'i': [], 'load': [], 'p_cs': []}
    for qq, pw, dp in zip(rb['q'], rb['mix']['power_kw'], rb['mix']['dp']):
        if dp <= 0 or pw is None or pw <= 0:
            continue
        x = run(mot, torque(pw, f), f, u_fix)
        by_q['q'].append(qq)
        by_q['i'].append(x['i'] if x else None)
        by_q['load'].append(x['load'] * 100.0 if x else None)
        by_q['p_cs'].append(x['p_cs_kw'] if x else None)
    # 4. частота: подобные режимы насоса (Q ~ f), напряжение на устье меняется пропорционально частоте
    by_f = {'f': [], 'p_shaft': [], 'load': [], 'i': [], 'p_avail': []}
    for k in range(0, 13):
        ff = 35.0 + 2.5 * k
        try:
            pt = E.bench_point(replace(c, freq=ff), q * ff / f, cond['p_int'], cond['t_int'])
            pw = 0.0 if pt.get('locked') else max(float(pt['power_kw']), 0.0)
        except Exception:
            continue
        x = run(mot, torque(pw, ff), ff, u_fix * ff / f)
        by_f['f'].append(ff)
        by_f['p_shaft'].append(pw)
        by_f['p_avail'].append(p_nom * ff / NOM_F)
        by_f['load'].append(x['load'] * 100.0 if x else None)
        by_f['i'].append(x['i'] if x else None)
    # 5. кабель: потери и падение напряжения для разных сечений (двигатель получает то же напряжение)
    cables = []
    for s in CABLES:
        mm = make_motor(p_nom, u_nom, d_od, s, c.h_pump)
        x = run(mm, m_show, f, u_surf_auto(mm, m_show, f))
        if x:
            cables.append({'s': s, 'r': cable_r(s), 'du': x['du'], 'loss_kw': x['p_cable_kw'], 'u_surf': x['u_surf'],
                           'loss_rel': x['p_cable_kw'] / x['p_cs_kw'] if x['p_cs_kw'] > 0 else 0.0})

    res = {
        'mode': 'motor', 'case': c.to_dict(), 'cond': cond, 'op': res_op, 'fluid': rb['fluid'],
        'motor': {'p_nom': p_nom, 'u_nom': u_nom, 'p_nom_auto': p_nom_auto, 'u_nom_auto': u_nom_auto, 'u_surf_auto': u_auto,
                  'i_nom': float(mot.nom.i_lin_a), 'm_nom': m_nom, 'd_od': d_od, 'fits': d_od + OD_GAP <= c.d_cas,
                  'eff_nom': NOM_EFF, 'cos_nom': NOM_COS, 'slip_nom': NOM_SLIP, 'lambda': LAMBDA,
                  'name': f'ПЭД{p_nom:.0f}-{d_od:.0f}, {u_nom:.0f} В', 'p_user': c.motor_p > 0, 'u_user': c.motor_u > 0, 'us_user': c.u_surf > 0,
                  'cable_len': c.h_pump, 'cable_r': cable_r(c.cable_s), 'cable_s': c.cable_s},
        'by_load': by_load, 'by_u': by_u, 'by_q': by_q, 'by_f': by_f, 'cables': cables, 'pump': rb['passport']['name'],
        'v_cool_min': V_COOL_MIN,
        'zone': rb['zone'], 'q_top': rb['q_top'],
    }
    # для меток «авто» в панели параметров
    res['cond'] = dict(cond, motor_p=p_nom, motor_u=u_nom, u_surf=res_op['u_surf'])
    res['messages'] = _messages(c, res)
    return res


def _messages(c: E.Case, res: dict) -> list:
    op, mt = res['op'], res['motor']
    out = []
    add = lambda level, text: out.append({'level': level, 'text': text})  # noqa: E731
    if op['locked']:
        add('bad', 'Насос сорвал подачу по газу: мощность на валу в модели не определена, двигатель показан на холостом ходу.')
    if op['stall']:
        add('bad', f'Двигатель не развивает нужный момент ({op["m_op"]:.0f} Н·м): при таком напряжении он опрокинется. '
                   'Поднимите напряжение на устье или поставьте двигатель мощнее. Показан режим при автоматическом напряжении.')
    elif op['load'] > 1.0:
        add('bad' if op['load'] > 1.15 else 'warn', f'Двигатель перегружен: загрузка {op["load"] * 100:.0f}%, ток {op["i_rel"] * 100:.0f}% от номинального. '
                                                    'Перегрев и срабатывание защиты по перегрузу.')
    elif op['load'] < 0.5 and not op['locked']:
        add('warn', f'Двигатель недогружен: загрузка {op["load"] * 100:.0f}%. КПД {op["eff"] * 100:.0f}% и cos φ {op["cos"]:.2f} заметно ниже номинальных, '
                    'возможны срабатывания защиты по недогрузу.')
    else:
        add('ok', f'Загрузка двигателя {op["load"] * 100:.0f}%: рабочий диапазон.')
    if op['u_clamped']:
        add('warn', f'Заданное напряжение на устье вне диапазона модели ({U_RANGE[0] * 100:.0f}-{U_RANGE[1] * 100:.0f}% от напряжения «под двигатель»): взято {op["u_surf"]:.0f} В.')
    if abs(op['u_dev']) > 0.05 and not op['stall']:
        add('warn', f'Напряжение на зажимах двигателя {op["u_motor"]:.0f} В, это {op["u_dev"] * 100:+.0f}% к расчётному для этой частоты ({op["u_rated"]:.0f} В). '
                    'Посмотрите на график «Ток от напряжения»: минимум тока обычно рядом с расчётным напряжением.')
    if op['du_rel'] > 0.1:
        add('warn', f'В кабеле теряется {op["du_rel"] * 100:.0f}% напряжения ({op["du"]:.0f} В) и {op["p_cable_kw"]:.1f} кВт. Стоит взять большее сечение.')
    if not mt['fits']:
        add('bad', f'Двигатель габарита {mt["d_od"]:.0f} мм не проходит в колонну {c.d_cas:.0f} мм.')
    if op['v_cool'] < res['v_cool_min']:
        add('warn', f'Скорость жидкости вдоль двигателя {op["v_cool"]:.3f} м/с, меньше {res["v_cool_min"]:.2f} м/с: охлаждения потоком не хватает.')
    if not mt['p_user']:
        add('info', f'Мощность двигателя подобрана автоматически: наименьший из ряда с загрузкой не выше {LOAD_TARGET * 100:.0f}%.')
    add('info', f'Скольжение {op["slip"] * 100:.1f}%: при частоте питания {op["freq"]:.1f} Гц вал вращался бы на {op["f_shaft"]:.1f} Гц. '
                'В стенде насос пока считается на заданной частоте, скольжение на него не влияет (в Unifloc влияет).')
    return out
