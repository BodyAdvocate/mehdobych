/* Стенд мехдобычи: логика интерфейса. Все расчеты делает сервер (stand/engine.py на ядре unfpy). */
'use strict';

const C = PAL;   // палитра: web/palette.js
const FAM_COLORS = PAL.fam;
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
const fmt = (v, d = 0) => (v == null || !isFinite(v)) ? '—' : numLoc(v, { minimumFractionDigits: d, maximumFractionDigits: d });   // numLoc и DEC: web/chart.js
/* Числовые поля: обычные текстовые (в поле типа number разделитель зависит от языка браузера, и рядом с числами стенда получалось то 0.7, то 0,7).
   Ввод принимается и с точкой, и с запятой; показывается всегда с DEC. Стрелки вверх и вниз меняют значение на шаг (data-step) */
const parseNum = s => { const t = String(s).replace(/\s/g, '').replace(',', '.'); return t === '' ? NaN : Number(t); };
const numText = (v, d) => Number(v).toFixed(d).replace('.', DEC);
function numField(inp) {
  inp.addEventListener('keydown', e => {
    if ((e.key !== 'ArrowUp' && e.key !== 'ArrowDown') || inp.disabled) return;
    const st = Number(inp.dataset.step) || 1, v = parseNum(inp.value);
    if (!isFinite(v)) return;
    e.preventDefault();
    let x = Math.round((v + (e.key === 'ArrowUp' ? st : -st)) / st) * st;
    if (inp.dataset.min !== undefined) x = Math.max(Number(inp.dataset.min), x);
    if (inp.dataset.max !== undefined) x = Math.min(Number(inp.dataset.max), x);
    inp.value = numText(x, (String(st).split('.')[1] || '').length);
    inp.dispatchEvent(new Event('change', { bubbles: true }));
  });
}
const STORE = 'mehstend.v6';   // v6 с v0.22.4: по умолчанию расчетная температура; из v5 переносится все, кроме модели температуры (из v4 еще и без корреляции)
const OIL = PAL.oil, WAT = PAL.water, GASC = PAL.gas;

let META = null;
const state = {
  all: false, // панель: false показывает одну группу, выбранную плиткой, true показывает все подряд
  grp: {},    // вкладка -> ключ выбранной группы
  fold: {},   // свернутые группы панели параметров: ключ группы -> true/false, без записи действует правило по умолчанию
  tab: 'natural',
  wellMode: 'natural',
  preset: 'young',
  case: {},
  res: { natural: null, esp: null, pvt: null, bench: null, sep: null, motor: null, choke: null, ann: null, temp: null },
  dirty: { natural: true, esp: true, pvt: true, bench: true, sep: true, motor: true, choke: true, ann: true, temp: true },
  base: { natural: null, esp: null, pvt: null, bench: null, sep: null, motor: null, choke: null, ann: null, temp: null },
  zoom: {},     // вкладка -> номер графика, развернутого на всю область (нет записи: плитка)
  anTab: 'prof',   // вкладка «Разбор режима»: какой вид открывался последним ('prof' по глубине, 'sens' чувствительность)
  side: true,   // левая панель параметров: показана или свернута в узкую полосу
  anim: !window.matchMedia('(prefers-reduced-motion: reduce)').matches,   // движение потока на схеме скважины
  notes: true,  // правая колонка «Что происходит» и «Что попробовать»: показана или свернута в узкую полосу
  pvtComp: 0,   // вид «Кривые»: 0 = пластовый флюид, 1 = состав после сепарации на приеме ЭЦН
  espQx: 'q',   // вкладка «Насос (ЭЦН)», карточка «Через насос»: расходы от дебита ('q') или от забойного давления ('p')
  tempAll: false,   // вкладка «Температура»: false = на графиках порода и выбранная модель, true = все три модели
  tempPeek: { q: false, warm: false, model: null },   // графики расчетной модели, открытые кнопкой на карточке при другой выбранной модели; не сохраняется
  pvtV: 'curves',
  pathK: 'gas',   // «По пути системы»: какое свойство на графике по узлам   // вкладка «Флюид»: кривые свойств или таблица «по пути системы»
  profV: 'p',   // вкладка «Разбор режима», вид «По глубине»: какой график показан крупно ('all' = все шесть плиткой)
  sepV: { nat: 'cont', pkv: 20, gsx: 'q' },   // вид вкладки «Сепарация»: постоянный режим или ПКВ, ось характеристики газосепаратора
  bench: null,   // условия на приеме из последнего расчета стенда насоса: что задано, что взято из скважины
  fluid: null,   // сводка по флюиду из последнего расчета: что задано, что взято из корреляции
  pvtT: { mode: 'two', t2: 20, from: null, to: null, n: 5 },   // температуры кривых на вкладке «Флюид»: пластовая и вторая (t2) или диапазон
  sens: { mode: 'natural', metric: 'q_liq', delta: 0.2, data: null },
  fam: { data: null },
};
let busy = 0, pending = false, timer = null, armed = false, held = false;   // busy: сколько пересчетов в работе; armed: пересчет уже назначен; held: тянут ползунок, а расчет медленный
const SLOW_MS = 400;   // дольше этого расчет считается медленным
const took = {};       // сколько шел последний расчет по каждому способу эксплуатации, мс (ответы из кэша не в счет)
/* Медленный расчет: ползунок пересчитывает стенд, когда его отпустили, а ответ, который устарел, пока считался, не рисуется.
   В браузере, пока не измерили, считаем медленным: Python там без numba */
const slow = lift => (took[lift] != null ? took[lift] : (window.StandLocal ? Infinity : 0)) >= SLOW_MS;
/* сколько пересчетов можно вести сразу: у сервера один; в браузере медленный расчет идет во всех готовых потоках,
   чтобы последний вариант начинал считаться, пока другой поток досчитывает устаревший */
const slots = lift => window.StandLocal && slow(lift) ? Math.max(1, window.StandLocal.workers()) : 1;
let gen = 0;          // номер пересчета по порядку запуска
const shown = {};     // номер последнего показанного пересчета по каждому способу эксплуатации: старый ответ не перекроет новый
const TABS = ['pvt', 'well', 'temp', 'natural', 'choke', 'esp', 'sep', 'bench', 'motor', 'ann', 'prof', 'sens'];   // 'prof' и 'sens': два вида одной вкладки «Разбор режима»
/* какой способ эксплуатации считается на текущей вкладке */
const liftOf = () => state.tab === 'sens' ? state.sens.mode : (state.tab === 'well' || state.tab === 'prof') ? state.wellMode : state.tab;

/* ---------- раскладка под размер окна ----------
   wide: все на одном экране, пояснения справа; mid: графики на экран, пояснения ниже; flow: обычная прокрутка */
let MODE = 'wide';
/* Стенд сверстан под окно около 1850 x 940. На большем экране весь интерфейс пропорционально увеличивается:
   подписи остаются читаемыми, а карточки не растягиваются вокруг пустоты */
function uiScale() {
  const k = Math.min(window.innerWidth / 1850, window.innerHeight / 940);
  return k < 1.05 ? 1 : Math.min(2.4, Math.floor(k * 100) / 100);
}
/* карточки без графика (цепочки, балансы, сравнения) растут по содержимому: строке сетки дается столько, сколько нужно,
   остаток получает соседняя, а если его мало, вкладка прокручивается целиком. NEED: нужная высота строк */
const NEED = {};
const needSig = () => [window.innerWidth, window.innerHeight, document.body.className, state.wellMode, state.res.choke && state.res.choke.lift].join('|');
function rowPlan(page, ch, total) {
  ch.style.gridTemplateRows = '';
  if (!ch.classList.contains('c-pvt') || ch.classList.contains('one') || page.classList.contains('zoomed') || MODE === 'flow') return;
  const sig = needSig(), n = NEED[page.id];
  if (!n || n.sig !== sig) { NEED[page.id] = { sig, rows: [] }; return; }
  if (!n.rows.length) return;
  const two = !total, count = two ? getComputedStyle(ch).gridTemplateRows.split(' ').length : 2, base = two ? 340 : (total - 12) / 2;
  const free = two ? 0 : total - 12 - n.rows.reduce((a, b) => a + (b || 0), 0);
  const rows = Array.from({ length: count }, (_, i) => n.rows[i] || (two ? base : Math.max(Math.min(320, base), free)));
  ch.style.height = two ? '' : rows[0] + rows[1] + 12 + 'px';
  ch.style.gridTemplateRows = rows.map(v => v + 'px').join(' ');
}
/* true, если какой-то карточке не хватило высоты: тогда вкладка рисуется еще раз с новой сеткой */
function growRows(tab) {
  const page = $('#page-' + tab), ch = page && $('.charts.c-pvt:not(.hidden)', page), n = NEED['page-' + tab];
  if (!ch || !n || n.sig !== needSig() || ch.classList.contains('one') || page.classList.contains('zoomed') || MODE === 'flow') return false;
  const hs = getComputedStyle(ch).gridTemplateRows.split(' ').map(parseFloat);
  let more = false;
  for (const b of $$('.bal', ch)) {
    const over = b.scrollHeight - b.clientHeight;
    if (over < 2 || !b.clientHeight) continue;
    const top = b.closest('.card').offsetTop - ch.firstElementChild.offsetTop;
    let i = 0, y = 0;
    while (i < hs.length - 1 && y + hs[i] / 2 < top) y += hs[i++] + 12;
    const want = Math.ceil(hs[i] + over);
    if (!(n.rows[i] >= want)) { n.rows[i] = want; more = true; }
  }
  return more;
}
function layoutMode() {
  const K = uiScale(), w = window.innerWidth / K, h = window.innerHeight / K;
  document.body.style.zoom = K === 1 ? '' : K;
  document.body.classList.toggle('m-xl', w >= 2200);   // сверхширокий монитор: боковые колонки шире
  MODE = (w < 1100 || h < 600) ? 'flow' : (w < 1580 ? 'mid' : 'wide');
  document.body.classList.toggle('m-flow', MODE === 'flow');
  document.body.classList.toggle('m-mid', MODE === 'mid');
  // вкладка ЭЦН: на широком экране сетка 3 x 2, иначе две колонки и прокрутка к пятому графику
  const main = $('.main');
  const esp3 = MODE === 'wide' && main.clientWidth >= 1500;
  document.body.classList.toggle('esp-3', esp3);
  document.body.classList.toggle('esp-2', MODE !== 'flow' && !esp3);
  document.body.classList.toggle('two', MODE === 'mid' && main.offsetWidth < 900);   // три колонки уже не помещаются
  for (const page of $$('.tab-page.fit')) {
    const ch = $('.charts', page), k = $('.kpis', page);
    const st = $('.strip', page);
    const avail = Math.max(430, main.clientHeight - (k ? k.offsetHeight + 12 : 0) - (st ? st.offsetHeight + 12 : 0));
    if (page.id === 'page-esp') {
      ch.style.height = '';
      page.style.setProperty('--esp-row', Math.max(300, Math.floor((avail - 12) / 2)) + 'px');
      page.style.setProperty('--esp-avail', avail + 'px');
      page.style.setProperty('--esp-kpi', (k ? k.offsetHeight : 60) + 'px');
    } else {
      // на вкладке анализа ЭЦН графикам с двумя осями и легендой нужна высота: на низком экране даем прокрутку
      const need = page.classList.contains('zoomed') ? 0 : (page.id === 'page-bench' || page.id === 'page-sep' || page.id === 'page-motor' || page.id === 'page-choke' || page.id === 'page-ann'
        || page.id === 'page-pvt' || page.id === 'page-temp' || (page.id === 'page-prof' && state.profV === 'all')) ? 630 : 0;
      const two = document.body.classList.contains('two') && ch.classList.contains('c-pvt') && !ch.classList.contains('one') && !page.classList.contains('zoomed');
      // графикам не хватает высоты под плитками и полосой: блок графиков получает высоту видимой области (не меньше 560 и не больше need),
      // после прокрутки вниз он виден целиком, карточки нижнего ряда не обрезаются
      const fitH = Math.max(avail, Math.min(need, Math.max(560, main.clientHeight)));
      ch.style.height = !two && (MODE === 'mid' || (MODE === 'wide' && avail < need)) ? fitH + 'px' : '';
      rowPlan(page, ch, two ? 0 : fitH);
    }
  }
}
const CH = (flow = 340) => MODE === 'flow' ? (isZoomed() ? Math.max(flow, Math.round(window.innerHeight * 0.62)) : flow) : 'fit';   // развернутому графику на узком экране даем больше высоты

/* ---------- сервер ---------- */
async function post(path, body, lane) {
  if (window.StandLocal) return window.StandLocal.call(path, body, lane);   // версия для браузера (папка site/): расчет идет в потоках страницы, сервера нет
  const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || r.statusText);
  const ms = r.headers.get('X-Stand-Ms');   // сколько шел расчет на сервере и был ли ответ из кэша
  if (ms != null && j && typeof j === 'object') Object.defineProperty(j, '_calc', { value: { ms: Number(ms), cached: r.headers.get('X-Stand-Cached') === '1' } });
  return j;
}
function setStatus(kind, text) {
  const s = $('#status');
  s.className = 'status ' + (kind || '');
  $('#status-text').textContent = text;
}

/* ---------- панель параметров ---------- */
const MOT = PAL.motor, CHK = PAL.plum, ANN = PAL.ann, TLIN = PAL.tLin, TCALC = PAL.bad, TGEO = PAL.oil;
const AM = [PAL.mid, ANN, PAL.tLin];  // цвета трех моделей затруба
const GROUPS = [   // tile: название плитки группы; show: что на ней написано (см. tileParts); sub: описание для подсказки; auto: подпись, когда все в группе считает стенд
  { name: 'Насос', tile: 'Насос', sub: 'ступени, частота', color: C.pump, items: ['sel:pump_id', 'stages', 'freq'], show: ['sel:pump_id', 'stages', 'freq'], only: 'bench' },
  { name: 'Модель насоса', tile: 'Газ и вязкость', sub: 'поправки к насосу', color: C.eff, items: ['sel:gas_model', 'sel:gas_sbs', 'sel:visc_corr'], show: ['sel:gas_model', 'sel:visc_corr'], only: 'bench',
    note: 'Эти настройки действуют и на вкладке «Насос (ЭЦН)».' },
  { name: 'Условия на приеме', tile: 'На приеме', sub: 'давление, дебит', color: C.vlp, items: ['auto:b_pint', 'auto:b_tint', 'auto:b_q', 'auto:b_sep'], show: ['-b_pint', '-b_q', 'b_tint', 'b_sep'], auto: 'из скважины', only: 'bench',
    note: 'Метка под названием переключает: взять из скважины или задать свое.' },
  { name: 'Прием насоса', tile: 'Насос и колонна', sub: 'размер, сепаратор', color: C.pump, items: ['sel:pump_id', 'sel:d_cas', 'sel:gas_sep', 'freq'], show: ['sel:d_cas', 'sel:gas_sep', 'freq'], only: 'sep' },
  { name: 'Модель сепарации', tile: 'Сепарация', sub: 'модель, доля газа', color: C.eff, items: ['sel:nat_model', 'auto:k_nat_man', 'auto:k_gs_man'], show: ['k_nat_man', 'sel:nat_model', 'k_gs_man'], only: 'sep',
    note: 'Действует во всем стенде. Метка под коэффициентом переключает: считать по модели или задать свое.' },
  { name: 'Условия на приеме', tile: 'На приеме', sub: 'давление, дебит', color: C.vlp, items: ['auto:b_pint', 'auto:b_tint', 'auto:b_q'], show: ['-b_pint', '-b_q', 'b_tint'], auto: 'из скважины', only: 'sep',
    note: 'Метка под названием переключает: взять из скважины или задать свое.' },
  { name: 'Двигатель', tile: 'Двигатель', sub: 'кВт и вольты', color: MOT, items: ['auto:motor_p', 'auto:motor_u'], show: ['motor_p', 'motor_u'], auto: 'по режиму насоса', only: 'motor',
    note: 'Метка под названием переключает: подобрать автоматически или задать свое.' },
  { name: 'Питание и кабель', tile: 'Питание', sub: 'частота, кабель', color: C.ipr, items: ['freq', 'auto:u_surf', 'sel:cable_s', 'h_pump'], show: ['freq', '+u_surf', 'sel:cable_s'], only: 'motor',
    note: 'Длина кабеля равна глубине спуска насоса.' },
  { name: 'Насос и режим', tile: 'Насос', sub: 'типоразмер, дебит', color: C.pump, items: ['sel:pump_id', 'stages', 'auto:b_pint', 'auto:b_q'], show: ['sel:pump_id', 'stages', '+b_q'], only: 'motor',
    note: 'Мощность на валу берется из «Анализа ЭЦН» при этих условиях.' },
  { name: 'Штуцер', tile: 'Штуцер', sub: 'диаметр, линия', color: CHK, items: ['auto:choke_d', 'p_line'], show: ['choke_d', 'p_line'], auto: 'нет штуцера', only: 'choke',
    note: 'Метка под диаметром ставит и убирает штуцер. Со штуцером давление на устье не задается, а считается от линейного.' },
  { name: 'Затруб', tile: 'Затруб', sub: 'модель, давление', color: ANN, items: ['sel:ann_model', 'p_cas', 'h_pump'], show: ['-p_cas', 'sel:ann_model'], only: 'ann',
    note: 'Модель действует на весь стенд: уровень и погружение на вкладках с насосом. На дебит она не влияет.' },
  { name: 'Колонна и прием', tile: 'Трубы', sub: 'колонна, НКТ, газ', color: C.pump, items: ['sel:d_cas', 'sel:d_tub', 'sel:gas_sep', 'sel:nat_model'], show: ['sel:d_cas', 'sel:d_tub', 'sel:gas_sep'], only: 'ann',
    note: 'От сепарации зависит, сколько газа уходит в затруб.' },
  { name: 'Условия на приеме', tile: 'На приеме', sub: 'давление, дебит', color: C.vlp, items: ['auto:b_pint', 'auto:b_q'], show: ['-b_pint', '-b_q'], auto: 'из скважины', only: 'ann',
    note: 'Метка под названием переключает: взять из скважины или задать свое.' },
  { name: 'Теплообмен с породой', tile: 'Теплообмен', sub: 'модель, порода', color: TCALC, items: ['sel:t_model', 't_amb', 't_days'], show: ['sel:t_model', 't_days', 't_amb'], only: 'temp',
    note: 'Модель действует на весь стенд. Порода у поверхности нужна геотерме и расчетной модели, время работы только расчетной.' },
  { name: 'Теплофизика породы и скважины', tile: 'Теплофизика', sub: 'порода, цемент, сталь', color: TCALC, items: ['k_form', 'c_form', 'rho_form', 'k_cem', 'k_tub', 'k_cas', 'h_liq', 'h_gas', 'h_conv'], show: heatTile, only: 'temp',
    note: 'Только для расчетной модели. По умолчанию значения Unifloc VBA (CAmbientFormation); плотность породы VBA снаружи не меняет.' },
  { name: 'Температура пласта и устья', tile: 'Температура', sub: 'в пласте и на устье', color: TLIN, items: ['t_res', 't_wh'], show: ['t_wh', 't_res'], only: 'temp',
    note: 'Температура на устье задается только в линейной модели. По геотерме она равна породе у поверхности.' },
  { name: 'Пласт', tile: 'Пласт', sub: 'давление, приток', color: C.ipr, items: ['p_res', 'pi'], show: ['-p_res', 'pi'], hide: 'pvt bench sep motor' },
  { name: 'Флюид', tile: 'Флюид', sub: 'вода, газ, нефть', color: PAL.ink3, items: ['fw', 'rsb', 'rho_oil', 'link:pvt'], show: ['fw', 'rsb'], hide: 'pvt' },
  { name: 'PVT-модель', tile: 'PVT-модель', sub: 'нефть, газ, вода', color: OIL, items: ['rho_oil', 'gamma_gas', 'rho_wat', 'rsb', 'sel:pvt_corr'], show: ['rho_oil', 'gamma_gas'], only: 'pvt' },
  { name: 'Калибровка PVT по лаборатории', tile: 'Калибровка PVT', sub: 'по анализам нефти', color: C.eff, items: ['auto:pb', 'auto:bob', 'auto:muob', 'auto:t_cal'], show: ['pb', 'bob', 'muob', 't_cal'], auto: 'по корреляции', only: 'pvt',
    note: 'Метка под названием переключает: расчетное значение или свое. Температура калибровки: при какой температуре получены заданные значения.' },
  { name: 'Поток', tile: 'Поток', sub: 'обводненность, ГФ', color: C.vlp, items: ['fw', 'auto:rp'], show: ['fw', '+rp'], only: 'pvt' },
  { name: 'Условия', tile: 'Условия', sub: 'в пласте', color: C.ipr, items: ['p_res', 't_res'], show: ['-p_res', '-t_res'], only: 'pvt' },
  { name: 'Скважина', tile: 'Ствол и трубы', sub: 'глубина, НКТ, устье', color: C.vlp, items: ['h_perf', 'p_wh', 'link:choke', 'sel:d_tub', 'sel:d_cas', 'sel:corr'], show: ['h_perf', 'sel:d_tub', 'sel:d_cas', 'p_wh'], hide: 'pvt bench sep motor ann' },
  { name: 'ЭЦН', tile: 'ЭЦН', sub: 'ступени, частота', color: C.pump, esp: true, items: ['sel:pump_id', 'stages', 'freq', 'h_pump', 'sel:gas_sep', 'p_cas', 'link:ann', 'link:sep', 'link:bench'], show: ['sel:pump_id', 'stages', 'freq', 'h_pump'] },
];
const HEAT_KEYS = ['k_form', 'c_form', 'rho_form', 'k_cem', 'k_tub', 'k_cas', 'h_liq', 'h_gas', 'h_conv'];
const SELECTS = {
  d_tub: { label: 'Насосно-компрессорные трубы', opts: () => META.tubing.map(t => [t.d, t.name]), num: true },
  d_cas: { label: 'Эксплуатационная колонна', opts: () => META.casing.map(t => [t.d, t.name]), num: true },
  corr: { label: 'Модель потока в трубе', opts: () => META.correlations.map(c => [c.id, c.name]), num: true },
  pvt_corr: { label: 'Набор PVT-корреляций', opts: () => META.pvt_sets.map(c => [c.id, c.name]), num: true },
  pump_id: { label: 'Типоразмер насоса', opts: () => META.pumps.map(p => [p.id, `${p.name}  (${fmt(p.q_opt_min)}–${fmt(p.q_opt_max)} м³/сут)`]), num: false },
  gas_sep: { label: 'Газосепаратор', opts: () => META.gas_separators.map(g => [g.id, g.q ? `${g.name}  (${fmt(g.q[0])}–${fmt(g.q[1])} м³/сут)` : g.name]), num: true },
  nat_model: { label: 'Естественная сепарация', opts: () => META.nat_models.map(g => [g.id, g.name]), num: true },
  ann_model: { label: 'Модель затруба', opts: () => META.ann_models.map(g => [g.id, g.name]), num: true },
  t_model: { label: 'Модель температуры', opts: () => META.t_models.map(g => [g.id, g.name]), num: true },
  gas_model: { label: 'Тип насоса по работе с газом', opts: () => META.gas_models.map(g => [g.id, g.id > 0 ? `${g.name} (до ${fmt(g.limit * 100)}% газа)` : g.name]), num: true },
  gas_sbs: { label: 'Поправка на газ считается', opts: () => [[1, `по газу вдоль насоса, шаг ${stageStep((state.case || {}).stages || 300)} ст`], [0, 'по газу на приеме, одна на весь насос']], num: true, live: true,
    title: 'Вдоль насоса: множитель к напору пересчитывается на каждом шаге расчета по доле газа в середине шага. Шаг около 1/30 числа ступеней, как dnum_stages_integrate в Unifloc. На приеме: один множитель на все ступени' },
  cable_s: { label: 'Кабель, сечение жилы', opts: () => META.cables.map(g => [g.id, g.name]), num: true },
  visc_corr: { label: 'Поправка на вязкость', opts: () => [[1, 'включена'], [0, 'выключена']], num: true },
};
/* шаг расчета насоса в ступенях: то же, что _stage_step в stand/engine.py (около 30 шагов на насос, по возможности без остатка) */
function stageStep(n) {
  const lo = Math.max(1, Math.floor(n / 40)), hi = Math.max(1, Math.floor(n / 20));
  let best = lo;
  for (let d = lo; d <= hi; d++) if (n % d < n % best || (n % d === n % best && Math.abs(d - n / 30) < Math.abs(best - n / 30))) best = d;
  return best;
}
const LINKS = { pvt: ['Свойства флюида →', 'pb-info'], bench: ['Анализ и модель насоса →', 'bench-info'], sep: ['Сепарация на приеме →', 'sep-info'], choke: ['Штуцер →', 'choke-info'], ann: ['Затруб и уровень →', 'ann-info'] };
const decimals = step => (String(step).split('.')[1] || '').length;
/* параметры с режимом «авто»: 0 в state.case значит «взять из корреляции», расчетное значение приходит в сводке по флюиду */
const AUTO = {
  pb: { eff: 'pb', label: 'по корреляции' },
  bob: { eff: 'bob', label: 'по корреляции' },
  muob: { eff: 'muob', label: 'по корреляции' },
  t_cal: { eff: 't_cal', label: 'как пластовая' },   // 0 = значения калибровки заданы при пластовой температуре, как в Unifloc
  rp: { eff: 'rp_eff', label: 'как газосодержание', tile: 'ГФ авто' },
  b_pint: { eff: 'p_int', label: 'из скважины', bench: true },
  b_tint: { eff: 't_int', label: 'по геотерме', bench: true },
  b_q: { eff: 'q', label: 'из скважины', bench: true, tile: 'Q из скважины' },
  choke_d: { eff: 'choke_d_none', label: 'нет штуцера', start: 8 },
  motor_p: { eff: 'motor_p', label: 'подобрана', bench: true },
  motor_u: { eff: 'motor_u', label: 'типовое', bench: true },
  u_surf: { eff: 'u_surf', label: 'под двигатель', bench: true, tile: 'U авто' },
  k_nat_man: { eff: 'k_nat_calc', label: 'по модели', res: 'sep', neg: true },   // ручные коэффициенты сепарации: как режим value_manual в Unifloc
  k_gs_man: { eff: 'k_gs_calc', label: 'по характеристике', res: 'sep', neg: true },
  b_sep: { eff: 'k_sep', label: 'по расчету', bench: true, neg: true },   // здесь ноль осмысленный (весь газ в насос), «авто» = минус один
};
const effective = key => { const a = AUTO[key], src = a && (a.res ? (state.res[a.res] && state.res[a.res].cond) : a.bench ? state.bench : state.fluid); return src ? src[a.eff] : null; };
const isManual = (key, v) => AUTO[key].neg ? v >= 0 : v > 0;

const BACK = '<button type="button" class="back"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="M6 3 2.8 6.2 6 9.4M3 6.2h6.2a3.6 3.6 0 0 1 0 7.2H6.4"/></svg></button>';
function buildControls() {
  const host = $('#controls');
  host.innerHTML = '';
  const spec = Object.fromEntries(META.params.map(p => [p.key, p]));
  GROUPS.forEach((g, gi) => {
    const box = document.createElement('div');
    box.className = 'group';
    if (g.esp) box.dataset.esp = '1';
    if (g.only) box.dataset.only = g.only;
    if (g.hide) box.dataset.hide = g.hide;
    box.dataset.fold = g.name + '|' + (g.only || '');
    box.dataset.gi = gi;
    box.innerHTML = `<h3><button type="button" class="fold" aria-expanded="true" title="Свернуть или развернуть группу"><i style="background:${g.color}"></i><span class="fold-name">${g.name}</span><span class="fold-sum"></span><span class="fold-ic" aria-hidden="true"></span></button></h3>` + (g.note ? `<p class="group-note">${g.note}</p>` : '');
    $('.fold', box).addEventListener('click', () => { state.fold[box.dataset.fold] = !box.classList.contains('folded'); save(); syncControls(); });
    for (const it of g.items) {
      const row = document.createElement('div');
      row.className = 'ctl';
      if (it.startsWith('link:')) {
        row.className = 'ctl link';
        const lk = LINKS[it.slice(5)];
        row.innerHTML = `<button type="button" class="linkbtn">${lk[0]}</button><span class="pb-info" id="${lk[1]}"></span>`;
        $('button', row).addEventListener('click', () => setTab(it.slice(5)));
      } else if (it.startsWith('sel:')) {
        const key = it.slice(4), sl = SELECTS[key], id = `c-${gi}-${key}`;
        row.dataset.key = key;
        row.innerHTML = `<div class="ctl-top"><label for="${id}">${sl.label}</label>${BACK}</div><select id="${id}"></select>`;
        const sel = $('select', row);
        for (const [v, name] of sl.opts()) sel.add(new Option(name, v));
        if (sl.title) sel.title = sl.title;
        sel.addEventListener('change', () => setParam(key, sl.num ? Number(sel.value) : sel.value));
      } else {
        const auto = it.startsWith('auto:'), key = auto ? it.slice(5) : it, p = spec[key], id = `c-${gi}-${key}`;
        row.dataset.key = key;
        if (auto) row.dataset.auto = '1';
        const range = `<input type="range" min="${p.min}" max="${p.max}" step="${p.step}" aria-label="${p.name}">`;
        row.innerHTML = `<div class="ctl-top"><label for="${id}">${p.name}${p.unit ? `<span class="unit">${p.unit}</span>` : ''}</label>
          <div class="ctl-val">${BACK}<input type="text" class="num" inputmode="decimal" autocomplete="off" id="${id}" data-min="${p.min}" data-max="${p.max}" data-step="${p.step}"></div></div>` +
          (auto ? `<div class="ctl-auto"><button type="button" class="chip" title="Переключить: расчетное значение или свое"></button>${range}</div>` : range);
        const num = $('input.num', row), rng = $('input[type=range]', row);
        numField(num);
        const clampStep = v => Number((Math.round(Math.max(p.min, Math.min(p.max, v)) / p.step) * p.step).toFixed(decimals(p.step)));
        rng.addEventListener('input', () => { num.value = numText(rng.value, decimals(p.step)); fillRange(rng); setParam(key, Number(rng.value), true); });
        rng.addEventListener('change', () => { if (held) release(); });   // отпустили ползунок (или шаг клавишей)
        num.addEventListener('change', () => {
          let v = parseNum(num.value);
          if (!isFinite(v)) v = state.case[key];
          v = Math.max(p.min, Math.min(p.max, v));
          setParam(key, v);
          syncControls();
        });
        if (auto) $('.chip', row).addEventListener('click', () => {
          // из «авто» в «задано»: стартуем с расчетного значения, чтобы кривые не прыгали
          if (isManual(key, state.case[key])) setParam(key, AUTO[key].neg ? -1 : 0);
          else { const e = effective(key); setParam(key, clampStep(e != null ? e : (AUTO[key].start != null ? AUTO[key].start : p.min))); }
        });
      }
      if (row.dataset.key) $('.back', row).addEventListener('click', () => giveBack(row.dataset.key));
      box.appendChild(row);
    }
    host.appendChild(box);
  });
  const ps = $('#preset');
  for (const p of META.presets) ps.add(new Option(p.name, p.id));
  ps.addEventListener('change', () => applyPreset(ps.value));
  $('#reset').addEventListener('click', () => applyPreset(state.preset));
}

function presetCase(id) {
  const p = META.presets.find(x => x.id === id) || META.presets[0];
  return Object.assign({}, META.defaults, p.case);
}
function applyPreset(id) {
  state.preset = id;
  state.case = presetCase(id);
  state.base = { natural: null, esp: null, pvt: null, bench: null, sep: null, motor: null, choke: null, ann: null, temp: null };
  syncPinButtons();
  syncControls();
  invalidate();
}
/* закрашенная часть дорожки ползунка: доля от 0 до 1 */
function fillRange(r) {
  const a = Number(r.min), b = Number(r.max);
  r.style.setProperty('--p', b > a ? ((Number(r.value) - a) / (b - a)).toFixed(4) : 0);
}
function syncControls() {
  const ref = presetCase(state.preset);
  $('#preset').value = state.preset;
  const p = META.presets.find(x => x.id === state.preset);
  $('#preset-note').textContent = p ? p.note : '';
  for (const row of $$('#controls .ctl[data-key]')) {
    const key = row.dataset.key, v = state.case[key];
    const sel = $('select', row);
    if (sel) {
      if (SELECTS[key].live) for (const [ov, name] of SELECTS[key].opts()) { const o = Array.from(sel.options).find(x => String(x.value) === String(ov)); if (o && o.text !== name) o.text = name; }   // подпись пункта зависит от других параметров
      if (!Array.from(sel.options).some(o => String(o.value) === String(v))) sel.add(new Option(`${v}`, v));
      sel.value = String(v);
    } else {
      const num = $('input.num', row), rng = $('input[type=range]', row);
      const d = decimals(num.dataset.step);
      let shown = v;
      if (row.dataset.auto) {
        const manual = isManual(key, v), chip = $('.chip', row);
        if (!manual) shown = effective(key);
        num.disabled = rng.disabled = !manual;
        row.classList.toggle('is-auto', !manual);
        chip.classList.toggle('on', manual);
        chip.textContent = manual ? 'задано' : AUTO[key].label;
      }
      if (key === 'p_wh') { const off = state.case.choke_d > 0; num.disabled = rng.disabled = off; row.classList.toggle('is-auto', off); }
      if (key === 't_cal') {   // пока Pнас, Bob и вязкость берутся по корреляции, температуре калибровки не к чему относиться: поле выключено
        const k = state.case, none = !(k.pb > 0 || k.bob > 0 || k.muob > 0), chip = $('.chip', row);
        chip.disabled = none;
        if (none) { num.disabled = rng.disabled = true; row.classList.add('is-auto'); chip.classList.remove('on'); chip.textContent = 'нет калибровки'; shown = effective(key); }
        row.title = 'Температура, при которой в лаборатории определены давление насыщения, объемный коэффициент и вязкость. ' + (none ? 'Сначала задайте хотя бы одно из этих значений.' : 'К пластовой температуре они пересчитываются по корреляциям.');
      }
      // вкладка «Температура»: поля, которые выбранной модели не нужны, видны, но выключены
      if (key === 't_amb' || key === 't_days' || HEAT_KEYS.includes(key) || (key === 't_wh' && row.closest('.group').dataset.only === 'temp')) {
        const m = state.case.t_model, off = key === 't_wh' ? m !== 0 : key === 't_amb' ? m === 0 : m !== 1;
        num.disabled = rng.disabled = off; row.classList.toggle('is-auto', off);
      }
      const rq = state.res[state.tab === 'sep' ? 'sep' : state.tab === 'motor' ? 'motor' : 'bench'];
      if (key === 'b_q' && rq) rng.max = Math.max(10, Math.ceil(rq.q_top));   // ползунок дебита под подачу выбранного насоса
      if (document.activeElement !== num) num.value = shown == null ? '' : numText(shown, d);
      if (document.activeElement !== rng && shown != null) rng.value = shown;
      fillRange(rng);
      // отметка на дорожке: где стоял ползунок у выбранной скважины
      const a = Number(rng.min), b = Number(rng.max), from = Number(ref[key]), mark = !(row.dataset.auto && !isManual(key, from)) && b > a && from >= a && from <= b;
      if (mark) rng.style.setProperty('--p0', ((from - a) / (b - a)).toFixed(4)); else rng.style.removeProperty('--p0');
      row.classList.toggle('has-from', mark);
    }
    row.classList.toggle('changed', Math.abs(Number(v) - Number(ref[key])) > 1e-9 || (isNaN(Number(v)) && v !== ref[key]));
    if (row.classList.contains('changed')) { const bk = $('.back', row); bk.title = `Вернуть: ${paramText(key, ref[key])}`; bk.setAttribute('aria-label', bk.title); }
  }
  const f = state.fluid, pi = $('#pb-info');
  if (pi) pi.textContent = f ? `Pнас ${fmt(f.pb)} атм, ${f.pb_user ? (f.t_cal_user ? `задано при ${fmt(f.t_cal)} °C` : 'задано') : 'расчет'}` : '';
  const bi = $('#bench-info'), gm = META.gas_models.find(x => x.id === state.case.gas_model);
  if (bi) bi.textContent = gm ? `по газу: ${gm.name.toLowerCase()}` : '';
  const si = $('#sep-info'), eo = state.res.esp && state.res.esp.op;
  if (si) si.textContent = eo ? `в затруб уходит ${fmt(eo.k_tot * 100)}% газа${state.case.k_nat_man >= 0 || state.case.k_gs_man >= 0 ? ' (задано)' : ''}` : '';
  const ai = $('#ann-info'), am = META.ann_models.find(g => g.id === state.case.ann_model);
  if (ai) ai.textContent = am ? am.name.toLowerCase() : '';
  const ci = $('#choke-info');
  if (ci) ci.textContent = state.case.choke_d > 0 ? `${fmt(state.case.choke_d, 1)} мм, в линию ${fmt(state.case.p_line)} атм: Pуст считается` : 'не установлен';
  const showEsp = liftOf() === 'esp' || ((state.tab === 'choke' || state.tab === 'temp') && state.wellMode === 'esp');
  for (const g of $$('#controls .group')) {
    let vis = true;
    if (g.dataset.only) vis = g.dataset.only === state.tab;
    if (g.dataset.hide && g.dataset.hide.split(' ').includes(state.tab)) vis = false;
    if (g.dataset.esp) vis = showEsp;
    g.classList.toggle('hidden', !vis);
    if (g.dataset.esp) g.classList.toggle('first', showEsp && !['sens', 'temp', 'choke'].includes(state.tab));
    // свернутая группа: остается заголовок с главными значениями. По умолчанию свернута только «Скважина», когда показан насос
    const fk = g.dataset.fold, folded = state.all && (fk in state.fold ? !!state.fold[fk] : (fk === 'Скважина|' && showEsp));
    g.classList.toggle('folded', folded);
    $('.fold', g).setAttribute('aria-expanded', String(!folded));
    $('.fold-sum', g).textContent = folded ? foldSummary(g) : '';
  }
  pickGroup();
  syncTools();
  syncNav();
}

/* ---------- панель: история, список изменений, быстрый переход ---------- */
const hist = { past: [], next: [], cur: null, key: null, at: 0 };
const snap = () => ({ preset: state.preset, case: Object.assign({}, state.case) });
const diffKeys = (a, b) => Object.keys(Object.assign({}, a, b)).filter(k => a[k] !== b[k] && paramName(k));
const paramSpec = key => META.params.find(p => p.key === key);
const paramName = key => SELECTS[key] ? SELECTS[key].label : (paramSpec(key) || {}).name;
const presetName = id => (META.presets.find(p => p.id === id) || {}).name || '';
/* значение параметра словами: число с единицей, пункт списка или «по расчету» */
function paramText(key, v) {
  if (SELECTS[key]) { const o = SELECTS[key].opts().find(x => String(x[0]) === String(v)); return o ? String(o[1]).split('  ')[0] : String(v); }
  if (AUTO[key] && !isManual(key, v)) return AUTO[key].label;
  const p = paramSpec(key);
  return `${fmt(v, decimals(p.step))}${p.unit ? ' ' + p.unit : ''}`;
}
/* запоминаем состояние перед каждым изменением; пока тянут один ползунок, это одно изменение */
function track() {
  const was = hist.cur, now = snap();
  if (!was) { hist.cur = now; return; }
  const ks = diffKeys(was.case, now.case), same = was.preset === now.preset;
  if (!ks.length && same) return;
  const key = same && ks.length === 1 ? ks[0] : null, t = Date.now();
  if (!(key && key === hist.key && t - hist.at < 900)) { hist.past.push(was); if (hist.past.length > 100) hist.past.shift(); }
  hist.next = []; hist.key = key; hist.at = t; hist.cur = now;
  syncTools();
}
function travel(from, to) {
  const s = from.pop();
  if (!s) return;
  const ks = diffKeys(hist.cur.case, s.case), moved = s.preset !== hist.cur.preset;
  to.push(hist.cur);
  hist.cur = s; hist.key = null;
  state.preset = s.preset;
  state.case = Object.assign({}, s.case);
  if (moved) { for (const k in state.base) state.base[k] = null; syncPinButtons(); }
  if (document.activeElement && document.activeElement.closest('#controls')) document.activeElement.blur();   // поле в фокусе иначе не обновится
  syncControls();
  invalidate();
  if (!moved && ks.length === 1) showParam(ks[0], false);
}
const undo = () => travel(hist.past, hist.next), redo = () => travel(hist.next, hist.past);
function stepText(a, b) {
  if (a.preset !== b.preset) return `скважина «${presetName(b.preset)}»`;
  const ks = diffKeys(a.case, b.case);
  return ks.length === 1 ? `${paramName(ks[0])}: ${paramText(ks[0], a.case[ks[0]])} → ${paramText(ks[0], b.case[ks[0]])}` : `параметров: ${ks.length}`;
}
function giveBack(key) {
  if (document.activeElement && document.activeElement.closest('.ctl')) document.activeElement.blur();
  setParam(key, presetCase(state.preset)[key]);
}
function syncTools() {
  const u = $('#undo'), r = $('#redo'), past = hist.past, next = hist.next;
  u.disabled = !past.length; r.disabled = !next.length;
  u.title = past.length ? `Отменить (Ctrl+Z). ${stepText(hist.cur, past[past.length - 1])}` : 'Отменять пока нечего';
  r.title = next.length ? `Вернуть (Ctrl+Y). ${stepText(hist.cur, next[next.length - 1])}` : 'Возвращать нечего';
  const ref = presetCase(state.preset), ks = diffKeys(ref, state.case), d = $('#diff'), list = $('#diff-list');
  d.innerHTML = ks.length ? `Изменено: <b>${ks.length}</b>` : 'Без изменений';
  d.title = ks.length ? 'Показать, что изменено' : '';
  d.disabled = !ks.length; $('#reset').disabled = !ks.length;
  if (!ks.length) state.diff = false;
  d.setAttribute('aria-expanded', String(!!state.diff));
  list.classList.toggle('hidden', !state.diff);
  if (state.diff) list.innerHTML = ks.map(k => {
    const here = !!paramRow(k), tab = here ? '' : tabWith(k);
    return `<div class="df"><button type="button" class="df-go" data-go="${k}"${here || tab ? '' : ' disabled'} title="${here ? 'Перейти к параметру' : tab ? 'Открыть вкладку и перейти к параметру' : ''}"><span>${paramName(k)}${tab ? `<i>${tabTitle(tab)}</i>` : ''}</span><small>${paramText(k, ref[k])} → <b>${paramText(k, state.case[k])}</b></small></button>${BACK.replace('class="back"', `class="back" data-back="${k}" title="Вернуть: ${paramText(k, ref[k])}" aria-label="Вернуть"`)}</div>`;
  }).join('');
}
/* вкладка, где меняется параметр, которого нет на текущей */
const tabTitle = tab => [...$(`#tabs button[data-tab="${tab}"]`).childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join('').trim();
function tabWith(key) {
  const tabs = GROUPS.filter(g => g.items.some(it => it.replace(/^(sel|auto):/, '') === key)).map(g => g.only || (g.esp ? 'esp' : 'natural'));
  return ['natural', 'esp', ...TABS].find(t => tabs.includes(t)) || '';
}
const paramRow = key => $$(`#controls .ctl[data-key="${key}"]`).find(r => !r.closest('.group').classList.contains('hidden'));
/* прокрутить панель к группе или параметру и на секунду подсветить */
function showInPanel(node, flash) {
  const body = $('#side-body'), scrolls = body.scrollHeight > body.clientHeight + 1 && getComputedStyle(body).overflowY !== 'visible';
  const smooth = window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth';
  const a = node.getBoundingClientRect(), b = body.getBoundingClientRect();
  if (scrolls) { const k = b.height / body.offsetHeight || 1; if (node.classList.contains('group') || a.top < b.top || a.bottom > b.bottom) body.scrollTo({ top: body.scrollTop + (a.top - b.top) / k - 4, behavior: smooth }); }
  else if (MODE === 'flow') node.scrollIntoView({ block: 'start', behavior: smooth });
  const el = flash || node;
  el.classList.remove('flash'); void el.offsetWidth; el.classList.add('flash');
}
function unfold(g) { if (g.classList.contains('folded')) { state.fold[g.dataset.fold] = false; save(); syncControls(); } }
function showParam(key, open = true) {
  const row = paramRow(key);
  if (!row) return;
  const g = row.closest('.group');
  if (!state.all) openGroup(g); else if (open) unfold(g);
  if (row.offsetParent) showInPanel(row);
}
/* режим «по одной»: на экране только выбранная группа. Выбор помнится для каждой вкладки, вначале открыта главная группа вкладки */
function pickGroup() {
  const gs = navGroups(), want = state.grp[state.tab] || (state.tab === 'well' ? 'Скважина|' : '');
  const at = gs.find(g => g.dataset.fold === want) || gs[0];
  for (const g of $$('#controls .group')) g.classList.toggle('off', !state.all && g !== at);
  $('#controls').classList.toggle('one', !state.all);
  return at;
}
function openGroup(g) {
  if (!g.classList.contains('off')) return;
  state.grp[state.tab] = g.dataset.fold;
  save(); syncControls();
  $('#side-body').scrollTop = 0;
}
let navKey = '', navHold = 0;
/* Подпись на плитке группы: что в группе задано сейчас. Плитка узкая (22-23 знака узким шрифтом), поэтому подписи короткие. Три правила.
   1. Параметр в режиме «авто» показан словом, а не нулем: без пометки его на плитке нет, а если в группе все считает стенд,
      стоит подпись группы (auto); с пометкой «+» рядом с заданными значениями стоит своя фраза (AUTO[key].tile).
   2. У числа всегда есть подпись или единица (TILE): «нефть 860», «Kпрод 4», «180 ст». Пометка «-» убирает подпись там,
      где о чем число, уже сказано названием плитки: «Пласт: 210 атм», «На приеме: 60 атм · 400 м³/сут».
   3. Пункт списка назван коротко (TILE_SEL): «ЭК 168», «НКТ 73», «расчетная».
   Части стоят по важности: что не помещается по ширине плитки, отбрасывается с конца (fitTiles). В подсказке все полными словами. */
const TILE = {   // параметр: [подпись перед числом, единица после]
  p_res: ['Pпл', 'атм'], pi: ['Kпрод', ''], t_res: ['Tпл', '°C'], t_wh: ['Tуст', '°C'], fw: ['вода', '%'], rsb: ['газ', ''], rp: ['ГФ', ''],
  rho_oil: ['нефть', ''], gamma_gas: ['газ', ''], pb: ['Pнас', 'атм'], bob: ['Bн', ''], muob: ['вязкость', 'сП'], t_cal: ['при', '°C'],
  h_perf: ['', 'м'], p_wh: ['Pуст', 'атм'], stages: ['', 'ст'], freq: ['', 'Гц'], h_pump: ['спуск', 'м'], p_cas: ['Pзатр', 'атм'],
  b_pint: ['Pпр', 'атм'], b_tint: ['Tпр', '°C'], b_q: ['Q', 'м³/сут'], b_sep: ['в затруб', '%'], k_nat_man: ['Kест', '%'], k_gs_man: ['Kгс', '%'],
  choke_d: ['', 'мм'], p_line: ['линия', 'атм'], motor_p: ['', 'кВт'], motor_u: ['', 'В'], u_surf: ['U', 'В'], t_amb: ['порода', '°C'], t_days: ['', 'сут'],
};
const TILE_SEL = {   // короткие названия пунктов; остальные списки: название пункта до скобки («ЭК 168», «НКТ 73», «ЭЦН5-80», «ГДНК5»)
  nat_model: { 0: 'упрощенная', 1: 'механистическая' },
  t_model: { 0: 'линейная', 2: 'по геотерме', 1: 'расчетная' },
  ann_model: { 0: 'простая', 1: 'по Unifloc', 2: 'по кольцу' },
  gas_model: { 0: 'без поправки', 1: 'стандартный ЭЦН', 2: 'газостаб. модуль', 3: 'осевой модуль', 4: 'модиф. ступени', 5: 'стенд Горидько' },
  gas_sep: { 0: 'без ГС' },
  visc_corr: { 0: 'без вязкости', 1: '' },
};
/* параметр, который при текущих настройках на расчет не влияет: на плитке его нет */
function tileSkip(key, c) {
  if (key === 't_amb') return c.t_model === 0;
  if (key === 't_days') return c.t_model !== 1;
  if (key === 't_wh') return c.t_model !== 0;
  if (key === 't_cal') return !(c.pb > 0 || c.bob > 0 || c.muob > 0);
  if (key === 'p_line') return !(c.choke_d > 0);
  if (key === 'p_wh') return c.choke_d > 0;
  if (key === 'k_gs_man') return !c.gas_sep;
  if (key === 'nat_model') return c.k_nat_man >= 0;
  return false;
}
function tileNum(key, v, bare) {
  const p = paramSpec(key), [pre, unit] = bare ? ['', TILE[key][1]] : TILE[key];
  const txt = numLoc(Number(v), { maximumFractionDigits: Math.min(3, decimals(p.step)) });
  return (pre ? pre + ' ' : '') + txt + (unit ? ' ' + unit : '');
}
function tileSel(key, v) {
  const own = TILE_SEL[key];
  if (own && v in own) return own[v];
  const o = SELECTS[key].opts().find(x => String(x[0]) === String(v));
  return o ? String(o[1]).split('  ')[0].split(' (')[0].replace(/ мм$/, '') : String(v);
}
/* теплофизика: девять чисел на плитке не показать, поэтому сколько из них отличается от умолчаний Unifloc */
function heatTile(c) {
  if (c.t_model !== 1) return ['не используется'];
  const n = HEAT_KEYS.filter(k => Math.abs(c[k] - META.defaults[k]) > 1e-9).length;
  return [n ? `изменено: ${n} из ${HEAT_KEYS.length}` : 'как в Unifloc'];
}
function tileParts(d) {
  const c = state.case;
  if (typeof d.show === 'function') return d.show(c);
  const parts = [];
  for (const it of d.show || []) {
    const sel = it.startsWith('sel:'), plus = it[0] === '+', bare = it[0] === '-', key = sel ? it.slice(4) : plus || bare ? it.slice(1) : it, v = c[key];
    if (v == null || tileSkip(key, c)) continue;
    if (sel) { const t = tileSel(key, v); if (t) parts.push(t); }
    else if (AUTO[key] && !isManual(key, v)) { if (plus) parts.push(AUTO[key].tile); }
    else parts.push(tileNum(key, v, bare));
  }
  return parts.length ? parts : [d.auto || d.sub];
}
const tileSub = d => tileParts(d).join(' · ');
/* подсказка плитки: то же полными словами и с единицами */
function tileTitle(d) {
  const c = state.case;
  if (typeof d.show !== 'function') {
    const keys = (d.show || []).map(it => it.replace(/^(sel:|[+-])/, '')).filter(k => c[k] != null && !tileSkip(k, c));
    if (keys.length) return `${d.name}. ` + keys.map(k => `${paramName(k)}: ${paramText(k, c[k])}`).join('; ');
  }
  return `${d.name}: ${tileSub(d)}`;
}
/* подпись в одну строку: убираем части с конца, пока не поместится (первая остается всегда, ее при нужде обрежет многоточие).
   Ширина меряется дробно: scrollWidth и clientWidth целые, и при масштабе страницы текст, который шире блока меньше чем на пиксель,
   считался поместившимся, а браузер ставил многоточие */
function tileOver(sm) {
  const box = sm.getBoundingClientRect().width;
  if (!(box > 0)) return false;
  const rg = document.createRange();
  rg.selectNodeContents(sm);
  return rg.getBoundingClientRect().width > box - 0.5;
}
function fitTiles() {
  const gs = navGroups();
  $$('#side-nav button').forEach((b, i) => {
    const sm = $('small', b), d = gs[i] && GROUPS[gs[i].dataset.gi];
    if (!sm || !d) return;
    const parts = tileParts(d);
    let n = parts.length;
    sm.textContent = parts.join(' · ');
    while (n > 1 && tileOver(sm)) sm.textContent = parts.slice(0, --n).join(' · ');
  });
}
const navGroups = () => $$('#controls .group:not(.hidden)').sort((a, b) => b.classList.contains('first') - a.classList.contains('first'));
function syncNav() {
  const nav = $('#side-nav'), gs = navGroups(), key = state.tab + gs.map(g => g.dataset.fold).join();
  if (key !== navKey) {
    navKey = key;
    nav.innerHTML = gs.map(g => { const d = GROUPS[g.dataset.gi]; return `<button type="button" title="${d.sub}"><b>${d.tile}</b><small>${tileSub(d)}</small></button>`; }).join('');
    $$('button', nav).forEach((b, i) => {
      b.style.setProperty('--c', $('.fold i', gs[i]).style.background);
      b.addEventListener('click', () => { if (!state.all) { openGroup(gs[i]); return; } navHold = Date.now() + 700; unfold(gs[i]); showInPanel(gs[i], $('.fold', gs[i])); markNav(i); });
    });
    $('#side-body').scrollTop = 0;
  }
  nav.classList.toggle('hidden', gs.length < 2);
  $('#nav-head').classList.toggle('hidden', gs.length < 2);
  $('#nav-all').textContent = state.all ? 'По одной' : 'Развернуть все';
  $('#nav-all').title = state.all ? 'Показывать только группу, выбранную плиткой' : 'Показать параметры всех групп одним списком';
  // плитка главной группы вкладки (ЭЦН на вкладках с насосом) занимает всю ширину: на ней четыре значения; при нечетном остатке широкая и последняя
  const lead = gs.length > 1 && gs[0].classList.contains('first') ? 1 : 0;
  $$('button', nav).forEach((b, i) => {
    const d = GROUPS[gs[i].dataset.gi];
    b.classList.toggle('dot', !!$('.ctl.changed', gs[i])); b.title = tileTitle(d);
    b.classList.toggle('wide', (lead && i === 0) || (i === gs.length - 1 && (gs.length - lead) % 2 === 1));
  });
  fitTiles();
  spyNav();
}
const markNav = i => $$('#side-nav button').forEach((b, k) => { b.classList.toggle('on', k === i); b.setAttribute('aria-pressed', String(k === i)); });
/* какая группа сейчас наверху панели */
function spyNav() {
  if (!state.all) { markNav(navGroups().findIndex(g => !g.classList.contains('off'))); return; }
  if (Date.now() < navHold) return;
  const body = $('#side-body');
  if (body.scrollHeight <= body.clientHeight + 1 || MODE === 'flow') { markNav(-1); return; }
  const top = body.getBoundingClientRect().top + 50, gs = navGroups();
  let at = 0;
  gs.forEach((g, i) => { if (g.getBoundingClientRect().top <= top) at = i; });
  if (body.scrollTop + body.clientHeight >= body.scrollHeight - 2) at = gs.length - 1;
  markNav(at);
}
function initPanel() {
  $('#undo').addEventListener('click', undo);
  $('#redo').addEventListener('click', redo);
  $('#diff').addEventListener('click', () => { state.diff = !state.diff; syncTools(); });
  $('#diff-list').addEventListener('click', e => {
    const b = e.target.closest('[data-back]'), g = e.target.closest('[data-go]');
    if (b) giveBack(b.dataset.back); else if (g) { if (!paramRow(g.dataset.go)) setTab(tabWith(g.dataset.go)); showParam(g.dataset.go); }
  });
  $('#nav-all').addEventListener('click', () => { state.all = !state.all; save(); syncControls(); $('#side-body').scrollTop = 0; });
  $('#side-body').addEventListener('scroll', spyNav, { passive: true });
  document.addEventListener('keydown', e => {
    if (!(e.ctrlKey || e.metaKey) || e.altKey || e.target.matches('input[type=text], textarea')) return;   // в поле ввода отмена обычная
    if (e.code === 'KeyZ') { e.preventDefault(); (e.shiftKey ? redo : undo)(); }
    else if (e.code === 'KeyY') { e.preventDefault(); redo(); }
  });
  track();
}
/* строка под заголовком свернутой группы: первые три значения */
function foldSummary(g) {
  const parts = [], names = [];
  for (const row of $$('.ctl[data-key]', g)) {
    const sel = $('select', row), num = $('input.num', row);
    if (sel) { const o = sel.selectedOptions[0]; if (o) names.push(o.text.split('  ')[0]); }
    else if (num && num.value !== '') { const u = $('.unit', row); parts.push(num.value + (u ? ' ' + u.textContent : '')); }
    if (parts.length === 3) break;
  }
  return (parts.length ? parts : names.slice(0, 1)).join(' · ');   // числа с единицами, а если в группе только списки, то первый выбор
}
function setParam(key, v, drag) {
  state.case[key] = v;
  syncControls();
  if (drag && state.tab !== 'sens' && slow(liftOf())) { hold(); return; }
  invalidate(drag);
}
/* ползунок тянут, а расчет медленный: не считаем каждое положение, только отмечаем, что графики устарели */
function hold() {
  held = true;
  clearTimeout(timer); armed = false;
  dirtyAll();
  save();
  dim(true);
  setStatus('', 'отпустите ползунок, и стенд пересчитает');
}
function release() { held = false; invalidate(); }
/* графики и плитки бледнеют, пока считается новый вариант: чтобы старое не принимали за новое */
function dim(on) { document.body.classList.toggle('calc', !!on); }
/* все, от чего зависит ответ расчета на вкладке: по нему видно, что ответ устарел, пока считался */
const reqKey = lift => JSON.stringify([state.case, lift, state.wellMode, state.pvtV, state.pvtComp, pvtTemps(), state.pvtT.t2, sepPkv()]);
let fluidTimer = null;
/* сводка по флюиду без расчета скважины: нужна панели параметров на вкладке чувствительности */
function refreshFluid() {
  clearTimeout(fluidTimer);
  fluidTimer = setTimeout(async () => {
    try { const r = await post('/api/pvt', { case: state.case, brief: true }, 'fluid'); state.fluid = r.summary; syncControls(); } catch (e) { if (!e.superseded) console.error(e); }
  }, 150);
}
function dirtyAll() {
  state.dirty.natural = state.dirty.esp = state.dirty.pvt = state.dirty.bench = state.dirty.sep = state.dirty.motor = state.dirty.choke = state.dirty.ann = state.dirty.temp = true;
}
function invalidate(drag) {
  track();
  dirtyAll();
  save();
  if (state.tab === 'sens') { markStale(); refreshFluid(); return; }
  // ползунок тянут, расчет быстрый: считаем по ходу движения, а не ждем, пока рука остановится
  if (drag && armed) return;
  clearTimeout(timer);
  armed = true;
  timer = setTimeout(() => { armed = false; recalc(); }, drag ? 25 : window.StandLocal ? 150 : 90);
  if (slow(liftOf())) dim(true);
}

/* ---------- расчет ---------- */
async function recalc() {
  const tab = state.tab;
  if (tab === 'sens') return;
  if (busy >= slots(liftOf())) { pending = true; return; }   // все потоки заняты: посчитаем последний вариант, как только один освободится
  pending = false;
  busy++;
  const lift = liftOf(), key = reqKey(lift), sent = JSON.stringify(state.case), t0 = performance.now(), my = ++gen;
  // пока считали, параметры поменяли: медленный ответ в таком случае не рисуем, следом уже идет свежий
  const outdated = () => slow(lift) && (armed || held || pending || reqKey(lift) !== key);
  const note = setTimeout(() => setStatus('busy', 'считаю…'), slow(lift) ? 0 : 250);   // быстрый расчет строкой состояния не мигает
  if (slow(lift)) dim(true);
  try {
    const r = lift === 'pvt' ? await post('/api/pvt', { case: state.case, temps: pvtTemps(), t2: state.pvtT.t2, comp: state.pvtComp && state.pvtV === 'curves' ? 1 : 0 }, 'main')
      : lift === 'bench' ? await post('/api/bench', { case: state.case }, 'main')
      : lift === 'sep' ? await post('/api/sep', { case: state.case, pkv: sepPkv() }, 'main')
      : lift === 'motor' ? await post('/api/motor', { case: state.case }, 'main')
      : lift === 'ann' ? await post('/api/ann', { case: state.case }, 'main')
      : lift === 'choke' ? await post('/api/choke', { case: Object.assign({}, state.case, { lift: state.wellMode }) }, 'main')
      : lift === 'temp' ? await post('/api/temp', { case: Object.assign({}, state.case, { lift: state.wellMode }) }, 'main')
      : await post('/api/calc', { case: Object.assign({}, state.case, { lift }) }, 'main');
    const c = r._calc;   // ответ из кэша о скорости расчета ничего не говорит
    if (c) { if (!c.cached) took[lift] = c.ms; } else { const ms = performance.now() - t0; if (ms >= 60) took[lift] = ms; }
    if (outdated()) return;
    let path = null, base = null;
    if (lift === 'pvt' && state.pvtV === 'path') { path = await post('/api/path', { case: Object.assign({}, state.case, { lift: state.wellMode }) }, 'main'); if (outdated()) return; }
    // база для флюида: это запомненный набор параметров, а температуры кривых общие с текущим видом
    const pb = state.base.pvt;
    if (lift === 'pvt' && pb && JSON.stringify(pb.req_temps) !== JSON.stringify(r.req_temps)) { base = await post('/api/pvt', { case: pb.case, temps: r.req_temps }, 'main'); if (outdated()) return; }
    if (my < (shown[lift] || 0)) return;   // пока считали, уже показали более свежий ответ
    shown[lift] = my;
    if (lift === 'bench' || lift === 'sep' || lift === 'motor' || lift === 'ann') state.bench = r.cond;
    state.res[lift] = r;
    if (path) state.res.path = path;
    if (base) state.base.pvt = base;
    state.fluid = lift === 'pvt' ? r.summary : r.fluid;
    if (sent === JSON.stringify(state.case)) {
      state.dirty[lift] = false;
      // сервер мог поджать значения (например, глубину насоса под перфорацию)
      for (const k of ['h_pump', 'stages']) if (r.case[k] !== state.case[k] && lift === 'esp') { state.case[k] = r.case[k]; if (hist.cur) hist.cur.case[k] = r.case[k]; }
      syncControls();
    }
    if (state.tab === tab) render(tab);
    if ((state.tab === tab || busy === 1) && !held) { dim(false); setStatus('', `готов · ${fmt((performance.now() - t0) / 1000, 2)} с`); }
  } catch (e) {
    if (!e.superseded) { setStatus('err', 'ошибка расчета'); dim(false); console.error(e); }   // superseded: запрос в очереди сменил более новый
  } finally {
    clearTimeout(note);
    busy--;
    if (pending) recalc();
  }
}

/* ---------- плитки ---------- */
function kpi(label, val, unit, d, opt = {}) {
  let delta = '';
  if (opt.base != null && val != null && isFinite(val) && isFinite(opt.base)) {
    const df = val - opt.base;
    const eps = Math.pow(10, -d) / 2;
    if (Math.abs(df) >= eps) {
      const cls = opt.good ? ((df > 0) === (opt.good === 'up') ? 'up' : 'down') : '';
      delta = `<div class="k-delta ${cls}">${df > 0 ? '▲ +' : '▼ −'}${fmt(Math.abs(df), d)} ${opt.baseName ? opt.baseName[0] : 'к базе'}</div>`;
    } else delta = `<div class="k-delta">${opt.baseName ? opt.baseName[1] : 'как в базе'}</div>`;
  } else delta = `<div class="k-delta">${opt.sub || ''}</div>`;
  return `<div class="kpi ${opt.cls || ''}"><div class="k-label" title="${opt.title || label}">${label}</div>
    <div class="k-val">${val == null ? '—' : (typeof val === 'string' ? val : fmt(val, d))}<small>${unit || ''}</small></div>${delta}</div>`;
}
const bop = (tab, k) => (state.base[tab] && state.base[tab].op) ? state.base[tab].op[k] : null;

/* ---------- вкладка «Флюид» ---------- */
const T_LIM = [0, 200], T_N = [2, 7];
const ft = t => fmt(t, Math.abs(t - Math.round(t)) > 0.04 ? 1 : 0);
const tempColor = (i, n) => FAM_COLORS[n <= 1 ? 0 : Math.round(i * 6 / (n - 1))];
/* приводим настройки температур к допустимым: границы, порядок, число кривых */
function normPvtT() {
  const t = state.pvtT, c = state.case, cl = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
  t.t2 = isFinite(t.t2) && t.t2 != null ? cl(Math.round(t.t2), T_LIM[0], T_LIM[1]) : 20;
  if (!isFinite(t.from) || t.from == null) t.from = Math.min(t.t2, c.t_res);
  if (!isFinite(t.to) || t.to == null) t.to = Math.max(t.t2, c.t_res);
  t.from = cl(Math.round(t.from * 10) / 10, T_LIM[0], T_LIM[1]);
  t.to = cl(Math.round(t.to * 10) / 10, T_LIM[0], T_LIM[1]);
  if (t.from > t.to) [t.from, t.to] = [t.to, t.from];
  if (t.to - t.from < 1) { if (t.to + 1 <= T_LIM[1]) t.to = t.from + 1; else t.from = t.to - 1; }
  t.n = cl(Math.round(t.n) || 5, T_N[0], T_N[1]);
}
/* список температур для запроса; null = две температуры: пластовая (из параметров скважины) и вторая (state.pvtT.t2) */
function pvtTemps() {
  const t = state.pvtT;
  if (t.mode !== 'range') return null;
  return Array.from({ length: t.n }, (_, i) => Number((t.from + (t.to - t.from) * i / (t.n - 1)).toFixed(1)));
}
function setPvtT(patch) {
  const t = state.pvtT;
  if ('from' in patch || 'to' in patch) t.touched = true;
  // диапазон, который еще не правили руками, каждый раз берется от второй температуры до пластовой
  if (patch.mode === 'range' && !t.touched) t.from = t.to = null;
  Object.assign(t, patch);
  normPvtT();
  syncPvtBar(state.res.pvt);
  state.dirty.pvt = true;
  save();
  recalc();
}
function syncPvtBar(r) {
  const t = state.pvtT, range = t.mode === 'range';
  $$('#pvt-tmode button').forEach(b => b.classList.toggle('on', b.dataset.v === t.mode));
  const path = state.pvtV === 'path';
  $$('#pvt-view button').forEach(b => b.classList.toggle('on', b.dataset.v === state.pvtV));
  $$('#pvt-comp button').forEach(b => b.classList.toggle('on', Number(b.dataset.v) === state.pvtComp));
  for (const e of $$('#pvt-bar .pv-curves')) e.classList.toggle('hidden', path);
  for (const e of $$('#pvt-bar .pv-path')) e.classList.toggle('hidden', !path);
  $$('#pvt-mode button').forEach(b => b.classList.toggle('on', b.dataset.mode === state.wellMode));
  for (const e of $$('#pvt-bar .t-range')) e.classList.toggle('hidden', !range || path);
  $('#pvt-tfrom').value = t.from; $('#pvt-tto').value = t.to;   // пишем и в поле с фокусом: значение могло быть поправлено (границы, порядок)
  $('#pvt-tn').value = t.n;
  const lg = $('#pvt-tlegend');
  if (!r) { lg.innerHTML = ''; lg.dataset.sig = ''; return; }
  /* легенда пересобирается только когда изменилось ее содержание: в ней стоит поле второй температуры, и пересборка сняла бы с него фокус */
  const sig = JSON.stringify([!!r.req_temps, r.curves.map(cu => cu.t), t.t2, r.case.t_res, !!(r.comp && r.comp.on && state.pvtComp)]);
  if (lg.dataset.sig === sig) return;
  lg.dataset.sig = sig;
  const cl = (r.comp && r.comp.on && state.pvtComp) ? `<span class="t-chip"><i class="dash" style="border-top-color:${C.base}"></i>пластовый флюид, ${ft(r.case.t_res)} °C</span>` : '';
  if (r.req_temps) lg.innerHTML = r.curves.map((cu, i) => `<span class="t-chip"><i style="border-top-color:${tempColor(i, r.curves.length)}"></i>${ft(cu.t)} °C</span>`).join('') +
    '<span class="t-chip"><b></b>давление насыщения при этой температуре</span>' + cl;
  else lg.innerHTML = `<span class="t-chip"><i></i>${cl ? 'после сепарации' : 'пласт'}, ${ft(r.curves[0].t)} °C</span>` +
    `<label class="t-chip" title="Вторая температура: при ней построены пунктирные кривые. Это параметр графика, а не температура на устье: свойства на устье скважины показывает вид «По пути системы»"><i class="dash"></i>${cl ? 'после сепарации, ' : ''}<input type="text" class="num" inputmode="decimal" autocomplete="off" id="pvt-t2" aria-label="Вторая температура кривых, °C" data-min="${T_LIM[0]}" data-max="${T_LIM[1]}" data-step="1" value="${t.t2}"> °C</label>` +
    (r.curves[1] ? '' : '<span class="t-chip">совпадает с пластовой</span>') + cl;
  const t2 = $('#pvt-t2');
  if (t2) { numField(t2); t2.addEventListener('change', e => { const v = parseNum(e.target.value); setPvtT({ t2: isFinite(v) ? v : t.t2 }); }); }
}

const PATH_PROPS = [
  { k: 'gas', n: 'Свободный газ', u: '% объема', f: v => v * 100 }, { k: 'pb', n: 'Pнас', u: 'атм' }, { k: 'rho', n: 'Плотность смеси', u: 'кг/м³' },
  { k: 'mu_o', n: 'Вязкость нефти', u: 'сП', log: true }, { k: 'q_mix', n: 'Расход смеси', u: 'м³/сут' }];
function setPvtV(v) { state.pvtV = v === 'path' ? 'path' : 'curves'; state.dirty.pvt = true; save(); recalc(); }
/* Вид «По пути системы»: свойства потока в узлах скважины. Возвращает true, если показан он, а не кривые */
function renderPvtPath() {
  const path = state.pvtV === 'path', host = $('#pvt-path');
  $('#pvt-charts').classList.toggle('hidden', path);
  host.classList.toggle('hidden', !path);
  if (!path) return false;
  const r = state.res.path;
  if (!r || r.lift !== state.wellMode) { if (!busy) { state.dirty.pvt = true; recalc(); } return true; }
  const dv = v => v < 10 ? 2 : v < 100 ? 1 : 0;
  const cols = [
    { k: 'p', n: 'P', u: 'атм', d: 0, t: 'Давление' }, { k: 't', n: 'T', u: '°C', d: 0, t: 'Температура флюида' },
    { k: 'rp', n: 'Газовый фактор', u: 'м³/м³', d: 0, t: 'Сколько газа приходится на кубометр нефти в этом потоке' },
    { k: 'pb', n: 'Pнас', u: 'атм', d: 0, t: 'Давление насыщения этого потока при местной температуре' },
    { k: 'rs', n: 'Растворено', u: 'м³/м³', d: 0, t: 'Сколько газа растворено в нефти в этой точке' },
    { k: 'bo', n: 'Bo', u: 'м³/м³', d: 3, t: 'Объемный коэффициент нефти' },
    { k: 'gas', n: 'Свободный газ', u: '% объема', d: 0, f: v => v * 100, bar: true },
    { k: 'rho', n: 'Плотность', u: 'смеси, кг/м³', d: 0 }, { k: 'mu_o', n: 'Вязкость', u: 'нефти, сП', dyn: true },
    { k: 'q_mix', n: 'Расход', u: 'смеси, м³/сут', d: 0, t: 'Объемный расход жидкости и свободного газа в этих условиях' }];
  let rows = '';
  for (const p of r.points) {
    if (p.step) rows += `<tr class="step${p.id === 'pin' ? ' sepr' : ''}"><td colspan="${cols.length + 1}">↓ ${p.step}</td></tr>`;
    rows += `<tr class="f${p.feed}"><th scope="row">${p.name}${p.sub ? `<small>${p.sub}</small>` : ''}</th>` + cols.map(c => {
      const f = c.f || (x => x), v = p[c.k] == null ? null : f(p[c.k]), d = c.dyn ? dv(v) : c.d, was = p.was && p.was[c.k] != null ? f(p.was[c.k]) : null;
      const chg = was != null && v != null && Math.abs(was - v) >= Math.pow(10, -d) / 2;
      return `<td${chg ? ' class="chg"' : ''}>${fmt(v, d)}${c.bar && v != null ? `<span class="gbar"><i style="width:${Math.min(100, v)}%"></i></span>` : ''}</td>`;
    }).join('') + '</tr>';
  }
  const two = r.points.some(p => p.feed === 1);
  let h = `<div class="card scroll"><div class="card-head"><h2>Флюид по пути системы<small>${r.ok ? `дебит жидкости ${fmt(r.q)} м³/сут` : 'скважина не работает'}</small></h2>` +
    `<div class="pp-lg"><span><i></i>пластовый флюид</span>${two ? '<span><i class="f1"></i>после сепарации на приеме</span>' : ''}</div></div>` +
    `<table class="pp"><thead><tr><th scope="col">Точка</th>${cols.map(c => `<th scope="col"${c.t ? ` title="${c.t}"` : ''}>${c.n}<small>${c.u}</small></th>`).join('')}</tr></thead><tbody>${rows}</tbody></table></div>`;
  const s = r.sep;
  if (s) {
    const dl = (name, a, b, unit) => `<div class="pp-d"><div class="pp-n">${name}</div><div class="pp-v">${fmt(a)} <span>→</span> <b>${fmt(b)}</b><small>${unit}</small></div></div>`;
    h += `<div class="card pp-side"><div class="card-head"><h2>Сепарация на приеме<small>в затруб уходит ${fmt(s.k_tot * 100)}% свободного газа</small></h2></div><div class="pp-delta">` +
      dl('Газовый фактор потока', s.rp0, s.rp1, 'м³/м³') + dl('Давление насыщения', s.pb0, s.pb1, 'атм') + dl('Свободный газ на приеме', s.gas0 * 100, s.gas1 * 100, '%') +
      dl('Расход смеси в насос', s.q0, s.q1, 'м³/сут') + '</div></div>';
  }
  const PK = PATH_PROPS.find(x => x.k === state.pathK) || PATH_PROPS[0];
  h += `<div class="card pp-chart"><div class="card-head"><h2>${two ? 'С сепарацией и без нее' : 'Свойства по узлам'}<small>${two ? 'давление и температура в точках те же, меняется только флюид' : 'состав потока один на всем пути'}</small></h2>` +
    `<div class="seg" id="pp-prop">${PATH_PROPS.map(x => `<button type="button" data-k="${x.k}"${x.k === PK.k ? ' class="on"' : ''}>${x.n}</button>`).join('')}</div></div><div class="ch" id="ch-pvt-path"></div></div>`;
  host.innerHTML = h;
  host.classList.toggle('nosep', !s);
  for (const e of $$('#pp-prop button')) e.addEventListener('click', () => { state.pathK = e.dataset.k; save(); renderPvtPath(); });
  if (r.points.length > 1) {
    const SHORT = { res: 'Пласт', wf: 'Забой', int: 'Прием', pin: 'Вход в насос', dis: 'Выкид', wh: 'Устье', line: 'За штуцером' };
    const f = PK.f || (x => x), xs = r.points.map((_, i) => i), val = p => p[PK.k] == null ? null : f(p[PK.k]);
    const ser = [];
    if (two) ser.push({ name: 'без сепарации (весь газ в насос)', color: PAL.ink3, dash: '6 4', width: 1.8, dots: true, x: xs, y: r.points.map(p => p.nosep ? f(p.nosep[PK.k]) : val(p)), unit: PK.u });
    ser.push({ name: two ? 'поток в скважине' : 'поток', color: C.pump, width: 2.6, dots: true, x: xs, y: r.points.map(val), unit: PK.u });
    const iSep = r.points.findIndex(p => p.id === 'pin');
    const ys = ser.flatMap(x => x.y).filter(v => v != null), top = Math.max(...ys);
    Chart.draw($('#ch-pvt-path'), { height: $('#ch-pvt-path').clientHeight >= 220 ? 'fit' : 280, xCats: r.points.map(p => SHORT[p.id] || p.name), series: ser,
      yLabel: `${PK.n}, ${PK.u}`, yMin: PK.log ? undefined : 0, yMax: PK.log ? undefined : (PK.k === 'gas' ? Math.max(40, Math.ceil(top / 10) * 10) : top * 1.12), logY: !!PK.log,
      bands: iSep > 0 ? [{ x0: iSep - 1, x1: iSep, color: C.pump, label: 'сепарация' }] : [] });
  }
  $('#pvt-path-note').textContent = `скважина и насос берутся с вкладок 2 и 3${r.t_calc ? ', температура расчетная' : ''}`;
  renderMsgs($('#msg-pvt'), r.messages);
  return true;
}
function renderPvt() {
  const r = state.res.pvt;
  if (!r) return;
  /* состав после сепарации: графики и плитки для нового флюида, пластовый показан серым на месте «базы» */
  const comp = !!(r.comp && r.comp.on && state.pvtComp), c = r.case;
  const b = comp ? { summary: r.summary, curves: [r.orig.res], p_max: r.p_max } : state.base.pvt, s = comp ? r.comp.summary : r.summary, B = k => (b ? b.summary[k] : null);
  const BN = comp ? ['к пластовому', 'как у пластового'] : undefined, BASE = comp ? 'пластовый флюид' : 'база';
  $('[data-pin=pvt]').classList.toggle('hidden', comp);
  if (comp) $('[data-unpin=pvt]').classList.add('hidden'); else syncPinButtons();
  // калибровка при своей температуре: на плитке значение при пластовой температуре, под ним лабораторное и температура замера
  const src = (user, corr, d, lab) => comp ? 'после сепарации' : user ? (s.t_cal_user ? `задано ${fmt(lab, d)} при ${fmt(s.t_cal)} °C` : `задано, корреляция ${fmt(corr, d)}`) : 'по корреляции';
  const dv = v => v < 10 ? 2 : v < 100 ? 1 : 0;
  let h = kpi('Давление насыщения', s.pb, 'атм', 0, { cls: 'lead', baseName: BN, base: B('pb'), sub: src(s.pb_user, s.pb_corr, 0, s.pb_lab), title: 'При пластовой температуре' });
  h += kpi('Газосодержание', s.rsb_eff, 'м³/м³', 0, { baseName: BN, base: B('rsb_eff'), sub: s.rp_free > 0.5 ? `газовый фактор ${fmt(s.rp_eff)}` : 'газовый фактор такой же',
    title: 'Сколько газа растворено в кубометре нефти при давлении насыщения' });
  h += kpi('Объемный коэф. Bob', s.bob, 'м³/м³', 3, { baseName: BN, base: B('bob'), sub: src(s.bob_user, s.bob_corr, 3, s.bob_lab), title: 'Объемный коэффициент нефти при давлении насыщения и пластовой температуре' });
  h += kpi('Вязкость при Pнас', s.muob, 'сП', dv(s.muob), { baseName: BN, base: B('muob'), sub: src(s.muob_user, s.muob_corr, dv(s.muob_corr), s.muob_lab), title: 'Вязкость нефти при давлении насыщения и пластовой температуре' });
  h += kpi('Вязкость без газа', s.mu_dead_res, 'сП', dv(s.mu_dead_res), { baseName: BN, base: B('mu_dead_res'), sub: `при ${fmt(c.t_res)} °C; при 20 °C: ${fmt(s.mu_dead_std, dv(s.mu_dead_std))}`,
    title: 'Вязкость дегазированной нефти при пластовой температуре' });
  h += kpi('Плотность в пласте', s.rho_res, 'кг/м³', 0, { baseName: BN, base: B('rho_res'), sub: `на поверхности ${fmt(c.rho_oil)}`, title: 'Плотность нефти при пластовых давлении и температуре' });
  h += kpi('Плотность газа', s.rho_gas_sc, 'кг/м³', 2, { baseName: BN, base: B('rho_gas_sc'), sub: 'в стандартных условиях' });
  h += comp ? kpi('Показан флюид', 'после сепарации', '', 0, { cls: 'txt', sub: `в затруб ушло ${fmt(r.comp.k_tot * 100)}% газа`, title: `Флюид, который идет в насос и по НКТ. На приеме ЭЦН (${fmt(r.comp.p_int)} атм) в затруб ушло ${fmt(r.comp.k_tot * 100)}% свободного газа` })
    : kpi('Нефть в пласте', s.saturated ? 'с газом' : 'недонасыщена', '', 0, { cls: 'txt' + (s.saturated ? ' warn' : ''),
    sub: `Pпл − Pнас = ${fmt(c.p_res - s.pb)} атм` });
  $('#kpi-pvt').innerHTML = h;
  syncPvtBar(r);
  layoutMode();
  if (renderPvtPath()) return;

  /* Два вида. «Две температуры»: цвет = флюид, сплошная линия при пластовой температуре, пунктир при второй (state.pvtT.t2).
     «Диапазон»: цвет = температура (от холодной к горячей), тип линии = флюид; вторые флюиды только при крайних температурах. */
  const range = !!r.req_temps, cs = r.curves, N = cs.length, T0 = cs[0], T1 = range ? null : cs[1];
  const bcs = b ? (range && !comp ? b.curves : [b.curves[0]]) : [];   // пластовый флюид для сравнения: одна кривая, при пластовой температуре
  const xMax = Math.max(r.p_max, b ? b.p_max : 0);
  const id = v => v;
  const top = (key, f = id, list = cs.concat(bcs)) => Math.max(...list.map(cu => Math.max(...cu[key].map(f))));
  const low = (key, f = id, list = cs.concat(bcs)) => Math.min(...list.map(cu => Math.min(...cu[key].map(f))));
  const ends = range && N > 1 ? [0, N - 1] : [0];          // при каких температурах рисуем вторые флюиды
  const endList = ends.map(i => cs[i]);
  const tl = cu => `${ft(cu.t)} °C`;
  const endsText = ends.map(i => ft(cs[i].t)).join(' и ') + ' °C';
  const vl = [{ x: s.pb, color: PAL.ink3, label: range ? `Pнас при ${ft(c.t_res)} °C` : 'Pнас' }, comp ? { x: r.comp.p_int, color: C.pump, label: 'прием', row: 1 } : { x: c.p_res, color: C.ipr, label: 'Pпл', row: 1 }];
  const baseLg = bcs.length ? [{ name: BASE, color: C.base, dash: '6 4' }] : [];
  /* основное свойство: по линии на каждую температуру */
  const ser = (key, color, o = {}) => {
    const f = o.f || id, pre = o.name ? o.name + ', ' : '', out = [];
    bcs.forEach((bc, i) => out.push({ name: BASE, legend: i === 0 && o.baseLegend !== false, color: C.base, dash: '6 4', width: range && !comp ? 1.4 : 1.8, x: bc.p, y: bc[key].map(f), hover: false, axis: o.axis }));
    if (range) cs.forEach((cu, i) => out.push({ name: pre + tl(cu), color: tempColor(i, N), width: 2.2, x: cu.p, y: cu[key].map(f), unit: o.unit, axis: o.axis }));
    else {
      out.push({ name: pre + tl(T0), color, x: T0.p, y: T0[key].map(f), unit: o.unit, axis: o.axis });
      if (T1) out.push({ name: pre + tl(T1), color, dash: '7 5', width: 1.7, opacity: 0.8, x: T1.p, y: T1[key].map(f), unit: o.unit, axis: o.axis });
    }
    return out;
  };
  /* второй флюид на том же графике (вода, газ): одна линия или две при крайних температурах */
  const sec = (key, color, name, o = {}) => {
    const f = o.f || id;
    if (!range) return [{ name, color, width: 1.8, x: T0.p, y: T0[key].map(f), unit: o.unit, axis: o.axis }];
    return ends.map(i => ({ name: `${o.short || name}, ${tl(cs[i])}`, color: tempColor(i, N), dash: o.dash, width: 1.6, x: cs[i].p, y: cs[i][key].map(f), unit: o.unit, axis: o.axis }));
  };
  /* излом на давлении насыщения: в диапазоне кружок на каждой кривой, иначе один с подписью */
  const kinks = (key, note, f = id) => range
    ? cs.filter(cu => cu.at_pb).map((cu, i) => ({ x: cu.pb, y: f(cu.at_pb[key]), color: tempColor(cs.indexOf(cu), N), hollow: true, r: 3.6 }))
    : [{ x: T0.pb, y: f(T0.at_pb ? T0.at_pb[key] : null), color: OIL, hollow: true, r: 4.5, note }];
  const common = { height: CH(300), xMin: 0, xMax, xLabel: 'Давление, атм', xName: 'P', xUnit: 'атм', vlines: vl };
  const lgd = items => range ? { legend: items.concat(baseLg) } : {};
  const one = lgd([]);

  const rsTop = Math.max(top('rs'), s.rp_free > 0.5 && s.rp_eff < 3 * s.rsb_eff ? s.rp_eff : 0);
  Chart.draw($('#ch-pvt-rs'), Object.assign({}, common, one, { series: ser('rs', OIL, { unit: 'м³/м³' }), yMin: 0, yMax: rsTop * 1.18,
    yLabel: 'Газосодержание, м³/м³', yUnit: 'м³/м³',
    hlines: s.rp_free > 0.5 ? [{ y: s.rp_eff, color: C.vlp, label: 'газовый фактор' }] : [],
    markers: kinks('rs', `Rsb ${fmt(s.rsb_eff)}`) }));

  Chart.draw($('#ch-pvt-bo'), Object.assign({}, common, one, { series: ser('bo', OIL, { unit: 'м³/м³' }),
    yMin: Math.min(1, Math.floor(low('bo') * 50) / 50), yMax: 1 + (top('bo') - 1) * 1.22,
    yLabel: 'Объемный коэф., м³/м³', yUnit: 'м³/м³', markers: kinks('bo', `Bob ${fmt(s.bob, 3)}`) }));

  Chart.draw($('#ch-pvt-mu'), Object.assign({}, common, lgd([{ name: 'нефть', color: C.ink }, { name: `вода: ${endsText}`, color: C.ink, dash: '6 4' }]), { logY: true,
    series: ser('mu_o', OIL, { name: 'нефть', unit: 'сП' }).concat(sec('mu_w', WAT, 'вода', { unit: 'сП', dash: '6 4' })),
    yLabel: 'Вязкость, сП (лог. шкала)', yUnit: 'сП', markers: kinks('mu_o', `${fmt(s.muob, dv(s.muob))} сП`) }));

  Chart.draw($('#ch-pvt-rho'), Object.assign({}, common,
    lgd([{ name: 'нефть', color: C.ink }, { name: 'вода', color: C.ink, dash: '6 4' }, { name: `газ (правая ось): ${endsText}`, color: C.ink, dotted: true }]), {
    series: ser('rho_o', OIL, { name: 'нефть', unit: 'кг/м³' }).concat(sec('rho_w', WAT, 'вода', { unit: 'кг/м³', dash: '6 4' }),
      sec('rho_g', GASC, 'газ (правая ось)', { short: 'газ', unit: 'кг/м³', axis: 'y2', dash: '2 5' })),
    yMin: Math.floor(low('rho_o') / 50) * 50, yMax: Math.ceil(top('rho_w', id, endList) / 50) * 50, y2Min: 0, y2Max: Math.ceil(top('rho_g', id, endList) / 50) * 50,
    yLabel: 'Нефть и вода, кг/м³', y2Label: 'Газ, кг/м³', yUnit: 'кг/м³' }));

  const mPa = v => v * 1000;
  Chart.draw($('#ch-pvt-z'), Object.assign({}, common, lgd([{ name: 'z-фактор', color: C.ink }, { name: `вязкость (правая ось): ${endsText}`, color: C.ink, dash: '6 4' }]), {
    series: ser('z', GASC, { name: 'z' }).concat(sec('mu_g', C.eff, range ? 'вязкость (правая ось)' : 'вязкость', { short: 'вязкость', unit: 'мкПа·с', axis: 'y2', f: mPa, dash: '6 4' })),
    yMin: Math.floor(low('z') * 10) / 10, yMax: Math.max(1.05, Math.ceil(top('z') * 20) / 20), y2Min: 0, y2Max: Math.ceil(top('mu_g', mPa, endList) / 10) * 10,
    yLabel: 'z-фактор', y2Label: 'Вязкость газа, мкПа·с' }, range ? {} : { y2Color: C.eff }));

  const pc = x => x * 100, lim = r.gas_limit * 100;
  const gm = range ? cs.filter(cu => cu.p_gas_limit != null).map(cu => ({ x: cu.p_gas_limit, y: lim, color: tempColor(cs.indexOf(cu), N), r: 3.6 }))
    : (T0.p_gas_limit != null ? [{ x: T0.p_gas_limit, y: lim, color: C.ink, r: 4.5, label: `${fmt(lim)}% газа при ${fmt(T0.p_gas_limit)} атм` }] : []);
  $('#pvt-gas-title').innerHTML = `Свободный газ в потоке <small>вода ${fmt(c.fw)}%, газовый фактор ${fmt(s.rp_eff)}${comp ? ' (в пласте ' + fmt(r.comp.rp0) + ')' : ''}</small>`;
  Chart.draw($('#ch-pvt-gas'), Object.assign({}, common, one, { series: ser('gas', GASC, { f: pc, unit: '%' }), yMin: 0, yMax: 100,
    yLabel: 'Доля газа, %', yUnit: '%', markers: gm,
    hlines: [{ y: lim, color: PAL.warn, label: 'предел для ЭЦН' }].concat(r.gas_lock ? [{ y: r.gas_lock * 100, color: PAL.bad, label: 'срыв подачи' }] : []) }));
  renderMsgs($('#msg-pvt'), r.messages);
}

/* ---------- вкладка 1 ---------- */
function renderNatural() {
  const r = state.res.natural;
  if (!r) return;
  const b = state.base.natural, op = r.op;
  let h = '';
  if (op) h += kpi('Дебит жидкости', op.q_liq, 'м³/сут', 1, { cls: 'lead', base: bop('natural', 'q_liq'), good: 'up' });
  else h += '<div class="kpi stopped"><div class="k-label">Состояние</div><div class="k-val">Не фонтанирует</div><div class="k-delta"></div></div>';
  h += kpi('Дебит нефти', op ? op.q_oil : null, 'м³/сут', 1, { base: bop('natural', 'q_oil'), good: 'up' });
  h += kpi('Забойное давление', op ? op.p_wf : null, 'атм', 0, { base: bop('natural', 'p_wf') });
  h += kpi('Депрессия', op ? op.drawdown : null, 'атм', 0, { base: bop('natural', 'drawdown') });
  h += kpi('Потенциал (AOF)', r.q_aof, 'м³/сут', 0, { base: b ? b.q_aof : null, title: 'Дебит при нулевом забойном давлении' });
  h += kpi('Доля от потенциала', op ? op.q_rel * 100 : null, '%', 0, {});
  h += kpi('Давление насыщения', r.pb, 'атм', 0, { base: b ? b.pb : null });
  $('#kpi-natural').innerHTML = h;

  const cu = r.curves, s = [];
  if (b) {
    s.push({ name: 'база', color: C.base, dash: '6 4', width: 1.8, x: b.curves.ipr_full.q, y: b.curves.ipr_full.p, hover: false });
    s.push({ name: 'база', legend: false, color: C.base, dash: '6 4', width: 1.8, x: b.curves.q, y: b.curves.vlp, hover: false });
  }
  s.push({ name: 'кривая притока', color: C.ipr, x: cu.ipr_full.q, y: cu.ipr_full.p });
  s.push({ name: 'кривая оттока', color: C.vlp, x: cu.q, y: cu.vlp });
  layoutMode();
  const pMax = Math.max(r.case.p_res, b ? b.case.p_res : 0);
  const vMax = Math.max(...cu.vlp.filter(v => v != null));
  Chart.draw($('#ch-nat-nodal'), {
    height: CH(), series: s,
    xMin: 0, xMax: Math.max(r.q_aof, b ? b.q_aof : 0) * 1.04, yMin: 0, yMax: Math.max(pMax * 1.1, Math.min(vMax * 1.05, pMax * 1.5)),
    xLabel: 'Дебит жидкости, м³/сут', yLabel: 'Забойное давление, атм', xName: 'Q', xUnit: 'м³/сут', yUnit: 'атм',
    hlines: [{ y: r.pb, color: PAL.ink3, label: 'давление насыщения' }],
    markers: r.points.map(p => ({ x: p.q, y: p.p_wf, color: C.ink, hollow: !p.stable, pulse: p.stable, drop: p.stable, note: p.stable ? `${fmt(p.q, 1)} м³/сут · ${fmt(p.p_wf)} атм` : '',
      label: p.stable ? 'рабочая точка' : 'неустойчивая точка' })).concat(kneeMarker(r)),
  });
  profileChart($('#ch-nat-prof'), r, b, {});
  const pg = $('#ch-nat-gas');
  if (r.profile) {
    const ss = [];
    if (b && b.profile) ss.push({ name: 'база', color: C.base, dash: '6 4', width: 1.8, x: b.profile.gas.map(v => v * 100), y: b.profile.h, hover: false });
    ss.push({ name: 'доля газа в потоке', color: PAL.ink2, x: r.profile.gas.map(v => v * 100), y: r.profile.h, unit: '%' });
    pg.className = 'ch';
    Chart.draw(pg, { height: CH(), series: ss, invertY: true, hover: 'y', xMin: 0, xMax: 100, yMin: 0, yMax: r.case.h_perf * 1.06,
      xLabel: 'Объемная доля газа, %', yLabel: 'Глубина, м', yName: 'Глубина', yUnit: 'м' });
  } else { pg.className = 'ch placeholder'; pg.textContent = 'Скважина не работает, профиля нет.'; }
  renderMsgs($('#msg-natural'), r.messages);
}

/* излом IPR обводненной скважины: дальше кривая Вогеля продолжается прямой */
function kneeMarker(r) {
  const k = r.ipr_knee;
  return k ? [{ x: k.q, y: k.p, color: C.ipr, hollow: true, r: 4.5, label: 'излом IPR (метод Брауна)' }] : [];
}

function profileChart(host, r, b, extra) {
  if (!r.profile) { host.className = 'ch placeholder'; host.textContent = 'Скважина не работает, профиля нет.'; return; }
  host.className = 'ch';
  const ss = [], hp = r.case.h_perf, pres = r.case.p_res, pwf = r.op.p_wf;
  if (b && b.profile) ss.push({ name: 'база', color: C.base, dash: '6 4', width: 1.8, x: b.profile.p, y: b.profile.h, hover: false });
  const nt = r.profile.n_tub;
  if (nt) {
    ss.push({ name: 'НКТ', color: C.ink, x: r.profile.p.slice(0, nt), y: r.profile.h.slice(0, nt), unit: 'атм' });
    ss.push({ name: 'насос', color: C.pump, width: 4, x: [r.profile.p_int, r.profile.p_dis], y: [r.profile.h_pump, r.profile.h_pump], hover: false });
    ss.push({ name: 'под насосом', color: PAL.mid, x: r.profile.p.slice(nt), y: r.profile.h.slice(nt), unit: 'атм' });
  } else ss.push({ name: 'давление в НКТ', color: C.ink, x: r.profile.p, y: r.profile.h, unit: 'атм' });
  // штуцер: на устье (глубина 0) от давления перед штуцером до линейного
  const wh = r.wellhead, chk = wh && wh.choke && wh.p_wh > wh.p_line;
  if (chk) ss.push({ name: `штуцер: ${fmt(wh.p_wh)} → ${fmt(wh.p_line)} атм`, color: CHK, width: 4, x: [wh.p_line, wh.p_wh], y: [0, 0], hover: false, clip: false });
  const an = r.profile.annulus;
  if (an) ss.push({ name: 'затруб', color: PAL.ann, dash: '5 4', width: 1.8, x: an.p, y: an.h, unit: 'атм' });
  // депрессия: от забойного давления до пластового на глубине перфорации
  ss.push({ name: 'депрессия', color: C.ipr, width: 4, x: [pwf, pres], y: [hp, hp], hover: false });
  const pm = Math.max(pres, ...r.profile.p, b && b.profile ? Math.max(...b.profile.p) : 0);
  const mk = [{ x: pres, y: hp, color: C.ipr, r: 5.5, note: `Pпл ${fmt(pres)}` }];
  mk.push({ x: pwf, y: hp, color: C.ink, r: 4.5, note: (pres - pwf) / (pm * 1.08) > 0.24 ? `Pзаб ${fmt(pwf)}` : null });
  if (nt) mk.push({ x: r.profile.p_int, y: r.profile.h_pump, color: C.pump, r: 4, note: `Pпр ${fmt(r.profile.p_int)}`, noteColor: C.pump });
  if (chk) mk.push({ x: wh.p_line, y: 0, color: CHK, r: 4 });
  if (an) mk.push({ x: an.p[0], y: 0, color: PAL.ann, r: 4, note: `Pзатр ${fmt(an.p[0])}` });
  const cfg = Object.assign({
    height: CH(), series: ss, invertY: true, hover: 'y', xMin: 0, xMax: pm * 1.08, yMin: 0, yMax: hp * 1.06,
    xLabel: 'Давление, атм', yLabel: 'Глубина, м', yName: 'Глубина', yUnit: 'м',
    vlines: [{ x: r.pb, color: PAL.ink3, label: 'Pнас' }],
  }, extra);
  cfg.markers = mk.concat(extra.markers || []);
  Chart.draw(host, cfg);
}

/* ---------- вкладка «Сепарация»: газ на приеме насоса ---------- */
const TO_ANN = PAL.sepAnn, TO_GS = PAL.sepGs, TO_PUMP = PAL.sepPump;
function normSepV() {
  const v = state.sepV;
  if (v.nat !== 'pkv') v.nat = 'cont';
  if (!['q', 'g', 'f'].includes(v.gsx)) v.gsx = 'q';
  v.pkv = Math.max(5, Math.min(95, Math.round(Number(v.pkv) || 20)));
}
const sepPkv = () => state.sepV.nat === 'pkv' ? state.sepV.pkv / 100 : null;
function setSepV(patch, recalcNeeded) {
  Object.assign(state.sepV, patch);
  normSepV();
  save();
  if (recalcNeeded) { state.dirty.sep = true; recalc(); } else render('sep');
}
function renderSep() {
  const r = state.res.sep;
  if (!r) return;
  const b = state.base.sep, op = r.op, cd = r.cond, c = r.case, bal = r.balance, gs = r.gassep, V = state.sepV;
  const pc = v => v * 100, B = k => (b ? b.op[k] : null), pcB = k => (B(k) != null ? B(k) * 100 : null);
  const hasGas = bal.free > 1e-6;
  let h = kpi('Газ в затруб', hasGas ? pc(op.k_tot) : null, '%', 0, { cls: 'lead', base: hasGas ? pcB('k_tot') : null, good: 'up',
    sub: hasGas ? `${fmt(bal.ann_nat + bal.ann_gs)} м³/сут` : 'свободного газа нет', title: 'Общий коэффициент сепарации: доля свободного газа, которая не попадает в насос' });
  h += kpi('Естественная', hasGas ? pc(op.k_nat) : null, '%', 0, { base: hasGas ? pcB('k_nat') : null, good: 'up', cls: op.k_nat_user ? 'warn' : '', sub: op.k_nat_user ? `задано, модель ${fmt(pc(op.k_nat_calc))}%` : c.nat_model === 1 ? 'механистич.' : 'упрощенная',
    title: 'Коэффициент естественной сепарации: доля свободного газа, уходящая в затруб без газосепаратора' });
  const gsOn = (c.gas_sep > 0 || op.k_gs_user) && hasGas;
  h += kpi('Газосепаратор', gsOn ? pc(op.k_gs) : null, '%', 0, { base: gsOn ? pcB('k_gs') : null, good: 'up', cls: op.k_gs_user ? 'warn' : '', sub: op.k_gs_user ? 'задано вручную' : c.gas_sep > 0 ? gs.name : 'не установлен',
    title: 'Коэффициент сепарации газосепаратора: доля газа, дошедшего до него, которую он сбрасывает в затруб' });
  h += kpi('Газ в потоке', pc(op.gas_before), '%', 0, { base: pcB('gas_before'), sub: 'до сепарации', title: 'Объемная доля свободного газа в потоке на приеме до сепарации' });
  h += kpi('Газ в насос', pc(op.gas_pump), '%', 0, { base: pcB('gas_pump'), good: 'down', cls: op.gas_pump > r.gas_limit ? 'bad' : op.gas_pump > 0.1 ? 'warn' : '',
    sub: `предел ${fmt(pc(r.gas_limit))}%`, title: 'Объемная доля свободного газа в насосе после сепарации; предел зависит от типа насоса по работе с газом' });
  h += kpi('Свободный газ', bal.free, 'м³/сут', 0, { base: b ? b.balance.free : null, sub: 'в ст. условиях', title: `Свободный газ на приеме, приведенный к стандартным условиям. Еще ${fmt(bal.dissolved)} м³/сут растворено в нефти` });
  h += kpi('Жидкость', op.vsl, 'м/с', 2, { base: B('vsl'), sub: 'в зазоре', title: 'Приведенная скорость жидкости в зазоре между колонной и корпусом насоса' });
  h += kpi('Всплытие газа', op.v_inf, 'м/с', 2, { base: B('v_inf'), sub: r.pattern, title: 'Скорость всплытия пузырьков в жидкости; подпись: режим потока в зазоре по карте Беггса-Брилла' });
  h += kpi('P на приеме', cd.p_int, 'атм', 0, { base: b ? b.cond.p_int : null, sub: cd.p_int_user ? 'задано' : cd.from_well ? 'из скважины' : 'по умолчанию', title: 'Давление на приеме' });
  h += kpi('Дебит жидкости', cd.q, 'м³/сут', 1, { base: b ? b.cond.q : null, sub: cd.q_user ? 'задан' : cd.from_well ? 'из скважины' : 'по умолчанию' });
  $('#kpi-sep').innerHTML = h;
  $('#kpi-sep').classList.add('k10');
  const manual = cd.p_int_user || cd.t_int_user || cd.q_user;
  $('#sep-cond').innerHTML = !manual && cd.from_well ? 'как в рабочей точке скважины' : manual ? 'заданы вручную' : 'по умолчанию: скважина с этим насосом не работает';
  $('#sep-link').classList.toggle('hidden', !manual);
  $('#sep-geom').textContent = `${r.geom.pump}, корпус ${fmt(r.geom.d_intake)} мм, в колонне ${fmt(r.geom.d_cas)} мм: зазор ${fmt(r.tracks.gap, 1)} мм`;
  layoutMode();

  /* 1. баланс газа */
  const share = v => bal.free > 0 ? v / bal.free * 100 : 0;
  const part = (v, color, name) => v > 0 ? `<i style="flex:${v};background:${color}" title="${name}: ${fmt(v)} м³/сут"></i>` : '';
  const row = (color, name, v) => `<li><i style="background:${color}"></i><span>${name}</span><b>${fmt(v)} м³/сут</b><em>${fmt(share(v))}%</em></li>`;
  const step = (v, cap, cls) => `<div class="bal-step ${cls || ''}"><b>${fmt(pc(v))}%</b><span>${cap}</span></div>`;
  $('#sep-balance').innerHTML = `
    <div class="bal-row"><span>Весь газ на приеме</span><b>${fmt(bal.total)} м³/сут</b></div>
    <div class="bal-bar thin">${part(bal.dissolved, PAL.oilSoft, 'растворен в нефти')}${part(bal.free, GASC, 'свободный')}</div>
    <div class="bal-note">ст. условия: растворен в нефти ${fmt(bal.dissolved)}, свободный ${fmt(bal.free)}</div>
    <div class="bal-row"><span>Куда уходит свободный газ</span><small title="Доля от расхода свободного газа на приеме, расходы в стандартных условиях">% свободного</small></div>
    <div class="bal-bar">${hasGas ? part(bal.ann_nat, TO_ANN, 'в затруб сам') + part(bal.ann_gs, TO_GS, 'в затруб через газосепаратор') + part(bal.pump, TO_PUMP, 'в насос') : '<i style="flex:1;background:var(--soft-2)"></i>'}</div>
    <ul class="bal-legend">${row(TO_ANN, 'в затруб сам', bal.ann_nat)}${row(TO_GS, 'в затруб через газосепаратор', bal.ann_gs)}${row(TO_PUMP, 'в насос', bal.pump)}</ul>
    <div class="bal-chain">${step(op.gas_before, 'до сепарации')}<span class="bal-arrow">→</span>${step(op.gas_nat, 'после естественной')}<span class="bal-arrow">→</span>${step(op.gas_pump, 'в насосе', op.gas_pump > r.gas_limit ? 'bad' : '')}</div>
    <div class="bal-note" title="Объемная доля свободного газа в смеси (газ и жидкость) при давлении и температуре приема. Это не доля от свободного газа: проценты в строках выше считаются от расхода свободного газа, здесь от объема смеси">объемная доля газа в смеси, условия приема</div>`;

  /* 2. естественная сепарация от дебита */
  const q = r.q, xMax = Math.max(r.q_top, b ? b.q_top : 0), pk = r.pkv, pkvMode = V.nat === 'pkv' && pk;
  $$('#sep-nat button').forEach(x => x.classList.toggle('on', x.dataset.v === V.nat));
  $('#sep-pkv-box').classList.toggle('hidden', V.nat !== 'pkv');
  if (document.activeElement !== $('#sep-pkv')) $('#sep-pkv').value = V.pkv;
  let s = [];
  const nat = $('#ch-s-nat'), gsh = $('#ch-s-gs');
  const noGas = 'Свободного газа на приеме нет: давление выше давления насыщения. Снизьте давление на приеме, чтобы увидеть сепарацию.';
  for (const e of [nat, gsh]) { e.className = hasGas ? 'ch' : 'ch placeholder'; if (!hasGas) e.textContent = noGas; }
  if (!hasGas) { /* графики сепарации строить не для чего */ } else if (pkvMode) {
    s.push({ name: 'насос работает постоянно', color: C.base, width: 2, x: q, y: r.curves.k_mech.map(pc), unit: '%' });
    s.push({ name: `ПКВ: в среднем за цикл`, color: TO_ANN, dash: '6 4', width: 1.8, x: q, y: pk.k_avg.map(pc), unit: '%' });
    s.push({ name: `ПКВ: пока насос работает`, color: TO_ANN, x: q, y: pk.k_work.map(pc), unit: '%' });
    Chart.draw(nat, { height: CH(300), series: s, xMin: 0, xMax: r.q_top, yMin: 0, yMax: 105, xLabel: 'Приток из пласта, м³/сут', yLabel: 'В затруб, % свободного газа',
      xName: 'Q', xUnit: 'м³/сут', yUnit: '%', vlines: pk.q_cut ? [{ x: pk.q_cut, color: HOT, label: 'газ уносит в насос' }] : [] });
  } else {
    const main = c.nat_model === 1 ? 'k_mech' : 'k_simple', other = c.nat_model === 1 ? 'k_simple' : 'k_mech';
    if (b) s.push({ name: 'база', color: C.base, dash: '6 4', width: 1.8, x: b.q, y: b.curves.k_nat.map(pc), hover: false });
    r.casings.forEach((cs, i) => s.push({ name: `колонна ${fmt(cs.d)} мм`, color: FAM_COLORS[[4, 5, 7][i % 3]], width: 1.5, opacity: 0.85, x: q, y: cs.k.map(pc), unit: '%' }));
    s.push({ name: c.nat_model === 1 ? 'упрощенная модель' : 'механистическая модель', color: TO_ANN, dash: '2 5', width: 1.8, x: q, y: r.curves[other].map(pc), unit: '%' });
    s.push({ name: `колонна ${fmt(r.geom.d_cas)} мм, ${c.nat_model === 1 ? 'механистическая' : 'упрощенная'}`, color: TO_ANN, x: q, y: r.curves[main].map(pc), unit: '%' });
    Chart.draw(nat, { height: CH(300), series: s, xMin: 0, xMax, yMin: 0, yMax: 105, xLabel: 'Дебит жидкости на поверхности, м³/сут', yLabel: 'В затруб, % свободного газа',
      xName: 'Q', xUnit: 'м³/сут', yUnit: '%', hlines: op.k_nat_user ? [{ y: pc(op.k_nat), color: C.ink, label: 'задано вручную' }] : [],
      markers: [{ x: op.q, y: pc(op.k_nat), color: C.ink, pulse: true, label: `${op.k_nat_user ? 'задано' : 'сейчас'} ${fmt(pc(op.k_nat))}%` }] });
  }

  /* 3. траектории пузырьков у приема */
  const tr = r.tracks, tk = $('#ch-s-track');
  if (tr.limit.x.length) {
    s = [{ name: 'граница зоны поворота потока', color: PAL.ink3, dash: '5 4', width: 1.4, x: [0, tr.gap], y: [0, tr.h] }];
    tr.escaped.forEach((t, i) => s.push({ name: 'уходит в затруб', legend: i === 0, color: TO_ANN, width: 1.6, x: t.x, y: t.y }));
    tr.captured.forEach((t, i) => s.push({ name: 'попадает в насос', legend: i === 0, color: TO_PUMP, width: 1.6, x: t.x, y: t.y }));
    s.push({ name: 'предельная траектория', color: C.ink, width: 2.6, x: tr.limit.x, y: tr.limit.y });
    tk.className = 'ch';
    // как в VBA: ниже зоны поворота пузырьки всплывают вертикально (от -0,2·h), уходящие в затруб видны и выше приема (до 1,2·h)
    Chart.draw(tk, { height: CH(300), series: s, hover: false, xMin: 0, xMax: tr.gap, yMin: -tr.h * 0.2, yMax: tr.h * 1.25, xLabel: 'Расстояние от корпуса насоса до колонны, мм', yLabel: 'Высота над низом приема, см',
      bands: [{ x0: 0, x1: tr.ri, color: TO_PUMP, label: 'в насос' }, { x0: tr.ri, x1: tr.gap, color: TO_ANN, label: 'в затруб' }],
      hlines: [{ y: tr.h, color: PAL.ink3, label: 'верх приема' }, { y: 0, color: PAL.ink3, label: 'низ приема' }],
      markers: [{ x: tr.ri, y: tr.hi != null ? tr.hi : tr.h * tr.ri / tr.gap, color: C.ink, r: 4, label: `в затруб ${fmt(pc(op.k_mech))}%` }] });
  } else { tk.className = 'ch placeholder'; tk.textContent = 'Свободного газа на приеме нет: траектории строить не для чего.'; }

  /* 4. характеристика газосепаратора */
  $$('#sep-gsx button').forEach(x => x.classList.toggle('on', x.dataset.v === V.gsx));
  $('#sep-gs-title').innerHTML = `Газосепаратор ${gs.name} <small>${gs.installed ? 'по стендовым испытаниям' : 'не установлен, для примера'}</small>`;
  const fi = gs.freqs.findIndex(f => Math.abs(f - c.freq) < 0.05);
  const fam = (xs, ks) => gs.freqs.map((f, i) => ({ name: `${fmt(f, f % 1 ? 1 : 0)} Гц`, color: i === fi ? C.pump : FAM_COLORS[[1, 4, 6, 7][i % 4]], width: i === fi ? 2.8 : 1.5, opacity: i === fi ? 1 : 0.8, x: xs, y: ks[i].map(pc), unit: '%' }))
    .sort((a, b2) => a.width - b2.width);
  const gsCfg = V.gsx === 'q'
    ? { series: fam(gs.by_q.x, gs.by_q.k), xMax: gs.by_q.x[gs.by_q.x.length - 1], xLabel: `Дебит жидкости, м³/сут (газа на входе ${fmt(pc(gs.g_in))}%)`, xName: 'Q', xUnit: 'м³/сут', rng: gs.range.q, xo: op.q }
    : V.gsx === 'g'
      ? { series: fam(gs.by_g.x, gs.by_g.k), xMax: 90, xLabel: `Газ на входе в газосепаратор, % (дебит ${fmt(op.q)} м³/сут)`, xName: 'Газ', xUnit: '%', rng: gs.range.g, xo: pc(gs.g_in) }
      : { series: [{ name: 'коэффициент сепарации', color: C.pump, x: gs.by_f.x, y: gs.by_f.k.map(pc), unit: '%' }], xMin: 30, xMax: 70, xLabel: `Частота, Гц (дебит ${fmt(op.q)} м³/сут, газа ${fmt(pc(gs.g_in))}%)`, xName: 'F', xUnit: 'Гц', rng: gs.range.f, xo: c.freq };
  if (hasGas) Chart.draw(gsh, { height: CH(300), series: gsCfg.series, xMin: gsCfg.xMin || 0, xMax: gsCfg.xMax, yMin: 0, yMax: 105, xLabel: gsCfg.xLabel, yLabel: 'Сбрасывает в затруб, %',
    xName: gsCfg.xName, xUnit: gsCfg.xUnit, yUnit: '%', bands: [{ x0: gsCfg.rng[0], x1: gsCfg.rng[1], color: C.pump, label: 'область испытаний' }],
    hlines: op.k_gs_user ? [{ y: pc(op.k_gs), color: C.ink, label: `задано вручную ${fmt(pc(op.k_gs))}%` }] : [],
    markers: [{ x: gsCfg.xo, y: pc(gs.k_op), color: C.ink, hollow: !gs.installed, pulse: gs.installed, label: `${gs.installed ? 'сейчас' : 'было бы'} ${fmt(pc(gs.k_op))}%` }] });

  /* 5. сравнение типов газосепараторов */
  $('#sep-rank').innerHTML = hasGas ? r.rank.map(x => `<button type="button" class="rk${x.id === c.gas_sep ? ' on' : ''}${x.in_range ? '' : ' out'}" data-id="${x.id}"
      title="${x.in_range ? 'Режим внутри области стендовых испытаний' : 'Режим вне области стендовых испытаний: значение получено продолжением характеристики'}">
      <span class="rk-name">${x.name}</span><span class="rk-bar"><i style="width:${pc(x.k).toFixed(1)}%"></i></span><span class="rk-val">${fmt(pc(x.k))}%</span></button>`).join('')
    : '<div class="ch placeholder">Свободного газа на приеме нет.</div>';
  for (const e of $$('#sep-rank .rk')) e.addEventListener('click', () => setParam('gas_sep', Number(e.dataset.id) === state.case.gas_sep ? 0 : Number(e.dataset.id)));
  $('#sep-rank-note').textContent = hasGas ? `газа на входе ${fmt(pc(gs.g_in))}%, дебит ${fmt(op.q)} м³/сут, ${fmt(c.freq, c.freq % 1 ? 1 : 0)} Гц` : '';

  /* 6. газ в насосе от дебита */
  s = [];
  if (b) s.push({ name: 'база', color: C.base, dash: '6 4', width: 1.8, x: b.q, y: b.curves.gas_pump.map(pc), hover: false });
  s.push({ name: 'в потоке, до сепарации', color: GASC, dash: '6 4', width: 1.8, x: q, y: r.curves.gas_before.map(pc), unit: '%' });
  s.push({ name: 'после естественной сепарации', color: TO_ANN, width: c.gas_sep > 0 ? 1.8 : 2.6, x: q, y: r.curves.gas_nat.map(pc), unit: '%' });
  if (c.gas_sep > 0) s.push({ name: 'в насосе, с газосепаратором', color: TO_PUMP, x: q, y: r.curves.gas_pump.map(pc), unit: '%' });
  const gTop = Math.min(100, Math.max(40, Math.ceil(Math.max(...r.curves.gas_before, r.gas_limit) * 100 / 10) * 10 + 10));
  Chart.draw($('#ch-s-gas'), { height: CH(300), series: s, xMin: 0, xMax, yMin: 0, yMax: gTop, xLabel: 'Дебит жидкости на поверхности, м³/сут', yLabel: 'Доля газа по объему, %',
    xName: 'Q', xUnit: 'м³/сут', yUnit: '%', hlines: [{ y: pc(r.gas_limit), color: PAL.warn, label: 'предел для насоса' }],
    markers: [{ x: op.q, y: pc(op.gas_pump), color: C.ink, pulse: true, label: `в насосе ${fmt(pc(op.gas_pump))}%` }] });
  renderMsgs($('#msg-sep'), r.messages);
}

/* ---------- вкладка «Анализ ЭЦН»: насос отдельно от скважины ---------- */
const HOT = PAL.bad;
function renderBench() {
  const r = state.res.bench;
  if (!r) return;
  const b = state.base.bench, op = r.op, cd = r.cond, c = r.case, B = k => (b ? b.op[k] : null), pcB = k => (B(k) != null ? B(k) * 100 : null);
  const zoneCls = op.zone === 'ok' ? '' : 'warn';
  const lk = op.locked;
  let h = kpi('Перепад', op.dp, 'атм', 1, { cls: 'lead' + (op.dp < 0 ? ' bad' : ''), base: B('dp'), good: 'up',
    sub: lk ? 'срыв подачи' : r.nogas ? `${fmt(op.dp_nogas)} без газа` : 'поправка на газ выключена', title: 'Перепад давления: на выкиде минус на приеме' });
  h += kpi('P на приеме', op.p_int, 'атм', 0, { base: B('p_int'), sub: cd.p_int_user ? 'задано' : cd.from_well ? 'из скважины' : 'по умолчанию', title: 'Давление на приеме' });
  h += kpi('P на выкиде', lk ? null : op.p_dis, 'атм', 0, { base: lk ? null : B('p_dis'), sub: `дебит ${fmt(op.q, 1)} м³/сут`, title: 'Давление на выкиде' });
  h += kpi('T на приеме', op.t_int, '°C', 0, { base: B('t_int'), sub: cd.t_int_user ? 'задано' : 'по геотерме', title: 'Температура на приеме' });
  h += kpi('T на выкиде', lk ? null : op.t_dis, '°C', 0, { base: lk ? null : B('t_dis'), cls: op.hot && !lk ? 'warn' : '', sub: lk ? '' : `нагрев +${fmt(op.heat, 1)} °C`, title: 'Температура на выкиде' });
  h += kpi('Газ на приеме', op.gas_int * 100, '%', 0, { base: pcB('gas_int'), good: 'down', cls: op.gas_int > r.gas_limit ? 'bad' : op.gas_int > 0.1 ? 'warn' : '',
    sub: `до сепарации ${fmt(op.gas_before * 100)}%`, title: 'Объемная доля свободного газа в смеси при давлении и температуре приема: в насосе после сепарации и в потоке до нее' });
  h += kpi('Подача смеси', op.q_mix_int, 'м³/сут', 0, { base: B('q_mix_int'), cls: zoneCls, sub: lk ? 'на приеме' : `${fmt(op.q_mix_dis)} на выкиде`, title: 'Объемный расход смеси в условиях приема' });
  h += kpi('Напор', lk ? null : op.head, 'м', 0, { base: lk ? null : B('head'), cls: lk || op.head < 0 ? 'bad' : '', sub: lk ? 'срыв подачи' : `${fmt(op.head_stage, 2)} м на ступень` });
  h += kpi('КПД насоса', op.eff * 100, '%', 0, { base: pcB('eff'), good: 'up', sub: `${fmt(Math.max(...r.water.eff) * 100)}% по паспорту` });
  h += kpi('Мощность', op.power_kw, 'кВт', 1, { base: B('power_kw'), good: 'down', sub: `${fmt(op.power_fluid_kw, 1)} кВт полезная`, title: 'Мощность на валу насоса' });
  $('#kpi-bench').innerHTML = h;
  $('#kpi-bench').classList.add('k10');
  const manual = cd.p_int_user || cd.t_int_user || cd.q_user || cd.sep_user;
  $('#bench-cond').innerHTML = cd.linked ? 'как в рабочей точке скважины' : manual ? 'заданы вручную' : 'по умолчанию: скважина с этим насосом не работает';
  $('#bench-link').classList.toggle('hidden', !manual);
  $('#bench-model').textContent = `${r.passport.name}, ${fmt(c.stages)} ступеней, ${fmt(c.freq, 1)} Гц · по газу: ${r.gas_model.toLowerCase()}`;
  layoutMode();

  const q = r.q, xMax = Math.max(r.q_top, b ? b.q_top : 0);
  const opName = cd.linked ? 'режим скважины' : 'расчетная точка';
  const zone = (r.zone.q_min != null && r.zone.q_max != null) ? [{ x0: r.zone.q_min, x1: r.zone.q_max, color: C.pump, label: 'рабочая зона' }] : [];
  const common = { height: CH(300), xMin: 0, xMax, xLabel: 'Дебит жидкости на поверхности, м³/сут', xName: 'Q', xUnit: 'м³/сут', bands: zone };
  const baseS = (y, o = {}) => b ? [Object.assign({ name: 'база', color: C.base, dash: '6 4', width: 1.8, x: b.q, y, hover: false }, o)] : [];

  /* 1. перепад давления от подачи */
  const dpTop = Math.max(...r.water.dp, ...r.mix.dp, ...(r.nogas ? r.nogas.dp : [0]), ...(b ? b.mix.dp : [0]));
  let s = baseS(b ? b.mix.dp : null);
  s.push({ name: 'на воде, паспорт', color: C.ipr, dash: '2 5', width: 1.8, x: r.water.q, y: r.water.dp, unit: 'атм' });
  if (r.nogas) s.push({ name: 'смесь без поправки на газ', color: C.vlp, dash: '7 5', width: 1.8, x: q, y: r.nogas.dp, unit: 'атм' });
  s.push({ name: 'смесь', color: C.pump, x: q, y: r.mix.dp, unit: 'атм' });
  Chart.draw($('#ch-b-dp'), Object.assign({}, common, { series: s, yMin: Math.min(0, Math.max(-0.16 * dpTop, Math.min(...r.mix.dp))), yMax: dpTop * 1.1,
    yLabel: 'Перепад давления, атм', yUnit: 'атм', hlines: [{ y: 0, color: PAL.ink3 }],
    markers: [{ x: op.q, y: op.dp, color: C.ink, pulse: true, label: lk ? `${opName}: срыв подачи` : `${opName}: ${fmt(op.dp)} атм` }] }));

  /* 2. давление и газ по ступеням */
  const nd = op.nodes, bn = b ? b.op.nodes : null, pTop = Math.max(...nd.p, ...(bn ? bn.p : [0]), op.p_int);
  const gTop = Math.max(5, Math.ceil(Math.max(...nd.gas, ...(bn ? bn.gas : [0])) * 100 / 5) * 5 + 5);
  s = bn ? [{ name: 'база', color: C.base, dash: '6 4', width: 1.8, x: bn.stage, y: bn.p, hover: false }] : [];
  s.push({ name: 'давление', color: C.pump, x: nd.stage, y: nd.p, unit: 'атм' });
  s.push({ name: 'доля газа (правая ось)', color: GASC, dash: '6 4', width: 1.8, x: nd.stage, y: nd.gas.map(v => v * 100), unit: '%', axis: 'y2' });
  const last = nd.stage.length - 1;
  Chart.draw($('#ch-b-st'), { height: CH(300), series: s, yColor: C.pump, xMin: 0, xMax: Math.max(c.stages, bn ? bn.stage[bn.stage.length - 1] : 0), yMin: Math.min(0, Math.floor(Math.min(...nd.p) / 10) * 10), yMax: pTop * 1.12,
    y2Min: 0, y2Max: gTop, xLabel: 'Номер ступени (от приема к выкиду)', yLabel: 'Давление, атм', y2Label: 'Доля газа, %', xName: 'Ступень', xUnit: '', yUnit: 'атм',
    markers: [{ x: 0, y: nd.p[0], color: C.pump, r: 4, note: `прием ${fmt(nd.p[0])}` }, { x: nd.stage[last], y: nd.p[last], color: lk ? HOT : C.pump, r: 4, note: lk ? 'давление упало до нуля' : `выкид ${fmt(nd.p[last])}`, noteColor: lk ? HOT : C.pump }] });

  /* 3. температура на выкиде от подачи */
  const tLo = Math.floor((op.t_int - 3) / 5) * 5, tHi = Math.ceil((r.t_cap + 2) / 5) * 5;
  s = baseS(b ? b.mix.t_dis : null);
  s.push({ name: 'на выкиде', color: HOT, x: q, y: r.mix.t_dis, unit: '°C' });
  Chart.draw($('#ch-b-t'), Object.assign({}, common, { series: s, yMin: tLo, yMax: tHi, yLabel: 'Температура, °C', yUnit: '°C',
    hlines: [{ y: op.t_int, color: C.ipr, label: 'на приеме' }],
    markers: [{ x: op.q, y: Math.min(op.t_dis, tHi), color: C.ink, r: 4.5, label: lk ? 'срыв подачи' : `нагрев +${fmt(op.heat, 1)} °C` }] }));

  /* 4. деградация напора по газу: все модели */
  s = [];
  r.degr.forEach((d, i) => {
    const cur = d.model === c.gas_model;
    s.push({ name: ['стандартный', 'газостаб. модуль', 'осевой модуль', 'модиф. ступени', `стенд Горидько, подача ${fmt(op.q_rel * 100)}%`][i], color: cur ? C.pump : FAM_COLORS[[0, 4, 6, 7, 8][i]],
      width: cur ? 3 : 1.6, opacity: cur ? 1 : 0.75, dash: d.model === 5 ? '6 4' : '', x: d.gas.map(v => v * 100), y: d.k });
  });
  const gi = op.gas_int * 100;
  // без поправки на газ множитель равен 1 при любой доле газа: это тоже линия на графике, и рабочая точка лежит на ней
  if (c.gas_model === 0) s.push({ name: 'без поправки', color: C.pump, width: 3, x: [0, 90], y: [1, 1] });
  Chart.draw($('#ch-b-degr'), { height: CH(300), series: s, xMin: 0, xMax: 90, yMin: -0.12, yMax: 1.12, xLabel: 'Доля свободного газа, %', yLabel: 'Множитель к напору ступени',
    xName: 'Газ', xUnit: '%', hlines: [{ y: 0, color: HOT, label: 'срыв подачи' }],
    vlines: gi > 0.5 ? [{ x: gi, color: PAL.ink3, label: `на приеме ${fmt(gi)}%` }] : [],
    markers: [{ x: gi, y: Math.max(op.k_int, -0.12), color: C.ink, r: 4.5, label: op.k_int > 0 ? `×${fmt(op.k_int, 2)}` : 'меньше нуля' }] });

  /* 5. КПД и мощность от подачи */
  const pc = v => v * 100, pwTop = Math.max(...r.mix.power_kw, ...r.water.power_kw) * 1.15 || 1;
  s = baseS(b ? b.mix.eff.map(pc) : null);
  s.push({ name: 'КПД на воде, паспорт', color: C.eff, dash: '2 5', width: 1.8, x: r.water.q, y: r.water.eff.map(pc), unit: '%' });
  // там, где насос не добавляет давление, модель мощность не считает: эти точки не рисуем
  const live = arr => arr.map((v, i) => r.mix.dp[i] > 0 ? v : null);
  s.push({ name: 'КПД на смеси', color: C.eff, x: q, y: live(r.mix.eff.map(pc)), unit: '%' });
  s.push({ name: 'мощность на валу', color: C.vlp, width: 1.8, x: q, y: live(r.mix.power_kw), unit: 'кВт', axis: 'y2' });
  Chart.draw($('#ch-b-eff'), Object.assign({}, common, { series: s, yColor: C.eff, y2Color: C.vlp, yMin: 0, yMax: Math.max(70, Math.ceil(Math.max(...r.water.eff) * 110 / 10) * 10), y2Min: 0, y2Max: pwTop,
    yLabel: 'КПД, %', y2Label: 'Мощность, кВт', yUnit: '%', markers: [{ x: op.q, y: op.eff * 100, color: C.ink, r: 4.5, label: `КПД ${fmt(op.eff * 100)}%` }] }));

  /* 6. напор ступени и поправка на газ вдоль насоса */
  const md = op.mids, bm = b ? b.op.mids : null, hTop = Math.max(...md.head, ...(bm ? bm.head : [0]), 0.5);
  s = bm ? [{ name: 'база', color: C.base, dash: '6 4', width: 1.8, x: bm.stage, y: bm.head, hover: false }] : [];
  s.push({ name: 'напор ступени', color: C.pump, x: md.stage, y: md.head, unit: 'м' });
  s.push({ name: 'множитель по газу (правая ось)', color: GASC, dash: '6 4', width: 1.8, x: md.stage, y: md.k.map(v => Math.max(v, -0.2)), axis: 'y2' });
  Chart.draw($('#ch-b-head'), { height: CH(300), series: s, yColor: C.pump, xMin: 0, xMax: c.stages, yMin: Math.min(0, Math.max(-0.25 * hTop, Math.min(...md.head))), yMax: hTop * 1.2, y2Min: -0.2, y2Max: 1.2,
    xLabel: 'Номер ступени (от приема к выкиду)', yLabel: 'Напор ступени, м', y2Label: 'Множитель по газу', xName: 'Ступень', xUnit: '', yUnit: 'м',
    hlines: [{ y: 0, color: PAL.ink3 }] });
  renderMsgs($('#msg-bench'), r.messages);
}

/* ---------- вкладка 2 ---------- */
function renderEsp() {
  const r = state.res.esp;
  if (!r) return;
  const b = state.base.esp, op = r.op, B = k => bop('esp', k);
  let h = '';
  if (op) h += kpi('Дебит жидкости', op.q_liq, 'м³/сут', 1, { cls: 'lead', base: B('q_liq'), good: 'up' });
  else h += '<div class="kpi stopped"><div class="k-label">Состояние</div><div class="k-val">Нет рабочей точки</div><div class="k-delta"></div></div>';
  h += kpi('Дебит нефти', op ? op.q_oil : null, 'м³/сут', 1, { base: B('q_oil'), good: 'up' });
  h += kpi('Забойное давление', op ? op.p_wf : null, 'атм', 0, { base: B('p_wf') });
  h += kpi('Давление на приеме', op ? op.p_int : null, 'атм', 0, { base: B('p_int') });
  const gp = op ? op.gas_pump * 100 : null;
  h += kpi('Газ на приеме', gp, '%', 0, { base: B('gas_pump') != null ? B('gas_pump') * 100 : null, good: 'down',
    cls: op ? (op.gas_pump > r.gas_limit ? 'bad' : op.gas_pump > 0.1 ? 'warn' : '') : '', title: 'Объемная доля свободного газа в насосе после сепарации' });
  h += kpi('Напор насоса', op ? op.head : null, 'м', 0, { base: B('head'), cls: op && op.head < 0 ? 'bad' : '', title: 'Минус: насос не добавляет давление, а отнимает' });
  h += kpi('КПД насоса', op ? op.eff * 100 : null, '%', 0, { base: B('eff') != null ? B('eff') * 100 : null, good: 'up' });
  h += kpi('Мощность', op ? op.power_el_kw : null, 'кВт', 1, { base: B('power_el_kw'), good: 'down', title: `Потребляемая, оценка: мощность на валу / ${META.motor_eff}` });
  h += kpi('Энергия на тонну нефти', op ? op.energy_kwh_t_oil : null, 'кВт·ч/т', 0, { base: B('energy_kwh_t_oil'), good: 'down' });
  h += kpi('Динамический уровень', op ? op.h_dyn : null, 'м', 0, { base: B('h_dyn'), sub: op ? (op.ann_model === 1 ? 'как в Unifloc VBA' : op.ann_model === 2 ? 'барботаж, кольцо' : `при Pзатр ${fmt(op.p_cas)} атм`) : '', title: 'Оценка: над уровнем газ под затрубным давлением, ниже до приема дегазированная нефть' });
  $('#kpi-esp').innerHTML = h;
  $('#kpi-esp').classList.add('k10');
  layoutMode();

  const cu = r.curves, s = [];
  if (b) {
    s.push({ name: 'база', color: C.base, dash: '6 4', width: 1.8, x: b.curves.ipr_full.q, y: b.curves.ipr_full.p, hover: false });
    s.push({ name: 'база', legend: false, color: C.base, dash: '6 4', width: 1.8, x: b.curves.q, y: b.curves.vlp, hover: false });
  }
  s.push({ name: 'кривая притока', color: C.ipr, x: cu.ipr_full.q, y: cu.ipr_full.p });
  s.push({ name: 'кривая оттока без насоса', color: C.vlp, dash: '2 5', width: 2, x: cu.q, y: cu.vlp_nat });
  s.push({ name: 'кривая оттока с ЭЦН', color: C.pump, x: cu.q, y: cu.vlp });
  const pMax = Math.max(r.case.p_res, b ? b.case.p_res : 0);
  const xMax = Math.max(r.q_aof, b ? b.q_aof : 0) * 1.04;
  Chart.draw($('#ch-esp-nodal'), {
    height: CH(), series: s, xMin: 0, xMax, yMin: 0, yMax: pMax * 1.12,
    xLabel: 'Дебит жидкости, м³/сут', yLabel: 'Забойное давление, атм', xName: 'Q', xUnit: 'м³/сут', yUnit: 'атм',
    hlines: [{ y: r.pb, color: PAL.ink3, label: 'давление насыщения' }],
    markers: r.points.map(p => ({ x: p.q, y: p.p_wf, color: C.ink, hollow: !p.stable, pulse: p.stable, drop: p.stable, note: p.stable ? `${fmt(p.q, 1)} м³/сут · ${fmt(p.p_wf)} атм` : '', label: p.stable ? 'рабочая точка' : 'неустойчивая точка' })).concat(kneeMarker(r)),
  });

  const fin = arr => arr.filter(v => v != null && isFinite(v));
  const dmax = Math.max(1, ...fin(cu.dp_pump), ...fin(cu.dp_req));
  // минус на этом графике: насос отнимает давление. Глубокий «хвост» в зоне срыва обрезаем, чтобы не сжимать остальное
  let dlow = Math.min(0, ...fin(cu.dp_req), Math.max(Math.min(0, ...fin(cu.dp_pump)), -0.45 * dmax), op ? op.dp_pump : 0);
  dlow = dlow < 0 ? dlow * 1.15 : 0;
  Chart.draw($('#ch-esp-dp'), {
    height: CH(), xMin: 0, xMax, yMin: dlow, yMax: dmax * 1.08,
    bands: r.gas_lock ? [{ x0: r.gas_lock.q_from, x1: xMax, color: PAL.bad, label: r.gas_lock.limit ? 'газа больше ' + fmt(r.gas_lock.limit * 100) + '%: срыв подачи' : 'срыв подачи по газу' }] : [],
    series: [
      { name: 'перепад на насосе', color: C.pump, x: cu.q, y: cu.dp_pump },
      { name: 'нужно для подъема до устья', color: C.vlp, x: cu.q, y: cu.dp_req },
    ],
    hlines: dlow < 0 ? [{ y: 0, color: PAL.ink, dash: '0', label: '' }] : [],
    xLabel: 'Дебит жидкости, м³/сут', yLabel: 'Перепад давления, атм', xName: 'Q', xUnit: 'м³/сут', yUnit: 'атм',
    markers: op ? [{ x: op.q_liq, y: op.dp_pump, color: C.ink, pulse: true, label: 'рабочая точка', note: `${op.dp_pump > 0 ? '+' : '−'}${fmt(Math.abs(op.dp_pump))} атм` }] : [],
  });

  // что идет через насос: жидкость на поверхности, она же в условиях приема, смесь с газом
  const ps = r.passport, byP = state.espQx === 'p';
  $$('#esp-qx button').forEach(x => x.classList.toggle('on', (x.dataset.v === 'p') === byP));
  if (byP) {
    /* те же расходы от забойного давления, вместе с кривой притока: зазор по горизонтали между притоком и смесью равен
       объему свободного газа и приросту объема нефти в условиях приема. Хвост ниже последней точки сетки дебитов: r.tail */
    const tl = r.tail || {}, has = cu.q.map((_, i) => i).filter(i => cu.q_mix[i] != null);   // точки сетки, где расчет прошел
    const cat = k => has.map(i => cu[k][i]).concat(tl[k] || []), pw = cat('ipr'), w = r.pwf_window;
    Chart.draw($('#ch-esp-q'), {
      height: CH(), hover: 'y', xMin: 0, xMax: Math.max(ps.q_max * 1.3, op ? op.q_mix_before * 1.12 : 0), yMin: 0, yMax: r.case.p_res * 1.04,
      bands: [{ x0: ps.q_opt_min, x1: ps.q_opt_max, color: C.pump, label: 'рабочая зона насоса' }],
      ybands: w ? [{ y0: w.p_lo, y1: w.p_hi, color: PAL.ink3, label: `область работы ЭЦН: ${fmt(w.p_lo)}...${fmt(w.p_hi)} атм` }] : [],
      series: [
        { name: 'кривая притока', color: C.ipr, x: cu.ipr_full.q, y: cu.ipr_full.p, unit: 'м³/сут' },
        { name: 'жидкость на приеме', color: C.base, dash: '6 4', width: 1.8, x: cat('q_liq_rc'), y: pw, unit: 'м³/сут' },
        { name: 'смесь с газом до сепарации', color: C.pump, dash: '2 5', width: 2, x: cat('q_mix_before'), y: pw, unit: 'м³/сут' },
        { name: 'смесь в насос', color: C.pump, x: cat('q_mix'), y: pw, unit: 'м³/сут' },
      ],
      xLabel: 'Дебит жидкости и расход в условиях приема, м³/сут', yLabel: 'Забойное давление, атм', yName: 'Pзаб', yUnit: 'атм', xUnit: 'м³/сут',
      markers: op ? [{ x: op.q_liq, y: op.p_wf, color: C.ipr, r: 4.5 },
        { x: op.q_mix, y: op.p_wf, color: C.ink, pulse: true, label: 'рабочая точка', note: `смесь ${fmt(op.q_mix)}` }] : [],
    });
  } else Chart.draw($('#ch-esp-q'), {
    height: CH(), xMin: 0, xMax, yMin: 0, yMax: Math.max(ps.q_max * 1.3, op ? op.q_mix_before * 1.12 : 0),
    ybands: [{ y0: ps.q_opt_min, y1: ps.q_opt_max, color: C.pump, label: 'рабочая зона насоса' }],
    hlines: [{ y: ps.q_max, color: PAL.bad, label: 'максимальная подача насоса' }],
    series: [
      { name: 'жидкость на поверхности', color: C.base, dash: '6 4', width: 1.8, x: cu.q, y: cu.q },
      { name: 'жидкость на приеме', color: C.ipr, width: 2, x: cu.q, y: cu.q_liq_rc },
      { name: 'смесь с газом до сепарации', color: C.pump, dash: '2 5', width: 2, x: cu.q, y: cu.q_mix_before },
      { name: 'смесь в насос', color: C.pump, x: cu.q, y: cu.q_mix },
    ],
    xLabel: 'Дебит жидкости на поверхности, м³/сут', yLabel: 'Расход в условиях приема, м³/сут', xName: 'Q', xUnit: 'м³/сут', yUnit: 'м³/сут',
    markers: op ? [{ x: op.q_liq, y: op.q_mix, color: C.ink, pulse: true, label: 'рабочая точка', note: `смесь ${fmt(op.q_mix)}` }] : [],
  });

  $('#passport-title').textContent = `Паспортная характеристика: ${ps.name}, ${r.case.stages} ст., ${fmt(r.case.freq, 1)} Гц`;
  const pser = [{ name: `напор при ${fmt(r.case.freq, 1)} Гц (вода)`, color: C.pump, x: ps.q, y: ps.head, unit: 'м' }];
  if (Math.abs(r.case.freq - 50) > 0.2) pser.push({ name: 'напор при 50 Гц', color: C.base, dash: '6 4', width: 1.8, x: ps.q50, y: ps.head50, unit: 'м' });
  pser.push({ name: 'КПД, %', color: C.eff, width: 1.8, axis: 'y2', x: ps.q, y: ps.eff.map(v => v * 100), unit: '%' });
  const mk = [];
  if (op) {
    // по мере роста давления в насосе газ растворяется и объем потока уменьшается:
    // первая ступень работает на подаче q_mix, последняя на q_mix_dis
    const qa = Math.min(op.q_mix_dis, op.q_mix), qb = Math.max(op.q_mix_dis, op.q_mix);
    const sx = [], sy = [];
    for (let i = 0; i <= 12; i++) { const q = qa + (qb - qa) * i / 12, hh = Chart.interp(ps.q, ps.head, q); if (hh != null) { sx.push(q); sy.push(hh); } }
    if (sx.length > 1) pser.push({ name: 'смесь по ступеням', color: C.ink, width: 6, opacity: 0.85, x: sx, y: sy, hover: false });
    mk.push({ x: op.q_mix_avg, y: op.head, color: C.ink, pulse: true, label: 'фактический напор' });
  }
  Chart.draw($('#ch-esp-pass'), {
    height: CH(), series: pser, y2Color: C.eff, markers: mk, xMin: 0,
    xMax: Math.max(ps.q_max, op ? Math.min(op.q_mix, ps.q_max * 1.4) : 0, Math.abs(r.case.freq - 50) > 0.2 ? ps.q50[ps.q50.length - 1] : 0) * 1.03,
    yMin: 0, y2Min: 0, y2Max: 100,
    bands: [{ x0: ps.q_opt_min, x1: ps.q_opt_max, color: C.pump, label: 'рабочая зона' }],
    xLabel: 'Подача через насос (в условиях приема), м³/сут', yLabel: 'Напор, м', y2Label: 'КПД, %', xName: 'Q', xUnit: 'м³/сут',
  });

  profileChart($('#ch-esp-prof'), r, b, {
    hlines: op ? [{ y: op.h_dyn, color: PAL.ink3, label: 'динамический уровень' }] : [],
  });
  renderMsgs($('#msg-esp'), r.messages);
}

/* ---------- вкладка: ПЭД и кабель ---------- */
function renderMotor() {
  const r = state.res.motor;
  if (!r) return;
  const b = state.base.motor, op = r.op, mt = r.motor, cd = r.cond, c = r.case, B = k => (b ? b.op[k] : null), pcB = k => (B(k) != null ? B(k) * 100 : null);
  const ldCls = (op.stall || op.load > 1.15) ? 'bad' : (op.load > 1 || op.load < 0.5) ? 'warn' : '';
  let h = kpi('Ток', op.i, 'А', 1, { cls: 'lead' + (op.i_rel > 1 ? ' bad' : ''), base: B('i'), good: 'down', sub: `номинальный ${fmt(mt.i_nom, 1)} А`, title: 'Линейный ток двигателя' });
  h += kpi('Загрузка', op.load * 100, '%', 0, { cls: ldCls, base: pcB('load'), sub: op.stall ? 'двигатель не тянет' : `момент ${fmt(op.m)} Н·м`, title: 'Момент на валу в долях номинального момента двигателя' });
  h += kpi('U на двигателе', op.u_motor, 'В', 0, { base: B('u_motor'), cls: Math.abs(op.u_dev) > 0.05 ? 'warn' : '', sub: `расчетное ${fmt(op.u_rated)} В`, title: 'Линейное напряжение на зажимах двигателя. Расчетное: номинальное, умноженное на частоту / 50' });
  h += kpi('U на устье', op.u_surf, 'В', 0, { base: B('u_surf'), sub: mt.us_user ? 'задано' : 'под двигатель', title: 'Линейное напряжение на выходе трансформатора' });
  h += kpi('Потери в кабеле', op.p_cable_kw, 'кВт', 1, { base: B('p_cable_kw'), good: 'down', cls: op.du_rel > 0.1 ? 'warn' : '', sub: `${fmt(op.du)} В, ${fmt(op.du_rel * 100, 1)}%`, title: 'Потери мощности и падение напряжения в кабеле' });
  h += kpi('cos φ', op.cos, '', 2, { base: B('cos'), good: 'up', sub: `номинальный ${fmt(mt.cos_nom, 2)}`, title: 'Коэффициент мощности двигателя' });
  h += kpi('КПД двигателя', op.eff * 100, '%', 0, { base: pcB('eff'), good: 'up', sub: `номинальный ${fmt(mt.eff_nom * 100)}%` });
  h += kpi('Скольжение', op.slip * 100, '%', 1, { base: pcB('slip'), sub: `вал ${fmt(op.f_shaft, 1)} Гц`, title: 'Отставание ротора от поля. В стенде на насос пока не влияет' });
  h += kpi('Мощность от сети', op.p_cs_kw, 'кВт', 1, { base: B('p_cs_kw'), good: 'down', sub: `${fmt(op.p_pump_kw, 1)} кВт на валу насоса`, title: 'Мощность на входе станции управления' });
  h += kpi('Удельный расход', op.kwh_m3, 'кВт·ч/м³', 1, { base: B('kwh_m3'), good: 'down', sub: op.kwh_t != null ? `${fmt(op.kwh_t)} кВт·ч на тонну нефти` : 'нефти нет', title: 'Электроэнергия на кубометр поднятой жидкости' });
  $('#kpi-motor').innerHTML = h;
  $('#kpi-motor').classList.add('k10');
  const manual = cd.p_int_user || cd.t_int_user || cd.q_user || cd.sep_user;
  $('#motor-cond').innerHTML = (cd.linked ? 'как в рабочей точке скважины' : manual ? 'задан вручную' : 'по умолчанию: скважина с этим насосом не работает')
    + ` · ${fmt(op.q, 1)} м³/сут, на приеме ${fmt(cd.p_int)} атм, на валу ${fmt(op.p_pump_kw, 1)} кВт`;
  $('#motor-link').classList.toggle('hidden', !manual);
  $('#motor-name').textContent = `${mt.name}${mt.p_user ? '' : ' (подобран)'} · кабель 3×${mt.cable_s} мм², ${fmt(mt.cable_len)} м · ${r.pump}, ${fmt(c.freq, 1)} Гц`;
  layoutMode();
  const pc = v => v * 100;

  /* 1. характеристики двигателя от загрузки */
  const L = r.by_load, iTop = Math.max(...L.i, ...(b ? b.by_load.i : [0]), mt.i_nom) * 1.12;
  let s = b ? [{ name: 'база: ток', color: C.base, dash: '6 4', width: 1.8, x: b.by_load.load, y: b.by_load.i, hover: false, axis: 'y2' }] : [];
  s.push({ name: 'КПД', color: C.pump, x: L.load, y: L.eff.map(pc), unit: '%' });
  s.push({ name: 'cos φ × 100', color: C.eff, x: L.load, y: L.cos.map(pc), unit: '' });
  s.push({ name: 'ток', color: MOT, x: L.load, y: L.i, unit: 'А', axis: 'y2' });
  Chart.draw($('#ch-m-load'), { height: CH(300), series: s, y2Color: MOT, xMin: 0, xMax: Math.max(140, Math.ceil(L.load[L.load.length - 1] / 20) * 20), yMin: 0, yMax: 100, y2Min: 0, y2Max: iTop,
    xLabel: 'Загрузка двигателя, %', yLabel: 'КПД и cos φ, %', y2Label: 'Ток, А', xName: 'Загрузка', xUnit: '%', yUnit: '%',
    bands: [{ x0: 50, x1: 100, color: C.pump, label: 'рабочий диапазон' }],
    markers: [{ x: op.load * 100, y: op.eff * 100, color: C.ink, pulse: true, label: `загрузка ${fmt(op.load * 100)}%: ${fmt(op.i, 1)} А` }] });

  /* 2. ток от напряжения на устье */
  const U = r.by_u, iMax = Math.max(...U.i, op.i, ...(b ? b.by_u.i : [0])), iMin = Math.min(...U.i);
  s = b ? [{ name: 'база', color: C.base, dash: '6 4', width: 1.8, x: b.by_u.u, y: b.by_u.i, hover: false }] : [];
  s.push({ name: 'ток', color: MOT, x: U.u, y: U.i, unit: 'А' });
  s.push({ name: 'КПД двигателя', color: C.pump, dash: '6 4', width: 1.8, x: U.u, y: U.eff.map(pc), unit: '%', axis: 'y2' });
  const kMin = U.i.indexOf(iMin);
  Chart.draw($('#ch-m-u'), { height: CH(300), series: s, yColor: MOT, y2Color: C.pump, xMin: U.u[0], xMax: Math.max(U.u[U.u.length - 1], op.u_surf), yMin: Math.floor(iMin * 0.8), yMax: iMax * 1.1, y2Min: 40, y2Max: 100,
    xLabel: 'Напряжение на устье, В', yLabel: 'Ток, А', y2Label: 'КПД, %', xName: 'U', xUnit: 'В', yUnit: 'А',
    vlines: [{ x: mt.u_surf_auto, color: PAL.ink3, label: 'под двигатель' }],
    markers: [{ x: U.u[kMin], y: iMin, color: MOT, r: 4, note: `минимум ${fmt(iMin, 1)} А` }, { x: op.u_surf, y: op.i, color: C.ink, pulse: true, label: `${fmt(op.u_surf)} В: ${fmt(op.i, 1)} А` }] });

  /* 3. куда уходит мощность */
  const bl = op.balance, parts = [['fluid', 'в жидкость (полезная)', C.pump], ['pump', 'потери в насосе', PAL.amber], ['motor', 'потери в двигателе', MOT],
    ['cable', 'потери в кабеле', C.vlp], ['tr', 'трансформатор', PAL.plum], ['cs', 'станция управления', PAL.ink2]];
  const share = v => bl.total > 0 ? v / bl.total * 100 : 0;
  const step = (v, cap) => `<div class="bal-step"><b>${fmt(v, 1)}</b><span>${cap}</span></div>`;
  $('#motor-balance').innerHTML = `
    <div class="bal-row"><span>От сети</span><b>${fmt(bl.total, 1)} кВт</b></div>
    <div class="bal-bar">${parts.map(([k, n, col]) => `<i style="flex:${Math.max(bl[k], 0)} 1 0;background:${col}" title="${n}: ${fmt(bl[k], 1)} кВт"></i>`).join('')}</div>
    <ul class="bal-legend">${parts.map(([k, n, col]) => `<li><i style="background:${col}"></i><span>${n}</span><b>${fmt(bl[k], 1)} кВт</b><em>${fmt(share(bl[k]))}%</em></li>`).join('')}</ul>
    <div class="bal-chain">${step(bl.total, 'кВт от сети')}<span class="bal-arrow">→</span>${step(op.p_el_kw, 'на двигателе')}<span class="bal-arrow">→</span>${step(op.p_shaft_kw, 'на валу')}<span class="bal-arrow">→</span>${step(bl.fluid, 'в жидкость')}</div>
    <div class="bal-note">КПД установки ${fmt(op.eff_total * 100)}% · за сутки ${fmt(op.kwh_day)} кВт·ч</div>`;

  /* 4. ток и загрузка от дебита */
  const Q = r.by_q, zone = (r.zone.q_min != null && r.zone.q_max != null) ? [{ x0: r.zone.q_min, x1: r.zone.q_max, color: C.pump, label: 'рабочая зона насоса' }] : [];
  const fin = a => a.filter(v => v != null);
  s = b ? [{ name: 'база', color: C.base, dash: '6 4', width: 1.8, x: b.by_q.q, y: b.by_q.load, hover: false }] : [];
  s.push({ name: 'загрузка', color: C.pump, x: Q.q, y: Q.load, unit: '%' });
  s.push({ name: 'ток', color: MOT, x: Q.q, y: Q.i, unit: 'А', axis: 'y2' });
  Chart.draw($('#ch-m-q'), { height: CH(300), series: s, yColor: C.pump, y2Color: MOT, xMin: 0, xMax: Math.max(r.q_top, b ? b.q_top : 0), yMin: 0, yMax: Math.max(120, Math.ceil(Math.max(...fin(Q.load), 0) / 20) * 20 + 10),
    y2Min: 0, y2Max: Math.max(...fin(Q.i), mt.i_nom) * 1.2, xLabel: 'Дебит жидкости на поверхности, м³/сут', yLabel: 'Загрузка, %', y2Label: 'Ток, А', xName: 'Q', xUnit: 'м³/сут', yUnit: '%',
    bands: zone, hlines: [{ y: 100, color: HOT, label: 'номинал двигателя' }],
    markers: [{ x: op.q, y: op.load * 100, color: C.ink, pulse: true, label: `${fmt(op.load * 100)}%, ${fmt(op.i, 1)} А` }] });

  /* 5. частота: нужная и располагаемая мощность */
  const F = r.by_f, pTop = Math.max(...F.p_shaft, ...F.p_avail) * 1.1;
  s = b ? [{ name: 'база', color: C.base, dash: '6 4', width: 1.8, x: b.by_f.f, y: b.by_f.p_shaft, hover: false }] : [];
  s.push({ name: 'нужна насосу', color: C.vlp, x: F.f, y: F.p_shaft, unit: 'кВт' });
  s.push({ name: 'может двигатель', color: MOT, dash: '7 5', width: 1.8, x: F.f, y: F.p_avail, unit: 'кВт' });
  s.push({ name: 'загрузка', color: C.pump, width: 1.8, x: F.f, y: F.load, unit: '%', axis: 'y2' });
  Chart.draw($('#ch-m-f'), { height: CH(300), series: s, y2Color: C.pump, xMin: F.f[0], xMax: F.f[F.f.length - 1], yMin: 0, yMax: pTop, y2Min: 0, y2Max: Math.max(150, Math.ceil(Math.max(...fin(F.load), 0) / 50) * 50),
    xLabel: 'Частота, Гц', yLabel: 'Мощность на валу, кВт', y2Label: 'Загрузка, %', xName: 'f', xUnit: 'Гц', yUnit: 'кВт',
    vlines: [{ x: op.freq, color: PAL.ink3, label: `сейчас ${fmt(op.freq, 1)} Гц` }] });

  /* 6. кабель */
  const lossTop = Math.max(...r.cables.map(x => x.loss_kw), 0.01);
  $('#motor-cables').innerHTML = `<div class="cab">${r.cables.map(x => `<button type="button" class="cab-row${x.s === c.cable_s ? ' on' : ''}" data-s="${x.s}" title="Поставить этот кабель">
      <span class="cab-name">3 × ${x.s} мм²<small>${fmt(x.r, 2)} Ом/км</small></span>
      <span class="cab-track"><i style="width:${Math.max(2, x.loss_kw / lossTop * 100)}%"></i></span>
      <span class="cab-val"><b>${fmt(x.loss_kw, 1)} кВт</b><small>${fmt(x.du)} В · ${fmt(x.loss_kw * 8.76, 1)} МВт·ч в год</small></span></button>`).join('')}</div>
    <div class="bal-note">Ток ${fmt(op.i, 1)} А, длина ${fmt(mt.cable_len)} м. Щелчок по строке ставит кабель. Сопротивление 16 мм² взято из Unifloc, остальные пересчитаны по сечению.</div>`;
  for (const e of $$('#motor-cables .cab-row')) e.addEventListener('click', () => setParam('cable_s', Number(e.dataset.s)));
  $('#motor-cab-note').textContent = `скорость охлаждения ${fmt(op.v_cool, 2)} м/с`;
  renderMsgs($('#msg-motor'), r.messages);
}

/* ---------- вкладка: затруб ---------- */
function renderAnn() {
  const r = state.res.ann;
  if (!r) return;
  const b = state.base.ann, op = r.op, c = r.case, cd = r.cond, ms = r.models, bd = r.build, hp = op.h_pump, B = k => (b ? b.op[k] : null);
  const stTxt = st => st === 'full' ? 'затруб залит до устья' : st === 'blown' ? 'отжат до приема' : '';
  const short = ['простая оценка', 'как в Unifloc VBA', 'барботаж, кольцо'];
  const other = op.model === 0 ? ms[1] : ms[0];
  let h = kpi('Динамический уровень', op.h_dyn, 'м', 0, { cls: 'lead' + (op.state !== 'ok' ? ' warn' : ''), base: B('h_dyn'), sub: stTxt(op.state) || short[op.model], title: 'Глубина раздела газа и жидкости в затрубе по выбранной модели' });
  h += kpi('Погружение', op.sub, 'м', 0, { base: B('sub'), good: 'up', cls: op.state === 'ok' && op.sub < 100 ? 'warn' : '', sub: `насос на ${fmt(hp)} м`, title: 'Сколько метров от уровня до приема насоса' });
  h += kpi('Затрубное давление', op.p_cas_eff, 'атм', 1, { base: B('p_cas_eff'), sub: Math.abs(op.p_cas_eff - c.p_cas) > 0.05 ? `задано ${fmt(c.p_cas)}` : `предельное ${fmt(op.p_limit)}`, title: 'Давление газа на устье затруба. Предельное: при котором уровень отжимается до приема' });
  h += kpi('P на приеме', op.p_int, 'атм', 0, { base: B('p_int'), sub: cd.p_int_user ? 'задано' : cd.from_well ? 'из скважины' : 'по умолчанию', title: 'Давление на приеме насоса: к нему подбирается уровень' });
  h += kpi('Газ в затруб', op.q_gas, 'м³/сут', 0, { base: B('q_gas'), sub: `${fmt(op.k_tot * 100)}% свободного газа`, title: 'Отсепарированный газ в стандартных условиях: естественная сепарация плюс газосепаратор' });
  h += kpi('Плотность столба', op.rho, 'кг/м³', 0, { base: B('rho'), sub: `мертвая нефть ${fmt(op.rho_oil)}`, title: 'Средняя плотность столба под уровнем по градиенту давления' });
  h += kpi('Газа в столбе', op.void != null ? op.void * 100 : null, '%', 0, { base: B('void') != null ? B('void') * 100 : null, sub: op.model === 0 ? 'в простой оценке газа нет' : `труба ${fmt(ms[op.model].d)} мм`, title: 'Средняя объемная доля газа в столбе под уровнем' });
  h += kpi(op.model === 0 ? 'Как в Unifloc VBA' : 'Простая оценка', other.h_dyn, 'м', 0, { sub: other.state !== 'ok' ? stTxt(other.state) : `разница ${fmt(Math.abs(other.h_dyn - op.h_dyn))} м`, title: 'Уровень по другой модели при тех же условиях' });
  $('#kpi-ann').innerHTML = h;
  $('#kpi-ann').classList.add('k8');
  const manual = cd.p_int_user || cd.q_user;
  $('#ann-cond').innerHTML = (cd.linked ? 'как в рабочей точке скважины' : manual ? 'задан вручную' : 'по умолчанию: скважина с этим насосом не работает')
    + ` · ${fmt(op.q, 1)} м³/сут, на приеме ${fmt(op.p_int)} атм, ${fmt(op.t_int)} °C`;
  $('#ann-link').classList.toggle('hidden', !manual);
  $('#ann-name').textContent = `колонна ${fmt(c.d_cas)} мм, НКТ снаружи ${fmt(op.d_tub_out)} мм · кольцо ${fmt(op.area_ring)} см², труба Unifloc ${fmt(op.area_vba)} см²`;
  layoutMode();
  const cur = ms[op.model], W = m => (m === op.model ? 3 : 1.8);

  /* 1. давление по глубине: как строится уровень */
  $('#ann-prof-note').textContent = '';
  let s = [];
  if (b) { const bm = b.models[b.op.model]; s.push({ name: 'база', color: C.base, dash: '6 4', width: 1.8, x: bm.p, y: bm.h, hover: false }); }
  s.push({ name: 'только газ', color: PAL.annSoft, dash: '2 5', width: 1.8, x: bd.gas_up.p, y: bd.gas_up.h, unit: 'атм' });
  s.push({ name: 'нефть с газом снизу', color: AM[2], dash: '6 4', width: 1.8, x: bd.liq_up.p, y: bd.liq_up.h, unit: 'атм' });
  if (bd.gas_down) s.push({ name: 'газ сверху', color: ANN, dash: '6 4', width: 1.8, x: bd.gas_down.p, y: bd.gas_down.h, unit: 'атм' });
  if (op.model !== 0) s.push({ name: 'простая оценка', color: AM[0], width: 1.6, x: ms[0].p, y: ms[0].h, unit: 'атм' });
  s.push({ name: 'итог', color: C.ink, width: 3, x: cur.p, y: cur.h, unit: 'атм' });
  const pTop = Math.max(op.p_int, ...cur.p, ...bd.gas_up.p, b ? Math.max(...b.models[b.op.model].p) : 0) * 1.1;
  const mk = [{ x: op.p_int, y: hp, color: C.pump, r: 4.5 }];
  if (op.state === 'ok') mk.push({ x: op.p_level, y: op.h_dyn, color: C.ink, pulse: true, label: `уровень ${fmt(op.h_dyn)} м` });
  mk.push({ x: bd.gas_up.p[0], y: 0, color: PAL.annSoft, r: 3.5, note: `предел ${fmt(op.p_limit)}` });
  Chart.draw($('#ch-a-prof'), { height: CH(300), series: s, invertY: true, hover: 'y', xMin: 0, xMax: pTop, yMin: 0, yMax: hp * 1.06,
    xLabel: `Давление, атм (построение: ${short[bd.model]})`, yLabel: 'Глубина, м', xName: 'P', xUnit: 'атм', yUnit: 'м',
    hlines: [{ y: hp, color: C.pump, label: 'прием насоса' }], markers: mk });

  /* 2. три модели рядом */
  $('#ann-models').innerHTML = `<div class="cab">${ms.map(m => `<button type="button" class="cab-row ann${m.id === op.model ? ' on' : ''}" data-m="${m.id}" title="Считать затруб по этой модели">
      <span class="cab-name">${m.name}<small>${m.id === 0 ? 'газ при z = 1, нефть без газа' : `труба ${fmt(m.d)} мм, сечение ${fmt(m.area)} см²`}</small></span>
      <span class="cab-val"><b>${m.state === 'ok' ? fmt(m.h_dyn) + ' м' : stTxt(m.state)}</b><small>столб ${fmt(m.rho)} кг/м³</small></span>
      <span class="cab-track"><i style="width:${Math.max(2, m.h_dyn / hp * 100)}%;background:${AM[m.id]}"></i></span></button>`).join('')}</div>
    <div class="bal-note">Полоса: уровень от устья до приема. Щелчок выбирает модель для всего стенда.</div>`;
  for (const e of $$('#ann-models .cab-row')) e.addEventListener('click', () => setParam('ann_model', Number(e.dataset.m)));

  /* 3. уровень от затрубного давления */
  const P = r.by_pcas;
  s = b ? [{ name: 'база', color: C.base, dash: '6 4', width: 1.8, x: b.by_pcas.p, y: b.by_pcas['h' + b.op.model], hover: false }] : [];
  for (const m of [0, 1, 2]) s.push({ name: short[m], color: AM[m], width: W(m), x: P.p, y: P['h' + m], unit: 'м' });
  Chart.draw($('#ch-a-pcas'), { height: CH(300), series: s, invertY: true, xMin: 0, xMax: P.p[P.p.length - 1], yMin: 0, yMax: hp * 1.06,
    xLabel: 'Затрубное давление, атм', yLabel: 'Динамический уровень, м', xName: 'Pзатр', xUnit: 'атм', yUnit: 'м',
    hlines: [{ y: hp, color: C.pump, label: 'прием насоса' }],
    vlines: op.p_limit <= P.p[P.p.length - 1] ? [{ x: op.p_limit, color: PAL.annSoft, label: `предельное ${fmt(op.p_limit)} атм` }] : [],
    markers: [{ x: c.p_cas, y: op.h_dyn, color: C.ink, pulse: true, label: `${fmt(c.p_cas)} атм: ${fmt(op.h_dyn)} м` }] });

  /* 4. столб под уровнем */
  const c1 = r.column['1'], c2 = r.column['2'];
  $('#ann-col-note').textContent = `газа в столбе ${fmt((c1.void_avg || 0) * 100)}% и ${fmt((c2.void_avg || 0) * 100)}%`;
  s = [{ name: 'простая оценка: мертвая нефть', color: AM[0], width: W(0), x: [op.rho_oil, op.rho_oil], y: [ms[0].h_dyn, hp], unit: 'кг/м³' }];
  if (c1.h.length) s.push({ name: short[1], color: AM[1], width: W(1), x: c1.rho, y: c1.h, unit: 'кг/м³' });
  if (c2.h.length) s.push({ name: short[2], color: AM[2], width: W(2), x: c2.rho, y: c2.h, unit: 'кг/м³' });
  Chart.draw($('#ch-a-col'), { height: CH(300), series: s, invertY: true, hover: 'y', xMin: 0, xMax: Math.max(1000, Math.ceil(op.rho_oil / 100) * 100), yMin: 0, yMax: hp * 1.06,
    xLabel: 'Плотность столба, кг/м³', yLabel: 'Глубина, м', xName: 'ρ', xUnit: 'кг/м³', yUnit: 'м',
    hlines: [{ y: hp, color: C.pump, label: 'прием насоса' }],
    vlines: [{ x: op.rho_oil_rc, color: PAL.ink3, label: `нефть в затрубе ${fmt(op.rho_oil_rc)}` }] });

  /* 5. уровень от дебита */
  const Q = r.by_q;
  s = b ? [{ name: 'база', color: C.base, dash: '6 4', width: 1.8, x: b.by_q.q, y: b.by_q['h' + b.op.model], hover: false }] : [];
  for (const m of [0, 1, 2]) s.push({ name: short[m], color: AM[m], width: W(m), x: Q.q, y: Q['h' + m], unit: 'м' });
  Chart.draw($('#ch-a-q'), { height: CH(300), series: s, invertY: true, xMin: 0, xMax: r.q_aof, yMin: 0, yMax: hp * 1.06,
    xLabel: 'Дебит жидкости, м³/сут', yLabel: 'Динамический уровень, м', xName: 'Q', xUnit: 'м³/сут', yUnit: 'м',
    hlines: [{ y: hp, color: C.pump, label: 'прием насоса' }],
    markers: cd.linked ? [{ x: op.q, y: op.h_dyn, color: C.ink, pulse: true, label: `${fmt(op.q, 1)} м³/сут: ${fmt(op.h_dyn)} м` }] : [] });

  /* 6. эхолот */
  const E = r.echo, eTop = Math.max(...E.p0, ...E.p1, ...E.p2) * 1.05;
  s = b ? [{ name: 'база', color: C.base, dash: '6 4', width: 1.8, x: b.echo.h, y: b.echo['p' + b.op.model], hover: false }] : [];
  for (const m of [0, 1, 2]) s.push({ name: short[m], color: AM[m], width: W(m), x: E.h, y: E['p' + m], unit: 'атм' });
  Chart.draw($('#ch-a-echo'), { height: CH(300), series: s, xMin: 0, xMax: hp, yMin: 0, yMax: eTop,
    xLabel: 'Замеренный уровень, м', yLabel: 'Давление на приеме, атм', xName: 'Hдин', xUnit: 'м', yUnit: 'атм',
    hlines: [{ y: op.p_int, color: PAL.ink3, label: `на приеме ${fmt(op.p_int)} атм` }],
    markers: op.state === 'ok' ? [{ x: op.h_dyn, y: op.p_int, color: C.ink, pulse: true, label: `${fmt(op.h_dyn)} м` }] : [] });
  renderMsgs($('#msg-ann'), r.messages);
}

/* ---------- вкладка: температура ---------- */
function renderTemp() {
  const r = state.res.temp;
  if (!r) return;
  const c = r.case, esp = r.lift === 'esp', [lin, geo, hot] = r.variants, cur = r.model === 1 ? hot : r.model === 2 ? geo : lin, oth = r.model === 1 ? lin : hot;
  const names = ['линейная', 'расчетная', 'по геотерме'], col = [TLIN, TCALC, TGEO], W = m => (m === r.model ? 3 : 1.8);
  const v = (o, k) => (o && o.ok && o[k] != null ? o[k] : null);
  let h = kpi('T на устье', v(cur, 't_wh'), '°C', 0, { cls: 'lead' + (cur.ok ? '' : ' bad'), sub: cur.ok ? (r.model === 1 ? 'расчет теплообмена' : r.model === 2 ? (esp ? 'порода + нагрев в насосе' : 'как порода у поверхности') : esp ? `задано ${fmt(c.t_wh)} + нагрев в насосе` : 'задано') : 'скважина не работает', title: 'Температура флюида на устье по выбранной модели' });
  h += kpi(r.model === 1 ? 'По линейной' : 'По расчетной', v(oth, 't_wh'), '°C', 0, { sub: oth.ok && cur.ok ? `разница ${fmt(Math.abs(oth.t_wh - cur.t_wh))} °C` : (oth.ok ? '' : 'точки нет'), title: 'Температура на устье по другой модели' });
  h += kpi('T пласта', c.t_res, '°C', 0, { sub: r.model === 1 && cur.ok ? `на забое ${fmt(cur.t_wf)} °C · ${fmt((c.t_res - c.t_amb) / c.h_perf * 100, 1)} °C/100 м` : `геотерма ${fmt((c.t_res - c.t_amb) / c.h_perf * 100, 1)} °C/100 м`, title: 'Пластовая температура задается (вкладка «Флюид» или плитка «Температура»). Геотерма: от породы у поверхности до пласта' });
  h += kpi('T на приеме', esp ? v(cur, 't_int') : null, '°C', 0, { sub: esp ? (r.model === 1 ? 'расчет' : 'по прямой') : 'насоса нет' });
  h += kpi('Нагрев в насосе', esp && cur.ok ? cur.t_dis - cur.t_int : null, '°C', 1, { sub: esp && cur.ok ? `на выкиде ${fmt(cur.t_dis)} °C` : '', title: 'Потери насоса уходят в жидкость' });
  h += kpi('Потеряно до устья', hot.ok ? (esp ? hot.t_dis : hot.t_wf) - hot.t_wh : null, '°C', 0, { sub: 'по расчетной модели', title: esp ? 'От выкида насоса до устья' : 'От забоя до устья' });
  h += kpi('Дебит жидкости', v(cur, 'q'), 'м³/сут', 1, { sub: cur.ok && oth.ok ? `по другой модели ${fmt(oth.q, 1)}` : '', title: 'Рабочая точка скважины по выбранной модели температуры' });
  h += kpi('Длина релаксации', r.relax ? (esp && hot.h_lev != null && hot.h_lev < 1 ? r.relax.liq : r.relax.gas) : null, 'м', 0, { sub: r.relax ? `расход ${fmt(r.relax.w, 2)} кг/с` : '', title: 'На такой длине разница температур флюида и породы падает в 2.7 раза' });
  $('#kpi-temp').innerHTML = h;
  $('#kpi-temp').classList.add('k8');
  for (const e of $$('#temp-mode button')) e.classList.toggle('on', e.dataset.mode === r.lift);
  const all = state.tempAll, shown = o => o.ok && (all || o.model === r.model);   // на графиках: порода и выбранная модель, остальные по переключателю
  for (const e of $$('#temp-lines button')) { const on = (e.dataset.all === '1') === all; e.classList.toggle('on', on); e.setAttribute('aria-pressed', String(on)); }
  $('#temp-cond').textContent = `в расчете стенда: ${r.model === 2 ? 'модель по геотерме' : names[r.model] + ' модель'}` + (cur.ok ? ` · ${fmt(cur.q, 1)} м³/сут` : ' · рабочей точки нет');
  layoutMode();

  /* 1. температура по глубине */
  const hMax = c.h_perf, tTop = Math.ceil(Math.max(c.t_res, ...(hot.ok ? hot.prof.t : []), ...(lin.ok ? lin.prof.t : []), ...(geo.ok ? geo.prof.t : [])) * 1.08 / 10) * 10;
  let s = [{ name: 'порода', color: C.base, dash: '6 4', width: 1.8, x: r.rock.t, y: r.rock.h, unit: '°C' }];
  for (const o of [lin, geo, hot]) if (shown(o)) s.push({ name: `флюид, ${names[o.model]}`, color: col[o.model], width: W(o.model), x: o.prof.t, y: o.prof.h, unit: '°C' });
  const mk = [], hl = [];
  if (cur.ok) mk.push({ x: cur.t_wh, y: 0, color: col[r.model], pulse: true, label: `устье ${fmt(cur.t_wh)} °C` });
  // пласт и забой: в расчетной модели поток на депрессии меняет температуру, подпись одна на две точки
  const jt = shown(hot) && Math.abs(hot.t_wf - c.t_res) >= 0.5;   // в линейной модели и по геотерме температура на забое равна пластовой
  mk.push({ x: c.t_res, y: c.h_perf, color: C.ink, r: 4.5, note: jt ? '' : `Tпл ${fmt(c.t_res)}` }, { x: c.t_amb, y: 0, color: C.base, r: 4, note: `порода ${fmt(c.t_amb)}` });
  if (jt) mk.push({ x: hot.t_wf, y: c.h_perf, color: TCALC, r: 4.5, note: `Tпл ${fmt(c.t_res)} → забой ${fmt(hot.t_wf)}`, noteColor: C.ink });
  if (esp) hl.push({ y: c.h_pump, color: C.pump, label: 'насос' });
  if (esp && hot.ok && hot.h_lev != null && hot.h_lev > 1 && hot.h_lev < c.h_pump - 1) hl.push({ y: hot.h_lev, color: ANN, label: 'уровень в затрубе' });
  $('#temp-prof-note').textContent = cur.ok ? '' : 'рабочей точки нет';
  Chart.draw($('#ch-t-prof'), { height: CH(520), series: s, invertY: true, hover: 'y', xMin: 0, xMax: tTop, yMin: 0, yMax: hMax * 1.04,
    xLabel: 'Температура, °C', yLabel: 'Глубина, м', xName: 'T', xUnit: '°C', yUnit: 'м', hlines: hl, markers: mk });

  /* 2. температура на устье от дебита */
  const Q = r.by_q, fin = a => a.filter(x => x != null), tq = fin(Q.t_wh);
  s = [{ name: 'расчетная модель', color: TCALC, width: W(1), x: Q.q, y: Q.t_wh, unit: '°C' }];
  if (esp && Q.t_int) s.push({ name: 'на приеме насоса', color: C.pump, width: 1.6, x: Q.q, y: Q.t_int, unit: '°C' });
  const hl2 = [{ y: c.t_amb, color: C.base, label: `порода у поверхности ${fmt(c.t_amb)} °C` }];
  if (shown(lin)) hl2.push({ y: lin.t_wh, color: TLIN, label: `линейная: ${fmt(lin.t_wh)} °C` });
  if (shown(geo) && esp) hl2.push({ y: geo.t_wh, color: TGEO, label: `по геотерме: ${fmt(geo.t_wh)} °C` });
  /* Зависимости от дебита и от времени работы есть только в расчетной модели. Если выбрана другая и на графиках показана только она,
     вместо кривых расчетной модели стоит пояснение: иначе график читается как свойство выбранной модели */
  const mName = r.model === 2 ? 'модели по геотерме' : 'линейной модели';
  /* Кнопка на карточке открывает график расчетной модели только в этой карточке и только до смены модели или перезагрузки:
     переключатель «На графиках» она не трогает, в строке легенды графика появляется «скрыть» */
  if (state.tempPeek.model !== r.model) state.tempPeek = { q: false, warm: false, model: r.model };
  const peekable = r.model !== 1 && !all, onQ = !peekable || state.tempPeek.q, onW = !peekable || state.tempPeek.warm;
  const noCalc = (host, key, text) => {
    host.className = 'ch placeholder';
    host.innerHTML = `<span>${text}</span><button type="button" class="linkbtn">Показать расчетную модель</button>`;
    $('button', host).addEventListener('click', () => { state.tempPeek[key] = true; renderTemp(); });
  };
  const peekHide = key => (peekable && state.tempPeek[key] ? { text: 'скрыть', title: 'Убрать график расчетной модели: выбрана другая модель', onClick: () => { state.tempPeek[key] = false; renderTemp(); } } : null);
  if (onQ) $('#ch-t-q').className = 'ch';
  if (onW) $('#ch-t-warm').className = 'ch';
  if (!onQ) noCalc($('#ch-t-q'), 'q', `В ${mName} теплообмен потока с породой не считается, зависимость температуры на устье от дебита не строится.${cur.ok ? ` На устье ${fmt(cur.t_wh)} °C${esp ? ', включая нагрев в насосе' : ''}.` : ''} Зависимость от дебита дает расчетная модель.`);
  else Chart.draw($('#ch-t-q'), { height: CH(300), series: s, xMin: 0, xMax: r.q_aof, yMin: 0, yMax: Math.ceil(Math.max(c.t_res, ...tq) * 1.08 / 10) * 10,
    xLabel: 'Дебит жидкости, м³/сут', yLabel: 'Температура, °C', xName: 'Q', xUnit: 'м³/сут', yUnit: '°C', hlines: hl2, legendLink: peekHide('q'),
    markers: hot.ok ? [{ x: hot.q, y: hot.t_wh, color: TCALC, pulse: r.model === 1, label: `${fmt(hot.q, 1)} м³/сут: ${fmt(hot.t_wh)} °C` }] : [] });

  /* 3. модели рядом */
  const dTp = o => (esp && o.ok && o.t_dis != null && o.t_int != null ? o.t_dis - o.t_int : null);   // нагрев в насосе: в линейной модели и по геотерме он прибавлен к температуре выше насоса
  const pumpOn = dTp(geo) != null || dTp(lin) != null;
  // подпись в одну строку, полная формулировка в подсказке строки
  const sub = [pumpOn ? 'задана + нагрев в насосе' : 'задана на устье', 'теплообмен с породой', pumpOn ? 'порода + нагрев в насосе' : 'T флюида = T породы'];
  const full = [`Линейная модель: на устье задано ${fmt(c.t_wh)} °C, между устьем и пластом прямая` + (dTp(lin) != null ? `; выше насоса к ней прибавлен нагрев в насосе ${fmt(dTp(lin), 1)} °C` : ''),
    'Расчетная модель: теплообмен потока с породой по Хасану-Кабиру, температура на устье зависит от дебита и времени работы',
    'Модель по геотерме: температура флюида равна температуре породы' + (dTp(geo) != null ? `; выше насоса к ней прибавлен нагрев в насосе ${fmt(dTp(geo), 1)} °C` : ' (предел при Q → 0)')];
  $('#temp-models').innerHTML = `<div class="cab">${[lin, geo, hot].map(o => `<button type="button" class="cab-row tmp${o.model === r.model ? ' on' : ''}" data-m="${o.model}" aria-pressed="${o.model === r.model}" title="${full[o.model]}${o.ok ? `. Дебит ${fmt(o.q, 1)} м³/сут, забойное давление ${fmt(o.p_wf)} атм` : ''}. Щелчок: считать стенд по этой модели">
      <span class="cab-name">${names[o.model][0].toUpperCase() + names[o.model].slice(1)}</span>
      <span class="cab-val">${o.ok ? fmt(o.t_wh) + ' °C на устье' : 'рабочей точки нет'}</span>
      <small class="cab-sub">${sub[o.model]}</small><small class="cab-q">${o.ok ? `${fmt(o.q, 1)} м³/сут` : ''}</small>
      <span class="cab-track" title="Полоса: температура на устье в долях пластовой"><i style="width:${o.ok ? Math.max(2, Math.min(100, o.t_wh / c.t_res * 100)) : 0}%;background:${col[o.model]}"></i></span></button>`).join('')}</div>
    <div class="bal-note">Щелчок по строке выбирает модель для всего стенда.</div>`;
  for (const e of $$('#temp-models .cab-row')) e.addEventListener('click', () => setParam('t_model', Number(e.dataset.m)));

  /* 4. прогрев после запуска */
  const Wm = r.warm;
  $('#temp-warm-note').textContent = !onW ? '' : Wm ? `дебит ${fmt(hot.q, 1)} м³/сут` : 'рабочей точки нет';
  if (!onW) noCalc($('#ch-t-warm'), 'warm', `В ${mName} температура на устье от времени работы не зависит. Прогрев породы вокруг ствола после запуска считает только расчетная модель.`);
  else if (Wm) {
    const tw = fin(Wm.t_wh), dMax = Wm.days[Wm.days.length - 1];
    const tNow = Wm.t_wh[Wm.days.findIndex(d => Math.abs(d - c.t_days) < 1e-9)];
    Chart.draw($('#ch-t-warm'), { height: CH(300), series: [{ name: r.model !== 1 ? 'расчетная модель, на устье' : 'температура флюида на устье', color: TCALC, width: W(1), x: Wm.days, y: Wm.t_wh, unit: '°C' }],
      xMin: 0, xMax: dMax, yMin: Math.min(0, Math.floor(Math.min(c.t_amb, ...tw) / 10) * 10), yMax: Math.ceil(Math.max(...tw) * 1.1 / 10) * 10,
      xLabel: 'Время работы после запуска, сут', yLabel: 'Температура на устье, °C', xName: 't', xUnit: 'сут', yUnit: '°C',
      hlines: [{ y: c.t_amb, color: C.base, label: 'порода у поверхности' }], legendLink: peekHide('warm'),
      markers: tNow != null ? [{ x: c.t_days, y: tNow, color: TCALC, pulse: r.model === 1, label: `${fmt(c.t_days, 1)} сут: ${fmt(tNow)} °C` }] : [] });
  } else Chart.draw($('#ch-t-warm'), { height: CH(300), series: [], xMin: 0, xMax: 90, yMin: 0, yMax: 100, xLabel: 'Время работы после запуска, сут', yLabel: 'Температура на устье, °C' });

  /* 5. температура по пути */
  const st = (x, cap) => `<div class="bal-step"><b>${x != null ? fmt(x) : '—'}</b><span>${cap}</span></div>`, ar = '<span class="bal-arrow">→</span>';
  const rowt = (cl, name, d) => `<li><i style="background:${cl}"></i><span>${name}</span><b>${d != null ? (d > 0 ? '−' : '+') + fmt(Math.abs(d), 1) + ' °C' : '—'}</b><em></em></li>`;
  const o = cur;
  let chain = st(c.t_res, 'пласт');
  const jr = r.model === 1;
  if (jr) chain += ar + st(v(o, 't_wf'), 'забой');
  if (esp) chain += ar + st(v(o, 't_int'), 'прием') + ar + st(v(o, 't_dis'), 'выкид');
  chain += ar + st(v(o, 't_wh'), 'устье');
  let rows = '';
  const rj = jr ? rowt(C.ipr, 'пласт → забой: депрессия', o.ok ? c.t_res - o.t_wf : null) : '', from = jr ? 'забой' : 'пласт', t0 = o.ok ? o.t_wf : null;
  if (esp) rows = rj + rowt(C.vlp, `${from} → прием: по колонне`, o.ok ? t0 - o.t_int : null) + rowt(C.pump, 'насос: потери греют жидкость', o.ok ? o.t_int - o.t_dis : null)
    + rowt(col[r.model], 'выкид → устье: по НКТ', o.ok ? o.t_dis - o.t_wh : null);
  else rows = rj + rowt(col[r.model], `${from} → устье: по НКТ`, o.ok ? t0 - o.t_wh : null);
  $('#temp-chain').innerHTML = `<div class="bal-row"><span>Температура флюида, °C (${r.model === 2 ? 'модель по геотерме' : names[r.model] + ' модель'})</span></div><div class="bal-chain top">${chain}</div>
    <div class="bal-row"><span>Где она меняется</span></div><ul class="bal-legend">${rows}</ul>
    <div class="bal-note">${o.ok ? 'минус: поток остывает, плюс: греется' : 'рабочей точки нет'}</div>`;
  renderMsgs($('#msg-temp'), r.messages);
}

/* ---------- вкладка: штуцер ---------- */
function renderChoke() {
  const r = state.res.choke;
  if (!r) return;
  const b = state.base.choke, op = r.op, wh = r.wellhead, c = r.case, on = c.choke_d > 0, fr = r.free, esp = r.lift === 'esp';
  const B = k => (b && b.op ? b.op[k] : null);
  let h = kpi('Дебит жидкости', op ? op.q_liq : null, 'м³/сут', 1, { cls: 'lead' + (op ? '' : ' bad'), base: B('q_liq'), good: 'up', sub: op ? `нефти ${fmt(op.q_oil, 1)} м³/сут` : 'скважина не работает' });
  h += kpi('P на устье', op ? wh.p_wh : null, 'атм', 1, { base: b && b.op ? b.wellhead.p_wh : null, sub: on ? 'перед штуцером, расчет' : 'задано числом', title: 'Буферное давление' });
  h += kpi('P в линии', on ? c.p_line : null, 'атм', 0, { sub: on ? 'после штуцера' : 'штуцера нет' });
  h += kpi('Перепад на штуцере', on && op ? wh.dp : null, 'атм', 1, { cls: on && op && wh.critical ? 'warn' : '', sub: on && op ? (wh.critical ? 'критическое истечение' : 'докритическое') : '' });
  h += kpi('Диаметр', on ? c.choke_d : null, 'мм', 1, { sub: on ? 'труба 70 мм' : 'не установлен' });
  h += kpi('Забойное давление', op ? op.p_wf : null, 'атм', 0, { base: B('p_wf'), sub: op ? `депрессия ${fmt(c.p_res - op.p_wf)} атм` : '' });
  h += kpi('Без штуцера', on && fr ? fr.q_liq : null, 'м³/сут', 1, { sub: on ? `сразу в линию ${fmt(c.p_line)} атм` : 'штуцера нет', title: 'Дебит, если на устье сразу линейное давление' });
  h += kpi('Штуцер снимает', (op && fr && on) ? Math.max(0, 1 - op.q_liq / fr.q_liq) * 100 : null, '%', 0, { sub: 'дебита', good: 'down' });
  $('#kpi-choke').innerHTML = h;
  $('#kpi-choke').classList.add('k8');
  for (const e of $$('#choke-mode button')) e.classList.toggle('on', e.dataset.mode === r.lift);
  $('#choke-cond').textContent = on ? `штуцер ${fmt(c.choke_d, 1)} мм, в линию ${fmt(c.p_line)} атм` : `штуцера нет, на устье ${fmt(c.p_wh)} атм`;
  layoutMode();
  const fin = a => a.filter(v => v != null), dCur = on ? c.choke_d : r.d_show;

  /* 1. узел на устье */
  const pTop = Math.max(...fin(r.avail), op ? wh.p_wh : 0, c.p_line * 2, c.p_wh) * 1.12;
  let s = b ? [{ name: 'база', color: C.base, dash: '6 4', width: 1.8, x: b.q, y: b.avail, hover: false }] : [];
  /* подписи кривых короткие: что это давление на устье, сказано на оси.
     узел на устье: к узлу поток приходит с располагаемым давлением (по IPR и лифту), от узла уходит через штуцер в линию (требуемое давление).
     Без штуцера выделена кривая равноценного штуцера (r.equiv): того, который при линейном давлении дает заданное давление на устье */
  const eqv = !on && r.equiv, dName = d => fmt(d, d % 1 ? 1 : 0);
  s.push({ name: 'располагаемое', color: C.ipr, x: r.q, y: r.avail, unit: 'атм' });
  if (!on) s.push({ name: `требуемое, Pуст ${fmt(c.p_wh)} атм`, color: C.vlp, width: 1.8, x: [0, r.q_aof], y: [c.p_wh, c.p_wh], unit: 'атм' });
  const shown = [4, 6, 8, 12, 20], tags = [];
  for (const cv of r.curves) {
    const cur = Math.abs(cv.d - dCur) < 1e-9;
    if (!cur && (!shown.includes(cv.d) || (eqv && Math.abs(cv.d - dCur) < 1.5))) continue;
    s.push({ name: !cur ? `штуцер ${dName(cv.d)} мм` : on ? `требуемое, штуцер ${dName(cv.d)} мм` : `равноценный штуцер ${dName(cv.d)} мм`, color: cur ? CHK : PAL.plumSoft, width: cur ? 3 : 1.4, dash: cur && !on ? '7 5' : '', x: r.q, y: cv.p.map(v => v != null && v <= pTop * 1.3 ? v : null), unit: 'атм', legend: cur });
    if (!cur) {  // подпись диаметра у конца тонкой кривой
      let k = -1;
      cv.p.forEach((v, i) => { if (v != null && v <= pTop * 0.97) k = i; });
      if (k >= 0) tags.push({ x: r.q[k], y: cv.p[k], color: PAL.plumSoft, r: 2, opt: true, note: `${fmt(cv.d)} мм`, noteColor: PAL.plumDim });
    }
  }
  const hl = [{ y: c.p_line, color: PAL.ink3, label: `линия ${fmt(c.p_line)} атм` }];
  Chart.draw($('#ch-c-node'), { height: CH(300), series: s, xMin: 0, xMax: r.q_aof, yMin: 0, yMax: pTop, xLabel: 'Дебит жидкости, м³/сут', yLabel: 'Давление на устье, атм',
    xName: 'Q', xUnit: 'м³/сут', yUnit: 'атм', hlines: hl,
    markers: tags.concat(op ? [{ x: op.q_liq, y: wh.p_wh, color: C.ink, pulse: true, drop: true, label: `${fmt(op.q_liq, 1)} м³/сут, ${fmt(wh.p_wh, 1)} атм` }] : []) });

  /* 2. дебит от диаметра */
  const rg = r.reg.filter(x => x.q != null), qTop = Math.max(...rg.map(x => x.q), fr ? fr.q_liq : 0, 1) * 1.15;
  s = (b && b.reg) ? [{ name: 'база', color: C.base, dash: '6 4', width: 1.8, x: b.reg.filter(x => x.q != null).map(x => x.d), y: b.reg.filter(x => x.q != null).map(x => x.q), hover: false }] : [];
  s.push({ name: 'дебит жидкости', color: C.pump, x: rg.map(x => x.d), y: rg.map(x => x.q), unit: 'м³/сут' });
  s.push({ name: 'давление на устье', color: CHK, dash: '6 4', width: 1.8, x: rg.map(x => x.d), y: rg.map(x => x.p_wh), unit: 'атм', axis: 'y2' });
  /* две оси: числа и название каждой оси в цвет своей кривой */
  Chart.draw($('#ch-c-reg'), { height: CH(300), series: s, yColor: C.pump, y2Color: CHK, xMin: 2, xMax: Math.max(21, (r.d_show || 0) + 1), yMin: 0, yMax: qTop, y2Min: 0, y2Max: Math.max(...rg.map(x => x.p_wh), 10) * 1.15,
    xLabel: 'Диаметр штуцера, мм', yLabel: 'Дебит жидкости, м³/сут', y2Label: 'Давление на устье, атм', xName: 'd', xUnit: 'мм', yUnit: 'м³/сут',
    hlines: fr ? [{ y: fr.q_liq, color: PAL.ink3, label: on ? 'без штуцера' : 'предел при Pуст = Pлин' }] : [],
    markers: (on && op) ? [{ x: c.choke_d, y: op.q_liq, color: C.ink, pulse: true, label: `${fmt(c.choke_d, 1)} мм: ${fmt(op.q_liq, 1)} м³/сут` }]
      : (eqv && op) ? [{ x: r.d_show, y: op.q_liq, color: C.ink, pulse: true, label: `равноценный штуцер ${dName(r.d_show)} мм: ${fmt(op.q_liq, 1)} м³/сут` }] : [] });

  /* 3. таблица диаметров */
  const qMaxT = Math.max(...rg.map(x => x.q), 1);
  $('#choke-table').innerHTML = `<div class="cab">${r.reg.map(x => `<button type="button" class="cab-row chk${on && Math.abs(x.d - c.choke_d) < 1e-9 ? ' on' : ''}" data-d="${x.d}" title="Поставить этот штуцер">
      <span class="cab-name">${fmt(x.d, x.d % 1 ? 1 : 0)} мм</span>
      <span class="cab-track"><i style="width:${x.q != null ? Math.max(2, x.q / qMaxT * 100) : 0}%;background:${x.critical ? CHK : C.pump}"></i></span>
      <span class="cab-val">${x.q != null ? `<b>${fmt(x.q, 1)} м³/сут</b> · ${fmt(x.p_wh)} атм${x.critical ? ' · крит.' : ''}` : 'не работает'}</span></button>`).join('')}</div>
    <div class="bal-note">Щелчок по строке ставит штуцер. Фиолетовым: критическое истечение. Значения сняты с графика узла, точный расчет идет для выбранного диаметра.</div>`;
  for (const e of $$('#choke-table .cab-row')) e.addEventListener('click', () => setParam('choke_d', Number(e.dataset.d)));
  $('#choke-tab-note').textContent = fr ? `${on ? 'без штуцера' : 'предел при Pуст = Pлин:'} ${fmt(fr.q_liq, 1)} м³/сут` : '';

  /* 4. забой: лифт со штуцером и без */
  const pB = Math.max(c.p_res, ...fin(r.vlp.p).filter(v => v < c.p_res * 1.6)) * 1.05;
  const clip = a => a.map(v => (v != null && v <= pB * 1.2) ? v : null);
  /* без штуцера линейное давление в расчет режима не входит: кривую «в линию» и ее точку показываем только со штуцером */
  s = [{ name: 'кривая притока', color: C.ipr, x: r.ipr.q, y: r.ipr.p, unit: 'атм' }];
  const vs = on ? r.vlp_set : null;   // кривая при заданном Pуст: была на графике до установки штуцера, остается тонким ориентиром
  if (on) s.push({ name: `отток, Pуст = Pлин ${fmt(c.p_line)} атм`, color: C.base, dash: '6 4', width: 1.8, x: r.vlp_free.q, y: clip(r.vlp_free.p), unit: 'атм' });
  if (vs) s.push({ name: `отток, Pуст ${fmt(vs.p_wh)} атм`, color: C.base, width: 1.1, x: vs.q, y: clip(vs.p), unit: 'атм' });
  s.push({ name: on ? `кривая оттока, штуцер ${dName(c.choke_d)} мм` : `кривая оттока, Pуст ${fmt(c.p_wh)} атм`, color: C.vlp, x: r.vlp.q, y: clip(r.vlp.p), unit: 'атм' });
  const mk = op ? [{ x: op.q_liq, y: op.p_wf, color: C.ink, pulse: true, label: `${fmt(op.q_liq, 1)} м³/сут, Pзаб ${fmt(op.p_wf)} атм` }] : [];
  if (on && fr) mk.push({ x: fr.q_liq, y: fr.p_wf, color: C.base, r: 4, note: 'Pуст = Pлин' });
  if (vs && vs.op) mk.push({ x: vs.op.q_liq, y: vs.op.p_wf, color: C.base, r: 3 });   // без подписи: рядом рабочая точка, подпись читалась бы как ее
  Chart.draw($('#ch-c-bot'), { height: CH(300), series: s, xMin: 0, xMax: r.q_aof, yMin: 0, yMax: pB, xLabel: 'Дебит жидкости, м³/сут', yLabel: 'Забойное давление, атм',
    xName: 'Q', xUnit: 'м³/сут', yUnit: 'атм', markers: mk });

  /* 5. характеристика штуцера */
  const ch = r.char, hostCh = $('#ch-c-char');
  hostCh.className = ch ? 'ch' : 'ch placeholder';
  if (!ch) {   // штуцера нет и равноценного ему нет: характеристику строить не для чего, условный диаметр не подставляем
    const why = !op ? 'скважина при заданном давлении на устье не работает'
      : c.p_wh <= c.p_line + 0.05 ? `давление на устье ${fmt(c.p_wh)} атм не выше линейного ${fmt(c.p_line)} атм`
      : 'перепад между устьем и линией меньше, чем на штуцере 30 мм';
    hostCh.textContent = `Штуцер не установлен, и равноценного ему нет: ${why}. Характеристика строится для установленного штуцера: включите его слева.`;
    $('#choke-char-note').textContent = '';
  } else {
  const rc = ch.ratio_crit;
  s = [{ name: 'дебит через штуцер', color: CHK, x: ch.ratio, y: ch.q, unit: 'м³/сут' }];
  const mk5 = (on && op) ? [{ x: Math.min(1, c.p_line / wh.p_wh), y: op.q_liq, color: C.ink, pulse: true, label: `сейчас: ${fmt(c.p_line / wh.p_wh, 2)}` }]
    : (eqv && op) ? [{ x: Math.min(1, c.p_line / c.p_wh), y: op.q_liq, color: C.ink, pulse: true, label: `сейчас: ${fmt(c.p_line / c.p_wh, 2)}` }] : [];
  Chart.draw($('#ch-c-char'), { height: CH(300), series: s, xMin: 0, xMax: 1, yMin: 0, yMax: Math.max(...ch.q, 1) * 1.2, xLabel: 'Давление после / до штуцера', yLabel: 'Дебит жидкости, м³/сут',
    xName: 'P₂/P₁', xUnit: '', yUnit: 'м³/сут', vlines: rc > 0.01 ? [{ x: rc, color: HOT, label: `критическое ${fmt(rc, 2)}` }] : [],
    bands: rc > 0.01 ? [{ x0: 0, x1: rc, color: CHK, label: 'критическое истечение' }] : [], markers: mk5 });
  $('#choke-char-note').textContent = `${dName(ch.d)} мм, вход ${fmt(ch.p_u)} атм`;
  }

  /* 6. давление по пути */
  const cn = r.chain, st = (v, cap, cls) => `<div class="bal-step ${cls || ''}"><b>${v != null ? fmt(v) : '—'}</b><span>${cap}</span></div>`, ar = '<span class="bal-arrow">→</span>';
  const rowp = (col, name, v) => `<li><i style="background:${col}"></i><span>${name}</span><b>${v != null ? (v > 0 ? '−' : '+') + fmt(Math.abs(v), 1) + ' атм' : '—'}</b><em></em></li>`;
  let chain = st(cn.p_res, 'пласт') + ar + st(cn.p_wf, 'забой');
  if (esp && cn.p_int != null) chain += ar + st(cn.p_int, 'прием') + ar + st(cn.p_dis, 'выкид');
  chain += ar + st(cn.p_wh, 'устье') + (on ? ar + st(cn.p_line, 'линия') : '');
  let rows = rowp(C.ipr, 'пласт → забой: депрессия', op ? cn.p_res - cn.p_wf : null);
  if (esp && cn.p_int != null) rows += rowp(C.vlp, 'забой → прием насоса', cn.p_wf - cn.p_int) + rowp(C.pump, 'насос', cn.p_int - cn.p_dis) + rowp(C.vlp, 'выкид → устье: подъем по НКТ', cn.p_dis - cn.p_wh);
  else rows += rowp(C.vlp, 'забой → устье: подъем по НКТ', op ? cn.p_wf - cn.p_wh : null);
  if (on) rows += rowp(CHK, 'устье → линия: штуцер', op ? cn.p_wh - cn.p_line : null);
  $('#choke-chain').innerHTML = `<div class="bal-row"><span>Давление в рабочей точке, атм</span></div><div class="bal-chain top">${chain}</div>
    <div class="bal-row"><span>Где оно теряется</span></div><ul class="bal-legend">${rows}</ul>
    <div class="bal-note">${op ? 'минус: давление падает, плюс: растет' : 'рабочей точки нет'}</div>`;
  renderMsgs($('#msg-choke'), r.messages);
}

/* ---------- значок вкладки браузера: тот же знак, что в шапке, цвета берем из палитры ----------
   Под знаком светлая подложка со скругленными углами: глаза и усы темные, и на темной полосе вкладок
   (режим инкогнито, темная тема браузера) без подложки от знака оставалась одна шляпа */
function setFavicon() {
  const svg = $('.logo svg'), cs = getComputedStyle(document.documentElement), v = n => cs.getPropertyValue(n).trim();
  if (!svg) return;
  const src = svg.outerHTML.replace(/<svg [^>]*>/, `<svg xmlns="http://www.w3.org/2000/svg" viewBox="1 4 46 46"><rect x="1" y="4" width="46" height="46" rx="11" fill="${v('--panel')}"/>`)
    .replace('class="lg-hat"', `fill="${v('--vlp')}"`).replace('class="lg-brim"', `fill="none" stroke="${v('--vlp')}" stroke-width="4.4" stroke-linecap="round"`).replace(/class="lg-ink"/g, `fill="${v('--ink')}"`);
  $('link[rel="icon"]').href = 'data:image/svg+xml,' + encodeURIComponent(src);
}

/* ---------- один график на всю область вместо плитки ---------- */
const ZOOM_TABS = ['pvt', 'natural', 'esp', 'sep', 'bench', 'motor', 'choke', 'ann', 'temp'];
const ZOOM_ICON = {
  open: '<svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9.5 2.5h4v4M13.5 2.5 9 7M6.5 13.5h-4v-4M2.5 13.5 7 9"/></svg>',
  close: '<svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M13.5 6.5h-4v-4M9.5 6.5 14 2M2.5 9.5h4v4M6.5 9.5 2 14"/></svg>',
};
const isZoomed = () => state.zoom[state.tab] != null && !(state.tab === 'pvt' && state.pvtV === 'path');
const zoomCards = tab => [...$('#page-' + tab + ' .charts').children].filter(c => c.classList.contains('card'));
function zoomName(card) {
  if (card.dataset.zname) return card.dataset.zname;
  let n = [...$('h2', card).childNodes].filter(x => x.nodeType === 3).map(x => x.textContent).join('').trim();
  if (n.length > 26 && n.includes(':')) n = n.split(':')[0];   // длинный заголовок: берем часть до двоеточия
  return n;
}
function initZoom() {
  for (const tab of ZOOM_TABS) {
    zoomCards(tab).forEach((c, i) => {
      if (!$('.ch', c)) return;   // карточки без графика (балансы, списки) не разворачиваются
      c.classList.add('z-able');
      c.insertAdjacentHTML('beforeend', `<button type="button" class="zoom-btn" data-z="${i}"></button>`);
    });
    $('#page-' + tab + ' .charts').insertAdjacentHTML('beforeend', '<div class="zoom-bar"></div>');   // в конец, чтобы не сбить порядок карточек; наверх ставится стилями
  }
  document.addEventListener('click', e => {
    const b = e.target.closest('.zoom-btn, .zoom-bar button');
    if (!b) return;
    const i = b.dataset.z === '' ? null : Number(b.dataset.z);
    setZoom(state.tab, b.classList.contains('zoom-btn') && state.zoom[state.tab] === i ? null : i);
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && ZOOM_TABS.includes(state.tab) && isZoomed() && !/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) setZoom(state.tab, null);
  });
  syncZoom();
}
function setZoom(tab, i) {
  if (i == null) delete state.zoom[tab]; else state.zoom[tab] = i;
  save(); syncZoom(); layoutMode(); render(tab);
}
function syncZoom() {
  for (const tab of ZOOM_TABS) {
    const page = $('#page-' + tab), cards = zoomCards(tab);
    let z = state.zoom[tab];
    if (z != null && !(cards[z] && cards[z].classList.contains('z-able'))) { delete state.zoom[tab]; z = null; }
    page.classList.toggle('zoomed', z != null);
    cards.forEach((c, i) => {
      c.classList.toggle('z-on', i === z);
      const b = $('.zoom-btn', c);
      if (!b) return;
      const t = i === z ? 'Вернуть все графики (Esc)' : 'Развернуть график на всю область';
      if (b.title !== t) { b.innerHTML = i === z ? ZOOM_ICON.close : ZOOM_ICON.open; b.title = t; b.setAttribute('aria-label', t); }
    });
    const html = z == null ? '' : cards.map((c, i) => c.classList.contains('z-able') ? `<button type="button" class="${i === z ? 'on' : ''}" data-z="${i}">${zoomName(c)}</button>` : '').join('') +
      '<button type="button" class="zb-all" data-z="" title="Вернуть плитку (Esc)">Все графики</button>';
    const bar = $('.zoom-bar', page);
    if (bar.innerHTML !== html) bar.innerHTML = html;
  }
}

/* ---------- пояснения справа: можно свернуть в узкую полосу ---------- */
function initNotes() {
  for (const info of $$('.info')) {
    for (const cd of $$(':scope > .card', info)) {   // «Скрыть» в заголовке каждой карточки: и у пояснений, и у заданий
      let head = $(':scope > .card-head', cd);
      const h2 = $(':scope > h2', cd);
      if (!head && h2) { head = document.createElement('div'); head.className = 'card-head'; cd.insertBefore(head, h2); head.appendChild(h2); }
      if (head) head.insertAdjacentHTML('beforeend', '<button type="button" class="notes-hide" title="Свернуть пояснения и задания: графикам будет больше места">Скрыть</button>');
    }
    info.insertAdjacentHTML('beforeend', '<button type="button" class="notes-rail" title="Показать пояснения и задания"><span class="nr-arrow" aria-hidden="true">‹</span><span>Пояснения и задания</span><b class="nr-badge hidden"></b></button>');
  }
  document.addEventListener('click', e => {
    const sd = e.target.closest('#side-hide, #side-rail');
    if (!sd && !e.target.closest('.notes-hide, .notes-rail')) return;
    if (sd) state.side = !state.side; else state.notes = !state.notes;
    save(); syncNotes(); layoutMode(); render(state.tab);
    if (state.tab === 'sens') { renderSens(); renderFam(); }
  });
  syncNotes();
}
function syncNotes() {
  document.body.classList.toggle('no-notes', !state.notes);
  document.body.classList.toggle('no-side', !state.side);
  const pn = (META.presets.find(p => p.id === state.preset) || {}).name;
  $('#side-rail').title = 'Показать параметры скважины' + (pn ? `: ${pn}` : '');
  const page = $('#page-' + state.tab), badge = page && $('.nr-badge', page);
  if (!badge) return;
  const n = $$('.msgs .msg.warn, .msgs .msg.bad', page).length;   // свернуто, а в пояснениях есть предупреждение: показываем метку
  badge.textContent = n; badge.classList.toggle('hidden', !n);
  $('.notes-rail', page).title = 'Показать пояснения и задания' + (n ? ` (предупреждений: ${n})` : '');
}
function renderMsgs(host, msgs) {
  host.innerHTML = (msgs && msgs.length)
    ? msgs.map(m => `<div class="msg${m.level === 'info' ? '' : ' ' + m.level}">${m.text}</div>`).join('')
    : '<div class="msg ok">Замечаний нет: скважина работает штатно.</div>';
}
function render(tab, again = 0) {
  layoutMode();
  setTimeout(syncNotes, 0);
  setTimeout(syncZoom, 0);   // названия графиков в полосе могли измениться (типоразмер насоса, сепаратор)
  if (tab === 'pvt') renderPvt();
  if (tab === 'natural') renderNatural();
  if (tab === 'esp') renderEsp();
  if (tab === 'sep') renderSep();
  if (tab === 'bench') renderBench();
  if (tab === 'motor') renderMotor();
  if (tab === 'choke') renderChoke();
  if (tab === 'ann') renderAnn();
  if (tab === 'temp') renderTemp();
  if (tab === 'well') renderWell();
  if (tab === 'prof') renderProf();
  if (again < 3 && growRows(tab)) render(tab, again + 1);
}

/* ---------- вкладка 4: конструкция ---------- */
function renderWell() {
  const lift = state.wellMode, r = state.res[lift];
  $$('#well-mode button').forEach(x => x.classList.toggle('on', x.dataset.v === lift));
  if (!r) return;
  const c = r.case, op = r.op, esp = lift === 'esp';
  const tub = META.tubing.find(t => Math.abs(t.d - c.d_tub) < 0.05), cas = META.casing.find(t => Math.abs(t.d - c.d_cas) < 0.05);
  const pump = META.pumps.find(p => String(p.id) === String(c.pump_id));
  const gs = META.gas_separators.find(g => g.id === c.gas_sep);
  const tubName = tub ? tub.name.split(' (')[0] : 'НКТ', casName = cas ? cas.name.split(' (')[0] : 'Эксплуатационная колонна';
  const hTub = esp ? c.h_pump : c.h_perf;
  // со штуцером устьевое давление не задано, а посчитано: показываем его, а не число из поля
  const chk = c.choke_d > 0, pwh = chk && op && r.wellhead ? r.wellhead.p_wh : c.p_wh;
  const labels = [
    { above: true, title: 'Устье', lines: [`Pуст = ${fmt(pwh)} атм` + (esp ? `, Pзатр = ${fmt(c.p_cas)} атм` : '')].concat(chk ? [`штуцер ${fmt(c.choke_d, 1)} мм, в линию ${fmt(c.p_line)} атм`] : [], op ? [`Qж = ${fmt(op.q_liq, 1)} м³/сут`] : ['скважина не работает']) },
    { h: hTub * 0.24, at: 'cas', title: casName.replace('ЭК', 'Экспл. колонна'), lines: [`внутр. диаметр ${fmt(c.d_cas, c.d_cas % 1 ? 1 : 0)} мм`] },
    { h: hTub * 0.52, at: 'tub', title: tubName, lines: [`внутр. диаметр ${fmt(c.d_tub, c.d_tub % 1 ? 1 : 0)} мм`, `спущены до ${fmt(hTub)} м`] },
  ];
  if (esp) {
    if (op) labels.push({ h: op.h_dyn, at: 'cas', color: C.ipr,
      title: op.annulus === 'blown' ? 'Уровень отжат до приема' : op.annulus === 'full' ? 'Затруб залит до устья' : `Динамический уровень ${fmt(op.h_dyn)} м`,
      lines: [`насос под уровнем на ${fmt(op.submergence)} м`, `газ над уровнем: ${fmt(op.p_level, 1)} атм`] });
    const pl = [`${c.stages} ступеней, ${fmt(c.freq, 1)} Гц`, `глубина спуска ${fmt(c.h_pump)} м`];
    if (c.gas_sep > 0 && gs) pl.push('газосепаратор ' + gs.name);
    if (op) pl.push(`Pприем ${fmt(op.p_int)} → Pвыкид ${fmt(op.p_dis)} атм`);
    labels.push({ h: c.h_pump, pumpBody: true, at: 'pump', color: C.pump, title: pump ? pump.name : 'ЭЦН', lines: pl });
  }
  const rl = [`Pпл = ${fmt(c.p_res)} атм`];
  if (op) rl.unshift(`Pзаб = ${fmt(op.p_wf)} атм`), rl.push(`депрессия ${fmt(op.drawdown)} атм`);
  labels.push({ h: c.h_perf, at: 'cas', perf: true, title: `Перфорация ${fmt(c.h_perf)} м`, lines: rl });
  // режимы течения: участки одного режима собираем в одну строку подписи
  const pr = r.profile, segs = pr && pr.flow ? pr.flow : [];
  const vm = pr ? pr.vsl.map((v, i) => v + pr.vsg[i]) : [], ga = pr ? pr.hl.map(v => 1 - v) : [];
  const span = (arr, s, d, k = 1) => { const v = arr.filter((_, i) => pr.h[i] >= s.h0 - 40 && pr.h[i] <= s.h1 + 40).map(x => fmt(x * k, d)); return v.length ? (v[0] === v[v.length - 1] ? v[0] : `${v[v.length - 1]} → ${v[0]}`) : '—'; };
  const rng = s => `${fmt(Math.round(s.h0 / 10) * 10)}–${fmt(Math.round(s.h1 / 10) * 10)}`;
  for (const s of segs) s.tip = `${s.name[0].toUpperCase() + s.name.slice(1)}: ${rng(s)} м\n` + (s.code === 'liq' ? 'течет одна жидкость' : `газ занимает ${span(ga, s, 0, 100)}% сечения`) + `\nскорость ${span(vm, s, 2)} м/с (снизу вверх)`;
  const names = [...new Set(segs.map(s => s.name))];
  $('#well-flow').innerHTML = segs.length ? names.map(n => { const g = []; for (const s of segs) if (s.name === n) { const p = g[g.length - 1]; if (p && Math.abs(p.h1 - s.h0) < 1) p.h1 = s.h1; else g.push({ color: s.color, h0: s.h0, h1: s.h1 }); } return `<span><i style="background:${g[0].color}"></i><b>${n}</b> ${g.map(rng).join(', ')} м</span>`; }).join('') : '<span>Скважина не работает, потока нет.</span>';
  const ab = $('#well-anim');
  ab.classList.toggle('off', !state.anim); ab.disabled = !segs.length;
  ab.title = state.anim ? 'Остановить движение потока' : 'Запустить движение потока'; ab.setAttribute('aria-label', ab.title);
  Chart.flowRun(state.anim);
  // где в НКТ появляется свободный газ: граница участка без газа и участка с газом над ним
  const gi = segs.findIndex((s, i) => i && s.code === 'liq' && segs[i - 1].code !== 'liq' && s.h0 < (esp ? c.h_pump : c.h_perf) - 1);
  const hg = gi > 0 ? segs[gi].h0 : null, nTub = pr && pr.n_tub ? pr.n_tub : pr ? pr.h.length : 0;
  const gasMk = hg ? [{ x: Chart.interp(pr.h.slice(0, nTub), pr.p.slice(0, nTub), hg), y: hg, color: C.vlp, r: 4.5, note: `газ выше ${fmt(Math.round(hg / 10) * 10)} м`, noteColor: C.vlp }] : [];
  Chart.well($('#ch-well'), { flow: segs.length ? { segs, h: pr.h, v: vm, a: ga, nt: pr.n_tub || 0 } : null, height: CH(560), lift, h_perf: c.h_perf, h_pump: c.h_pump, d_tub: c.d_tub, d_cas: c.d_cas,
    working: !!op, h_dyn: op ? op.h_dyn : null, gasSep: esp && c.gas_sep > 0, labels });
  profileChart($('#ch-well-prof'), r, null, { height: CH(560), markers: gasMk,
    hlines: esp && op ? [{ y: op.h_dyn, color: PAL.ink3, label: 'динамический уровень' }] : [] });

  const row = (k, v, u) => `<dt>${k}</dt><dd>${v}${u ? `<small>${u}</small>` : ''}</dd>`;
  const sec = (name, color, rows) => `<h3><i style="background:${color}"></i>${name}</h3><dl>${rows.join('')}</dl>`;
  let h = sec('Пласт', C.ipr, [row('Пластовое давление', fmt(c.p_res), 'атм'), row('Продуктивность', fmt(c.pi, 2), 'м³/сут/атм'),
    row('Давление насыщения', fmt(r.pb), 'атм'), row('Пластовая температура', fmt(c.t_res), '°C'), row('Потенциал (AOF)', fmt(r.q_aof), 'м³/сут')]);
  const fl = r.fluid || {};
  h += sec('Флюид', PAL.ink3, [row('Обводненность', fmt(c.fw), '%'), row('Газосодержание', fmt(fl.rsb_eff), 'м³/м³'), row('Газовый фактор', fmt(fl.rp_eff), 'м³/м³'),
    row('Плотность нефти', fmt(c.rho_oil), 'кг/м³'), row('Плотность воды', fmt(c.rho_wat), 'кг/м³'), row('Плотность газа по воздуху', fmt(c.gamma_gas, 2), ''),
    row('Объемный коэф. при Pнас', fmt(fl.bob, 3), 'м³/м³'), row('Вязкость при Pнас', fmt(fl.muob, fl.muob < 10 ? 2 : 1), 'сП')]);
  h += sec('Конструкция', C.vlp, [row('Перфорация', fmt(c.h_perf), 'м'), row(casName, fmt(c.d_cas, c.d_cas % 1 ? 1 : 0), 'мм внутр.'),
    row(tubName, fmt(c.d_tub, c.d_tub % 1 ? 1 : 0), 'мм внутр.'), row('Башмак НКТ', fmt(hTub), 'м'), row(chk ? 'Устьевое давление (расчет)' : 'Устьевое давление', chk && !op ? '—' : fmt(pwh), 'атм')]
    .concat(chk ? [row('Штуцер', fmt(c.choke_d, 1), 'мм'), row('Линейное давление', fmt(c.p_line), 'атм')] : []));
  if (esp) h += sec('ЭЦН', C.pump, [row('Насос', pump ? pump.name : '—', ''), row('Ступеней', c.stages, 'шт'), row('Частота', fmt(c.freq, 1), 'Гц'),
    row('Глубина спуска', fmt(c.h_pump), 'м'), row('Газосепаратор', c.gas_sep > 0 && gs ? gs.name : 'нет', ''), row('Затрубное давление', fmt(c.p_cas), 'атм')]);
  const mode = [row('Способ', esp ? 'ЭЦН' : 'фонтан', '')];
  if (op) {
    mode.push(row('Дебит жидкости', fmt(op.q_liq, 1), 'м³/сут'), row('Дебит нефти', fmt(op.q_oil, 1), 'м³/сут'), row('Забойное давление', fmt(op.p_wf), 'атм'), row('Депрессия', fmt(op.drawdown), 'атм'));
    if (esp) mode.push(row('Давление на приеме', fmt(op.p_int), 'атм'), row('Давление на выкиде', fmt(op.p_dis), 'атм'), row('Перепад на насосе', fmt(op.dp_pump), 'атм'),
      row('Жидкость на приеме', fmt(op.q_liq_rc, 1), 'м³/сут'), row('Смесь в насос', fmt(op.q_mix, 1), 'м³/сут'), row('Газ на приеме', fmt(op.gas_pump * 100), '%'), row('Динамический уровень', fmt(op.h_dyn), 'м'));
  } else mode.push(row('Состояние', 'не работает', ''));
  h += sec('Режим', C.ink, mode);
  $('#well-pass').innerHTML = h;
}

/* ---------- вкладка «Графики»: профили по глубине в рабочей точке ---------- */
const PROF_VIEWS = ['p', 't', 'gas', 'v', 'rho', 'grad', 'map', 'all'];
function setProfV(v) { state.profV = PROF_VIEWS.includes(v) ? v : 'p'; save(); renderProf(); }
function renderProf() {
  const lift = state.wellMode, r = state.res[lift];
  $$('#prof-mode button').forEach(x => x.classList.toggle('on', x.dataset.v === lift));
  const V = state.profV, on = v => v === 'map' ? V === 'map' : (V === 'all' || V === v);   // карта не про глубину: в плитку из шести профилей не входит
  $$('#prof-view button').forEach(x => x.classList.toggle('on', x.dataset.v === V));
  $('#prof-charts').classList.toggle('one', V !== 'all');
  for (const cd of $$('#prof-charts .card')) { cd.classList.toggle('hidden', !on(cd.dataset.view)); $('.card-head', cd).title = V === 'all' ? 'Открыть крупно' : ''; }
  if (!r) return;
  const pr = r.profile, c = r.case, op = r.op, ids = ['ch-p-t', 'ch-p-gas', 'ch-p-v', 'ch-p-rho', 'ch-p-grad'];
  const corr = (META.correlations.find(x => x.id === c.corr) || {}).name || '';
  $('#prof-cond').textContent = op ? `рабочая точка: Qж = ${fmt(op.q_liq, 1)} м³/сут, Pзаб = ${fmt(op.p_wf)} атм` : 'скважина не работает';
  $('#prof-name').textContent = `корреляция потока: ${corr}`;
  const H = V === 'all' ? CH() : CH(560);
  if (on('p')) profileChart($('#ch-p-p'), r, null, { height: H });
  if (!pr) {
    for (const id of ids.concat('ch-p-map')) { const e = $('#' + id); e.className = 'ch placeholder'; e.textContent = 'Скважина не работает, профиля нет.'; }
    $('#prof-map-note').textContent = $('#prof-map-hint').textContent = '';
    $('#prof-t-note').textContent = $('#prof-reg-note').textContent = '';
    renderMsgs($('#msg-prof'), [{ level: 'bad', text: `Скважина ${lift === 'esp' ? 'с этим насосом' : 'сама'} не работает: рабочей точки нет, строить профили не по чему. ${lift === 'esp' ? '' : 'Переключите на ЭЦН.'}` }]);
    return;
  }
  for (const id of ids) $('#' + id).className = 'ch';
  const h = pr.h, nt = pr.n_tub || 0, hp = c.h_perf;
  const base = { height: H, invertY: true, hover: 'y', yMin: 0, yMax: hp * 1.06, yLabel: 'Глубина, м', yName: 'Глубина', yUnit: 'м',
    hlines: nt ? [{ y: pr.h_pump, color: C.pump, label: 'насос' }] : [] };
  const top = arr => Math.max(...arr);
  const pc = arr => arr.map(v => v * 100);

  /* температура */
  let ss = [];
  if (nt || pr.t_calc) ss.push({ name: pr.t_calc ? 'порода' : 'без нагрева в насосе', color: C.base, dash: '6 4', width: 1.8, x: pr.t_line.t, y: pr.t_line.h, unit: '°C' });
  ss.push({ name: 'температура флюида', color: PAL.bad, x: pr.t, y: h, unit: '°C' });
  $('#prof-t-note').textContent = pr.t_calc ? 'рассчитана по теплообмену с породой' : 'принята линейной';
  if (on('t')) Chart.draw($('#ch-p-t'), Object.assign({}, base, { series: ss, xMin: 0, xMax: Math.ceil(top(pr.t) * 1.1 / 10) * 10, xLabel: 'Температура, °C',
    markers: [{ x: pr.t[0], y: 0, color: PAL.bad, r: 4, note: `Tуст ${fmt(pr.t[0])}` }, { x: pr.t[h.length - 1], y: hp, color: PAL.bad, r: 4, note: `${pr.t_calc ? 'Tзаб' : 'Tпл'} ${fmt(pr.t[h.length - 1])}` }] }));

  /* газ и режим течения */
  const gasSec = pr.hl.map(v => (1 - v) * 100);
  ss = [{ name: 'доля газа в расходе', color: PAL.ink2, dash: '5 4', width: 1.8, x: pc(pr.gas), y: h, unit: '%' },
    { name: 'доля газа в сечении трубы', color: C.ink, x: gasSec, y: h, unit: '%' }];
  $('#prof-reg-note').textContent = pr.regimes.length ? pr.regime_src : 'режимы не различаются';
  if (on('gas')) Chart.draw($('#ch-p-gas'), Object.assign({}, base, { series: ss, xMin: 0, xMax: 100, xLabel: 'Объемная доля газа, %',
    ybands: pr.regimes.map(g => ({ y0: g.h0, y1: g.h1, color: g.color, label: g.name })) }));

  /* скорости */
  const vm = pr.vsl.map((v, i) => v + pr.vsg[i]);
  ss = [{ name: 'смесь', color: C.base, dash: '6 4', width: 1.8, x: vm, y: h, unit: 'м/с' },
    { name: 'жидкость', color: C.ipr, x: pr.vsl, y: h, unit: 'м/с' }, { name: 'газ', color: C.vlp, x: pr.vsg, y: h, unit: 'м/с' }];
  if (on('v')) Chart.draw($('#ch-p-v'), Object.assign({}, base, { series: ss, xMin: 0, xMax: Math.max(0.1, top(vm) * 1.1), xLabel: 'Приведенная скорость, м/с' }));

  /* плотность */
  ss = [{ name: 'если бы газ не проскальзывал', color: PAL.ink2, dash: '5 4', width: 1.8, x: pr.rho_ns, y: h, unit: 'кг/м³' },
    { name: 'смесь в трубе', color: C.ink, x: pr.rho, y: h, unit: 'кг/м³' }];
  if (on('rho')) Chart.draw($('#ch-p-rho'), Object.assign({}, base, { series: ss, xMin: 0, xMax: Math.ceil(top(pr.rho) * 1.08 / 100) * 100, xLabel: 'Плотность, кг/м³' }));

  /* градиент */
  const tot = pr.dpg.map((v, i) => v + pr.dpf[i]);
  ss = [{ name: 'всего', color: C.ink, x: tot, y: h, unit: 'атм/100 м' }, { name: 'вес столба', color: C.ipr, x: pr.dpg, y: h, unit: 'атм/100 м' },
    { name: 'трение', color: C.vlp, x: pr.dpf, y: h, unit: 'атм/100 м' }];
  if (on('grad')) Chart.draw($('#ch-p-grad'), Object.assign({}, base, { series: ss, xMin: 0, xMax: Math.max(1, top(tot) * 1.1), xLabel: 'Градиент давления, атм на 100 м' }));

  /* карта режимов */
  if (on('map')) {
    const mp = pr.map, host = $('#ch-p-map');
    if (!mp) {
      host.className = 'ch placeholder';
      host.textContent = 'Корреляция Хагедорна-Брауна режимы течения не различает, карты у нее нет. Выберите Ансари или Беггса-Брилла (модель потока в трубе, слева).';
      $('#prof-map-note').textContent = $('#prof-map-hint').textContent = '';
    } else {
      host.className = 'ch';
      const tr = mp.track, n = tr.h.length;
      $('#prof-map-note').textContent = `${mp.src}, НКТ ${fmt(mp.d, mp.d % 1 ? 1 : 0)} мм`;
      let t = `Фон: границы режимов для свойств флюида на устье (${fmt(mp.p)} атм, ${fmt(mp.t)} °C). Точки: ствол скважины, цвет точки это режим по свойствам на ее глубине.`;
      if (!n) t += ' Свободного газа в НКТ нет, поэтому точек на карте нет.';
      else if (tr.other) t += ` С глубиной границы немного сдвигаются: ${tr.other} из ${n} точек по своим свойствам в другом режиме, чем фон под ними.`;
      if (tr.h.length && tr.h[n - 1] < (nt ? pr.h_pump : hp) - 1) t += ` Глубже ${fmt(tr.h[n - 1], 0)} м свободного газа в НКТ нет.`;
      if (mp.below_pump) t += ' Участок под насосом (колонна, другой диаметр) на карту не нанесен.';
      if (c.corr === 0) t += ' У Беггса-Брилла это карта для горизонтальной трубы: по ней выбирается формула доли жидкости.';
      $('#prof-map-hint').textContent = t;
      Chart.regimeMap(host, { height: H, map: mp, track: tr, xLabel: 'Приведенная скорость газа, м/с', yLabel: 'Приведенная скорость жидкости, м/с',
        ends: ['устье', n ? `${fmt(tr.h[n - 1], 0)} м` : ''] });
    }
  }

  renderMsgs($('#msg-prof'), pr.notes);
}

/* ---------- база ---------- */
function syncPinButtons() {
  for (const t of ['natural', 'esp', 'pvt', 'bench', 'sep', 'motor', 'choke', 'ann']) {
    $(`[data-unpin=${t}]`).classList.toggle('hidden', !state.base[t]);
    $(`[data-pin=${t}]`).textContent = state.base[t] ? 'Обновить базу' : 'Запомнить как базу';
  }
}

/* ---------- вкладка 3 ---------- */
function markStale() {
  for (const id of ['ch-tornado', 'ch-fam']) {
    const e = $('#' + id);
    if (e.classList.contains('chart')) e.style.opacity = 0.45;
  }
  $('#ch-fam-q').style.opacity = 0.45;
  setStatus('', 'параметры изменены: перестройте');
}
/* по каким параметрам построены графики: если они уже другие, график бледнеет до перестройки */
const sensSig = () => state.sens.mode + JSON.stringify(state.case);
const sensWait = (id, text) => { const e = $('#' + id); if (e.classList.contains('placeholder')) e.textContent = text; };
/* первый заход на вкладку: сразу строим оба графика, чтобы экран не стоял пустым */
async function autoSens() {
  if (state.sens.data || state.sens.auto) return;
  state.sens.auto = true;
  sensWait('ch-fam', 'Построю после торнадо…');
  // Фонтан не работает, а насос задан: первое торнадо и семейство строим для ЭЦН, иначе там одно «стоп»
  if (state.sens.mode === 'natural') {
    try {
      const nat = await post('/api/calc', { case: Object.assign({}, state.case, { lift: 'natural' }) }, 'sens');
      if (!nat.op && state.case.pump_id) {
        state.sens.mode = 'esp';
        $$('#sens-mode button').forEach(x => x.classList.toggle('on', x.dataset.v === 'esp'));
        syncControls(); fillFamKeys();
      }
    } catch (e) { console.error(e); }
  }
  await runSens();
  if (!state.fam.data) await runFam();
}
async function runSens() {
  const btn = $('#sens-run');
  btn.disabled = true;
  setStatus('busy', 'считаю торнадо…');
  sensWait('ch-tornado', 'Считаю торнадо…');
  const sig = sensSig();
  try {
    state.sens.delta = Number($('#sens-delta').value);
    state.sens.data = await post('/api/sens', { case: Object.assign({}, state.case, { lift: state.sens.mode }), delta: state.sens.delta }, 'sens');
    state.sens.sig = sig;
    if (state.tab === 'sens') renderSens();
    setStatus('', 'готов');
  } catch (e) { setStatus('err', 'ошибка расчета'); console.error(e); sensWait('ch-tornado', 'Нажмите «Построить».'); }
  btn.disabled = false;
}
function renderSens() {
  const d = state.sens.data, host = $('#ch-tornado');
  if (!d) return;
  const fit = MODE === 'wide';   // на широком экране графики делят высоту окна
  host.className = fit ? 'ch' : '';
  host.style.opacity = state.sens.sig === sensSig() ? 1 : 0.45;
  const m = state.sens.metric;
  const rows = d.rows.map(r => ({ name: r.name, unit: r.unit, lo: r.lo, hi: r.hi, vLo: r[m + '_lo'], vHi: r[m + '_hi'], okLo: r.ok_lo, okHi: r.ok_hi }))
    .sort((a, b) => Math.abs(b.vHi - b.vLo) - Math.abs(a.vHi - a.vLo));
  Chart.tornado(host, rows, d.base[m], { xLabel: (m === 'q_liq' ? 'Дебит жидкости' : 'Дебит нефти') + ', м³/сут', colorLo: C.ipr, colorHi: C.vlp, height: fit ? 'fit' : 0, reserve: d.base.ok ? 0 : 64 });
  if (!d.base.ok) {
    const n = document.createElement('div');
    n.className = 'msg warn';
    n.textContent = 'В базовом варианте скважина не работает (дебит 0). Торнадо показывает, какие изменения ее запускают.';
    host.appendChild(n);
  }
}
function famKeys() {
  const keys = META.params.filter(p => p.key !== 'p_cas' && p.group !== 'Стенд' && (state.sens.mode === 'esp' || p.group !== 'ЭЦН')).map(p => [p.key, p.name]);
  keys.push(['corr', 'Модель потока в трубе']);
  return keys;
}
function fillFamKeys() {
  const sel = $('#fam-key'), cur = sel.value;
  sel.innerHTML = '';
  for (const [k, n] of famKeys()) sel.add(new Option(n, k));
  sel.value = Array.from(sel.options).some(o => o.value === cur) ? cur : 'fw';
  famDefaults();
}
function famDefaults() {
  const key = $('#fam-key').value;
  const isCorr = key === 'corr';
  for (const e of $$('.fam-range')) e.classList.toggle('hidden', isCorr);
  if (isCorr) return;
  const p = META.params.find(x => x.key === key);
  let v = Number(state.case[key]);
  if (p.auto && !(v > 0)) v = effective(key) || p.min;   // параметр в режиме «авто»: отталкиваемся от расчетного значения
  let a = Math.max(p.min, v * 0.5), b = Math.min(p.max, v * 1.5);
  if (key === 'fw') { a = 0; b = 90; }
  if (key === 'h_pump') b = Math.min(b, state.case.h_perf - 50);
  const d = decimals(p.step);
  $('#fam-from').value = numText(a, d); $('#fam-to').value = numText(b, d);
  $('#fam-from').dataset.step = $('#fam-to').dataset.step = p.step;
}
async function runFam() {
  const btn = $('#fam-run');
  btn.disabled = true;
  setStatus('busy', 'считаю семейство…');
  sensWait('ch-fam', 'Считаю семейство кривых…');
  const sig = sensSig();
  try {
    const key = $('#fam-key').value;
    let values;
    if (key === 'corr') values = META.correlations.map(c => c.id);
    else {
      let a = parseNum($('#fam-from').value), b = parseNum($('#fam-to').value);
      if (!isFinite(a) || !isFinite(b)) { famDefaults(); a = parseNum($('#fam-from').value); b = parseNum($('#fam-to').value); }   // пустое или нечисловое поле: диапазон по умолчанию
      const n = Number($('#fam-n').value);
      const st = META.params.find(x => x.key === key).step;
      values = Array.from({ length: n }, (_, i) => Number((Math.round((a + (b - a) * i / (n - 1)) / st) * st).toFixed(4)));
    }
    state.fam.data = await post('/api/family', { case: Object.assign({}, state.case, { lift: state.sens.mode }), key, values }, 'fam');
    state.fam.sig = sig;
    if (state.tab === 'sens') renderFam();
    setStatus('', 'готов');
  } catch (e) { setStatus('err', 'ошибка расчета'); console.error(e); sensWait('ch-fam', 'Нажмите «Построить».'); }
  btn.disabled = false;
}
function renderFam() {
  const d = state.fam.data, host = $('#ch-fam'), hq = $('#ch-fam-q');
  if (!d) return;
  const fit = MODE === 'wide';
  host.className = fit ? 'ch' : ''; host.style.opacity = hq.style.opacity = state.fam.sig === sensSig() ? 1 : 0.45;
  const n = d.items.length;
  const col = i => FAM_COLORS[n <= 1 ? 0 : Math.round(i * (6 / (n - 1)))] || FAM_COLORS[i % FAM_COLORS.length];
  const p = META.params.find(x => x.key === d.key);
  const lab = it => d.key === 'corr' ? (META.correlations.find(c => c.id === it.value) || {}).name : `${fmt(it.value, p ? decimals(p.step) : 0)} ${d.unit}`;
  const s = [], mk = [];
  let xMax = 0, yMax = 0;
  d.items.forEach((it, i) => {
    s.push({ name: 'IPR', legend: false, color: col(i), dash: '5 4', width: 1.7, x: it.q, y: it.ipr, hover: false });
    s.push({ name: lab(it), color: col(i), width: 2.2, x: it.q, y: it.vlp });
    if (it.op) mk.push({ x: it.op.q_liq, y: it.op.p_wf, color: col(i), r: 5 });
    xMax = Math.max(xMax, it.q_aof); yMax = Math.max(yMax, ...it.ipr);
  });
  const main = () => Chart.draw(host, { height: fit ? 'fit' : 420, series: s, markers: mk, xMin: 0, xMax: xMax * 1.03, yMin: 0, yMax: yMax * 1.15,
    xLabel: 'Дебит жидкости, м³/сут   (сплошные: VLP, пунктир: IPR, точки: рабочий режим)', yLabel: 'Забойное давление, атм', xName: 'Q', xUnit: 'м³/сут', yUnit: 'атм' });
  // сначала правая часть: от нее зависит, сколько высоты достанется кривым
  if (d.key === 'corr') {
    hq.className = 'msgs fam-msgs';
    hq.innerHTML = d.items.map(it => `<div class="msg">${lab(it)}: ${it.op ? `<b>${fmt(it.op.q_liq, 1)}</b> м³/сут при забойном ${fmt(it.op.p_wf, 0)} атм` : 'скважина не работает'}</div>`).join('') +
      '<div class="msg warn">Модели потока дают разный ответ на одних и тех же данных. В инженерной практике модель настраивают по замерам.</div>';
    main();
  } else {
    hq.innerHTML = '';
    hq.className = fit ? 'ch' : '';
    main();
    Chart.draw(hq, { height: fit ? 'fit' : 420, xLabel: `${d.name}${d.unit ? ', ' + d.unit : ''}`, yLabel: 'Дебит, м³/сут', yMin: 0, xName: d.name, xUnit: d.unit, yUnit: 'м³/сут',
      series: [
        { name: 'жидкость', color: C.ink, dots: true, x: d.items.map(i => i.value), y: d.items.map(i => i.op ? i.op.q_liq : 0) },
        { name: 'нефть', color: C.vlp, dots: true, x: d.items.map(i => i.value), y: d.items.map(i => i.op ? i.op.q_oil : 0) },
      ] });
  }
}

/* ---------- вкладки, сохранение ---------- */
/* телефон: вместо ряда вкладок список разделов со стрелками «назад» и «вперед» */
function initTabPick() {
  const sel = $('#tab-sel');
  for (const g of $$('#tabs .tab-group')) {
    const og = document.createElement('optgroup');
    og.label = $('.tab-cap', g).textContent;
    for (const b of $$('button', g)) og.append(new Option(b.textContent.trim().replace(/^(\d+)\s+/, '$1. '), b.dataset.tab));
    sel.append(og);
  }
  const go = i => { const b = $$('#tabs button')[i]; if (b) b.click(); };
  sel.addEventListener('change', () => go(sel.selectedIndex));
  for (const b of $$('#tab-pick button')) b.addEventListener('click', () => go(sel.selectedIndex + Number(b.dataset.step)));
}
function syncTabPick() {
  const sel = $('#tab-sel');
  sel.selectedIndex = Array.from($$('#tabs button')).findIndex(b => b.classList.contains('on'));
  for (const b of $$('#tab-pick button')) b.disabled = !sel.options[sel.selectedIndex + Number(b.dataset.step)];
}
function setTab(tab) {
  state.tab = tab;
  if (tab === 'natural' || tab === 'esp') state.wellMode = tab;
  if (tab === 'prof' || tab === 'sens') state.anTab = tab;
  for (const b of $$('#tabs button')) b.classList.toggle('on', b.dataset.tab === (tab === 'sens' ? 'prof' : tab));
  for (const b of $$('.an-view button')) b.classList.toggle('on', b.dataset.tab === tab);
  for (const t of TABS) $('#page-' + t).classList.toggle('hidden', t !== tab);
  syncControls();
  save();
  layoutMode();
  syncTabPick();
  if (tab !== 'sens') { const l = liftOf(); if (state.dirty[l] || !state.res[l]) recalc(); else { render(tab); setStatus('', 'готов'); } }
  else {
    fillFamKeys();
    if (!state.fluid) refreshFluid();
    renderSens(); renderFam();
    const old = [state.sens, state.fam].some(o => o.data && o.sig !== sensSig());
    setStatus('', old ? 'параметры изменены: перестройте' : 'готов');
    if (new URLSearchParams(location.hash.slice(1)).get('auto') !== '1') autoSens();
  }
}
function save() {
  try { localStorage.setItem(STORE, JSON.stringify({ tab: state.tab, preset: state.preset, case: state.case, wellMode: state.wellMode, pvtT: state.pvtT, pvtV: state.pvtV, pvtComp: state.pvtComp, notes: state.notes, side: state.side, zoom: state.zoom, pathK: state.pathK, sepV: state.sepV, profV: state.profV, tempAll: state.tempAll, espQx: state.espQx, fold: state.fold, all: state.all, grp: state.grp, anim: state.anim })); } catch (e) { /* без сохранения */ }
}
function restore() {
  state.case = presetCase(state.preset);
  try {
    let s = JSON.parse(localStorage.getItem(STORE) || 'null');
    if (!s) {
      s = JSON.parse(localStorage.getItem('mehstend.v5') || 'null');
      if (s && s.case) delete s.case.t_model;   // там почти всегда стояла прежняя умолчательная линейная модель
    }
    if (!s) {
      s = JSON.parse(localStorage.getItem('mehstend.v4') || 'null');
      if (s && s.case) { delete s.case.corr; delete s.case.t_model; }   // там почти всегда стояли прежние умолчания: Беггс-Брилл и линейная
    }
    if (!s && window.innerWidth < 760) state.side = false;   // на телефоне сначала результат, параметры открываются кнопкой
    if (s && s.case) {
      state.preset = META.presets.some(p => p.id === s.preset) ? s.preset : state.preset;
      state.case = Object.assign(presetCase(state.preset), s.case);
      state.tab = TABS.includes(s.tab) ? s.tab : 'natural';
      if (s.wellMode === 'esp') state.wellMode = 'esp';
      if (typeof s.anim === 'boolean') state.anim = s.anim;
      if (s.pvtT && (s.pvtT.mode === 'two' || s.pvtT.mode === 'range')) Object.assign(state.pvtT, s.pvtT);
      if (s.sepV) Object.assign(state.sepV, s.sepV);
      state.tempAll = s.tempAll === true;
      if (s.espQx === 'p') state.espQx = 'p';
      if (s.fold && typeof s.fold === 'object') state.fold = s.fold;
      if (s.grp && typeof s.grp === 'object') state.grp = s.grp;
      state.all = s.all === true;
      if (PROF_VIEWS.includes(s.profV)) state.profV = s.profV;
      if (s.pvtV === 'path') state.pvtV = 'path';
      if (s.pvtComp === 1) state.pvtComp = 1;
      if (s.notes === false) state.notes = false;
      if (s.side === false) state.side = false;
      if (s.zoom && typeof s.zoom === 'object') for (const [k, v] of Object.entries(s.zoom)) if (ZOOM_TABS.includes(k) && Number.isInteger(v)) state.zoom[k] = v;
      if (PATH_PROPS.some(x => x.k === s.pathK)) state.pathK = s.pathK;
    }
  } catch (e) { /* начинаем с чистого листа */ }
  const h = new URLSearchParams(location.hash.slice(1));
  if (h.get('preset') && META.presets.some(p => p.id === h.get('preset'))) { state.preset = h.get('preset'); state.case = presetCase(state.preset); }
  if (TABS.includes(h.get('tab'))) state.tab = h.get('tab');
  for (const [k, v] of h) if (k in META.defaults && k !== 'lift') state.case[k] = (k === 'pump_id') ? v : Number(v);
  if (h.get('mode') === 'esp') { state.sens.mode = 'esp'; state.wellMode = 'esp'; }
  if (h.get('tmin') != null && h.get('tmax') != null) state.pvtT = { mode: 'range', from: Number(h.get('tmin')), to: Number(h.get('tmax')), n: Number(h.get('tn') || 5) };
  if (h.get('pkv')) Object.assign(state.sepV, { nat: 'pkv', pkv: Number(h.get('pkv')) });
  if (['q', 'g', 'f'].includes(h.get('gsx'))) state.sepV.gsx = h.get('gsx');
  if (PROF_VIEWS.includes(h.get('view'))) state.profV = h.get('view');
  if (h.get('zoom') != null && ZOOM_TABS.includes(state.tab)) { if (/^\d+$/.test(h.get('zoom'))) state.zoom[state.tab] = Number(h.get('zoom')); else delete state.zoom[state.tab]; }
  if (h.get('notes') != null) state.notes = h.get('notes') !== '0';
  if (h.get('side') != null) state.side = h.get('side') !== '0';
  if (h.get('fcomp') != null) state.pvtComp = h.get('fcomp') === '1' ? 1 : 0;
  if (h.get('fview')) state.pvtV = h.get('fview') === 'path' ? 'path' : 'curves';
  if (PATH_PROPS.some(x => x.k === h.get('fprop'))) state.pathK = h.get('fprop');
  normSepV();
  normPvtT();
}

async function init() {
  layoutMode();
  setStatus('busy', 'загрузка…');
  META = window.StandLocal ? await window.StandLocal.call('/api/meta') : await (await fetch('/api/meta')).json();
  buildControls();
  restore();
  $('#foot').innerHTML = `Версия ${META.version}${window.StandLocal ? '<span id="foot-mode">, считает в браузере</span>' : ''}. Физика: unfpy ${META.unfpy_version}${META.numba ? ' + numba' : ''} (PVT, многофазный поток, ЭЦН, сепарация); IPR: Вогель с поправкой на обводненность. PVT сверен с Unifloc VBA.
    Допущения: вертикальная скважина, установившийся режим, температура линейная или по теплообмену (вкладка «Температура»). Мощность и динамический уровень: оценки. Дебиты жидкости, нефти, воды и газа даны в стандартных условиях; расходы в условиях приема подписаны отдельно. Учебный стенд, не для проектных расчетов.`;
  window.addEventListener('stand-workers', ev => { const e = $('#foot-mode'); if (e) e.textContent = ', считает в браузере' + (ev.detail > 1 ? `, потоков расчета: ${ev.detail}` : ''); });
  if (window.StandLocal) window.dispatchEvent(new CustomEvent('stand-workers', { detail: window.StandLocal.workers() }));
  layoutMode();
  for (const b of $$('#tabs button')) b.addEventListener('click', () => setTab(b.dataset.tab === 'prof' ? state.anTab : b.dataset.tab));
  initTabPick();
  for (const b of $$('.an-view button')) b.addEventListener('click', () => setTab(b.dataset.tab));
  for (const b of $$('[data-pin]')) b.addEventListener('click', () => { const t = b.dataset.pin; state.base[t] = state.res[t]; syncPinButtons(); render(t); });
  for (const b of $$('[data-unpin]')) b.addEventListener('click', () => { const t = b.dataset.unpin; state.base[t] = null; syncPinButtons(); render(t); });
  const seg = (id, fn) => $$(`#${id} button`).forEach(b => b.addEventListener('click', () => { $$(`#${id} button`).forEach(x => x.classList.toggle('on', x === b)); fn(b.dataset.v); }));
  seg('sens-mode', v => { state.sens.mode = v; syncControls(); fillFamKeys(); markStale(); });
  seg('sens-metric', v => { state.sens.metric = v; renderSens(); });
  seg('esp-qx', v => { state.espQx = v === 'p' ? 'p' : 'q'; save(); renderEsp(); });
  $('#well-anim').addEventListener('click', () => { state.anim = !state.anim; save(); renderWell(); });
  seg('well-mode', v => { state.wellMode = v; setTab('well'); });
  seg('prof-mode', v => { state.wellMode = v; setTab('prof'); });
  seg('prof-view', setProfV);
  for (const cd of $$('#prof-charts .card')) $('.card-head', cd).addEventListener('click', () => { if (state.profV === 'all') setProfV(cd.dataset.view); });
  seg('pvt-tmode', v => setPvtT({ mode: v }));
  seg('sep-nat', v => setSepV({ nat: v }, true));
  seg('sep-gsx', v => setSepV({ gsx: v }, false));
  $('#sep-pkv').addEventListener('change', e => setSepV({ pkv: parseNum(e.target.value) }, true));
  $('#sep-link').addEventListener('click', () => { Object.assign(state.case, { b_pint: 0, b_tint: 0, b_q: 0 }); syncControls(); invalidate(); });
  for (const e of $$('#choke-mode button')) e.addEventListener('click', () => { state.wellMode = e.dataset.mode; state.dirty.choke = true; syncControls(); save(); recalc(); });
  for (const e of $$('#pvt-view button')) e.addEventListener('click', () => setPvtV(e.dataset.v));
  for (const e of $$('#pvt-comp button')) e.addEventListener('click', () => { state.pvtComp = Number(e.dataset.v); state.dirty.pvt = true; save(); recalc(); });
  for (const e of $$('#pvt-mode button')) e.addEventListener('click', () => { state.wellMode = e.dataset.mode; state.dirty.pvt = true; syncControls(); save(); recalc(); });
  for (const e of $$('#temp-mode button')) e.addEventListener('click', () => { state.wellMode = e.dataset.mode; state.dirty.temp = true; syncControls(); save(); recalc(); });
  for (const e of $$('#temp-lines button')) e.addEventListener('click', () => { state.tempAll = e.dataset.all === '1'; save(); renderTemp(); });
  $('#ann-link').addEventListener('click', () => { Object.assign(state.case, { b_pint: 0, b_tint: 0, b_q: 0 }); syncControls(); invalidate(); });
  $('#motor-link').addEventListener('click', () => { Object.assign(state.case, { b_pint: 0, b_tint: 0, b_q: 0, b_sep: -1 }); syncControls(); invalidate(); });
  $('#bench-link').addEventListener('click', () => { Object.assign(state.case, { b_pint: 0, b_tint: 0, b_q: 0, b_sep: -1 }); syncControls(); invalidate(); });
  $('#pvt-tfrom').addEventListener('change', e => setPvtT({ from: parseNum(e.target.value) }));
  $('#pvt-tto').addEventListener('change', e => setPvtT({ to: parseNum(e.target.value) }));
  for (const e of $$('#pvt-tfrom, #pvt-tto, #sep-pkv, #fam-from, #fam-to')) numField(e);
  $('#pvt-tn').addEventListener('change', e => setPvtT({ n: Number(e.target.value) }));
  $$('#sens-mode button').forEach(x => x.classList.toggle('on', x.dataset.v === state.sens.mode));
  $('#sens-run').addEventListener('click', runSens);
  $('#fam-run').addEventListener('click', runFam);
  $('#fam-key').addEventListener('change', famDefaults);
  initPanel();
  initNotes();
  setFavicon();
  initZoom();
  syncPinButtons();
  setTab(state.tab);
  const h = new URLSearchParams(location.hash.slice(1));
  if (h.get('auto') === '1' && state.tab === 'sens') { await runSens(); if (h.get('fam')) $('#fam-key').value = h.get('fam'); famDefaults(); await runFam(); }
}
let rz = null;
window.addEventListener('resize', () => { clearTimeout(rz); rz = setTimeout(() => { if (!META) return; render(state.tab); if (state.tab === 'sens') { renderSens(); renderFam(); } }, 120); });
/* подписи плиток подогнаны по ширине: ее меняют и окно, и сворачивание панели, и загрузка шрифта */
const refit = () => { if (META) fitTiles(); };
if (window.ResizeObserver) new ResizeObserver(refit).observe($('#side-nav'));
if (document.fonts && document.fonts.ready) document.fonts.ready.then(refit);
init().catch(e => { setStatus('err', 'сервер недоступен'); console.error(e); });
