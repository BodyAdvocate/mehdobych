import math
"""Самопроверка расчетного ядра: python tests/check.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from stand import engine as E  # noqa: E402

# Готовые скважины до v0.22.7. Проверки ниже считают на этих наборах: на них сняты эталон 0.9.7 (ops_ref.json) и цифры сверок.
# В v0.22.7 насосы в трех примерах заменены (режим в рабочей зоне), текущие примеры проверяются отдельно: «Готовые скважины».
REF_PRESETS = [
    {'id': 'young', 'case': {'p_res': 250, 'pi': 1.0, 'fw': 10, 'rsb': 100, 'h_perf': 2000, 'd_tub': 62, 'p_wh': 20}},
    {'id': 'watered', 'case': {'p_res': 190, 'pi': 1.0, 'fw': 70, 'rsb': 100, 'h_perf': 2000, 'd_tub': 62, 'p_wh': 20,
                               'pump_id': '1006', 'stages': 250, 'freq': 50, 'h_pump': 1600}},
    {'id': 'gassy', 'case': {'p_res': 270, 'pi': 0.8, 'fw': 20, 'rsb': 160, 'h_perf': 2400, 'd_tub': 62, 'p_wh': 25,
                             'pump_id': '1006', 'stages': 300, 'freq': 50, 'h_pump': 1300}},
    {'id': 'low', 'case': {'p_res': 180, 'pi': 0.15, 'fw': 40, 'rsb': 60, 'h_perf': 2200, 'd_tub': 62, 'p_wh': 15,
                           'pump_id': '739', 'stages': 400, 'freq': 50, 'h_pump': 2000}},
    {'id': 'big', 'case': {'p_res': 210, 'pi': 4.0, 'fw': 90, 'rsb': 80, 'h_perf': 1900, 'd_tub': 76, 'd_cas': 150, 'p_wh': 18,
                           'pump_id': '753', 'stages': 180, 'freq': 50, 'h_pump': 1500}},
]

ok = True


def check(name, cond, info=''):
    global ok
    ok = ok and bool(cond)
    print(('  OK   ' if cond else '  FAIL ') + name + ('  ' + str(info) if info else ''))


print('Приток (эталон: unifloc_vba, examples/ex020.IPR.xlsm)')
q_ref = [0, 2.206, 4.594, 6.981, 9.369, 11.757, 14.144, 16.532, 18.92, 21.307, 23.632, 25.763, 27.69, 29.409,
         30.913, 32.195, 33.249, 34.068, 34.644, 34.992]
p_ref = [251, 237.842, 224.684, 211.526, 198.368, 185.211, 172.053, 158.895, 145.737, 132.579, 119.421, 106.263,
         93.105, 79.947, 66.789, 53.632, 40.474, 27.316, 14.158, 1]
err = max(abs(E.ipr_q(p, 250, 130, 0.18146, 10) - q) for q, p in zip(q_ref, p_ref))
check('IPR совпадает с Excel', err < 0.002, f'макс. расхождение {err:.4f} м3/сут')
err = max(abs(E.ipr_pwf(E.ipr_q(p, 250, 120, 1.2, fw), 250, 120, 1.2, fw) - p) for fw in (0, 30, 80, 100) for p in range(0, 250, 5))
check('IPR обратима', err < 1e-6)

print('Труба: вода, 2000 м, НКТ 62 мм')
c = E.Case(fw=99.5, rp=1.0, rho_wat=1000.0, t_res=20.0, t_wh=20.0, p_wh=1.0)
p1 = E.vlp_natural(c, 1.0)
p2 = E.vlp_natural(c, 1000.0)
check('гидростатика около 194,6 атм', abs(p1 - 194.6) < 1.5, f'{p1:.1f}')
check('трение при 1000 м3/сут около 54 атм и со знаком плюс', 45 < p2 - p1 < 62, f'{p2 - p1:.1f}')

print('Флюид (эталон: unifloc_vba, examples/ex010.PVT.xlsx, лист «графики от давления», 40 °C)')
# столбцы: P, Rs, Bo, вязкость нефти, газа, воды, плотность газа, воды, нефти, Bg, Bw
pvt_ref = [
    [1.0, 0.407997, 1.010129, 9.771316, 0.011671, 0.827111, 0.684507, 1089.464223, 851.672378, 1.070872, 1.009671],
    [50.8, 46.186738, 1.066553, 2.658257, 0.012751, 0.852935, 38.167902, 1090.059381, 838.079395, 0.019205, 1.009119],
    [100.6, 105.144207, 1.149063, 1.407608, 0.014746, 0.881511, 82.685531, 1090.939743, 815.510184, 0.008865, 1.008305],
    [130.48, 120.0, 1.16531, 1.326191, 0.016324, 0.899978, 110.252789, 1091.605413, 813.485514, 0.006649, 1.00769],
    [200.2, 120.0, 1.153537, 1.622326, 0.020463, 0.94692, 166.264881, 1093.562054, 821.78788, 0.004409, 1.005887],
    [250.0, 120.0, 1.149178, 1.881666, 0.023374, 0.983753, 197.005191, 1095.308139, 824.904638, 0.003721, 1.004284],
]
cf = E.Case.from_dict({'gamma_gas': 0.6, 'rho_oil': 860, 'rho_wat': 1100, 'rsb': 120, 'pb': 130, 't_res': 80, 'bob': 1.2, 'muob': 0.6})
ff = E.make_feed(cf, 10.0)
attrs = ('rs_m3m3', 'b_oil_m3m3', 'mu_oil_cP', 'mu_gas_cP', 'mu_wat_cP', 'rho_gas_rc_kgm3', 'rho_wat_rc_kgm3', 'rho_oil_rc_kgm3', 'b_gas_m3m3', 'b_wat_m3m3')
err = 0.0
for row in pvt_ref:
    ff.calc(row[0], 40.0)
    err = max(err, max(abs(float(getattr(ff, a)) / v - 1.0) for a, v in zip(attrs, row[1:])))
check('десять свойств флюида совпадают с Excel (калибровка по Pнас, Bob и вязкости)', err < 1e-3, f'макс. расхождение {err * 100:.4f}%')
fs = E.fluid_summary(cf)
check('калибровка: при давлении насыщения свойства равны заданным', abs(fs['pb'] - 130) < 0.01 and abs(fs['bob'] - 1.2) < 1e-4 and abs(fs['muob'] - 0.6) < 1e-4,
      f"Pнас {fs['pb']:.1f}, Bob {fs['bob']:.3f}, вязкость {fs['muob']:.3f}; по корреляции {fs['pb_corr']:.0f}, {fs['bob_corr']:.3f}, {fs['muob_corr']:.3f}")
ok_sets = True
for k in E.PVT_SETS:
    rp = E.calc_pvt(E.Case(pvt_corr=k))
    cu = rp['curves'][0]
    ok_sets = ok_sets and all(b >= a - 1e-6 for a, b in zip(cu['rs'], cu['rs'][1:])) and all(b <= a + 1e-9 for a, b in zip(cu['gas'], cu['gas'][1:]))
check('кривые: газосодержание не убывает с давлением, доля свободного газа не растет (оба набора корреляций)', ok_sets)
cg1, cg2 = E.Case(rsb=100, rp=250), E.Case(rsb=100, rp=60)
check('газовый фактор больше газосодержания: Pнас не меняется, появляется свободный газ',
      abs(E.bubble_point(cg1) - E.bubble_point(E.Case(rsb=100))) < 1e-6 and E.fluid_summary(cg1)['rp_free'] == 150)
check('газовый фактор меньше газосодержания: приоритет у газового фактора (как в Unifloc)',
      abs(E.bubble_point(cg2) - E.bubble_point(E.Case(rsb=60))) < 1e-6)
rt = E.calc_pvt(E.Case(), temps=[80, 20, 50, 50, 300])
pbs = [cu['pb'] for cu in rt['curves']]
check('семейство кривых по температуре: список упорядочен, без повторов, в границах; Pнас растет с температурой',
      [cu['t'] for cu in rt['curves']] == [20.0, 50.0, 80.0, 200.0] and pbs == sorted(pbs), 'Pнас: ' + ', '.join(f'{v:.0f}' for v in pbs))
import math
fm = E.make_feed(E.Case(pvt_corr=1), 10.0)
fm.calc(50.0, 5.0)
cold = E.calc_natural(E.Case(pvt_corr=1, t_wh=5.0), n=8, with_profile=False) if math.isfinite(fm.b_oil_m3m3) else None
check('набор Маккейна на холодном устье (5 °C): свойства конечны, расчет скважины завершается',
      cold is not None and cold['op'] is not None, '' if cold is None or cold['op'] is None else f"Qж = {cold['op']['q_liq']:.1f} м3/сут")
rc = E.calc_pvt(E.Case(pvt_corr=1), temps=[0, 40, 80])
check('набор Маккейна: кривые ниже 16 °C заменяются кривой при 16 °C', [cu['t'] for cu in rc['curves']] == [16.0, 40.0, 80.0] and rc['t_clamped'])
old = E.Case.from_dict({'rp': 140, 'gamma_wat': 1.1})
check('старый формат данных (до v0.4) читается', old.rsb == 140 and old.rp == 0 and old.rho_wat == 1100)

print('Приток: форма кривой')
import itertools
import numpy as np
bad = 0
for pres, pb, pi, fw in itertools.product([60, 200, 350], [40, 180, 300], [0.1, 1, 5], [0, 30, 60, 90, 99]):
    qs = np.linspace(0, E.ipr_q(0, pres, pb, pi, fw), 200)
    p = [E.ipr_pwf(q, pres, pb, pi, fw) for q in qs]
    bad += any(b > a + 1e-9 for a, b in zip(p, p[1:]))
check('IPR монотонна при любой обводненности', bad == 0)

print('Узел на насосе')
c = E.Case(lift='esp', p_res=200, pi=2.0, fw=99.5, rp=1.0, rho_wat=1000.0, pump_id='1006', stages=200, freq=50, h_pump=1500)
ps = E.pump_passport(c)
err = 0.0
for q in (40, 60, 80, 100):
    up = E.esp_chain_up(c, q, E.ipr_pwf(q, c.p_res, E.bubble_point(c), c.pi, c.fw))
    dp_pass = up['sep']['rho_mix'] * E.G * float(np.interp(up['sep']['q_mix'], ps['q'], ps['head'])) / E.ATM
    err = max(err, abs(up['p_dis'] - up['p_int'] - dp_pass))
check('на воде перепад насоса равен паспортному напору', err < 1.0, f'макс. расхождение {err:.2f} атм')
h40 = float(np.interp(64, E.pump_passport(E.Case(**{**c.to_dict(), 'freq': 40.0}))['q'], E.pump_passport(E.Case(**{**c.to_dict(), 'freq': 40.0}))['head']))
h50 = float(np.interp(80, ps['q'], ps['head']))
check('законы подобия: напор растет как квадрат частоты', abs(h40 - h50 * 0.64) < 0.01 * h50, f'{h40:.0f} м при 40 Гц, {h50:.0f} м при 50 Гц')

print('ЭЦН на газожидкостной смеси (эталон: unifloc_vba, examples/ex072.ESP_dp.xlsm)')
# ЭЦН5-80, 250 ступеней, 50 Гц; на приеме 100 атм и 30 °C; 30 м3/сут жидкости, вода 10%, газовый фактор 120
cx = E.Case.from_dict({'lift': 'esp', 'gamma_gas': 0.6, 'rho_oil': 860, 'rho_wat': 1100, 'rsb': 120, 'pb': 130, 'bob': 1.2, 'muob': 0.6,
                       't_res': 80, 'fw': 10, 'pump_id': '1006', 'stages': 250, 'freq': 50, 'gas_model': 1, 'gas_sbs': 0, 'b_sep': 0})
ref = {'p_dis': 236.80936, 't_dis': 46.16375, 'head': 1672.39346, 'eff': 0.2786395, 'power_fluid_kw': 5.50803, 'power_kw': 19.76759}
fx = E.make_feed(cx, 30.0)
pu = E._make_pump(cx, fx.clone())
pu.dnum_stages_integrate = 1  # как в тетрадке: по одной ступени
tr = E.pump_trace(pu, 100.0, 30.0, record=True)
rel = {k: abs(tr[k] / ref[k] - 1) for k in ('head', 'eff', 'power_fluid_kw', 'power_kw')}
check('напор, КПД и мощности совпадают с Excel', max(rel.values()) < 2e-4, 'макс. расхождение %.4f%%' % (max(rel.values()) * 100))
check('давление на выкиде совпадает с Excel', abs(tr['p_dis'] - ref['p_dis']) < 0.02, '%.3f и %.3f атм' % (tr['p_dis'], ref['p_dis']))
check('температура на выкиде близка к Excel', abs(tr['t_dis'] - ref['t_dis']) < 0.2, '%.2f и %.2f °C' % (tr['t_dis'], ref['t_dis']))
check('доля газа на приеме совпадает с Excel', abs(tr['gas_int'] - 0.06675485) < 1e-6, '%.4f%%' % (tr['gas_int'] * 100))
st_ref = [0, 13.1579, 26.3158, 52.6316, 105.2632, 157.8947, 210.5263, 250]
p_st_ref = [100, 106.94002, 114.11252, 128.49378, 157.32122, 186.20294, 215.11482, 236.80936]
err = max(abs(float(np.interp(st, tr['nodes']['stage'], tr['nodes']['p'])) - pr) for st, pr in zip(st_ref, p_st_ref))
check('давление по ступеням совпадает с Excel', err < 0.05, 'макс. расхождение %.3f атм' % err)
bp = E.bench_point(cx, 30.0, 100.0, 30.0)
check('стенд (счет пачками ступеней) дает то же', abs(bp['p_dis'] - ref['p_dis']) < 0.25, 'расхождение %.2f атм' % (bp['p_dis'] - ref['p_dis']))
pu2 = E._make_pump(cx, fx.clone())
pu2.calc_ESP(100.0, 30.0)
tr2 = E.pump_trace(E._make_pump(cx, fx.clone()), 100.0, 30.0)
check('расчет по ступеням в стенде повторяет ESPPump.calc_ESP из unfpy', abs(tr2['p_dis'] - pu2.p_dis_atma) < 1e-9 and abs(tr2['t_dis'] - pu2.t_dis_C) < 1e-9)

print('Характеристика насоса и модели деградации по газу')
worst = 0.0
for it in E.pump_list():
    d = E.repo().get_pump(it['id'])
    worst = max(worst, max(abs(E.crv_akima(d.rate_points, d.head_points, float(x)) - float(h)) for x, h in zip(d.rate_points, d.head_points)))
check('напорная характеристика проходит через паспортные точки (все насосы базы)', worst < 1e-9)
locks = {m: E.gas_lock_frac(m) for m in (1, 2, 3, 4)}
check('пределы срыва подачи по моделям 1-4', all(abs(locks[m] - v) < 0.002 for m, v in ((1, 0.368), (2, 0.720), (3, 0.900), (4, 0.526))),
      ', '.join('%d: %.1f%%' % (m, v * 100) for m, v in locks.items()))
check('модель 5 (стенд Горидько): узлы таблицы из надстройки', abs(E.gas_factor(5, 0.05, 0.53) - 0.775547445) < 1e-9 and abs(E.gas_factor(5, 0.09, 0.37) - 0.596638655) < 1e-9
      and abs(E.gas_factor(5, 0.25, 0.0) - 0.141732283) < 1e-9 and abs(E.gas_factor(5, 0.0, 0.8) - 1.0) < 1e-12)
check('без газа все модели дают множитель 1', all(abs(E.gas_factor(m, 0.0, 0.5) - 1.0) < 1e-12 for m in E.GAS_MODELS))
cb = E.Case.from_dict({**REF_PRESETS[1]['case'], 'lift': 'esp'})
rb = E.calc_bench(cb)
w = rb['cond']['well']
check('стенд насоса в условиях скважины повторяет ее рабочую точку', rb['cond']['linked'] and abs(rb['op']['dp'] - w['dp']) < 0.5,
      'перепад %.1f и %.1f атм' % (rb['op']['dp'], w['dp']))
rb0 = E.calc_bench(E.Case.from_dict({**cb.to_dict(), 'b_sep': 100, 'b_pint': 60, 'b_q': 60}))
check('весь газ в затруб: поправка на газ не нужна', abs(rb0['op']['dp'] - rb0['op']['dp_nogas']) < 0.01 and rb0['op']['gas_int'] < 1e-6)
by_model = {m: E.calc_bench(E.Case.from_dict({**cb.to_dict(), 'gas_model': m, 'b_pint': 30, 'b_q': 60, 'b_sep': 0}))['op']['dp'] for m in (0, 1, 2, 3, 4)}
check('чем выше газовый предел насоса, тем меньше потеря перепада', by_model[1] < by_model[4] < by_model[2] <= by_model[0] + 1e-6,
      ', '.join('%d: %.0f' % (m, v) for m, v in by_model.items()))

print('Сепарация на приеме (эталон: unifloc_vba, examples/ex070.MF_Separator.xlsm)')
import json  # noqa: E402
import math  # noqa: E402

from stand import marquez as MQ  # noqa: E402
from stand._unfpy import Feed, NaturalSeparation, feed_mod_after_separation  # noqa: E402

X = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ex070_ref.json'), encoding='utf-8'))
S, P = X['separation'], X['pkv']


def fs(q):  # лист Separation: на приеме 30 атм и 80 °C, корпус 100 мм
    return Feed(gamma_gas=0.9, gamma_oil=0.875, gamma_wat=1.0, rsb_m3m3=80, rp_m3m3=80, pb_atma=120, b_oilb_m3m3=1.2, mu_oilb_cP=1.0,
                t_res_C=120, pvt_correlation=0, q_liq_sm3day=q, fw_fr=0.0)


def fp(q):  # лист «Сепарация ПКВ»: на приеме 50 атм и 80 °C, корпус 102 мм, колонна 130 мм
    return Feed(gamma_gas=0.9, gamma_oil=0.875, gamma_wat=1.0, rsb_m3m3=80, rp_m3m3=120, pb_atma=120, b_oilb_m3m3=1.2, mu_oilb_cP=0.3,
                t_res_C=80, pvt_correlation=0, q_liq_sm3day=q, fw_fr=0.1)


def nsep(feed, p, t, d_int, d_cas, sigma_mult=1.0, pkv=0.0):
    ns = NaturalSeparation()
    ns.d_cas_m, ns.d_intake_m, ns.d_tub_m, ns.h_intake_m = d_cas / 1000, d_int / 1000, 0.073, 0.1
    ns.calibr_li, ns.calibr_st, ns.pkv_ratio = 2.0, sigma_mult, pkv
    ns.init_pvt(feed, p, t)
    return ns


err = max(abs(E.gassep_ksep(3, g, q, 50.0) - k) for g, q, k in zip(S['gas_after_nat_104'], S['q'], S['k_gassep_type3']))
check('газосепаратор ГДНК5А совпадает с Excel (26 режимов)', err < 1e-9, 'макс. расхождение %.1e' % err)
err = 0.0
for q, k1, g1, k2, g2 in zip(S['q'], S['k_nat_104'], S['gas_after_nat_104'], S['k_total'], S['gas_pump']):
    f = fs(q)
    f.calc(30.0, 80.0)
    ql, qg = f.q_liq_rcm3day, f.q_gas_rcm3day
    err = max(err, abs(qg * (1 - k1) / (ql + qg * (1 - k1)) - g1), abs(qg * (1 - k2) / (ql + qg * (1 - k2)) - g2))
check('доля газа после отбора части газа совпадает с Excel', err < 1e-9, 'макс. расхождение %.1e' % err)
err_f = err_g = 0.0
for q, k, ref_f, g in zip(P['q'], P['k_mech'], P['feed_after'], P['gas_after_mech']):
    f = feed_mod_after_separation(fp(q), 50.0, 80.0, k)
    f.calc(50.0, 80.0)
    err_f = max(err_f, max(abs(a - b) / b for a, b in zip((f.rsb_m3m3, f.pb_atma, f.b_oilb_m3m3, f.mu_oilb_cP), ref_f)))
    err_g = max(err_g, abs(float(f.gas_fraction_d) - g))
check('флюид после сепарации (Rsb, Pнас, Bob, вязкость) совпадает с Excel', err_f < 2e-3, 'макс. расхождение %.3f%%' % (err_f * 100))
check('доля газа в насосе после сепарации совпадает с Excel', err_g < 2e-4, 'макс. расхождение %.1e' % err_g)

# Естественная сепарация. В надстройке натяжение считается при давлении, заниженном в 9,87 раза (в calc_ST уходят МПа вместо атм),
# unfpy считает при настоящем. Поэтому с Excel сверяем с натяжением «как в VBA», без каких-либо подгонок.
def nsep_vba(feed, p, t, d_int, d_cas, fw, pkv=0.0):
    ns = nsep(feed, p, t, d_int, d_cas, 1.0, pkv)
    ns.sigma_liq_Nm = E.sigma_vba761(p, t, 0.875, fw)
    return ns


def ksimple(q, d_cas, vba=True):
    ns = nsep_vba(fs(q), 30.0, 80.0, 100, d_cas, 0.0) if vba else nsep(fs(q), 30.0, 80.0, 100, d_cas)
    return ns.ksep_simplified_Marquez(ns.qliq_rcm3day, ns.q_gas_rcm3day)


err = max(max(abs(ksimple(q, 130) - a), abs(ksimple(q, 104) - b)) for q, a, b in zip(S['q'], S['k_nat_130'], S['k_nat_104']))
check('упрощенная модель Маркеса совпадает с Excel при натяжении как в VBA (две колонны, 52 точки)', err < 3e-5, 'макс. расхождение %.1e' % err)
err_now = max(abs(ksimple(q, 130, False) - a) for q, a in zip(S['q'], S['k_nat_130']))
print('       с натяжением unfpy (настоящее давление) расхождение с Excel до %.3f: это разница в натяжении, а не в модели' % err_now)
err = max(abs(MQ.ksep_mech(nsep_vba(fp(q), 50.0, 80.0, 102, 130, 0.1))[0] - k) for q, k in zip(P['q'], P['k_mech']))
check('механистическая модель Маркеса (порт из VBA) совпадает с Excel при натяжении как в VBA (26 точек)', err < 6e-4, 'макс. расхождение %.1e' % err)
err = max(abs(MQ.ksep_pkv(nsep_vba(fp(q), 50.0, 80.0, 102, 130, 0.1, pkv=0.2))[0] - k) for q, k in zip(P['q'], P['k_pkv_work']))
check('модель ПКВ (порт из VBA) совпадает с Excel при натяжении как в VBA', err < 1e-3, 'макс. расхождение %.1e' % err)
SG = X['sigma_ex010']
err_o = max(abs(E.sigma_vba761(p, SG['t_C'], SG['gamma_oil'], 0.0) / v - 1) for p, v in zip(SG['p'], SG['st_oilgas']))
err_w = max(abs(E.sigma_vba761(p, SG['t_C'], SG['gamma_oil'], 1.0) / v - 1) for p, v in zip(SG['p'], SG['st_watgas']))
check('натяжение в Excel (ex010, 26 давлений) это calc_ST с давлением в МПа вместо атм', max(err_o, err_w) < 1e-9, 'макс. расхождение %.0e' % max(err_o, err_w))
fx = Feed(gamma_gas=0.6, gamma_oil=SG['gamma_oil'], gamma_wat=1.1, rsb_m3m3=120, rp_m3m3=120, pb_atma=130, b_oilb_m3m3=1.2, mu_oilb_cP=0.6, t_res_C=80,
          pvt_correlation=0, q_liq_sm3day=10, fw_fr=0.0)
rat = []
for p, v in zip(SG['p'], SG['st_oilgas']):
    fx.calc(p, SG['t_C'])
    rat.append(v / float(fx.sigma_liq_Nm))
print('       натяжение нефть-газ в unfpy меньше, чем в VBA: в %.2f раза при %.0f атм и в %.1f раза при %.0f атм' % (rat[3], SG['p'][3], rat[-1], SG['p'][-1]))

print('Сепарация: код надстройки 7.61, выполненный в LibreOffice (tests/vba_*_ref.json)')
VG = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'vba_gassep_ref.json'), encoding='utf-8'))
import unfpy.esp.gas_separator as GS  # noqa: E402

err = err_u = 0.0
n = n_u = 0
for t, ks in VG['k'].items():
    it = iter(ks)
    for g in VG['g']:
        for q in VG['q']:
            for f in VG['f']:
                k = next(it)
                n += 1
                err = max(err, abs(E._gassep_vba(int(t), g, q, f) - k))
                du = abs(max(0.0, min(100.0, float(GS.my_sepfactor(int(t), g, q, f)))) - k)
                n_u += du > 1e-4
                err_u = max(err_u, du)
check('газосепаратор: все 29 типов совпадают с VBA, включая экстраполяцию (%d точек)' % n, err < 1e-5, 'макс. расхождение %.0e %%' % err)
print('       сам unfpy расходится с VBA в %d точках (газа меньше минимума на испытаниях и дебит вне диапазона), до %.0f %%' % (n_u, err_u))
VN = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'vba_natsep_ref.json'), encoding='utf-8'))['rows']
e = [0.0] * 6
for r in VN:
    ns = NaturalSeparation()
    i, v = r['in'], r['vba']
    ns.h_intake_m, ns.calibr_li, ns.calibr_st = 0.1, 2.0, 1.0
    ns.d_intake_m, ns.d_cas_m, ns.qliq_rcm3day, ns.q_gas_rcm3day, ns.sigma_liq_Nm, ns.rho_liq_rc_kgm3, ns.rho_gas_rc_kgm3, ns.mu_liq_cP, ns.mu_gas_cP, ns.d_tub_m = i
    e[0] = max(e[0], abs(float(ns.ksep_simplified_Marquez(ns.qliq_rcm3day, ns.q_gas_rcm3day)) - v[0]))
    e[1] = max(e[1], abs(int(ns.flow_pattern) - v[1]), abs(float(ns.v_inf_msec(0)) - v[2]))
    e[2] = max(e[2], abs(MQ.li_vba(ns, 1) - v[3]) / v[3])
    e[3] = max(e[3], abs(MQ.ksep_mech(ns)[0] - v[4]))
    for pk, j in ((0.2, 5), (0.5, 7)):
        ns.pkv_ratio = pk
        w, a = MQ.ksep_pkv(ns)[:2]
        e[4] = max(e[4], abs(w - v[j]), abs(a - v[j + 1]))
    ns.pkv_ratio = 0.0
check('упрощенная модель Маркеса, режим потока и скорость всплытия совпадают с VBA (%d режимов)' % len(VN), e[0] < 2e-5 and e[1] < 1e-9, 'макс. расхождение %.0e' % e[0])
check('механистическая модель (порт) совпадает с VBA', e[3] < 2e-5 and e[2] < 1e-4, 'макс. расхождение %.0e' % e[3])
check('модель ПКВ (порт) совпадает с VBA: работа и среднее за цикл, доля работы 0,2 и 0,5', e[4] < 2e-5, 'макс. расхождение %.0e' % e[4])

cs = E.Case.from_dict({**REF_PRESETS[1]['case'], 'lift': 'esp', 'gas_sep': 1})
rs = E.calc_sep(cs)
wop = E.calc(cs)['op']
bal = rs['balance']
check('вкладка «Сепарация» в условиях скважины повторяет ее расчет', all(abs(rs['op'][k] - wop[k]) < 2e-3 for k in ('k_nat', 'k_gs', 'k_tot', 'gas_pump')),
      'в затруб %.1f%%, в насос %.1f%% газа' % (rs['op']['k_tot'] * 100, rs['op']['gas_pump'] * 100))
check('баланс газа сходится', abs(bal['ann_nat'] + bal['ann_gs'] + bal['pump'] - bal['free']) < 1e-6 and abs(bal['dissolved'] + bal['free'] - bal['total']) < 1e-6)
big = [x['k'][-1] for x in sorted(rs['casings'], key=lambda x: x['d'])]
check('чем шире колонна, тем выше естественная сепарация', all(a <= b + 1e-9 for a, b in zip(big, big[1:])))
k0 = E.calc(E.Case.from_dict({**cs.to_dict(), 'nat_model': 0, 'gas_sep': 0}))['op']['k_nat']
k1 = E.calc(E.Case.from_dict({**cs.to_dict(), 'nat_model': 1, 'gas_sep': 0}))['op']['k_nat']
check('модель естественной сепарации переключается и в расчете скважины', abs(k0 - k1) > 0.01, 'упрощенная %.2f, механистическая %.2f' % (k0, k1))
check('газосепараторы 21-29 в стенд не выведены', E.Case.from_dict({'gas_sep': 24}).gas_sep == 0 and len(E.gas_sep_list()) == 21)
rg = E.calc_sep(E.Case.from_dict({**cs.to_dict(), 'b_pint': 300.0}))
check('свободного газа нет: сепарировать нечего', rg['balance']['free'] == 0 and rg['op']['gas_pump'] == 0)

print('ПЭД и кабель (эталон: unifloc_vba, examples/ex080.Motor_basic.xlsm и ex073.ESP_system.xlsm)')
from unfpy.esp.motor import ESPMotor  # noqa: E402

from stand import motor as MT  # noqa: E402

XM = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ex080_ref.json'), encoding='utf-8'))
mm = ESPMotor()
mm.set_motor(1000, 32, 50, 0.85, 0.8, 0.02, 117, MT.LAMBDA, MT.ALPHA0, MT.XI0, MT.IX_CF, 2)
mm.h_mes_top_m = 3500
err_i = err_u = err_e = 0.0
for r in XM['rows']:
    mm.calc_motor_mom_surf_Nm(r[5], 55, 1200)  # момент берем тот, что получился в Excel (там он подбирается с точностью 0,01)
    d = mm.data
    err_i = max(err_i, abs(d.i_lin_a / r[1] - 1), abs(d.cosphi / r[2] - 1))
    err_u = max(err_u, abs(mm.cable.du_v / r[8] - 1), abs(d.u_lin_v / r[9] - 1))
    if r[0] >= 29:  # при малых моментах значения в Excel округлены до третьего знака
        err_e = max(err_e, abs(d.eff_d / r[10] - 1), abs(d.s_d / r[4] - 1), abs(d.eff_full_d / r[3] - 1))
check('схема замещения ПЭД совпадает с Excel: ток и cos φ (26 моментов)', err_i < 1e-3, 'макс. расхождение %.2f%%' % (err_i * 100))
check('падение напряжения в кабеле и напряжение на двигателе совпадают с Excel', err_u < 5e-4, 'макс. расхождение %.3f%%' % (err_u * 100))
check('КПД и скольжение совпадают с Excel', err_e < 2e-3, 'макс. расхождение %.2f%%' % (err_e * 100))
try:
    mm.calc_motor_mom_surf_Nm(207, 55, 1200)
    m_max = None
except ValueError as e:
    m_max = float(str(e).split('exceeds max')[1].split('Nm')[0])
check('критический момент совпадает с Excel', m_max is not None and abs(m_max - XM['m_max']) < 0.1, '' if m_max is None else '%.1f и %.1f Н·м' % (m_max, XM['m_max']))
x3 = XM['ex073']
m0 = ESPMotor()
m0.set_motor(1000, 30, 50, 0.82, 0.88, 0.053, 117, 2.8, 0.5, 1.05, 0.4, 0)
m0.h_mes_top_m = 1000
m0.calc_motor_mom_surf_Nm(x3['m'], 50, 1000)
d = m0.data
err = max(abs(d.p_shaft_kw / x3['p_shaft_kw'] - 1), abs(d.p_electr_kw / x3['p_motor_kw'] - 1), abs(d.power_cs_calc_w / 1000 / x3['p_cs_kw'] - 1))
check('цепочка мощностей (вал, двигатель, станция управления) совпадает с Excel, простая модель ПЭД', err < 5e-3 and abs(d.i_lin_a / x3['i'] - 1) < 0.03,
      'мощности до %.2f%%, ток %.2f и %.2f А' % (err * 100, d.i_lin_a, x3['i']))
cm = E.Case.from_dict({**REF_PRESETS[1]['case'], 'lift': 'esp'})
rm = MT.calc_motor(cm)
om, bm = rm['op'], rm['op']['balance']
check('автоподбор: двигатель из ряда, загрузка 50-80%, на зажимах расчетное напряжение',
      rm['motor']['p_nom'] in MT.P_SERIES and 0.5 <= om['load'] <= 0.8 + 1e-6 and abs(om['u_dev']) < 1e-3, '%s, загрузка %.0f%%, ток %.1f А' % (rm['motor']['name'], om['load'] * 100, om['i']))
check('баланс мощности сходится: потери плюс полезная равны мощности от сети',
      abs(bm['cs'] + bm['tr'] + bm['cable'] + bm['motor'] + bm['pump'] + bm['fluid'] - bm['total']) < 1e-6 and min(bm.values()) >= 0, 'от сети %.1f кВт, в жидкость %.1f кВт' % (bm['total'], bm['fluid']))
k = rm['by_u']['i'].index(min(rm['by_u']['i']))
check('минимум тока лежит рядом с напряжением «под двигатель»', 0.8 < rm['by_u']['u'][k] / rm['motor']['u_surf_auto'] < 1.1, '%.0f и %.0f В' % (rm['by_u']['u'][k], rm['motor']['u_surf_auto']))
r2 = MT.calc_motor(E.Case.from_dict({**cm.to_dict(), 'cable_s': 10}))
r3 = MT.calc_motor(E.Case.from_dict({**cm.to_dict(), 'motor_p': 90}))
check('тоньше кабель: потери больше; двигатель с большим запасом: cos φ и КПД ниже',
      r2['op']['p_cable_kw'] > om['p_cable_kw'] * 1.4 and r3['op']['cos'] < om['cos'] - 0.1 and r3['op']['eff'] < om['eff'],
      'кабель %.1f и %.1f кВт, cos φ %.2f и %.2f' % (om['p_cable_kw'], r2['op']['p_cable_kw'], om['cos'], r3['op']['cos']))
w0 = E.calc(cm)['op']
w1 = E.calc(E.Case.from_dict({**cm.to_dict(), 'motor_p': 90, 'motor_u': 2000, 'u_surf': 1500, 'cable_s': 35}))['op']
check('параметры ПЭД и кабеля не меняют расчет скважины', all(abs(w0[k] - w1[k]) < 1e-9 for k in ('q_liq', 'p_wf', 'p_int', 'p_dis')))

print('Затруб: динамический уровень (эталон для градиента: unifloc_vba, examples/ex055.MF_gradient_pressure.xlsm)')
from stand import annulus as AN  # noqa: E402
from unfpy.flow.correlations.ansari import ansari_gradient  # noqa: E402

XA = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ex055_ref.json'), encoding='utf-8'))
eg = ef = 0.0
for ql, tot, grav, fric, acc in XA['rows']:
    g = ansari_gradient(0.062, -1.0, 1e-5, ql, 100.0, 0.6, 0.03, 0.25, 600.0, 20.0, 100.0)
    eg = max(eg, abs(abs(float(g[1])) / grav - 1))
    ef = max(ef, abs(float(g[2]) / fric - 1))
g = ansari_gradient(0.062, -1.0, 1e-5, 40.0, 100.0, 0.6, 0.03, 0.25, 600.0, 20.0, 100.0)
r17 = XA['row17']['vals']
check('градиент Ансари из unfpy: вес столба и доля жидкости совпадают с Excel (22 расхода жидкости)',
      eg < 1e-3 and abs(float(g[6]) - r17[6]) < 1e-4 and int(g[7]) == int(r17[7]), 'вес до %.3f%%, трение до %.1f%%' % (eg * 100, ef * 100))
check('градиент Ансари: трение отличается от Excel не больше чем на 5% (для затруба трение почти не важно)', ef < 0.05, 'до %.1f%%' % (ef * 100))

ca = E.Case.from_dict({**[p for p in REF_PRESETS if p['id'] == 'watered'][0]['case'], 'lift': 'esp', 't_model': 0})  # линейная температура: проверяем затруб, а не теплообмен
wa = E.solve_esp(ca)
pta = AN.point(ca, wa['q'], wa['p_int'], ca.t_at(ca.h_pump))
la = {m: AN.level(ca, m, pta, wa['p_int'], detail=True) for m in (0, 1, 2)}
check('труба вместо затруба как в VBA: колонна минус НКТ минус две стенки; у модели с кольцом площадь равна площади кольца',
      abs(AN.d_pipe(ca, 1) - (ca.d_cas - ca.d_tub - 10.0)) < 1e-9
      and abs(AN.area_cm2(AN.d_pipe(ca, 2)) - math.pi / 400.0 * (ca.d_cas ** 2 - (ca.d_tub + 10.0) ** 2)) < 1e-6,
      '%.0f и %.0f мм' % (AN.d_pipe(ca, 1), AN.d_pipe(ca, 2)))
check('газ делает столб легче: уровень с барботажем выше, чем по мертвой нефти; труба Unifloc дает самый высокий',
      la[1]['h_dyn'] < la[2]['h_dyn'] < la[0]['h_dyn'] and la[1]['column']['rho_avg'] < la[2]['column']['rho_avg'] < ca.rho_oil,
      'уровень %.0f, %.0f и %.0f м; столб %.0f, %.0f и %.0f кг/м³' % (la[1]['h_dyn'], la[2]['h_dyn'], la[0]['h_dyn'],
                                                                    la[1]['column']['rho_avg'], la[2]['column']['rho_avg'], ca.rho_oil))
back = [AN.p_int_by_level(ca, m, pta, [la[m]['h_dyn']])[0] for m in (0, 1, 2)]
check('обратная задача: давление на приеме по найденному уровню возвращает исходное (три модели)',
      all(abs(b - wa['p_int']) < 0.6 for b in back), 'исходное %.1f, обратно %.1f, %.1f и %.1f атм' % (wa['p_int'], *back))
hs_p = [AN.level(ca, 1, pta, wa['p_int'], p_cas=p)['h_dyn'] for p in (2, 10, 20, 30, 40)]
lim = la[1]['p_limit']
over = AN.level(ca, 1, pta, wa['p_int'], p_cas=lim + 3.0)
check('затрубное давление отжимает уровень; выше предельного оно срезается, уровень на приеме (как в CWellESP)',
      all(a < b for a, b in zip(hs_p, hs_p[1:])) and over['state'] == 'blown' and abs(over['p_cas'] - lim) < 1e-6 and over['h_dyn'] == ca.h_pump,
      'уровень %s м, предельное %.1f атм' % (', '.join('%.0f' % v for v in hs_p), lim))
under = AN.level(ca, 1, pta, wa['p_int'], p_cas=la[1]['p_limit'] - 0.5)
check('чуть ниже предельного давления уровень еще над приемом, а не скачком', under['state'] == 'ok' and under['h_dyn'] > 0.9 * ca.h_pump,
      '%.0f м при насосе на %.0f м' % (under['h_dyn'], ca.h_pump))
cg = E.Case.from_dict({**ca.to_dict(), 'b_pint': E.bubble_point(ca) + 3.0, 'b_q': 60.0, 'h_pump': 2200.0, 'h_perf': 2300.0})  # на приеме выше давления насыщения
rg = AN.calc_annulus(cg)
check('без свободного газа барботажа нет: обе модели Unifloc дают один уровень, газа в столбе нет',
      rg['op']['q_gas'] < 1.0 and rg['models'][1]['state'] == 'ok' and abs(rg['models'][1]['h_dyn'] - rg['models'][2]['h_dyn']) < 5.0 and rg['models'][1]['void'] < 0.01,
      'газ в затруб %.1f м³/сут, уровни %.0f и %.0f м' % (rg['op']['q_gas'], rg['models'][1]['h_dyn'], rg['models'][2]['h_dyn']))
ops = [E.calc(E.Case.from_dict({**ca.to_dict(), 'ann_model': m}))['op'] for m in (0, 1, 2)]
check('модель затруба не меняет расчет скважины: дебит и давления те же, меняется только уровень',
      all(abs(ops[m][k] - ops[0][k]) < 1e-9 for m in (1, 2) for k in ('q_liq', 'p_wf', 'p_int', 'p_dis')) and ops[1]['h_dyn'] < ops[0]['h_dyn'],
      'уровень %.0f, %.0f и %.0f м' % (ops[0]['h_dyn'], ops[1]['h_dyn'], ops[2]['h_dyn']))
ra = AN.calc_annulus(E.Case.from_dict({**ca.to_dict(), 'ann_model': 2}))
check('вкладка «Затруб» и расчет скважины дают один уровень; простая оценка на вкладке равна прежней',
      abs(ra['op']['h_dyn'] - ops[2]['h_dyn']) < 2.0 and abs(ra['models'][0]['h_dyn'] - ops[0]['h_dyn']) < 2.0,
      '%.0f и %.0f м' % (ra['op']['h_dyn'], ops[2]['h_dyn']))
_ch = E.Case.from_dict({**ca.to_dict(), 'ann_model': 2, 't_model': 1})
_rah, _oph = AN.calc_annulus(_ch), E.calc(_ch)['op']
check('с расчетной температурой вкладка «Затруб» и расчет скважины тоже сходятся по уровню (до 5 м)',
      abs(_rah['op']['h_dyn'] - _oph['h_dyn']) < 5.0, '%.0f и %.0f м' % (_rah['op']['h_dyn'], _oph['h_dyn']))

print('Профили по стволу (вкладка «Графики»)')


def prof_of(pid, lift, corr):
    cc = E.Case.from_dict({**[p for p in REF_PRESETS if p['id'] == pid][0]['case'], 'lift': lift, 'corr': corr, 't_model': 0})
    rr = E.calc(cc)
    return cc, rr, rr['profile']


def grad_sum(pr, a, b):
    hh = pr['h']
    return sum(0.5 * (pr['dpg'][i] + pr['dpf'][i] + pr['dpg'][i + 1] + pr['dpf'][i + 1]) * (hh[i + 1] - hh[i]) for i in range(a, b - 1)) / 100.0


cp1, rp1, pp1 = prof_of('young', 'natural', 1)
check('фонтан: профиль доходит до забойного давления, температура от устьевой до пластовой',
      abs(pp1['p'][-1] - rp1['op']['p_wf']) < 1.5 and abs(pp1['t'][0] - cp1.t_wh) < 1e-6 and abs(pp1['t'][-1] - cp1.t_res) < 1e-6,
      'внизу %.1f и %.1f атм' % (pp1['p'][-1], rp1['op']['p_wf']))
dsum = grad_sum(pp1, 0, len(pp1['h']))
check('градиент на графике согласован с профилем давления: вес столба плюс трение дают перепад по стволу',
      abs(dsum - (pp1['p'][-1] - pp1['p'][0])) < 0.03 * (pp1['p'][-1] - pp1['p'][0]), '%.1f и %.1f атм' % (dsum, pp1['p'][-1] - pp1['p'][0]))
worst_slip = min(g - (1.0 - hl) for g, hl in zip(pp1['gas'], pp1['hl']))
check('газ проскальзывает: его доля в сечении не больше доли в расходе, плотность смеси не меньше расходной',
      worst_slip > -0.02 and all(a >= b - 5.0 for a, b in zip(pp1['rho'], pp1['rho_ns'])), 'на устье %.0f%% в расходе и %.0f%% в сечении'
      % (pp1['gas'][0] * 100, (1 - pp1['hl'][0]) * 100))
segs = pp1['regimes']
check('режимы Ансари: участки без разрывов покрывают весь ствол, названия известны',
      segs and segs[0]['h0'] == 0.0 and abs(segs[-1]['h1'] - cp1.h_perf) < 1e-6 and all(abs(a['h1'] - b['h0']) < 1e-6 for a, b in zip(segs, segs[1:]))
      and all(g['code'] in E.REGIMES and g['code'] != 'na' for g in segs), ', '.join(g['name'] for g in segs))
_, _, pp4 = prof_of('young', 'natural', 4)
_, _, pp0 = prof_of('young', 'natural', 0)
check('Хагедорн-Браун режимы не различает (участков нет, есть пояснение); у Беггса-Брилла они есть',
      pp4['regimes'] == [] and any('не различает' in n['text'] for n in pp4['notes']) and len(pp0['regimes']) >= 1)
check('режимы на схеме скважины: участки без разрывов, у трех корреляций берутся из модели Ансари',
      all(p['flow'] and p['flow'][0]['h0'] == 0.0 and abs(p['flow'][-1]['h1'] - cp1.h_perf) < 1e-6
          and all(abs(a['h1'] - b['h0']) < 1e-6 for a, b in zip(p['flow'], p['flow'][1:]))
          and all(g['code'] == 'liq' or g['code'].startswith('an') for g in p['flow']) for p in (pp0, pp1, pp4)),
      ', '.join('%s %.0f–%.0f м' % (g['name'], g['h0'], g['h1']) for g in pp1['flow']))
cp2, rp2, pp2 = prof_of('watered', 'esp', 0)
nt2 = pp2['n_tub']
check('ЭЦН: на насосе скачок давления и нагрев, ниже и выше насоса свои участки',
      abs(pp2['h'][nt2 - 1] - cp2.h_pump) < 1e-6 and abs(pp2['h'][nt2] - cp2.h_pump) < 1e-6
      and abs(pp2['t'][nt2 - 1] - rp2['op']['t_dis']) < 1e-6 and pp2['t'][nt2 - 1] > pp2['t'][nt2]
      and abs(pp2['t'][nt2] - (cp2.t_wh + (cp2.t_res - cp2.t_wh) * cp2.h_pump / cp2.h_perf)) < 1e-6
      and abs(pp2['p'][nt2 - 1] - rp2['op']['p_dis']) < 1.5 and abs(pp2['p'][nt2] - rp2['op']['p_int']) < 1e-6,
      'нагрев %.1f °C, перепад %.0f атм' % (pp2['t'][nt2 - 1] - pp2['t'][nt2], pp2['p'][nt2 - 1] - pp2['p'][nt2]))
big2 = [g for g in pp2['regimes'] if g['code'] == 'liq']
check('ЭЦН: сразу над насосом давление выше давления насыщения, свободного газа нет; к устью он появляется снова',
      pp2['gas'][nt2 - 1] < 1e-6 and pp2['gas'][0] > 0.05 and big2 and big2[0]['h1'] == cp2.h_pump, 'без газа %.0f–%.0f м' % (big2[0]['h0'], big2[0]['h1']))
check('режимы на схеме скважины с ЭЦН: сразу над насосом газа нет, граница участков проходит по насосу',
      any(abs(g['h1'] - cp2.h_pump) < 1e-6 and g['code'] == 'liq' for g in pp2['flow']) and any(abs(g['h0'] - cp2.h_pump) < 1e-6 for g in pp2['flow'])
      and abs(pp2['flow'][-1]['h1'] - cp2.h_perf) < 1e-6, ', '.join('%s %.0f–%.0f м' % (g['name'], g['h0'], g['h1']) for g in pp2['flow']))
check('новые профили не меняют расчет скважины: рабочая точка та же, что без профиля',
      abs(E.calc_esp(cp2, with_profile=False)['op']['q_liq'] - rp2['op']['q_liq']) < 1e-9)

print('Карта режимов течения (вкладка «Графики»)')
mp1 = pp1['map']
tr1 = mp1['track']
check('карта Ансари: есть пузырьковый, пробковый, кольцевой и дисперсно-пузырьковый режимы, пустых ячеек нет',
      {'an102', 'an103', 'an104', 'an105'} <= set(mp1['codes']) and 'na' not in mp1['codes']
      and len(mp1['cells']) == mp1['ny'] and all(len(rw) == mp1['nx'] for rw in mp1['cells']), ', '.join(g['name'] for g in mp1['legend']))


def map_code(mp, vsg, vsl):
    ix = min(mp['nx'] - 1, max(0, int((math.log10(vsg) - mp['x0']) / (mp['x1'] - mp['x0']) * mp['nx'])))
    iy = min(mp['ny'] - 1, max(0, int((math.log10(vsl) - mp['y0']) / (mp['y1'] - mp['y0']) * mp['ny'])))
    return mp['legend'][mp['cells'][iy][ix]]['name']


check('карта и ствол согласованы: точка на устье лежит в области своего режима',
      map_code(mp1, tr1['vsg'][0], tr1['vsl'][0]) == tr1['name'][0] and abs(tr1['h'][0]) < 1e-9, tr1['name'][0])
check('путь скважины: к устью газ расширяется, его скорость растет; точек с другим режимом, чем фон, единицы',
      all(a >= b - 1e-9 for a, b in zip(tr1['vsg'], tr1['vsg'][1:])) and tr1['other'] <= 3 and len(tr1['h']) > 20,
      'газ %.2f м/с на устье и %.2f м/с на забое, не совпало %d из %d' % (tr1['vsg'][0], tr1['vsg'][-1], tr1['other'], len(tr1['h'])))
ix_mid = mp1['nx'] // 2
col = [mp1['legend'][mp1['cells'][iy][-1]]['code'] for iy in range(mp1['ny'] // 3)]
check('физика карты: при большой скорости газа и малой скорости жидкости режим кольцевой, при малой скорости газа пузырьковый',
      all(k == 'an105' for k in col) and mp1['legend'][mp1['cells'][mp1['ny'] // 3][0]]['code'] == 'an102')
check('Хагедорн-Браун: карты нет; Беггс-Брилл: карта есть, ствол лежит в областях своих режимов без исключений',
      pp4['map'] is None and pp0['map']['track']['other'] == 0 and len(pp0['map']['codes']) == 4)
check('ЭЦН: на карту нанесены только НКТ (участок под насосом в колонне другого диаметра не входит)',
      pp2['map']['below_pump'] and max(pp2['map']['track']['h']) <= cp2.h_pump and pp2['map']['d'] == cp2.d_tub)

print('Сепарация: коэффициенты заданы вручную (режим value_manual в CWellSeparation)')
by = {**[p for p in REF_PRESETS if p['id'] == 'young'][0]['case'], 'lift': 'esp'}


def kman(**kw):
    cc = E.Case.from_dict({**by, **kw})
    return cc, E.calc(cc)['op']


ck0, ko0 = kman()
ck1, ko1 = kman(k_nat_man=ko0['k_nat'] * 100.0)
check('задать вручную то же, что дает модель: рабочая точка та же', abs(ko1['q_liq'] - ko0['q_liq']) < 0.3 and abs(ko1['gas_pump'] - ko0['gas_pump']) < 0.003,
      'Qж %.1f и %.1f м³/сут' % (ko0['q_liq'], ko1['q_liq']))
ck2, ko2 = kman(k_nat_man=40, k_gs_man=50)
check('общий коэффициент из двух ручных: Kест + (1 - Kест) x Kгс', abs(ko2['k_nat'] - 0.4) < 1e-9 and abs(ko2['k_gs'] - 0.5) < 1e-9 and abs(ko2['k_tot'] - 0.7) < 1e-9,
      'в затруб %.0f%%' % (ko2['k_tot'] * 100))
ck3, ko3 = kman(k_nat_man=0)
ck4, ko4 = kman(k_nat_man=80)
check('больше газа в затруб: меньше газа в насосе и выше дебит; ноль: весь свободный газ идет в насос',
      ko3['gas_pump'] > ko0['gas_pump'] > ko4['gas_pump'] and ko3['q_liq'] < ko0['q_liq'] < ko4['q_liq'] and ko3['k_tot'] == 0.0,
      'газ в насосе %.0f, %.0f и %.0f%%, Qж %.0f, %.0f и %.0f м³/сут' % (ko3['gas_pump'] * 100, ko0['gas_pump'] * 100, ko4['gas_pump'] * 100,
                                                                      ko3['q_liq'], ko0['q_liq'], ko4['q_liq']))
ck5, ko5 = kman(gas_sep=1, k_gs_man=0)
check('ручной ноль для газосепаратора выключает его, даже если тип выбран', abs(ko5['q_liq'] - ko0['q_liq']) < 0.3 and ko5['k_gs'] == 0.0)
rs2 = E.calc_sep(ck2)
check('вкладка «Сепарация» показывает ручные коэффициенты и рядом расчетные', abs(rs2['op']['k_tot'] - 0.7) < 1e-9 and rs2['op']['k_nat_user']
      and abs(rs2['cond']['k_nat_calc'] - rs2['op']['k_nat_calc'] * 100) < 1e-9 and 20 < rs2['cond']['k_nat_calc'] < 80,
      'задано 40%%, по модели %.0f%%' % rs2['cond']['k_nat_calc'])
qg0 = AN.calc_annulus(ck0)['op']['q_gas']
qg4 = AN.calc_annulus(ck4)['op']['q_gas']
check('ручной коэффициент доходит до затруба: газа в затруб больше', qg4 > 1.3 * qg0, '%.0f и %.0f м³/сут' % (qg0, qg4))

print('Штуцер (эталон: unifloc_vba, examples/ex040.MF_choke.xlsm)')
from stand.choke import Choke  # noqa: E402

XC = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ex040_ref.json'), encoding='utf-8'))


def chk(q):
    f = Feed(gamma_gas=0.6, gamma_oil=0.86, gamma_wat=1.1, rsb_m3m3=120, rp_m3m3=120, pb_atma=130, b_oilb_m3m3=1.2, mu_oilb_cP=0.6, t_res_C=80,
             pvt_correlation=0, q_liq_sm3day=q, fw_fr=0.1)
    return Choke(f, 10, 70, 0.82)


e1 = e2 = 0.0
same = True
for q, pu, pd in XC['rows']:
    e1 = max(e1, abs(chk(q).p_buf(25.0, 30.0) - pu))
    v = chk(q).p_lin(25.0, 30.0)
    if pd < 0 or v < 0:
        same = same and pd < 0 and v < 0
    else:
        e2 = max(e2, abs(v - pd))
check('давление до штуцера по давлению после него совпадает с Excel (23 дебита)', e1 < 0.003, 'макс. расхождение %.4f атм' % e1)
check('давление после штуцера совпадает с Excel, предельный дебит определяется так же', e2 < 0.03 and same, 'макс. расхождение %.3f атм' % e2)
x = XC['q']
ch = chk(30)
qv = ch.q_liq(x['p_in'], x['p_out'], 30.0)
check('дебит через штуцер, критический дебит и давление в горловине совпадают с Excel',
      abs(qv - x['q']) < 0.005 and abs(ch.q_liq_max - x['q_max']) < 0.01 and abs(ch.p_crit_atma - x['p_crit']) < 0.005 and abs(ch.sonic_vel_msec - x['v_sonic']) < 0.05,
      'дебит %.3f и %.3f м³/сут' % (qv, x['q']))
cy = E.Case.from_dict({**REF_PRESETS[0]['case'], 'lift': 'natural', 't_model': 0})
o0 = E.calc(cy)['op']
o1 = E.calc(E.Case.from_dict({**cy.to_dict(), 'p_line': 37}))['op']
check('без штуцера расчет скважины прежний: линейное давление ни на что не влияет', abs(o0['q_liq'] - o1['q_liq']) < 1e-9 and abs(o0['p_wf'] - o1['p_wf']) < 1e-9)
qd = {}
for d in (4, 8, 12, 40):
    cc = E.Case.from_dict({**cy.to_dict(), 'choke_d': d, 'p_line': 10})
    rr = E.calc(cc)
    qd[d] = (rr['op']['q_liq'], rr['wellhead'], rr['op']['p_wf'], cc)
free = E.calc(E.Case.from_dict({**cy.to_dict(), 'p_wh': 10}))['op']['q_liq']
check('чем меньше штуцер, тем меньше дебит; широкий штуцер почти не мешает', qd[4][0] < qd[8][0] < qd[12][0] < qd[40][0] and abs(qd[40][0] / free - 1) < 0.02,
      ', '.join('%d мм: %.0f' % (d, v[0]) for d, v in qd.items()) + ', без штуцера %.0f м³/сут' % free)
q8, w8, pwf8, c8 = qd[8]
p_up = E.pipe_up(E.make_feed(c8, q8), c8.h_perf, c8.d_tub, pwf8, c8.t_wh, c8.t_res, c8.corr)
check('в рабочей точке давление, дошедшее до устья, равно давлению перед штуцером', abs(p_up - w8['p_wh']) < 0.5, '%.1f и %.1f атм' % (p_up, w8['p_wh']))
q8b = E.calc(E.Case.from_dict({**c8.to_dict(), 'p_line': 16}))['op']['q_liq']
c20 = qd[40][3]
q20b = E.calc(E.Case.from_dict({**c20.to_dict(), 'p_line': 16}))['op']['q_liq']
check('критическое истечение: дебит не зависит от давления в линии, докритическое: зависит',
      w8['critical'] and abs(q8b / q8 - 1) < 0.005 and not qd[40][1]['critical'] and q20b < qd[40][0] * 0.99,
      '8 мм: %.1f и %.1f, 40 мм: %.1f и %.1f м³/сут' % (q8, q8b, qd[40][0], q20b))
ce = E.Case.from_dict({**REF_PRESETS[1]['case'], 'lift': 'esp', 'choke_d': 6, 'p_line': 10})
re_ = E.calc(ce)
check('скважина с ЭЦН и штуцером: рабочая точка есть, устьевое давление согласовано', re_['op'] is not None and re_['wellhead']['p_wh'] > 10.5
      and re_['op']['q_liq'] < E.calc(E.Case.from_dict({**ce.to_dict(), 'choke_d': 0, 'p_wh': 10}))['op']['q_liq'],
      '' if re_['op'] is None else 'Qж = %.1f м³/сут, перед штуцером %.1f атм' % (re_['op']['q_liq'], re_['wellhead']['p_wh']))
rc = E.calc_choke(c8)
x8 = [x for x in rc['reg'] if x['d'] == 8.0][0]
check('вкладка «Штуцер»: точка с графика узла совпадает с точным расчетом скважины', abs(x8['q'] / q8 - 1) < 0.02 and abs(rc['op']['q_liq'] - q8) < 1e-6,
      '%.1f и %.1f м³/сут' % (x8['q'], q8))

print('Газ в насосе и затруб')
from stand._unfpy import ESPPump
cg = E.Case(lift='esp', pump_id='1006', stages=250, rp=100, fw=70, h_pump=1500)
fg = E.make_feed(cg, 70.0)
err = 0.0
for p_int in (150, 60, 45, 40, 30):  # от почти без газа до срыва подачи
    ref = ESPPump()
    ref.db, ref.stage_num, ref.freq_hz, ref.fluid, ref.dnum_stages_integrate = E._get_pump_db(cg), 250, 50.0, fg.clone(), 1
    ref.calc_ESP(p_int, 65.0)
    fast = E._make_pump(cg, fg.clone())
    fast.calc_ESP(p_int, 65.0)
    err = max(err, abs(ref.p_dis_atma - fast.p_dis_atma))
check('счет пачками ступеней совпадает со счетом unfpy по одной ступени', err < 2.0, f'макс. расхождение {err:.2f} атм')
cu = E.Case.from_dict({'lift': 'esp', 'p_res': 188, 'pi': 2.05, 'fw': 26, 'rp': 175, 'rho_oil': 895, 'h_perf': 1950,
                       'h_pump': 1700, 'stages': 420, 'pump_id': '756', 'd_cas': 124})
ru = E.calc_esp(cu)
check('фонтанирующая скважина с запертым по газу насосом: точка есть, перепад отрицательный',
      ru['op'] is not None and ru['op']['dp_pump'] < 0, '' if ru['op'] is None else f"Qж = {ru['op']['q_liq']:.1f}, перепад {ru['op']['dp_pump']:.0f} атм")
an = E.annulus(E.Case(lift='esp', h_pump=1600, p_cas=10), 50.0)
bal = an['p_level'] + 860 * E.G * (1600 - an['h_dyn']) / E.ATM
check('динамический уровень: газ над уровнем плюс столб нефти дают давление на приеме', abs(bal - 50.0) < 0.1, f"уровень {an['h_dyn']:.0f} м")

print('Температура по стволу (эталон: класс CAmbientFormation из Unifloc VBA, выполнен в LibreOffice Basic)')
import json  # noqa: E402
from dataclasses import replace  # noqa: E402
from stand import heat  # noqa: E402
_here = os.path.dirname(os.path.abspath(__file__))
href = json.load(open(os.path.join(_here, 'vba_heat_ref.json')))
e_u = e_d = 0.0
for (hh, tt, ww, cp, cj, dpdl, vv, dvdl, hp, hd, thr, rti, rto, rci, rco, rwb, ts, tr, hr, d_ref, u1, u2, u3) in href:
    env = heat.Env(ts, tr, hr, 62, 130, days=thr / 24.0, h_pump=hp, h_dyn=hd)
    a = env.amb
    a.rti_m, a.rto_m, a.rci_m, a.rco_m, a.rwb_m = rti, rto, rci, rco, rwb
    env.td, env.u_cas, env.u_liq, env.u_gas = float(a._td), float(a.Uto_cas_Jm2secC), float(a.Uto_tub_liqcas_Jm2secC), float(a.Uto_tub_gascas_Jm2secC)
    e_u = max(e_u, abs(env.u_cas / u1 - 1), abs(env.u_liq / u2 - 1), abs(env.u_gas / u3 - 1))
    e_d = max(e_d, abs(heat.dtdl(env, hh, tt, ww, cp, cj, dpdl, vv, dvdl, vba=True, cap=False) - d_ref) / max(abs(d_ref), 1e-6))
check(f'коэффициенты теплопередачи трех зон совпадают с VBA ({len(href)} случаев)', e_u < 1e-9, f'макс. расхождение {e_u:.1e}')
check('градиент температуры в записи VBA совпадает с VBA', e_d < 1e-9, f'макс. расхождение {e_d:.1e}')
ops = json.load(open(os.path.join(_here, 'ops_ref.json')))
bad = []
for pr in REF_PRESETS:
    for lift in ('natural', 'esp'):
        o = E.solve(E.Case.from_dict(dict(pr['case'], lift=lift, corr=0, t_model=0)))   # эталон 0.9.7: Беггс-Брилл и линейная температура
        want = ops[f"{pr['id']}|{lift}"]
        if (want is None) != (not o['ok']) or (want and (abs(o['q_liq'] - want[0]) > 1e-6 or abs(o['p_wf'] - want[1]) > 1e-6)):
            bad.append(f"{pr['id']} {lift}")
check('по умолчанию температура расчетная (с v0.22.4); с линейной моделью и Беггсом-Бриллом рабочие точки готовых скважин те же, что в версии 0.9.7', E.Case().t_model == 1 and not bad, ', '.join(bad))
check('по умолчанию корреляция потока Ансари: она механистическая и считает режимы для вертикальной трубы', E.Case().corr == 1)
ch = E.Case(t_model=1)
fw_ = E.make_feed(E.Case(fw=99.5, rp=1.0, rho_wat=1000.0), 100.0)
fw_.calc(100.0, 50.0)
bal = E.G / float(fw_.cmix_JkgC()) - float(fw_.cJT_Katm()) * float(fw_.rho_liq_rc_kgm3) * E.G / E.ATM
check('жидкость без газа: слагаемые «подъем» и «расширение» сокращаются', abs(bal) < 0.03 * E.G / float(fw_.cmix_JkgC()), f'остаток {bal * 1000:.4f} °C на км')
cw = E.Case(fw=99.5, rp=1.0, rho_wat=1000.0, t_model=1, p_wh=5.0)
f1 = E.make_feed(cw, 150.0)
env = E.heat_env(cw)
p_top, tt = E.pipe_up_heat(f1, cw.h_perf, cw.d_tub, 230.0, cw.t_res, cw.corr, env)
f1.calc(100.0, 50.0)
hs, ts = heat.ramey(env, 0.0, cw.h_perf, cw.t_res, E._mass_rate(f1), float(f1.cmix_JkgC()), n=41)
check('вода: расчет по трубе совпадает с формулой затухающей экспоненты', abs(tt.top - ts[0]) < 1.0, f'на устье {tt.top:.1f} и {ts[0]:.1f} °C')
tq = [E.nat_heat(ch, q)['t_wh'] for q in (5.0, 20.0, 60.0, 120.0, 200.0)]
check('температура на устье растет с дебитом и лежит между породой и пластом', all(b > a for a, b in zip(tq, tq[1:])) and ch.t_amb <= tq[0] and tq[-1] < ch.t_res,
      ', '.join(f'{v:.0f}' for v in tq) + ' °C')
check('почти нулевой дебит: поток приходит на устье с температурой породы', abs(E.nat_heat(ch, 0.5)['t_wh'] - ch.t_amb) < 2.5, f"{E.nat_heat(ch, 0.5)['t_wh']:.1f} °C при породе {ch.t_amb:.0f}")
td = [E.nat_heat(replace(ch, t_days=d), 100.0)['t_wh'] for d in (0.1, 1.0, 10.0, 100.0)]
check('после запуска устье прогревается', all(b > a for a, b in zip(td, td[1:])), ', '.join(f'{v:.1f}' for v in td) + ' °C')
nh = E.nat_heat(ch, 100.0)
p_back, tt2 = E.pipe_up_heat(E.make_feed(ch, 100.0), ch.h_perf, ch.d_tub, nh['p_wf'], nh['t_wf'], ch.corr, E.heat_env(ch))
check('расчет сверху вниз и снизу вверх сходятся', abs(p_back - ch.p_wh) < 0.7 and abs(tt2.top - nh['t_wh']) < 0.5, f'устье {p_back:.2f} атм при заданных {ch.p_wh:.0f}, температура {tt2.top:.1f} и {nh["t_wh"]:.1f} °C')
e_lo = heat.Env(10, 80, 2000, 62, 130, h_pump=1500, h_dyn=600)
check('газ в затрубе изолирует НКТ лучше жидкости, поток по колонне остывает быстрее всего', e_lo.u_gas < e_lo.u_liq < e_lo.u_cas, f'{e_lo.u_gas:.2f} < {e_lo.u_liq:.2f} < {e_lo.u_cas:.2f}')
good, info = True, []
for pr in E.PRESETS:
    for lift in ('natural', 'esp'):
        cc = E.Case.from_dict(dict(pr['case'], lift=lift, t_model=1))
        r = E.calc(cc)
        op = r['op']
        if op is None:
            continue
        g = cc.t_amb - 0.5 <= op['t_wh'] <= cc.t_res + E.MAX_PUMP_DT and abs(r['profile']['t'][0] - op['t_wh']) < 0.3 and abs(r['profile']['t'][-1] - op['t_wf']) < 0.3 and 0 <= op['t_wf'] - cc.t_res < E.DT_RES_MAX
        if lift == 'esp':
            v = float(np.interp(op['q_liq'], r['curves']['q'], r['curves']['vlp']))
            up = E.esp_chain_up(cc, op['q_liq'], op['p_wf'])
            g = g and abs(v - op['p_wf']) < 4.0 and (op['limit'] or abs(up['p_wh'] - cc.p_wh) < 0.5) and op['t_int'] < op['t_wf']
        good = good and g
        info.append(f"{op['t_wh']:.0f}")
check('расчетная модель на всех готовых скважинах: точка на кривых, температура устья в разумных пределах', good, 'устье, °C: ' + ', '.join(info))
cj_c = E.Case(t_model=1)
pbj, qj = E.bubble_point(cj_c), 100.0
pwj = E.ipr_pwf(qj, cj_c.p_res, pbj, cj_c.pi, cj_c.fw)
fj = E.make_feed(cj_c, qj)
fj.calc(pwj, cj_c.t_res)
tj = cj_c.t_res + (cj_c.p_res - pwj) * float(fj.cJT_Katm())
check('температура на забое: формула класса пласта Unifloc (calc_t_fluid_C)', abs(E.t_inflow(cj_c, qj) - tj) < 1e-9, f'{tj:.1f} °C при депрессии {cj_c.p_res - pwj:.0f} атм')
cwj = E.Case(fw=99.5, rp=1.0, rho_wat=1000.0, t_model=1, pi=1.0)
dtw = E.t_inflow(cwj, 100.0) - cwj.t_res
check('вода: на 100 атм депрессии нагрев около 2,4 °C (давление делить на плотность и теплоемкость)', 2.0 < dtw < 3.0, f'{dtw:.2f} °C')
check('без депрессии и в линейной модели температура на забое равна пластовой',
      abs(E.t_inflow(cj_c, 1e-6) - cj_c.t_res) < 0.01 and E.t_inflow(E.Case(t_model=0), 100.0) == E.Case().t_res and E.solve(E.Case(t_model=0))['ok'])
rt0, rt1 = E.calc_temp(E.Case(lift='esp')), E.calc_temp(E.Case(lift='esp', t_model=1, choke_d=8.0))
c0, c1 = E.calc(E.Case(lift='esp')), E.calc(E.Case(lift='esp', t_model=1, choke_d=8.0))
check('вкладка «Температура»: выбранная модель дает ту же рабочую точку, что и остальной стенд (без штуцера и со штуцером)',
      abs(rt0['op']['q'] - c0['op']['q_liq']) < 0.2 and abs(rt1['op']['q'] - c1['op']['q_liq']) < 0.2 and abs(rt1['op']['t_wh'] - c1['op']['t_wh']) < 0.2,
      f"{rt0['op']['q']:.2f} и {c0['op']['q_liq']:.2f}; {rt1['op']['q']:.2f} и {c1['op']['q_liq']:.2f} м3/сут")
bc = E.bench_conditions(E.Case(lift='esp', t_model=1))
check('анализ ЭЦН и сепарация берут температуру на приеме из расчета', bc['well'] is not None and abs(bc['t_int'] - c_t) < 1e-6 if (c_t := E.solve_esp(E.Case(lift='esp', t_model=1))['t_int']) else False, f"{bc['t_int']:.1f} °C")

print('Модели температуры как в Unifloc VBA (TEMP_CALC_METHOD) и теплофизика CAmbientFormation')
_rg = E.calc_temp(E.Case(t_model=2, t_amb=12.0))
_src_app_t = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'web', 'app.js'), encoding='utf-8').read()
_g = _rg['variants'][1]
check('по геотерме: на устье температура породы у поверхности, профиль совпадает с породой',
      _g['ok'] and abs(_g['t_wh'] - 12.0) < 1e-9 and _g['prof']['t'] == [12.0, E.Case().t_res], f"{_g['t_wh']:.1f} °C")
_re = E.calc_temp(E.Case(lift='esp', t_model=2, t_amb=12.0))['variants'][1]
_rge = E.calc_temp(E.Case(lift='esp', t_model=2, t_amb=12.0)); _mge = ' '.join(m['text'] for m in _rge['messages']); _vge = _rge['variants'][1]
check('по геотерме с ЭЦН: пояснение и подпись карточки называют температуру на устье с нагревом в насосе, а не температуру породы',
      _vge['ok'] and _vge['t_wh'] > 12.5 and f'На устье {_vge["t_wh"]:.0f} °C при температуре породы у поверхности 12 °C' in _mge and 'на устье 12 °C' not in _mge
      and 'на устье 12 °C' in ' '.join(m['text'] for m in _rg['messages']) and 'остыл до породы' not in _src_app_t and "pumpOn ? 'порода + нагрев в насосе' : 'T флюида = T породы'" in _src_app_t,
      f'на устье {_vge["t_wh"]:.1f} °C, нагрев в насосе {_vge["t_dis"] - _vge["t_int"]:.1f} °C')
check('по геотерме с ЭЦН: выше насоса геотерма плюс нагрев в насосе', _re['ok'] and abs(_re['t_wh'] - (12.0 + _re['t_dis'] - E.Case(t_amb=12.0, t_model=2).t_at(E.Case().h_pump))) < 0.05,
      f"устье {_re['t_wh']:.1f} °C")
_d = E.Case()
check('теплофизика по умолчанию = CAmbientFormation.Class_Initialize (Unifloc VBA)',
      (_d.k_form, _d.c_form, _d.rho_form, _d.k_cem, _d.k_tub, _d.k_cas, _d.h_liq, _d.h_gas, _d.h_conv) == (2.4252, 200.0, 4000.0, 6.965, 32.0, 32.0, 200.0, 10.0, 200.0))
_c2 = E.Case(t_model=1, k_cem=0.7, h_gas=3.0, k_form=1.5)
_env = E.heat_env(_c2, 1500.0, 600.0)
_a = _env.amb
_u_gas = 1 / (math.log(_a.rwb_m / _a.rco_m) / 0.7 + math.log(_a.rco_m / _a.rci_m) / 32 + 1 / _a.rto_m / 3.0 + math.log(_a.rto_m / _a.rti_m) / 32 + 1 / _a.rti_m / 200)
_u_cas = 1 / (math.log(_a.rwb_m / _a.rco_m) / 0.7 + math.log(_a.rco_m / _a.rci_m) / 32 + 1 / _a.rci_m / 200)
check('свои теплопроводности доходят до расчета: U как в формулах CAmbientFormation',
      abs(_env.u_gas - _u_gas) < 1e-9 and abs(_env.u_cas - _u_cas) < 1e-9 and _env.k_form == 1.5, f"U газ {_env.u_gas:.3f}, U колонна {_env.u_cas:.3f}")
_t0 = E.calc_temp(E.Case(t_model=1))['op']['t_wh']
_t1 = E.calc_temp(E.Case(t_model=1, h_gas=2.0))['op']['t_wh']
check('хуже теплоотдача через газ в затрубе: устье теплее', _t1 > _t0 + 0.5, f"{_t0:.1f} → {_t1:.1f} °C")

print('Готовые скважины')
_bad_op = []
for pr in E.PRESETS:
    if 'pump_id' not in pr['case']:
        continue
    _re = E.calc_esp(E.Case.from_dict(dict(pr['case'], lift='esp')), with_profile=False); _oe = _re['op']
    _rn = E.calc_natural(E.Case.from_dict(dict(pr['case'], lift='natural')), with_profile=False)['op']
    if (_oe is None or _oe['zone'] != 'ok' or any(m['level'] == 'bad' for m in _re['messages'])
            or _oe['gas_pump'] >= E.gas_limit_frac(E.Case.from_dict(pr['case']).gas_model) or (_rn and _oe['q_liq'] < _rn['q_liq'])):
        _bad_op.append(pr['id'])
check('готовые скважины с ЭЦН: насос в рабочей зоне, газа на приеме меньше предела, дебит не ниже фонтанного (модели по умолчанию)',
      not _bad_op and len([p for p in E.PRESETS if 'pump_id' in p['case']]) == 4, ', '.join(_bad_op) or '4 примера')
_pn = [p['name'] for p in E.PRESETS]; _idx = open(os.path.join(_here, '..', 'web', 'index.html'), encoding='utf-8').read()
check('названия готовых скважин: без слова «скважина» (оно в подписи списка), не длиннее 26 знаков, разные; подсказки на вкладках называют примеры так же',
      len(set(_pn)) == 5 and all(len(n) <= 26 and 'скважин' not in n.lower() for n in _pn) and [p['id'] for p in E.PRESETS] == ['young', 'watered', 'gassy', 'low', 'big'] and 'клиент' not in ' '.join(p['note'] for p in E.PRESETS)
      and all(f'«{n}»' in _idx for n in _pn[:3]) and not any(o in _idx for o in ('Обводнилась и встала', 'Молодой фонтанирующей', 'Высокого газового фактора')),
      ', '.join(_pn))
for pr in E.PRESETS:
    for lift in ('natural', 'esp'):
        cc = E.Case.from_dict(dict(pr['case'], lift=lift, t_model=0))   # баланс ниже собран для линейной температуры
        r = E.calc(cc)
        op = r['op']
        txt = 'нет рабочей точки' if op is None else f"Qж = {op['q_liq']:.1f} м3/сут, Pзаб = {op['p_wf']:.0f} атм"
        good = True
        if op is not None:
            good = 0 < op['q_liq'] <= r['q_aof'] and 0 < op['p_wf'] < cc.p_res
            if lift == 'esp':  # кривая лифта с насосом должна проходить через рабочую точку
                v = float(np.interp(op['q_liq'], r['curves']['q'], r['curves']['vlp']))
                good = good and abs(v - op['p_wf']) < 4.0
                # баланс давлений: от устья вниз по НКТ должны прийти к давлению на выкиде насоса
                up = E.esp_chain_up(cc, op['q_liq'], op['p_wf'])
                p_dis = E.pipe_down(up['_feed_pump'].clone(), cc.h_pump, cc.d_tub, cc.p_wh,
                                    cc.t_wh + (up['t_dis'] - up['t_int']), up['t_dis'], cc.corr)
                good = good and abs(up['p_wh'] - cc.p_wh) < 0.5 and abs(p_dis - up['p_dis']) < 1.0
                txt += f", баланс на насосе сходится до {abs(p_dis - up['p_dis']):.1f} атм"
        check(f"{pr['name']:28s} {lift:8s}", good, txt)


# --------------------------------------------------------------------------------------
# Интерфейс: вся палитра в одном файле, шесть размеров шрифта
# --------------------------------------------------------------------------------------
import os as _os, re as _re
print('\nФлюид по пути системы')
cp = E.Case.from_dict(dict(REF_PRESETS[1]['case'], lift='esp'))
rp_ = E.calc_path(cp); ce = E.calc(cp); P = {x['id']: x for x in rp_['points']}
check('точки пути совпадают с рабочей точкой стенда: дебит, давления на забое, приеме и выкиде',
      abs(rp_['q'] - ce['op']['q_liq']) < 0.05 and abs(P['wf']['p'] - ce['op']['p_wf']) < 0.05 and abs(P['int']['p'] - ce['op']['p_int']) < 0.05
      and abs(P['dis']['p'] - ce['op']['p_dis']) < 0.05 and abs(rp_['q'] - E.solve(cp)['q_liq']) < 1e-9, f"Q {rp_['q']:.1f} м3/сут, прием {P['int']['p']:.1f}, выкид {P['dis']['p']:.1f} атм")
check('после сепарации газовый фактор и давление насыщения потока ниже, доля газа на входе в насос та же, что на вкладке насоса',
      P['pin']['rp'] < P['int']['rp'] - 1 and P['pin']['pb'] < P['int']['pb'] - 1 and abs(P['pin']['gas'] - ce['op']['gas_pump']) < 1e-4
      and abs(P['dis']['rp'] - P['pin']['rp']) < 1e-9 and abs(P['wh']['rp'] - P['pin']['rp']) < 1e-9,
      f"газовый фактор {P['int']['rp']:.0f} -> {P['pin']['rp']:.0f}, Pнас {P['int']['pb']:.0f} -> {P['pin']['pb']:.0f} атм, газ {P['pin']['gas'] * 100:.1f}%")
check('газ, ушедший в затруб, сходится с коэффициентом сепарации',
      abs(rp_['sep']['q_gas_ann'] / (P['int']['q_gas'] * rp_['sep']['k_tot']) - 1) < 0.08, f"{rp_['sep']['q_gas_ann']:.1f} м3/сут при {P['int']['q_gas'] * rp_['sep']['k_tot']:.1f} по коэффициенту")
check('линия «без сепарации»: на входе в насос это флюид до сепарации, выше насоса газа и давления насыщения больше, чем в потоке',
      abs(P['pin']['nosep']['gas'] - P['int']['gas']) < 1e-9 and abs(P['pin']['nosep']['pb'] - P['int']['pb']) < 1e-9 and 'nosep' not in P['wf']
      and P['wh']['nosep']['gas'] > P['wh']['gas'] and P['dis']['nosep']['pb'] > P['dis']['pb'] and abs(P['wh']['nosep']['rp'] - P['res']['rp']) < 1e-9,
      f"устье: газа {P['wh']['gas'] * 100:.0f}% в потоке и {P['wh']['nosep']['gas'] * 100:.0f}% без сепарации")
cn = E.Case.from_dict(dict(REF_PRESETS[0]['case'], lift='natural', choke_d=8.0)); rn_ = E.calc_path(cn); cnn = E.calc(cn)
check('фонтан: состав один от пласта до линии, со штуцером есть точка «за штуцером» с линейным давлением',
      len({round(x['rp'], 6) for x in rn_['points']}) == 1 and rn_['sep'] is None and rn_['points'][-1]['id'] == 'line' and abs(rn_['points'][-1]['p'] - cn.p_line) < 1e-9
      and abs(rn_['q'] - cnn['op']['q_liq']) < 0.05, f"{len(rn_['points'])} точек, Q {rn_['q']:.1f} м3/сут")
cx = E.Case.from_dict(dict(REF_PRESETS[1]['case'], lift='natural')); rx_ = E.calc_path(cx)
check('скважина не работает: показан только пласт и есть пояснение', not rx_['ok'] and len(rx_['points']) == 1 and rx_['messages'][0]['level'] == 'warn')

print('\nФлюид: кривые для состава после сепарации')
import json as _json
_cq = E.Case.from_dict(dict(REF_PRESETS[1]['case'], lift='esp')); _pl = E.calc_pvt(_cq); _cm = E.calc_pvt(_cq, comp=True); _pp = {x['id']: x for x in E.calc_path(_cq)['points']}
_d = lambda o: _json.dumps(o, sort_keys=True)
check('переключатель выключен: ответ по флюиду тот же, что и раньше (в нем нет нового состава)', 'comp' not in _pl and 'orig' not in _pl)
check('пластовый флюид в режиме сравнения: те же кривые, что без переключателя', _d(_cm['orig']['curves']) == _d(_pl['curves']) and _d(_cm['summary']) == _d(_pl['summary'])
      and _d(_cm['orig']['res']) == _d(_pl['curves'][0]))
_c = _cm['comp']; _s1 = _c['summary']
check('состав после сепарации: газовый фактор тот же, что в строке «вход в насос» таблицы по пути системы',
      _c['on'] and abs(_c['rp1'] - _pp['pin']['rp']) < 1e-6 and abs(_c['p_int'] - _pp['int']['p']) < 0.05, f"{_c['rp1']:.1f} м3/м3 вместо {_c['rp0']:.0f}")
check('после сепарации газа, давления насыщения и объемного коэффициента меньше, вязкость при Pнас больше',
      _c['rp1'] < _c['rp0'] and _c['pb1'] < _c['pb0'] and _s1['bob'] < _pl['summary']['bob'] and _s1['muob'] > _pl['summary']['muob'],
      f"Pнас {_c['pb1']:.0f} вместо {_c['pb0']:.0f} атм, Bob {_s1['bob']:.3f} вместо {_pl['summary']['bob']:.3f}")
_k0, _k1 = _pl['curves'][0], _cm['curves'][0]
_lo = [i for i, pv in enumerate(_k0['p']) if 1.0 < pv < 0.8 * _c['p_int']]; _hi = [i for i, pv in enumerate(_k0['p']) if pv > _c['pb1'] + 5]
check('ниже давления на приеме растворенного газа столько же (ушел только свободный), выше нового Pнас газосодержание не растет',
      _lo and max(abs(_k1['rs'][i] - _k0['rs'][i]) for i in _lo) < 0.02 * _c['rp0'] and max(_k1['rs'][i] for i in _hi) - min(_k1['rs'][i] for i in _hi) < 1e-6
      and all(_k1['gas'][i] <= _k0['gas'][i] + 1e-9 for i in range(len(_k0['p']))), f"до {0.8 * _c['p_int']:.0f} атм расхождение {max(abs(_k1['rs'][i] - _k0['rs'][i]) for i in _lo):.2f} м3/м3")
_cr = E.calc_pvt(_cq, temps=[20, 46.7, 73.3, 100], comp=True)
check('диапазон температур: новый состав на каждой температуре, пластовый флюид одной кривой при пластовой температуре',
      len(_cr['curves']) == 4 and abs(_cr['orig']['res']['t'] - _cq.t_res) < 1e-9 and _d(_cr['orig']['res']['rs']) == _d(_pl['curves'][0]['rs']))
_cz = E.calc_pvt(E.Case.from_dict(dict(REF_PRESETS[1]['case'], lift='esp', stages=20)), comp=True)
check('насос не тянет, рабочей точки нет: показан пластовый флюид и есть пояснение',
      _cz['comp'] == {'on': False} and _cz['messages'][0]['level'] == 'warn' and _d(_cz['curves']) == _d(E.calc_pvt(E.Case.from_dict(dict(REF_PRESETS[1]['case'], lift='esp', stages=20)))['curves']))

print('\nИнтерфейс')
_web = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..', 'web')
_src = {f: open(_os.path.join(_web, f), encoding='utf-8').read() for f in ('style.css', 'app.js', 'chart.js', 'index.html', 'palette.js')}
_hex = _re.compile(r'#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b')
_stray = {f: _hex.findall(t) for f, t in _src.items() if f != 'palette.js' and _hex.findall(t)}
check('цвета заданы только в web/palette.js: в стилях и в коде графиков нет своих', not _stray, str(_stray)[:120] if _stray else f"{len(set(_hex.findall(_src['palette.js'])))} цветов в палитре")
_keys = {_re.sub(r'(\d+)', r'-\1', _re.sub(r'([A-Z])', r'-\1', k)).lower() for k in _re.findall(r"\b([a-zA-Z0-9]+): '#", _src['palette.js'])}
_keys |= set(_re.findall(r'--([a-z0-9-]+)\s*:', _src['style.css']))
_keys |= set(_re.findall(r'--([a-z0-9-]+)', _src['app.js'] + _src['index.html']))   # размеры раскладки, которые ставит сам интерфейс
_used = {v for f, t in _src.items() if f != 'palette.js' for v in _re.findall(r'var\(--([a-z0-9-]+)', t)}
check('каждая переменная цвета из стилей есть в палитре', _used <= _keys, ', '.join(sorted(_used - _keys)) or f'{len(_used)} переменных')
_pal = set(_re.findall(r'\bPAL\.([a-zA-Z0-9]+)', _src['app.js'] + _src['chart.js'])); _pk = set(_re.findall(r"\b([a-zA-Z0-9]+): ['\[]", _src['palette.js']))
check('каждый цвет графиков (PAL.имя) есть в палитре', _pal <= _pk, ', '.join(sorted(_pal - _pk)) or f'{len(_pal)} имен')
_fs = set(_re.findall(r'font-size: ([0-9.]+)px', _src['style.css']))
check('размеров шрифта в стилях семь: 11, 12, 13, 14, 16, 20, 26', _fs == {'11', '12', '13', '14', '16', '20', '26'}, ', '.join(sorted(_fs, key=float)))
check('пояснения справа по умолчанию показаны, их можно свернуть, шапка при этом не меняется',
      'notes: true,' in _src['app.js'] and 'body.no-notes .info > .card { display: none; }' in _src['style.css'] and 'notes' not in _src['index.html'].split('</header>')[0])
check('левая панель параметров по умолчанию показана, ее можно свернуть; «Скрыть» есть у каждой карточки пояснений',
      'side: true,' in _src['app.js'] and 'body.no-side .side > :not(.side-rail) { display: none !important; }' in _src['style.css']
      and 'id="side-rail"' in _src['index.html'] and "for (const cd of $$(':scope > .card', info))" in _src['app.js'])
check('светлая тема: выбранное подсвечено цветом выделения из палитры, темной заливки нет; подпись плитки переносится, а не обрезается',
      "accent: '#" in _src['palette.js'] and 'background: var(--ink)' not in _src['style.css'] and '.tabs button.on { background: var(--accent-soft)' in _src['style.css']
      and '.kpi .k-delta { font-size: 11px; font-variant-numeric: tabular-nums; min-height: 14px;' in _src['style.css'])
_nav = _re.findall(r'<button data-tab="(\w+)"', _src['index.html'].split('</nav>')[0])
check('вкладки идут от исходных данных к результату; «По глубине» и «Чувствительность» — два вида одной вкладки',
      _nav == ['pvt', 'well', 'temp', 'natural', 'choke', 'esp', 'sep', 'bench', 'motor', 'ann', 'prof']
      and _src['index.html'].count('class="seg an-view"') == 2 and all(f'id="page-{t}"' in _src['index.html'] for t in _nav + ['sens']), ' '.join(_nav))
check('график можно развернуть на всю область на девяти вкладках, по умолчанию плитка',
      "const ZOOM_TABS = ['pvt', 'natural', 'esp', 'sep', 'bench', 'motor', 'choke', 'ann', 'temp'];" in _src['app.js'] and 'zoom: {},' in _src['app.js']
      and '.tab-page.zoomed .charts > .card:not(.z-on) { display: none; }' in _src['style.css'])
check('имя стенда «Мехдобыч» в шапке и в заголовке страницы, знак нарисован цветами из палитры',
      '<h1>Мехдобыч</h1>' in _src['index.html'] and '<title>Мехдобыч' in _src['index.html'] and '.logo .lg-hat { fill: var(--vlp); }' in _src['style.css'])
# подписи на плитках групп («Группы параметров»): правила из комментария к TILE в web/app.js
_grp = [l for l in _src['app.js'].split('const GROUPS = [')[1].split('\n];')[0].splitlines() if l.lstrip().startswith('{ name:')]
_shows = [_re.search(r"show: (\[[^\]]*\]|\w+)", l) for l in _grp]
_tile = {k: (a, b) for k, a, b in _re.findall(r"(\w+): \['([^']*)', '([^']*)'\]", _src['app.js'].split('const TILE = {')[1].split('};')[0])}
_its = [it for m in _shows if m and m.group(1).startswith('[') for it in _re.findall(r"'([^']+)'", m.group(1))]
_nums = [it.lstrip('+-') for it in _its if not it.startswith('sel:')]
_auto_tile = set(_re.findall(r"^  (\w+): \{ eff: [^\n]*tile: '", _src['app.js'], _re.M)); _sel_keys = set(_re.findall(r"^  (\w+): \{ label: '", _src['app.js'], _re.M))
check('плитки групп: у каждой группы своя подпись, у числа есть подпись или единица, параметр «авто» показан словом, а не нулем; блок назван «Группы параметров»',
      len(_grp) > 20 and all(_shows) and all(k in _tile and (_tile[k][0] or _tile[k][1]) for k in _nums)
      and all(_tile[it[1:]][1] for it in _its if it[0] == '-') and all(it[1:] in _auto_tile for it in _its if it[0] == '+')
      and all(it[4:] in _sel_keys for it in _its if it.startswith('sel:')) and 'state.auto' not in _src['app.js']
      and "else if (AUTO[key] && !isManual(key, v)) { if (plus) parts.push(AUTO[key].tile); }" in _src['app.js']
      and '<span>Группы параметров</span>' in _src['index.html'] and "'По одной' : 'Развернуть все'" in _src['app.js'] and ": 'Без изменений';" in _src['app.js']
      and '.side-nav small { font-family: var(--font-num); font-size: 11px; color: var(--ink-2); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }' in _src['style.css'],
      f'{len(_grp)} групп, {len(set(_nums))} чисел и {len({it for it in _its if it.startswith("sel:")})} списков на плитках')

print('Состав после сепарации (эталон: unifloc_vba, examples/ex016.PVT_mod_separation_gas.xlsm)')
import json as _j16
from stand._unfpy import Feed as _Feed16, feed_mod_after_separation as _fmas
_here = _os.path.dirname(_os.path.abspath(__file__))
X16 = _j16.load(open(_os.path.join(_here, 'ex016_ref.json'), encoding='utf-8'))
_f = X16['feed']
_c16 = E.Case(gamma_gas=_f['gamma_gas'], rho_oil=_f['gamma_oil'] * 1000, rho_wat=_f['gamma_wat'] * 1000, rsb=_f['rsb_m3m3'], rp=_f['rp_m3m3'], pb=_f['pb_atma'],
              bob=_f['bob_m3m3'], muob=_f['muob_cP'], t_res=_f['t_res_C'], fw=_f['fw_perc'], pvt_corr=_f['PVT_corr_set'])
_f0 = E.make_feed(_c16, _f['q_liq_sm3day'])
_KEYS = (('rsb_m3m3', 'rsb_m3m3'), ('pb_atma', 'pb_atma'), ('bob_m3m3', 'b_oilb_m3m3'), ('muob_cP', 'mu_oilb_cP'), ('rp_m3m3', 'rp_m3m3'))
for _sol, _name in ((0.0, 'газ обратно не растворяется'), (1.0, 'газ растворяется обратно, как в расчете насоса')):
    _g = _fmas(_f0, X16['p_atma'], X16['t_C'], X16['k_sep'], _sol)
    _r = X16['after_sol%d' % int(_sol)]
    _e = max(abs(float(getattr(_g, b)) - _r[a]) for a, b in _KEYS)
    check(f'новый поток ({_name}): газосодержание, Pнас, Bob, вязкость и газовый фактор совпадают с Excel до округления книги',
          _e < 6e-4, f'макс. расхождение {_e:.4f} при трех знаках в книге')


def _curve_err(feed, rows):
    e = [0.0, 0.0, 0.0]
    for p_, rs_, bo_, mu_ in rows:
        g = feed.clone(); g.calc(float(p_), float(X16['curve_t_C']))
        for i, (a, b) in enumerate(((g.rs_m3m3, rs_), (g.b_oil_m3m3, bo_), (g.mu_oil_cP, mu_))):
            e[i] = max(e[i], abs(float(a) - b) / abs(b))
    return max(e)


_e0 = _curve_err(_f0, X16['curve_before']); _e1 = _curve_err(_fmas(_f0, X16['p_atma'], X16['t_C'], X16['k_sep'], 0.0), X16['curve_after_sol0'])
check('кривые газосодержания, объемного коэффициента и вязкости нефти: до сепарации совпадают с Excel (16 давлений)', _e0 < 1e-4, f'макс. расхождение {_e0 * 100:.4f}%')
check('те же кривые для состава после сепарации совпадают с Excel (16 давлений; в книге новый поток округлен до трех знаков)', _e1 < 5e-4, f'макс. расхождение {_e1 * 100:.4f}%')
_s16 = E._feed_summary(_c16, _fmas(_f0, X16['p_atma'], X16['t_C'], X16['k_sep'], 1.0)); _r1 = X16['after_sol1']
check('плитки вкладки «Флюид» для нового состава показывают те же Pнас и газосодержание, что Excel',
      abs(_s16['pb'] - _r1['pb_atma']) < 0.01 and abs(_s16['rsb_eff'] - _r1['rsb_m3m3']) < 1e-3, f"Pнас {_s16['pb']:.3f} против {_r1['pb_atma']}, газосодержание {_s16['rsb_eff']:.3f} против {_r1['rsb_m3m3']}")

print('Нагрев при притоке: коэффициент Джоуля-Томсона (эталон: unifloc_vba, examples/ex015.PVT_feed.xlsm)')
X15 = _j16.load(open(_os.path.join(_here, 'ex015_cjt_ref.json'), encoding='utf-8'))
_f = X15['feed']
_f15 = _Feed16(gamma_gas=_f['gamma_gas'], gamma_oil=_f['gamma_oil'], gamma_wat=_f['gamma_wat'], rsb_m3m3=_f['rsb_m3m3'], rp_m3m3=_f['rp_m3m3'], q_liq_sm3day=_f['q_liq_sm3day'],
               fw_fr=_f['fw_perc'] / 100.0, pb_atma=-1.0, b_oilb_m3m3=_f['bob_m3m3'], mu_oilb_cP=_f['muob_cP'], t_res_C=X15['t_res_C'], pvt_correlation=_f['PVT_corr_set'])
_f15.q_gas_free_sm3day = float(_f['q_gas_free_sm3day'])
_ej = _ec = 0.0; _sign = True
for _r in X15['rows']:
    _g = _f15.clone(); _g.calc(float(_r['p_atma']), float(_r['t_C'])); _cj = float(_g.cJT_Katm())
    _ej = max(_ej, abs(_cj - _r['cJT_Katm']) / abs(_r['cJT_Katm'])); _ec = max(_ec, abs(float(_g.cmix_JkgC()) - _r['cmix_JkgC']) / _r['cmix_JkgC'])
    _sign = _sign and (_cj > 0) == (_r['cJT_Katm'] > 0)
check('коэффициент Джоуля-Томсона смеси совпадает с Excel на 20 давлениях от 1 до 340 атм (от 99% газа до 16%)', _ej < 2e-3, f'макс. расхождение {_ej * 100:.2f}%, по теплоемкости смеси {_ec * 100:.2f}%')
check('знак тот же, что в Excel: при большой доле газа поток охлаждается, при малой греется (смена между 100 и 120 атм)', _sign and X15['rows'][7]['cJT_Katm'] < 0 < X15['rows'][8]['cJT_Katm'])
_ct = E.Case(t_model=1, p_res=250, pi=1.0, fw=30)
_q = 60.0; _pb = E.bubble_point(_ct); _pw = E.ipr_pwf(_q, _ct.p_res, _pb, _ct.pi, _ct.fw); _g = E.make_feed(_ct, _q); _g.calc(_pw, _ct.t_res)
_tv = _ct.t_res + (_ct.p_res - _pw) * float(_g.cJT_Katm())
check('температура на забое в стенде = Tпл + (Pпл - Pзаб) * Cj при забойном давлении: та же строка, что в CReservoirVogel.calc_t_fluid_C',
      abs(E.t_inflow(_ct, _q) - _tv) < 1e-9 and _tv > _ct.t_res, f'{_tv:.2f} °C при депрессии {_ct.p_res - _pw:.0f} атм')

print('Версия для браузера (папка site/)')
import filecmp as _fc, json as _json, math as _math, subprocess as _sp, tempfile as _tf
_root = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
sys.path.insert(0, _os.path.join(_root, 'tools'))
import build_site as _bs
from stand import api as _api, server as _server
check('локальный сервер и версия для браузера считают одним и тем же модулем stand/api.py', _server.api is _api.api and _server._cache is _api._cache)
_tmp = _tf.mkdtemp(prefix='site_'); _bs.build(_tmp)
_names = sorted(_os.listdir(_tmp)); _site = _os.path.join(_root, 'site')
_same = _os.path.isdir(_site) and sorted(_os.listdir(_site)) == _names and all(_fc.cmp(_os.path.join(_tmp, f), _os.path.join(_site, f), shallow=False) for f in _names)
check('папка site/ собрана из текущего кода (иначе: python tools/build_site.py)', _same, f'{len(_names)} файлов')
check('интерфейс сайта тот же, что у локальной версии: app.js, chart.js, style.css, palette.js совпадают с web/',
      all(_fc.cmp(_os.path.join(_site, f), _os.path.join(_root, 'web', f), shallow=False) for f in ('app.js', 'chart.js', 'style.css', 'palette.js')))


def _close(a, b):
    if isinstance(a, dict) and isinstance(b, dict):
        return set(a) == set(b) and all(_close(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_close(x, y) for x, y in zip(a, b))
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return _math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-9)
    return a == b


_pc = next(p for p in REF_PRESETS if p['id'] == 'watered')['case']
_reqs = [{'path': '/api/calc', 'body': {'case': dict(_pc, lift='esp')}}, {'path': '/api/pvt', 'body': {'case': dict(_pc, lift='esp'), 'comp': 1}},
         {'path': '/api/temp', 'body': {'case': dict(_pc, lift='natural', p_res=250, fw=10)}}, {'path': '/api/nope', 'body': {}}]
_run = _sp.run([sys.executable, _os.path.join(_root, 'tests', 'site_emul.py'), _site], input='\n'.join(_json.dumps(r) for r in _reqs), capture_output=True, text=True, timeout=240)
_got = [_json.loads(l) for l in _run.stdout.splitlines()]
_ref = [_json.loads(_api.call_json(r['path'], _json.dumps(r['body']))) for r in _reqs]
check('ядро из site/stand.zip без numba, click и сервера (условия как в браузере) дает те же ответы, что локальная версия',
      len(_got) == len(_reqs) and all(g['ok'] for g in _got[:3]) and all(_close(a['data'], b['data']) for a, b in zip(_ref[:3], _got[:3])), _run.stderr[-200:] if _run.stderr else f'{len(_got) - 1} запроса')
_loc = open(_os.path.join(_root, 'browser', 'local.js'), encoding='utf-8').read()
check('в браузере расчет идет в фоновых потоках (Web Worker), их один или два; в очереди к ним только последний запрос каждого вида',
      'new Worker(' in _loc and 'workers: () => live().length' in _loc and 'e.superseded = true' in _loc and '?workers=1' in _loc and "if (WANT > 1) setTimeout(() => spawn(false)" in _loc)
_app = open(_os.path.join(_root, 'web', 'app.js'), encoding='utf-8').read()
check('медленный расчет: ползунок пересчитывает стенд, когда его отпустили; устаревший ответ не рисуется, старый не перекрывает новый',
      "rng.addEventListener('change', () => { if (held) release(); });" in _app and _app.count('if (outdated()) return;') == 3
      and 'if (my < (shown[lift] || 0)) return;' in _app and 'const SLOW_MS = 400;' in _app and 'body.calc .tab-page .charts' in open(_os.path.join(_root, 'web', 'style.css'), encoding='utf-8').read())
_q = {'case': dict(REF_PRESETS[0]['case'], lift='natural', p_wh=21)}
_api._cache.clear()
_t1 = _api.api_timed('/api/calc', _q); _t2 = _api.api_timed('/api/calc', _q)
_cj = _json.loads(_api.call_json('/api/calc', _json.dumps(_q)))
check('сервер и версия для браузера сообщают, сколько шел расчет и был ли ответ из кэша; сам ответ тот же',
      not _t1[1] and _t2[1] and _t1[0] is _t2[0] and _t1[2] > 0 and _cj['cached'] is True and _cj['ok'] and _close(_cj['data'], _t1[0]),
      f'расчет {_t1[2]:.0f} мс, из кэша {_t2[2]:.1f} мс')
check('неизвестный метод в версии для браузера: понятная ошибка, а не падение', len(_got) == 4 and _got[3] == {'ok': False, 'error': 'нет такого метода'})

# ---- v0.22.8: десятичный разделитель, вкладка «Температура», плитки ----
import re as _re8
_w8 = {f: open(_os.path.join(_root, 'web', f), encoding='utf-8').read() for f in ('app.js', 'chart.js', 'index.html', 'style.css')}


def _strs(o):
    if isinstance(o, str):
        yield o
    elif isinstance(o, dict):
        for v in o.values():
            yield from _strs(v)
    elif isinstance(o, (list, tuple)):
        for v in o:
            yield from _strs(v)


_bad8 = []
for _pid, _lift in (('young', 'natural'), ('watered', 'esp'), ('gassy', 'esp')):
    _c8 = dict(next(p for p in E.PRESETS if p['id'] == _pid)['case'], lift=_lift)
    for _path in ('/api/calc', '/api/temp', '/api/pvt', '/api/choke') + (('/api/bench', '/api/motor', '/api/ann', '/api/sep') if _lift == 'esp' else ()):
        _j8 = _json.loads(_api.call_json(_path, _json.dumps({'case': _c8})))
        _bad8 += [f'{_pid}{_path}: {t[:60]}' for t in _strs(_j8.get('data')) if _re8.search(r'\d,\d', t)]
_bad8 += [f'meta: {t[:60]}' for t in _strs(_json.loads(_api.call_json('/api/meta', '{}')).get('data')) if _re8.search(r'\d,\d', t)]
check('десятичный разделитель один, точка: в сообщениях и подписях расчета нет чисел с запятой',
      E.DEC == '.' and E._ru(0.5) == '0.5' and not _bad8, '; '.join(_bad8[:3]) if _bad8 else 'три скважины, все вкладки')
_html8 = _re8.sub(r'<script.*?</script>|<style.*?</style>', '', _w8['index.html'], flags=_re8.S)
check('в интерфейсе тот же разделитель: числа форматирует одна функция, поля ввода текстовые и понимают и точку, и запятую',
      "const DEC = '.';" in _w8['chart.js'] and 'toLocaleString' not in _w8['app.js'] and _w8['chart.js'].count('toLocaleString') == 1
      and 'type="number"' not in _w8['app.js'] + _w8['index.html'] and 'type=number' not in _w8['app.js'] + _w8['style.css']
      and ".replace(',', '.')" in _w8['app.js'] and 'inputmode="decimal"' in _w8['app.js'] and not _re8.search(r'\d,\d', _html8))
check('вкладка «Температура»: на графиках порода и выбранная модель, остальные по переключателю; карточки рассчитаны на окно 1905 x 870',
      'tempAll: false,' in _w8['app.js'] and 'shown = o => o.ok && (all || o.model === r.model)' in _w8['app.js'] and 'if (shown(o)) s.push(' in _w8['app.js']
      and 'if (shown(lin)) hl2.push(' in _w8['app.js'] and 'id="temp-lines"' in _w8['index.html'] and "'name val' 'sub q' 'track track'" in _w8['style.css']
      and "page.id === 'page-temp'" in _w8['app.js'] and ') ? 690' not in _w8['app.js'])
check('плитки групп: ширина подписи меряется дробно, плитка главной группы вкладки занимает всю ширину',
      'function tileOver(sm)' in _w8['app.js'] and 'while (n > 1 && tileOver(sm))' in _w8['app.js'] and "b.classList.toggle('wide'," in _w8['app.js']
      and '.side-nav button.wide { grid-column: 1 / -1; }' in _w8['style.css'] and '.side-nav button:last-child' not in _w8['style.css'])
_rl8 = E.calc_temp(E.Case(lift='esp', t_model=0)); _vl8 = _rl8['variants'][0]; _ml8 = ' '.join(m['text'] for m in _rl8['messages'])
_rh8 = E.calc_temp(E.Case(lift='esp', t_model=1)); _mh8 = ' '.join(m['text'] for m in _rh8['messages'])
check('линейная модель с ЭЦН: пояснения называют температуру на устье с нагревом в насосе; U и температуропроводность породы перенесены в пояснение модели',
      _vl8['ok'] and _vl8['t_wh'] > E.Case().t_wh + 0.5 and f'поэтому на устье {_vl8["t_wh"]:.0f} °C' in _ml8
      and f'С линейной моделью ({_rh8["variants"][0]["t_wh"]:.0f} °C на устье)' in _mh8 and 'Коэффициенты теплопередачи U: ниже насоса' in _mh8 and 'температуропроводность породы' in _mh8,
      f'на устье {_vl8["t_wh"]:.1f} °C при заданных {E.Case().t_wh:.0f}')

_mg9 = ' '.join(m['text'] for m in E.calc_temp(E.Case(lift='esp', t_model=2))['messages'])
_vg9 = E.calc_temp(E.Case(lift='natural', t_model=2))['variants']
check('линейная модель и геотерма: температура на забое равна пластовой; забой расчетной модели и графики «от дебита» и «прогрев» показаны только вместе с расчетной моделью',
      abs(_vg9[0]['t_wf'] - E.Case().t_res) < 1e-9 and abs(_vg9[1]['t_wf'] - E.Case().t_res) < 1e-9 and abs(_vg9[2]['t_wf'] - E.Case().t_res) > 0.5
      and 'const jt = shown(hot) &&' in _w8['app.js'] and 'const peekable = r.model !== 1 && !all' in _w8['app.js'] and "if (!onQ) noCalc($('#ch-t-q'), 'q'," in _w8['app.js']
      and "if (!onW) noCalc($('#ch-t-warm'), 'warm'," in _w8['app.js'] and 'state.tempPeek[key] = true; renderTemp();' in _w8['app.js'] and 'state.tempAll = true' not in _w8['app.js']
      and "legendLink: peekHide('q')" in _w8['app.js'] and "legendLink: peekHide('warm')" in _w8['app.js'] and 'if (cfg.legendLink) {' in _w8['chart.js'] and 'Температура флюида на устье от дебита' in _w8['index.html']
      and 'По расчетной модели в диапазоне дебитов скважины' in _mg9 and 'на графике температура' not in _mg9,
      f'забой: линейная {_vg9[0]["t_wf"]:.1f}, геотерма {_vg9[1]["t_wf"]:.1f}, расчетная {_vg9[2]["t_wf"]:.1f} °C')
check('окно ниже нужной высоты: блок графиков получает высоту видимой области, привязки прокрутки нет',
      'const fitH = Math.max(avail, Math.min(need, Math.max(560, main.clientHeight)));' in _w8['app.js'] and "rowPlan(page, ch, two ? 0 : fitH);" in _w8['app.js']
      and 'scroll-snap' not in _w8['style.css'] and 'Хасан-Кабир, как в Unifloc VBA</span>' in _w8['index.html']
      and "tile: 'ЭЦН'" in _w8['app.js'] and 'Насос ЭЦН' not in _w8['app.js'])
check('значок вкладки браузера: под знаком светлая подложка, знак читается на темной полосе вкладок',
      '<rect x="1" y="4" width="46" height="46" rx="11" fill="${v(\'--panel\')}"/>' in _w8['app.js'] and 'viewBox="1 4 46 46"' in _w8['app.js'])
_lv10 = {}
for _p10 in E.PRESETS:
    _c10 = E.Case.from_dict(dict(_p10['case'], lift='esp')); _o10 = AN.calc_annulus(_c10)['op']
    _lv10[_p10['id']] = (_o10['h_dyn'], _c10.h_pump, _o10['state'])
_cy10 = next(p for p in E.PRESETS if p['id'] == 'young')['case']
check('в каждом примере с насосом есть динамический уровень: ниже устья не меньше чем на 100 м, насос под уровнем не меньше чем на 100 м',
      all(st == 'ok' and 100.0 <= h <= hp - 100.0 for h, hp, st in _lv10.values())
      and abs(E.calc(E.Case.from_dict(dict(_cy10, lift='natural')))['op']['q_liq'] - E.calc(E.Case.from_dict(dict(_cy10, lift='natural', p_cas=10)))['op']['q_liq']) < 1e-9,
      ', '.join(f'{k} {v[0]:.0f} м' for k, v in _lv10.items()))
_dl10 = {}
for _p10 in E.PRESETS:
    for _tm10 in (0, 1, 2):
        _c10 = E.Case.from_dict(dict(_p10['case'], lift='esp', t_model=_tm10))
        _dl10[(_p10['id'], _tm10)] = abs(E.calc(_c10)['op']['h_dyn'] - AN.calc_annulus(_c10)['op']['h_dyn'])
check('уровень на вкладках «Насос (ЭЦН)» и «Затруб» один и тот же при любой модели температуры: расхождение меньше 2 м по всем примерам',
      max(_dl10.values()) < 2.0, 'наибольшее расхождение %.1f м (%s, модель температуры %d)' % ((max(_dl10.values()),) + max(_dl10, key=_dl10.get)))
_css10 = _w8['style.css']
check('телефон: двойное касание не увеличивает страницу, поля и списки со шрифтом 16 px, восемь видов «Разбора режима» в две строки',
      'html { -webkit-text-size-adjust: 100%; text-size-adjust: 100%; touch-action: manipulation; }' in _css10
      and '@media (pointer: coarse) and (max-width: 1099px) { select, input.num, textarea { font-size: 16px; } }' in _css10
      and '#prof-view { display: grid; grid-template-columns: repeat(4, auto); width: 100%; }' in _css10
      and '.strip-text.right { margin-left: 0; flex: 1 0 100%; max-width: none; white-space: normal; }' in _css10
      and 'maximum-scale' not in _w8['index.html'] and 'user-scalable' not in _w8['index.html'])
_cg10 = E.Case.from_dict(dict(next(p for p in E.PRESETS if p['id'] == 'gassy')['case'], lift='natural'))
_rc10 = E.calc_choke(_cg10)
_eq10 = _rc10['equiv']
_rc11 = E.calc_choke(E.Case.from_dict(dict(_cg10.to_dict(), choke_d=_eq10['d']))) if _eq10 else None
_rn10 = E.calc_choke(E.Case.from_dict(dict(_cg10.to_dict(), p_wh=_cg10.p_line)))   # устье в линию: равноценного штуцера нет
check('штуцер выключен: заданному давлению на устье сопоставлен равноценный штуцер (при линейном давлении дает тот же режим), графики вкладки построены для него, без него условный диаметр не подставляется; кривая «в линию» на графике забоя только со штуцером',
      _eq10 is not None and _rc11['op'] is not None and abs(_rc11['op']['q_liq'] - _rc10['op']['q_liq']) < 0.3
      and abs(_rc11['wellhead']['p_wh'] - _cg10.p_wh) < 0.2 and _rc11['equiv'] is None
      and any('соответствуют штуцеру' in m['text'] for m in _rc10['messages'])
      and abs(_rc10['d_show'] - round(_eq10['d'], 1)) < 1e-9 and abs(_rc10['char']['p_u'] - _cg10.p_wh) < 1e-9
      and _rn10['d_show'] is None and _rn10['char'] is None and _rn10['equiv'] is None and len(_rn10['curves']) == len(E.CHOKE_SERIES)
      and 'пример' not in ' '.join(m['text'] for m in _rn10['messages']) and "yColor: C.pump, y2Color: CHK" in _w8['app.js']
      and "yColor: MOT, y2Color: C.pump" in _w8['app.js'] and "yColor: C.eff, y2Color: C.vlp" in _w8['app.js'] and 'ток (правая ось)' not in _w8['app.js']
      and "name: `требуемое, Pуст ${fmt(c.p_wh)} атм`" in _w8['app.js'] and "'предел при Pуст = Pлин'" in _w8['app.js']
      and "if (on) s.push({ name: `отток, Pуст = Pлин ${fmt(c.p_line)} атм`" in _w8['app.js'] and "if (on && fr) mk.push(" in _w8['app.js']
      and '<h2>Узловой анализ (устье)</h2>' in _w8['index.html'] and '<h2>Узловой анализ (забой)</h2>' in _w8['index.html']
      and "name: 'располагаемое', color: C.ipr" in _w8['app.js'] and "name: 'кривая притока', color: C.ipr" in _w8['app.js']
      and 'равноценный штуцер' in _w8['app.js'],
      '' if not _eq10 else 'штуцер %.1f мм: %.1f м³/сут и %.1f атм на устье против %.1f и %.0f' % (
          _eq10['d'], _rc11['op']['q_liq'], _rc11['wellhead']['p_wh'], _rc10['op']['q_liq'], _cg10.p_wh))
_cj10 = _w8['chart.js']
check('подписи опорных линий: вертикальные размещаются раньше горизонтальных, подпись горизонтальной линии не встает вплотную под подписью вертикальной и имеет место в середине',
      'const vKeep = [];' in _cj10 and 0 < _cj10.find('for (const v of cfg.vlines || [])') < _cj10.find('for (const h of cfg.hlines || []) {\n      if (h.y == null')
      and "[m.l + pw / 2, -5, 'middle']" in _cj10 and "'text-anchor': p[2] })), vKeep);" in _cj10
      and '<h2>Давление по пути системы</h2>' in _w8['index.html'] and '<h2>Температура по пути системы</h2>' in _w8['index.html']
      and '<h2>Флюид по пути системы<small>' in _w8['app.js'] and 'по пути потока' not in _w8['index.html'].lower())
_pp10 = {p['id']: E.Case.from_dict(p['case']) for p in E.PRESETS}
_win_ok, _win_txt = True, []
for _id10, _kw10 in (('young', {}), ('watered', {}), ('gassy', {}), ('gassy', {'gas_sep': 0}), ('low', {}), ('big', {})):
    _c10 = E.Case.from_dict(dict(_pp10[_id10].to_dict(), **_kw10))
    _r10 = E.calc_esp(_c10, with_profile=False)
    _w10, _o10, _ps10 = _r10['pwf_window'], _r10['op'], _r10['passport']
    _in_zone = _o10 is not None and _o10['zone'] == 'ok' and _o10['gas_pump'] <= _r10['gas_limit']
    _inside = _w10 is not None and _o10 is not None and _w10['p_lo'] - 0.5 <= _o10['p_wf'] <= _w10['p_hi'] + 0.5
    _len10 = {len(v) for k, v in _r10['curves'].items() if isinstance(v, list)}
    _tl10 = _r10['tail']
    _win_ok = (_win_ok and _w10 is not None and _w10['p_lo'] < _w10['p_hi'] and _in_zone == _inside and len(_len10) == 1
               and len({len(v) for v in _tl10.values()}) == 1 and all(a > b for a, b in zip(_tl10['ipr'], _tl10['ipr'][1:]))
               and (not _tl10['q'] or _tl10['q'][0] > max(q for q, v in zip(_r10['curves']['q'], _r10['curves']['q_mix']) if v is not None)))
    _win_txt.append('%s%s: %.0f...%.0f атм, рабочая точка %.0f атм %s' % (_id10, ' без ГС' if _kw10 else '', _w10['p_lo'], _w10['p_hi'], _o10['p_wf'],
                                                                        'в окне' if _inside else 'вне окна') if _w10 and _o10 else _id10 + ': нет')
check('область работы ЭЦН по забойному давлению: рабочая точка лежит в окне тогда и только тогда, когда насос в рабочей зоне и газа на входе не больше предела; '
      'хвост кривых продолжает сетку дебитов вниз по давлению',
      _win_ok and "seg('esp-qx'" in _w8['app.js'] and "label: `область работы ЭЦН: ${fmt(w.p_lo)}...${fmt(w.p_hi)} атм`" in _w8['app.js']
      and 'id="esp-qx"' in _w8['index.html'], '; '.join(_win_txt))
check('названия: «Узловой анализ (забой)» на вкладках скважины и насоса, кривые притока и оттока, «по пути системы», «температура флюида»',
      _w8['index.html'].count('<h2>Узловой анализ (забой)</h2>') == 3 and 'Узловой анализ на забое' not in _w8['index.html']
      and _w8['app.js'].count("name: 'кривая притока'") == 4 and "name: 'кривая оттока без насоса'" in _w8['app.js'] and "name: 'кривая оттока с ЭЦН'" in _w8['app.js']
      and 'IPR: приток' not in _w8['app.js'] and 'VLP без насоса' not in _w8['app.js'] and 'VLP: что нужно лифту' not in _w8['app.js']
      and 'data-v="path">По пути системы</button>' in _w8['index.html']
      and 'емпература потока' not in _w8['app.js'] and 'емпература потока' not in _html8
      and not any('емпература потока' in m['text'] for m in E.calc_temp(_pp10['young'])['messages']))
_rb11 = E.calc_bench(E.Case.from_dict(dict(_pp10['watered'].to_dict(), gas_model=0)))
check('без поправки на газ: множитель к напору на приеме равен 1, на графике деградации у режима своя линия и рабочая точка на ней',
      abs(_rb11['op']['k_int'] - 1.0) < 1e-9 and "if (c.gas_model === 0) s.push({ name: 'без поправки'" in _w8['app.js']
      and 'markers: c.gas_model > 0 ?' not in _w8['app.js'], 'множитель %.2f при %.0f%% газа на приеме' % (_rb11['op']['k_int'], _rb11['op']['gas_int'] * 100))
check('график «Прогрев после запуска»: ось температуры начинается с нуля, линия породы у поверхности не ложится на ось',
      "xMin: 0, xMax: dMax, yMin: Math.min(0, Math.floor(Math.min(c.t_amb, ...tw) / 10) * 10), yMax:" in _w8['app.js'])
check('подпись широкой полосы на графике остается в своей полосе (зоны «в насос» и «в затруб» на графике пузырьков); в балансе газа подписано, '
      'от чего считается каждая доля',
      "wide ? [{ y: m.t + 13 }, { y: m.t + 27 }, { y: m.t + ph - 7 }, { x: sx(a) + 5, y: m.t + 13, 'text-anchor': 'start' }, { x: sx(c) - 5, y: m.t + 13, 'text-anchor': 'end' }]" in _w8['chart.js']
      and '>% свободного</small>' in _w8['app.js'] and 'объемная доля газа в смеси, условия приема' in _w8['app.js']
      and "step(op.gas_before, 'до сепарации')" in _w8['app.js'] and '% в потоке`' not in _w8['app.js'])
def _js_step11(n):   # формула stageStep из web/app.js, переписанная один в один
    lo, hi = max(1, n // 40), max(1, n // 20)
    best = lo
    for d in range(lo, hi + 1):
        if n % d < n % best or (n % d == n % best and abs(d - n / 30) < abs(best - n / 30)):
            best = d
    return best
check('поправка на газ «вдоль насоса»: в подписи стоит шаг расчета в ступенях, и он тот же, что в расчете (от 1 до 1000 ступеней)',
      all(_js_step11(n) == E._stage_step(n) for n in range(1, 1001))
      and 'const lo = Math.max(1, Math.floor(n / 40)), hi = Math.max(1, Math.floor(n / 20));' in _w8['app.js']
      and 'if (n % d < n % best || (n % d === n % best && Math.abs(d - n / 30) < Math.abs(best - n / 30))) best = d;' in _w8['app.js']
      and '`по газу вдоль насоса, шаг ${stageStep(' in _w8['app.js'] and 'по газу в каждой ступени' not in _w8['app.js']
      and 'в каждой ступени' not in _w8['index.html'] and [E._stage_step(n) for n in (180, 220, 300, 350)] == [6, 5, 10, 10],
      'шаг при 180, 220, 300, 350 ступенях: %s' % [E._stage_step(n) for n in (180, 220, 300, 350)])
from dataclasses import replace as _rep11
_cs11 = _rep11(_pp10['gassy'], lift='natural')
_vs11 = E.calc_choke(_rep11(_cs11, choke_d=8.0))
_vn11 = E.calc_natural(_rep11(_cs11, choke_d=0.0), with_profile=False)
check('вкладка «Штуцер», узел забоя со штуцером: кроме кривой при давлении на устье, равном линейному, остается кривая оттока при заданном '
      'давлении на устье (та, что была до установки штуцера); без штуцера и при Pуст = Pлин ее нет',
      _vs11['vlp_set'] is not None and abs(_vs11['vlp_set']['op']['q_liq'] - _vn11['op']['q_liq']) < 0.3
      and abs(_vs11['vlp_set']['op']['p_wf'] - _vn11['op']['p_wf']) < 0.5 and _vs11['vlp_set']['p_wh'] == _cs11.p_wh
      and _vs11['free']['q_liq'] > _vs11['vlp_set']['op']['q_liq'] > _vs11['op']['q_liq']
      and E.calc_choke(_rep11(_cs11, choke_d=0.0))['vlp_set'] is None
      and E.calc_choke(_rep11(_cs11, choke_d=8.0, p_wh=_cs11.p_line))['vlp_set'] is None
      and E.calc_choke(_rep11(_pp10['gassy'], lift='esp', choke_d=8.0))['vlp_set']['op'] is not None
      and "name: `отток, Pуст ${fmt(vs.p_wh)} атм`" in _w8['app.js'] and "note: 'Pуст = Pлин'" in _w8['app.js'],
      'при заданных %.0f атм %.1f м³/сут, в линию %.1f, со штуцером 8 мм %.1f' % (_cs11.p_wh, _vs11['vlp_set']['op']['q_liq'], _vs11['free']['q_liq'], _vs11['op']['q_liq']))
_cw11 = _pp10['watered']
_PT11 = ((190, 80), (150, 80), (100, 70), (60, 79), (30, 40), (10, 20))
def _props11(feed):
    out = []
    for _p, _t in _PT11:
        feed.calc(_p, _t)
        out += [float(feed.rs_m3m3), float(feed.b_oil_m3m3), float(feed.mu_oil_cP), float(feed.pb_calc_atma), float(feed.gas_fraction_d)]
    return out
_cal_ok, _cal_err, _cal_txt = True, 0.0, ''
for _corr11 in E.PVT_SETS:
    for _kw11 in ({'pb': 150.0}, {'pb': 150.0, 'bob': 1.25, 'muob': 1.0}, {'bob': 1.25}, {'muob': 1.0}):
        _c11 = _rep11(_cw11, pvt_corr=_corr11, t_cal=60.0, **_kw11)
        # прямая передача температуры калибровки в unfpy: то, что сделал бы Unifloc VBA со своим t_res_C
        _fd11 = E._StandFeed(gamma_gas=_c11.gamma_gas, gamma_oil=_c11.gamma_oil, gamma_wat=_c11.gamma_wat, rsb_m3m3=_c11.rsb_eff, rp_m3m3=_c11.rp_eff,
                             q_liq_sm3day=50.0, fw_fr=_c11.fw / 100.0, pb_atma=_kw11.get('pb', -1.0), b_oilb_m3m3=_kw11.get('bob', -1.0),
                             mu_oilb_cP=_kw11.get('muob', -1.0), t_res_C=60.0, pvt_correlation=_corr11)
        _a11, _b11 = _props11(_fd11), _props11(E.make_feed(_c11, 50.0))
        _cal_err = max(_cal_err, max(abs(x - y) / max(abs(x), 1e-9) for x, y in zip(_a11, _b11)))
        _f11 = E.make_feed(_c11, 1.0); _f11.calc(1.0, 60.0); _pb11 = float(_f11.pb_calc_atma); _f11.calc(_pb11 * E.PB_UP, 60.0)
        _s11 = E.fluid_summary(_c11)
        _cal_ok = (_cal_ok and ('pb' not in _kw11 or abs(_pb11 - 150.0) < 1e-3) and ('bob' not in _kw11 or abs(float(_f11.b_oil_m3m3) - 1.25) < 1e-5)
                   and ('muob' not in _kw11 or abs(float(_f11.mu_oil_cP) - 1.0) < 1e-5) and _s11['t_cal_user'] and _s11['t_cal'] == 60.0
                   and ('pb' not in _kw11 or _s11['pb'] > 150.5) and ('bob' not in _kw11 or _s11['bob'] > 1.25) and ('muob' not in _kw11 or _s11['muob'] < 1.0))
        if _corr11 == 0 and len(_kw11) == 3:
            _cal_txt = 'Стендинг, 60 → 80 °C: Pнас 150 → %.0f атм, Bob 1.250 → %.3f, вязкость 1.00 → %.2f сП' % (_s11['pb'], _s11['bob'], _s11['muob'])
check('температура калибровки: при ней свойства при давлении насыщения равны заданным; флюид тот же, что при прямой передаче этой температуры в unfpy '
      '(оба набора корреляций); к более высокой пластовой температуре Pнас и Bob растут, вязкость падает',
      _cal_ok and _cal_err < 1e-6, _cal_txt + '; расхождение свойств %.1e' % _cal_err)
_q11 = lambda c: E.solve(_rep11(c, lift='esp'))
_n11 = [_props11(E.make_feed(_rep11(_cw11, **kw), 50.0)) for kw in ({}, {'t_cal': 60.0})]
_m11 = [_props11(E.make_feed(_rep11(_cw11, pb=150.0, **kw), 50.0)) for kw in ({}, {'t_cal': _cw11.t_res})]
check('температура калибровки не влияет на расчет, пока калибровка не задана или температура равна пластовой; в старых данных поля нет (как пластовая)',
      _n11[0] == _n11[1] and _m11[0] == _m11[1] and _q11(_cw11) == _q11(_rep11(_cw11, t_cal=60.0)) and E.Case.from_dict({}).t_cal == 0.0
      and not E.fluid_summary(_rep11(_cw11, t_cal=60.0))['t_cal_user'] and E.Case.from_dict({'t_cal': 5}).t_cal == 20.0
      and "t_cal: { eff: 't_cal', label: 'как пластовая' }" in _w8['app.js'] and "'auto:t_cal'" in _w8['app.js'])
_t2a = E.calc_pvt(_cw11, n=12)
_t2b = [E.calc_pvt(_rep11(_cw11, t_model=_tm, t_wh=55.0, lift=_lf), n=12, t2=35) for _tm in (0, 1, 2) for _lf in ('natural', 'esp')]
_t2c = _json.loads(_api.call_json('/api/pvt', _json.dumps({'case': _cw11.to_dict(), 't2': 35})))['data']
check('вкладка «Флюид»: вторая кривая строится при заданной второй температуре (по умолчанию 20 °C) и не зависит от модели температуры, '
      'температуры на устье и способа эксплуатации',
      [cu['t'] for cu in _t2a['curves']] == [_cw11.t_res, 20.0] and _t2a['t2'] == 20.0
      and all([cu['t'] for cu in r['curves']] == [_cw11.t_res, 35.0] and r['curves'][1]['rs'] == _t2b[0]['curves'][1]['rs'] for r in _t2b)
      and [cu['t'] for cu in _t2c['curves']] == [_cw11.t_res, 35.0]
      and [cu['t'] for cu in E.calc_pvt(_cw11, n=12, t2=_cw11.t_res)['curves']] == [_cw11.t_res]
      and '>Две температуры</button>' in _w8['index.html'] and 'Пласт и устье' not in _w8['index.html'] and 'id="pvt-t2"' in _w8['app.js']
      and "items: ['p_res', 't_res'], show: ['-p_res', '-t_res'], only: 'pvt'" in _w8['app.js'] and "t2: state.pvtT.t2" in _w8['app.js']
      and 'вторую кривую свойств' not in open(_os.path.join(_root, 'stand', 'engine.py'), encoding='utf-8').read()
      and 'обе заданы на вкладке' not in open(_os.path.join(_root, 'stand', 'engine.py'), encoding='utf-8').read())
_yo8 = []
for _d8, _ds8, _fs8 in _os.walk(_root):
    _ds8[:] = [d for d in _ds8 if d not in ('vendor', '__pycache__', '.git', '.github')]
    for _f8 in _fs8:
        if _f8.rsplit('.', 1)[-1] in ('py', 'js', 'html', 'css', 'md', 'json', 'txt', 'sh', 'bat'):
            _t8 = open(_os.path.join(_d8, _f8), encoding='utf-8', errors='ignore').read()
            if '\u0451' in _t8 or '\u0401' in _t8:
                _yo8.append(_os.path.relpath(_os.path.join(_d8, _f8), _root))
check('тексты проекта пишутся через «е»: буквы «е с двумя точками» нет нигде, кроме копии unfpy', not _yo8, ', '.join(_yo8[:5]))

print('\nВСЕ В ПОРЯДКЕ' if ok else '\nЕСТЬ ОШИБКИ')
sys.exit(0 if ok else 1)
