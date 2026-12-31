/* Мини-библиотека графиков на SVG. Без зависимостей, работает офлайн. */
/* Десятичный разделитель один на весь интерфейс: числа на экране, подписи графиков, поля ввода. Группы разрядов разделяет пробел.
   В сообщениях расчета тот же знак задает DEC в stand/engine.py */
const DEC = '.';
const numLoc = (v, opt) => v.toLocaleString('ru-RU', opt).replace(',', DEC);
const Chart = (() => {
  const NS = 'http://www.w3.org/2000/svg';
  const el = (tag, attrs = {}, parent) => {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  };
  const fmt = (v, d) => {
    if (v == null || !isFinite(v)) return '—';
    if (d == null) d = Math.abs(v) >= 100 ? 0 : Math.abs(v) >= 10 ? 1 : 2;
    return numLoc(v, { minimumFractionDigits: 0, maximumFractionDigits: d });
  };

  function niceStep(span, n) {
    const raw = span / Math.max(1, n);
    const p = Math.pow(10, Math.floor(Math.log10(raw)));
    const f = raw / p;
    return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * p;
  }
  function ticks(min, max, n) {
    if (!(max > min)) max = min + 1;
    const st = niceStep(max - min, n);
    const out = [];
    for (let v = Math.ceil(min / st - 1e-9) * st; v <= max + st * 1e-6; v += st) out.push(Math.abs(v) < st * 1e-9 ? 0 : v);
    return out;
  }
  /* логарифмическая ось: границы и деления по ряду 1-2-5 */
  function logBounds(a, b) {
    const down = v => { const p = Math.pow(10, Math.floor(Math.log10(v) + 1e-9)), f = v / p; return (f >= 5 ? 5 : f >= 2 ? 2 : 1) * p; };
    const up = v => { const p = Math.pow(10, Math.floor(Math.log10(v) + 1e-9)), f = v / p; return (f <= 1.0001 ? 1 : f <= 2.0001 ? 2 : f <= 5.0001 ? 5 : 10) * p; };
    a = down(Math.max(a, 1e-6)); b = up(Math.max(b, a * 1.01));
    if (b / a < 5) b = up(a * 5);
    return [a, b];
  }
  function logTicks(a, b) {
    const out = [];
    for (let k = Math.floor(Math.log10(a)) - 1; k <= Math.ceil(Math.log10(b)); k++)
      for (const f of [1, 2, 5]) { const v = f * Math.pow(10, k); if (v >= a * 0.999 && v <= b * 1.001) out.push(Number(v.toPrecision(3))); }
    return out;
  }
  function extent(vals, lo, hi) {
    let a = Infinity, b = -Infinity;
    for (const v of vals) if (v != null && isFinite(v)) { if (v < a) a = v; if (v > b) b = v; }
    if (a === Infinity) { a = 0; b = 1; }
    return [lo != null ? lo : a, hi != null ? hi : b];
  }
  function interp(xs, ys, x) {
    for (let i = 0; i < xs.length - 1; i++) {
      const x0 = xs[i], x1 = xs[i + 1];
      if (x0 == null || x1 == null || ys[i] == null || ys[i + 1] == null) continue;
      if ((x >= x0 && x <= x1) || (x <= x0 && x >= x1)) {
        if (x1 === x0) return ys[i];
        return ys[i] + (ys[i + 1] - ys[i]) * (x - x0) / (x1 - x0);
      }
    }
    return null;
  }

  /* Подсказка у курсора. Сначала справа от него, если не помещается, то слева; если не помещается ни там, ни там
     (узкий график), то под курсором или над ним, по ширине в пределах графика. За край графика не выходит. */
  function placeTip(tip, host, ev) {
    // на большом экране интерфейс увеличен (body zoom): экранные пиксели переводим в пиксели раскладки
    const br = host.getBoundingClientRect(), k = br.width / host.offsetWidth || 1, hr = { width: br.width / k, height: br.height / k };
    const cx = (ev.clientX - br.left) / k, cy = (ev.clientY - br.top) / k, gap = 14, pad = 4;
    tip.classList.remove('wrap');
    tip.style.maxWidth = Math.max(120, hr.width - 2 * pad) + 'px';
    if (tip.scrollWidth > tip.clientWidth + 1) tip.classList.add('wrap');   // подсказка шире графика: разрешаем перенос строк
    const w = tip.offsetWidth, h = tip.offsetHeight;
    const clampY = y => Math.max(pad, Math.min(y, hr.height - h - pad));
    let tx, ty;
    if (cx + gap + w <= hr.width - pad) { tx = cx + gap; ty = clampY(cy + 12); }
    else if (cx - gap - w >= pad) { tx = cx - gap - w; ty = clampY(cy + 12); }
    else {
      tx = Math.max(pad, Math.min(cx - w / 2, hr.width - w - pad));
      const below = cy + 18, above = cy - h - gap;
      ty = below + h <= hr.height - pad ? below : above >= pad ? above : clampY(hr.height - cy > cy ? below : above);
    }
    tip.style.left = tx + 'px'; tip.style.top = ty + 'px';
  }

  /* cfg: { xLabel, yLabel, y2Label, yColor, y2Color (цвет чисел и названия оси: в цвет кривой, когда на оси одна кривая),
            xMin, xMax, yMin, yMax, y2Min, y2Max, invertY, hover: 'x'|'y'|false,
            series: [{name, color, x, y, dash, width, axis, opacity, legend, unit}],
            bands: [{x0, x1, color, label}], hlines: [{y, color, dash, label}], vlines: [{x, color, dash, label, row}],
            markers: [{x, y, color, hollow, label, axis}], xUnit, yUnit, height } */
  /* Плавный переход: если график тот же, а числа другие, старые кривые и точка перетекают в новые за 0.18 с.
     Точка при этом все время лежит на пересечении своих кривых: сдвигаются данные, а не картинка */
  const MOVE_MS = 180, still = window.matchMedia('(prefers-reduced-motion: reduce)');
  const mix = (a, b, k) => typeof a === 'number' && typeof b === 'number' && isFinite(a) && isFinite(b) ? a + (b - a) * k : b;
  const mixArr = (a, b, k) => b.map((v, i) => mix(a[i], v, k));
  const mixObj = (a, b, k) => { const o = Object.assign({}, b); for (const q in b) if (typeof b[q] === 'number') o[q] = mix(a[q], b[q], k); return o; };
  const LISTS = ['markers', 'hlines', 'vlines', 'bands', 'ybands'];
  const alike = (a, b) => (a.series || []).length === (b.series || []).length && !!a.logY === !!b.logY && a.xLabel === b.xLabel && a.yLabel === b.yLabel && !a.xCats && !b.xCats
    && (b.series || []).every((s, i) => { const t = a.series[i]; return s && t && s.x && t.x && s.x.length === t.x.length && s.name === t.name && s.axis === t.axis; });
  const between = (a, b, k) => {
    const o = mixObj(a, b, k);
    o.series = b.series.map((s, i) => Object.assign({}, s, { x: mixArr(a.series[i].x, s.x, k), y: mixArr(a.series[i].y, s.y, k) }));
    for (const n of LISTS) if (b[n] && a[n] && a[n].length === b[n].length) o[n] = b[n].map((v, i) => v && a[n][i] ? mixObj(a[n][i], v, k) : v);
    return o;
  };
  const numbers = c => JSON.stringify([(c.series || []).map(s => s && [s.x, s.y]), (c.markers || []).map(m => [m.x, m.y])]);
  function draw(host, cfg) {
    cancelAnimationFrame(host._move);
    const old = host._cfg, sig = numbers(cfg), seen = old && host._svg && host._svg.parentNode === host && host.clientWidth > 0;
    const go = seen && !still.matches && host._sig !== sig && alike(old, cfg);
    host._sig = sig;
    if (!go) { paint(host, cfg); return; }
    const t0 = performance.now();
    let last = t0;
    const step = now => {
      if (host._svg.parentNode !== host) return;   // за это время график заменили сообщением
      const p = Math.min(1, Math.max(0, now - t0) / MOVE_MS), late = now - last > 60;
      last = now;
      if (p >= 1 || late) { paint(host, cfg); return; }   // слабый компьютер не успевает: сразу показываем итог
      paint(host, between(old, cfg, 1 - (1 - p) * (1 - p)));
      host._move = requestAnimationFrame(step);
    };
    host._move = requestAnimationFrame(step);
  }
  function paint(host, cfg) {
    host._cfg = cfg;
    host.innerHTML = '';
    host.classList.add('chart');
    // рисуем в реальных пикселях контейнера, чтобы подписи не масштабировались
    const W = Math.max(260, Math.round(host.clientWidth || cfg.width || 640));
    const hasY2 = (cfg.series || []).some(s => s.axis === 'y2');
    const series = (cfg.series || []).filter(s => s && s.x && s.x.length);

    // легенда
    const lg = document.createElement('div');
    lg.className = 'legend';
    // cfg.legend = [{name, color, dash, dotted}] заменяет легенду по сериям (когда цвет и тип линии объясняются отдельно)
    for (const s of cfg.legend || series) {
      if (s.legend === false) continue;
      const it = document.createElement('span');
      it.className = 'lg-item';
      const sw = document.createElement('i');
      sw.style.borderTopColor = s.color;
      sw.style.borderTopStyle = s.dotted ? 'dotted' : s.dash ? 'dashed' : 'solid';
      sw.style.opacity = s.opacity || 1;
      it.appendChild(sw);
      it.appendChild(document.createTextNode(s.name));
      lg.appendChild(it);
    }
    for (const mk of cfg.markers || []) {
      if (!mk.label) continue;
      const it = document.createElement('span');
      it.className = 'lg-item';
      const dot = document.createElement('b');
      if (mk.pulse) dot.className = 'op';
      dot.style.borderColor = mk.color;
      dot.style.background = mk.hollow ? PAL.panel : mk.color;
      it.appendChild(dot);
      it.appendChild(document.createTextNode(mk.label));
      lg.appendChild(it);
    }
    // cfg.legendLink = { text, title, onClick }: ссылка в конце легенды. Добавляется до расчета высоты графика, поэтому перенос легенды на вторую строку график не обрезает
    if (cfg.legendLink) {
      const lk = document.createElement('button');
      lk.type = 'button'; lk.className = 'linkbtn lg-link'; lk.textContent = cfg.legendLink.text;
      if (cfg.legendLink.title) lk.title = cfg.legendLink.title;
      lk.addEventListener('click', cfg.legendLink.onClick);
      lg.appendChild(lk);
    }
    host.appendChild(lg);
    // высота 'fit': занять все место, что осталось в контейнере под легендой
    // карточка уже 260 px: рисунок ужимается по ширине, поэтому высоту берем с запасом, чтобы он занял ее целиком
    const sq = Math.max(1, W / (host.clientWidth || W));
    const H = cfg.height === 'fit' ? Math.max(150, Math.floor((host.clientHeight - lg.offsetHeight - 2) * sq)) : (cfg.height || 380);
    const small = H < 250;
    const m = { l: 58, r: hasY2 ? 54 : 18, t: small ? 8 : 12, b: small ? 40 : 46 };
    const pw = W - m.l - m.r, ph = H - m.t - m.b;

    // границы осей
    const xsAll = [], ysAll = [], y2All = [];
    for (const s of series) {
      for (let i = 0; i < s.x.length; i++) {
        if (s.x[i] == null || s.y[i] == null) continue;
        xsAll.push(s.x[i]);
        (s.axis === 'y2' ? y2All : ysAll).push(s.y[i]);
      }
    }
    for (const mk of cfg.markers || []) { xsAll.push(mk.x); (mk.axis === 'y2' ? y2All : ysAll).push(mk.y); }
    let [x0, x1] = extent(xsAll, cfg.xMin, cfg.xMax);
    let [y0, y1] = extent(ysAll, cfg.yMin, cfg.yMax);
    let [z0, z1] = extent(y2All, cfg.y2Min, cfg.y2Max);
    if (x1 <= x0) x1 = x0 + 1;
    if (y1 <= y0) y1 = y0 + 1;
    if (z1 <= z0) z1 = z0 + 1;
    const logY = !!cfg.logY;
    if (logY) [y0, y1] = logBounds(Math.min(...ysAll.filter(v => v > 0), y1), y1);
    const cats = cfg.xCats || null;   // ось X по названиям: точки стоят в 0, 1, 2…, подписи берутся из списка
    if (cats) { x0 = -0.4; x1 = cats.length - 0.6; }
    const xt = cats ? cats.map((_, i) => i) : ticks(x0, x1, Math.max(3, Math.round(pw / 85))), yt = logY ? logTicks(y0, y1) : ticks(y0, y1, Math.max(3, Math.round(ph / 55))), zt = ticks(z0, z1, 5);
    if (cfg.xMax == null && !cats) x1 = Math.max(x1, xt[xt.length - 1]);
    if (cfg.yMax == null && !logY) y1 = Math.max(y1, yt[yt.length - 1] < y1 ? yt[yt.length - 1] + (yt[1] - yt[0]) : yt[yt.length - 1]);
    const sx = v => m.l + (v - x0) / (x1 - x0) * pw;
    const lg0 = logY ? Math.log10(y0) : 0, lgSpan = logY ? Math.log10(y1) - lg0 : 1;
    const sy = logY ? v => m.t + ph - (Math.log10(Math.max(v, y0 * 1e-3)) - lg0) / lgSpan * ph
      : cfg.invertY ? v => m.t + (v - y0) / (y1 - y0) * ph : v => m.t + ph - (v - y0) / (y1 - y0) * ph;
    const sz = v => m.t + ph - (v - z0) / (z1 - z0) * ph;

    const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img' });
    host.appendChild(svg);
    host._svg = svg;
    const cid = 'clip' + Math.random().toString(36).slice(2);
    const defs = el('defs', {}, svg);
    el('rect', { x: m.l, y: m.t, width: pw, height: ph }, el('clipPath', { id: cid }, defs));

    // полосы
    const topLabels = [];   // подписи полос рисуются поверх кривых, иначе линия того же цвета съедает буквы
    /* подпись ставится на первое место из списка, где она не выходит за рисунок и не ложится на другую подпись или точку */
    const busy = [];
    for (const mk of cfg.markers || []) if (mk.x != null && mk.y != null) { const X = sx(mk.x), Y = (mk.axis === 'y2' ? sz : sy)(mk.y); busy.push({ x: X - 6, y: Y - 6, w: 12, h: 12, mk }); }
    /* точки кривых через каждые 5 пикселей: подпись опорной линии выбирает место, где кривых под ней меньше всего */
    const trail = [], refs = [];   // refs: опорные линии, их обходит подпись рабочей точки
    for (const s of series) {
      const f = s.axis === 'y2' ? sz : sy;
      let a = null;
      for (let i = 0; i < s.x.length; i++) {
        if (s.x[i] == null || s.y[i] == null || !isFinite(s.y[i])) { a = null; continue; }
        const b = [sx(s.x[i]), f(s.y[i])];
        if (!isFinite(b[0]) || !isFinite(b[1])) { a = null; continue; }
        const n = a ? Math.min(400, Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / 5))) : 1;
        for (let k = 1; k <= n; k++) trail.push(a ? [a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n] : b);
        a = b;
      }
    }
    for (const h of cfg.hlines || []) if (h.y != null && isFinite(sy(h.y))) for (let x = m.l; x <= m.l + pw; x += 5) refs.push([x, sy(h.y)]);
    const hit = (a, o) => a.x < o.x + o.w && a.x + a.w > o.x && a.y < o.y + o.h && a.y + a.h > o.y;
    const place = (t, spots, own, avoid) => {   // avoid: области, рядом с которыми подпись не ставится (см. подписи опорных линий)
      let box = null, best = null, least = Infinity, fits = null;
      for (const s of spots) {
        for (const k in s) t.setAttribute(k, s[k]);
        const b = t.getBBox();
        box = { x: b.x, y: b.y + 2, w: b.width, h: b.height - 4 };
        const inside = box.x >= m.l - 6 && box.x + box.w <= m.l + pw + 6 && box.y >= m.t - 4 && box.y + box.h <= m.t + ph + 2;
        if (inside && !fits) fits = s;
        if (inside && !(avoid || []).some(o => hit(box, o)) && !busy.some(o => !(own && o.mk === own) && box.x < o.x + o.w && box.x + box.w > o.x && box.y < o.y + o.h && box.y + box.h > o.y)) {
          const over = own && !own.drop ? 0 : (own ? trail.concat(refs) : trail).filter(p => p[0] > box.x && p[0] < box.x + box.w && p[1] > box.y - 1 && p[1] < box.y + box.h + 1).length;
          if (over < least) { least = over; best = s; }
          if (!over) break;
        }
      }
      if (!best && own && own.opt) { t.remove(); return; }   // необязательная подпись: свободного места нет, не рисуем
      best = best || (avoid && fits) || spots[0];   // свободного места нет: хотя бы внутри рисунка
      for (const k in best) t.setAttribute(k, best[k]);
      const b = t.getBBox();
      box = { x: b.x, y: b.y + 2, w: b.width, h: b.height - 4 };
      busy.push(box);
    };
    const topLabel = (t, text, spots, avoid) => { t.textContent = text; topLabels.push(t); place(t, spots, null, avoid); };
    for (const b of cfg.bands || []) {
      const a = Math.max(x0, Math.min(x1, b.x0)), c = Math.max(x0, Math.min(x1, b.x1));
      el('rect', { x: sx(a), y: m.t, width: Math.max(0, sx(c) - sx(a)), height: ph, fill: b.color, opacity: 0.13 }, svg);
      if (b.label && sx(c) - sx(a) > 4) {
        const wide = sx(c) - sx(a) > b.label.length * 6.6;
        const t = el('text', { x: wide ? (sx(a) + sx(c)) / 2 : sx(c) - 5, y: m.t + 13, 'text-anchor': wide ? 'middle' : 'end', class: 'band-label', fill: b.color }, svg); /* широкая полоса: подпись не покидает свою полосу (иначе «в затруб» оказывается над зоной «в насос»); узкая: подпись шире полосы, ищем место у краев рисунка */
        topLabel(t, b.label, wide ? [{ y: m.t + 13 }, { y: m.t + 27 }, { y: m.t + ph - 7 }, { x: sx(a) + 5, y: m.t + 13, 'text-anchor': 'start' }, { x: sx(c) - 5, y: m.t + 13, 'text-anchor': 'end' }]
          : [{ y: m.t + 13 }, { y: m.t + 27 }, { y: m.t + ph - 7 }, { x: m.l + 6, y: m.t + 13, 'text-anchor': 'start' }, { x: m.l + pw - 6, y: m.t + 13, 'text-anchor': 'end' }]);
      }
    }
    for (const b of cfg.ybands || []) {
      const lo = Math.max(y0, Math.min(y1, Math.min(b.y0, b.y1))), hi = Math.max(y0, Math.min(y1, Math.max(b.y0, b.y1)));
      const ya = Math.min(sy(lo), sy(hi)), hh = Math.abs(sy(hi) - sy(lo));
      if (hh < 1) continue;
      el('rect', { x: m.l, y: ya, width: pw, height: hh, fill: b.color, opacity: 0.13 }, svg);
      if (b.label && hh >= 16) { const t = el('text', { x: m.l + 7, y: ya + 13, class: 'band-label', fill: b.color }, svg); topLabel(t, b.label, [{ x: m.l + 7, 'text-anchor': 'start' }, { x: m.l + pw - 6, 'text-anchor': 'end' }]); }  // в тонкой полосе подпись не помещается
    }
    // сетка и подписи
    for (const v of yt) {
      if (v < y0 - 1e-9 || v > y1 + 1e-9) continue;
      el('line', { x1: m.l, x2: m.l + pw, y1: sy(v), y2: sy(v), class: 'grid' }, svg);
      if (logY && yt.length * 16 > ph && Math.abs(Math.log10(v) - Math.round(Math.log10(v))) > 1e-6) continue;
      el('text', Object.assign({ x: m.l - 8, y: sy(v) + 4, 'text-anchor': 'end', class: 'tick' }, cfg.yColor ? { style: `fill:${cfg.yColor}` } : {}), svg).textContent = fmt(v);
    }
    for (const v of xt) {
      if (v < x0 - 1e-9 || v > x1 + 1e-9) continue;
      el('line', { x1: sx(v), x2: sx(v), y1: m.t, y2: m.t + ph, class: 'grid' }, svg);
      const t = el('text', { x: sx(v), y: m.t + ph + 17, 'text-anchor': 'middle', class: cats ? 'tick cat' : 'tick' }, svg);
      t.textContent = cats ? cats[v] : fmt(v);
      if (cats && xt.length > 1) {   // названия точек на узком экране сжимаются, чтобы не слипаться
        const room = Math.abs(sx(xt[1]) - sx(xt[0])) - 6;
        if (t.getBBox().width > room) { t.setAttribute('textLength', room); t.setAttribute('lengthAdjust', 'spacingAndGlyphs'); }
      }
    }
    if (hasY2) for (const v of zt) {
      if (v < z0 - 1e-9 || v > z1 + 1e-9) continue;
      el('text', Object.assign({ x: m.l + pw + 8, y: sz(v) + 4, 'text-anchor': 'start', class: 'tick' }, cfg.y2Color ? { style: `fill:${cfg.y2Color}` } : {}), svg).textContent = fmt(v);
    }
    el('rect', { x: m.l, y: m.t, width: pw, height: ph, class: 'frame' }, svg);
    /* название оси целиком внутри рисунка: длинное сдвигается от края, а если длиннее самого рисунка, сжимается по длине */
    const axisName = (text, x, y, mid, room, turn, color) => {
      const t = el('text', Object.assign({ x, y, 'text-anchor': 'middle', class: 'axis-label' }, color ? { style: `fill:${color}` } : {}), svg);
      t.textContent = text;
      const full = t.getBBox().width, len = Math.min(full, room - 6), at = Math.max(len / 2 + 3, Math.min(room - len / 2 - 3, mid));
      if (len < full) { t.setAttribute('textLength', len); t.setAttribute('lengthAdjust', 'spacingAndGlyphs'); }
      if (turn) { t.setAttribute('y', at); t.setAttribute('transform', `rotate(${turn} ${x} ${at})`); } else t.setAttribute('x', at);
    };
    if (cfg.xLabel) axisName(cfg.xLabel, m.l + pw / 2, H - 8, m.l + pw / 2, W, 0);
    if (cfg.yLabel) axisName(cfg.yLabel, 14, 0, m.t + ph / 2, H, -90, cfg.yColor);
    if (hasY2 && cfg.y2Label) axisName(cfg.y2Label, W - 13, 0, m.t + ph / 2, H, 90, cfg.y2Color);

    const g = el('g', { 'clip-path': `url(#${cid})` }, svg);
    /* опорные линии. Сначала вертикальные: их подписи привязаны к строке у кромки рисунка. Подпись горизонтальной линии ставится после
       и не ближе строки к ним (vKeep): иначе две подписи встают друг под другом и читаются как одна в две строки.
       Места для подписи горизонтальной линии по порядку: у правого края, у левого, в середине */
    const vKeep = [];
    for (const v of cfg.vlines || []) {
      if (v.x == null || v.x < x0 || v.x > x1) continue;
      el('line', { x1: sx(v.x), x2: sx(v.x), y1: m.t, y2: m.t + ph, stroke: v.color || PAL.ink3, 'stroke-dasharray': v.dash || '4 4', 'stroke-width': 1.2 }, g);
      if (v.label) {
        const right = sx(v.x) + 8 + v.label.length * 6.3 > m.l + pw;   // подпись не помещается справа от линии: ставим слева
        const spots = [];
        for (const side of right ? ['end', 'start'] : ['start', 'end']) for (let r = v.row || 0; r < 6; r++)
          spots.push({ x: sx(v.x) + (side === 'end' ? -5 : 5), y: cfg.invertY ? m.t + 14 + 14 * r : m.t + ph - 7 - 14 * r, 'text-anchor': side });
        topLabel(el('text', { class: 'ref-label', fill: v.color || PAL.ink2 }, g), v.label, spots);
        const vb = busy[busy.length - 1];
        vKeep.push({ x: vb.x - 8, y: vb.y - 14, w: vb.w + 16, h: vb.h + 28 });
      }
    }
    for (const h of cfg.hlines || []) {
      if (h.y == null || h.y < Math.min(y0, y1) || h.y > Math.max(y0, y1)) continue;
      el('line', { x1: m.l, x2: m.l + pw, y1: sy(h.y), y2: sy(h.y), stroke: h.color || PAL.ink3, 'stroke-dasharray': h.dash || '4 4', 'stroke-width': 1.2 }, g);
      if (h.label) topLabel(el('text', { x: m.l + pw - 6, y: sy(h.y) - 5, 'text-anchor': 'end', class: 'ref-label', fill: h.color || PAL.ink2 }, g), h.label,
        [[m.l + pw - 6, -5, 'end'], [m.l + pw - 6, 13, 'end'], [m.l + 7, -5, 'start'], [m.l + 7, 13, 'start'], [m.l + pw / 2, -5, 'middle'], [m.l + pw / 2, 13, 'middle']]
          .map(p => ({ x: p[0], y: sy(h.y) + p[1], 'text-anchor': p[2] })), vKeep);
    }
    // линии
    for (const s of series) {
      const f = s.axis === 'y2' ? sz : sy;
      let d = '', pen = false;
      for (let i = 0; i < s.x.length; i++) {
        if (s.x[i] == null || s.y[i] == null || !isFinite(s.y[i])) { pen = false; continue; }
        d += (pen ? 'L' : 'M') + sx(s.x[i]).toFixed(1) + ' ' + f(s.y[i]).toFixed(1);
        pen = true;
      }
      el('path', { d, fill: 'none', stroke: s.color, 'stroke-width': s.width || 2.4, 'stroke-dasharray': s.dash || '', opacity: s.opacity || 1, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }, s.clip === false ? svg : g);   // clip: false, чтобы линия на самой кромке (глубина 0) не срезалась наполовину
      if (s.dots) for (let i = 0; i < s.x.length; i++) {
        if (s.x[i] == null || s.y[i] == null) continue;
        el('circle', { cx: sx(s.x[i]), cy: f(s.y[i]), r: 3.2, fill: s.color }, g);
      }
    }
    for (const t of topLabels) svg.appendChild(t);
    // маркеры
    for (const mk of cfg.markers || []) {
      if (mk.x == null || mk.y == null) continue;
      const f = mk.axis === 'y2' ? sz : sy;
      const cxp = sx(mk.x), cyp = f(mk.y);
      if (cxp < m.l - 1 || cxp > m.l + pw + 1 || cyp < m.t - 1 || cyp > m.t + ph + 1) continue;
      if (mk.drop) {   // от рабочей точки к осям: видно, какие дебит и давление ей соответствуют
        el('path', { d: `M${m.l} ${cyp}H${cxp}V${m.t + ph}`, fill: 'none', stroke: mk.color, 'stroke-width': 1.2, 'stroke-dasharray': '1 5', 'stroke-linecap': 'round', opacity: 0.55 }, svg);
      }
      if (mk.pulse) {   // рабочая точка: мишень с мягким ореолом, без анимации
        el('circle', { cx: cxp, cy: cyp, r: 12, fill: mk.color, opacity: 0.13 }, svg);
        el('circle', { cx: cxp, cy: cyp, r: 6.8, fill: PAL.panel, stroke: mk.color, 'stroke-width': 2.4 }, svg);
        el('circle', { cx: cxp, cy: cyp, r: 2.9, fill: mk.color }, svg);
      } else el('circle', { cx: cxp, cy: cyp, r: mk.r || 6.5, fill: mk.hollow ? PAL.panel : mk.color, stroke: mk.hollow ? mk.color : PAL.panel, 'stroke-width': 2.2 }, svg);
      if (mk.note) {
        const anchor = cxp > m.l + pw - 44 ? 'end' : cxp < m.l + 44 ? 'start' : 'middle';
        const below = cyp - 14 < m.t + 10;
        const dx = anchor === 'end' ? 4 : anchor === 'start' ? -4 : 0;
        const up = { x: cxp + dx, y: cyp - 11, 'text-anchor': anchor }, down = { x: cxp + dx, y: cyp + 20, 'text-anchor': anchor };
        const t = el('text', { class: 'mk-note', fill: mk.noteColor || mk.color }, svg);
        t.textContent = mk.note;
        const free = !mk.drop ? [] : [[14, -11, 'start'], [-14, -11, 'end'], [14, 23, 'start'], [-14, 23, 'end'], [14, -28, 'start'], [-14, -28, 'end'], [14, 40, 'start'], [-14, 40, 'end']].map(p => ({ x: cxp + p[0], y: cyp + p[1], 'text-anchor': p[2] }));
        if (mk.pulse && !mk.drop) { up.y -= 4; down.y += 4; }   // ореол шире точки
        place(t, [...free, ...(below ? [down, up] : [up, down]), { x: cxp + 11, y: cyp + 5, 'text-anchor': 'start' }, { x: cxp - 11, y: cyp + 5, 'text-anchor': 'end' }], mk);
      }
    }

    // наведение
    if (cfg.hover !== false) {
      const tip = document.createElement('div');
      tip.className = 'tip';
      host.appendChild(tip);
      const cross = el('line', { class: 'cross', x1: 0, x2: 0, y1: 0, y2: 0, visibility: 'hidden' }, svg);
      const byY = cfg.hover === 'y';
      svg.addEventListener('mousemove', ev => {
        const r = svg.getBoundingClientRect();
        let px = (ev.clientX - r.left) / r.width * W; const py = (ev.clientY - r.top) / r.height * H;
        if (px < m.l || px > m.l + pw || py < m.t || py > m.t + ph) { tip.style.display = 'none'; cross.setAttribute('visibility', 'hidden'); return; }
        let rows = '', head;
        if (byY) {
          const yv = cfg.invertY ? y0 + (py - m.t) / ph * (y1 - y0) : y0 + (m.t + ph - py) / ph * (y1 - y0);
          head = `${cfg.yName || ''} ${fmt(yv)} ${cfg.yUnit || ''}`;
          for (const s of series) {
            if (s.hover === false) continue;
            const v = interp(s.y, s.x, yv);
            if (v != null) rows += `<div><i style="background:${s.color}"></i>${s.name}<b>${fmt(v)} ${s.unit || cfg.xUnit || ''}</b></div>`;
          }
          cross.setAttribute('x1', m.l); cross.setAttribute('x2', m.l + pw); cross.setAttribute('y1', py); cross.setAttribute('y2', py);
        } else {
          let xv = x0 + (px - m.l) / pw * (x1 - x0);
          if (cats) { xv = Math.max(0, Math.min(cats.length - 1, Math.round(xv))); px = sx(xv); }   // по названиям: прилипаем к ближайшей точке
          head = cats ? cats[xv] : `${cfg.xName || ''} ${fmt(xv)} ${cfg.xUnit || ''}`;
          for (const s of series) {
            if (s.hover === false) continue;
            const v = interp(s.x, s.y, xv);
            if (v != null) rows += `<div><i style="background:${s.color}"></i>${s.name}<b>${fmt(v)} ${s.unit || cfg.yUnit || ''}</b></div>`;
          }
          cross.setAttribute('x1', px); cross.setAttribute('x2', px); cross.setAttribute('y1', m.t); cross.setAttribute('y2', m.t + ph);
        }
        if (!rows) { tip.style.display = 'none'; return; }
        cross.setAttribute('visibility', 'visible');
        tip.innerHTML = `<div class="tip-head">${head}</div>${rows}`;
        tip.style.display = 'block';
        placeTip(tip, host, ev);
      });
      svg.addEventListener('mouseleave', () => { tip.style.display = 'none'; cross.setAttribute('visibility', 'hidden'); });
    }
  }

  /* Карта режимов течения: фон из ячеек (логарифмические оси), поверх путь скважины.
     d = { height, map: {x0, x1, nx, y0, y1, ny, cells, legend, labels}, track: {vsg, vsl, h, p, name, color}, xLabel, yLabel, ends: [текст у первой точки, у последней] } */
  function regimeMap(host, d) {
    host.innerHTML = '';
    host.classList.add('chart');
    const mp = d.map, tr = d.track || { vsg: [], vsl: [], h: [] };
    const W = Math.max(260, Math.round(host.clientWidth || 640));
    const lg = document.createElement('div');
    lg.className = 'legend';
    for (const it of mp.legend) {
      const s = document.createElement('span');
      s.className = 'lg-item';
      s.innerHTML = `<b style="border-radius:2px;border-color:${it.color};background:${it.color};opacity:.55"></b>${it.name}`;
      lg.appendChild(s);
    }
    if (tr.h.length) { const s = document.createElement('span'); s.className = 'lg-item'; s.innerHTML = '<i style="border-top-color:var(--ink);border-top-style:solid"></i>ствол скважины, точка = глубина'; lg.appendChild(s); }
    host.appendChild(lg);
    const H = d.height === 'fit' ? Math.max(180, host.clientHeight - lg.offsetHeight - 2) : (d.height || 420);
    const m = { l: 62, r: 18, t: 12, b: 46 }, pw = W - m.l - m.r, ph = H - m.t - m.b;
    const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img' });
    host.appendChild(svg);
    const sx = lgv => m.l + (lgv - mp.x0) / (mp.x1 - mp.x0) * pw, sy = lgv => m.t + ph - (lgv - mp.y0) / (mp.y1 - mp.y0) * ph;
    const cl = (v, a, b) => Math.min(b, Math.max(a, v));
    const px = v => sx(cl(Math.log10(Math.max(v, 1e-12)), mp.x0, mp.x1)), py = v => sy(cl(Math.log10(Math.max(v, 1e-12)), mp.y0, mp.y1));
    // фон: в каждой строке соседние ячейки одного режима сливаются в один прямоугольник
    const cw = pw / mp.nx, chh = ph / mp.ny, g = el('g', { opacity: 0.2 }, svg);   // прозрачность у группы: нахлест прямоугольников не дает полос
    for (let iy = 0; iy < mp.ny; iy++) {
      const row = mp.cells[iy];
      for (let a = 0; a < mp.nx;) {
        let b = a;
        while (b + 1 < mp.nx && row[b + 1] === row[a]) b++;
        el('rect', { x: m.l + a * cw, y: m.t + ph - (iy + 1) * chh, width: (b - a + 1) * cw + 0.5, height: chh + 0.5, fill: mp.legend[row[a]].color }, g);
        a = b + 1;
      }
    }
    // сетка по декадам и подписи
    const tick = k => numLoc(Math.pow(10, k), { maximumFractionDigits: 3 });
    for (let k = Math.ceil(mp.x0); k <= mp.x1; k++) {
      el('line', { class: 'grid', x1: sx(k), x2: sx(k), y1: m.t, y2: m.t + ph }, svg);
      el('text', { x: sx(k), y: m.t + ph + 16, 'text-anchor': 'middle', class: 'tick' }, svg).textContent = tick(k);
    }
    for (let k = Math.ceil(mp.y0); k <= mp.y1; k++) {
      el('line', { class: 'grid', x1: m.l, x2: m.l + pw, y1: sy(k), y2: sy(k) }, svg);
      el('text', { x: m.l - 7, y: sy(k) + 4, 'text-anchor': 'end', class: 'tick' }, svg).textContent = tick(k);
    }
    el('rect', { class: 'frame', x: m.l, y: m.t, width: pw, height: ph }, svg);
    el('text', { x: m.l + pw / 2, y: H - 6, 'text-anchor': 'middle', class: 'axis-label' }, svg).textContent = d.xLabel || '';
    el('text', { x: 14, y: m.t + ph / 2, 'text-anchor': 'middle', class: 'axis-label', transform: `rotate(-90 14 ${m.t + ph / 2})` }, svg).textContent = d.yLabel || '';
    for (const lb of mp.labels) el('text', { x: sx(lb.x), y: sy(lb.y) + 4, 'text-anchor': 'middle', class: 'band-label', fill: lb.color, style: 'font-size:13px' }, svg).textContent = lb.name;
    // путь скважины
    const n = tr.h.length, pts = [];
    for (let i = 0; i < n; i++) pts.push([px(tr.vsg[i]), py(tr.vsl[i])]);
    if (n > 1) el('polyline', { points: pts.map(p => p.join(',')).join(' '), fill: 'none', stroke: PAL.ink, 'stroke-width': 2.4, 'stroke-linejoin': 'round' }, svg);
    for (let i = 0; i < n; i++) el('circle', { cx: pts[i][0], cy: pts[i][1], r: (i === 0 || i === n - 1) ? 6 : 3.6, fill: tr.color[i], stroke: PAL.ink, 'stroke-width': 1.3 }, svg);
    const note = (i, text) => {
      const up = pts[i][1] - 16 > m.t + 8, anchor = pts[i][0] > m.l + pw - 70 ? 'end' : pts[i][0] < m.l + 70 ? 'start' : 'middle';
      el('text', { x: pts[i][0], y: pts[i][1] + (up ? -12 : 22), 'text-anchor': anchor, class: 'mk-note', fill: PAL.ink }, svg).textContent = text;
    };
    if (n) note(0, (d.ends || [])[0] || '');
    if (n > 1) note(n - 1, (d.ends || [])[1] || '');
    // наведение: ближайшая точка ствола
    if (n) {
      const tip = document.createElement('div');
      tip.className = 'tip';
      host.appendChild(tip);
      const ring = el('circle', { r: 9, fill: 'none', stroke: PAL.ink, 'stroke-width': 1.5, visibility: 'hidden' }, svg);
      svg.addEventListener('mousemove', ev => {
        const r = svg.getBoundingClientRect(), x = (ev.clientX - r.left) / r.width * W, y = (ev.clientY - r.top) / r.height * H;
        let best = 0, bd = Infinity;
        for (let i = 0; i < n; i++) { const dd = (pts[i][0] - x) ** 2 + (pts[i][1] - y) ** 2; if (dd < bd) { bd = dd; best = i; } }
        if (bd > 70 * 70) { tip.style.display = 'none'; ring.setAttribute('visibility', 'hidden'); return; }
        ring.setAttribute('cx', pts[best][0]); ring.setAttribute('cy', pts[best][1]); ring.setAttribute('visibility', 'visible');
        tip.innerHTML = `<div class="tip-head">Глубина ${fmt(tr.h[best], 0)} м, ${fmt(tr.p[best])} атм</div>`
          + `<div><i style="background:${tr.color[best]}"></i>${tr.name[best]}</div>`
          + `<div>газ<b>${fmt(tr.vsg[best], tr.vsg[best] < 0.1 ? 3 : 2)} м/с</b></div><div>жидкость<b>${fmt(tr.vsl[best], tr.vsl[best] < 0.1 ? 3 : 2)} м/с</b></div>`;
        tip.style.display = 'block';
        placeTip(tip, host, ev);
      });
      svg.addEventListener('mouseleave', () => { tip.style.display = 'none'; ring.setAttribute('visibility', 'hidden'); });
    }
  }

  /* Торнадо: rows = [{name, lo, hi, vLo, vHi, unit, okLo, okHi}], base = значение метрики на базе */
  function tornado(host, rows, base, opts = {}) {
    host.innerHTML = '';
    host.classList.add('chart');
    const W = Math.max(420, Math.round(host.clientWidth || 760)), m = { l: Math.min(230, W * 0.34), r: 70, t: 30, b: 40 };
    // высота 'fit': строки делят всю карточку
    const room = opts.height === 'fit' ? (host.clientHeight - (opts.reserve || 0) - 2) * W / (host.clientWidth || W) - m.t - m.b : 0;
    const rowH = Math.max(34, room / Math.max(1, rows.length));
    const H = m.t + m.b + rowH * Math.max(1, rows.length);
    const pw = W - m.l - m.r;
    const vals = [base];
    rows.forEach(r => vals.push(r.vLo, r.vHi));
    let lo = Math.min(...vals), hi = Math.max(...vals);
    const pad = (hi - lo) * 0.08 || 1;
    lo = Math.max(0, lo - pad); hi = hi + pad;
    const gap = lo === 0 ? 34 : 0;   // столбик от нуля: слева нужно место под «стоп»
    const sx = v => m.l + gap + (v - lo) / (hi - lo) * (pw - gap);
    const svg = el('svg', { viewBox: `0 0 ${W} ${H}` });
    host.appendChild(svg);
    for (const v of ticks(lo, hi, 7)) {
      el('line', { x1: sx(v), x2: sx(v), y1: m.t, y2: H - m.b, class: 'grid' }, svg);
      el('text', { x: sx(v), y: H - m.b + 16, 'text-anchor': 'middle', class: 'tick' }, svg).textContent = fmt(v);
    }
    el('text', { x: m.l + pw / 2, y: H - 6, 'text-anchor': 'middle', class: 'axis-label' }, svg).textContent = opts.xLabel || '';
    rows.forEach((r, i) => {
      const h = Math.min(rowH - 12, 22 + (rowH - 34) * 0.4), y = m.t + i * rowH + (rowH - h) / 2;
      const t = el('text', { x: m.l - 12, y: y + h / 2 - 1, 'text-anchor': 'end', class: 'tor-name' }, svg);
      t.textContent = r.name;
      el('text', { x: m.l - 12, y: y + h / 2 + 12, 'text-anchor': 'end', class: 'tor-range' }, svg).textContent =
        `${fmt(r.lo)} … ${fmt(r.hi)} ${r.unit || ''}`;
      const a = sx(r.vLo), b = sx(r.vHi), c = sx(base);
      el('rect', { x: Math.min(a, c), y, width: Math.abs(c - a), height: h, fill: opts.colorLo || PAL.ipr, rx: 2 }, svg);
      el('rect', { x: Math.min(b, c), y, width: Math.abs(c - b), height: h, fill: opts.colorHi || PAL.vlp, rx: 2 }, svg);
      const left = Math.min(a, b), right = Math.max(a, b);
      const vl = a <= b ? r.vLo : r.vHi, vr = a <= b ? r.vHi : r.vLo;
      const okl = a <= b ? r.okLo : r.okHi, okr = a <= b ? r.okHi : r.okLo;
      el('text', { x: left - 5, y: y + h / 2 + 4, 'text-anchor': 'end', class: 'tor-val' }, svg).textContent = okl ? fmt(vl) : 'стоп';
      el('text', { x: right + 5, y: y + h / 2 + 4, 'text-anchor': 'start', class: 'tor-val' }, svg).textContent = okr ? fmt(vr) : 'стоп';
    });
    el('line', { x1: sx(base), x2: sx(base), y1: m.t - 6, y2: H - m.b, stroke: PAL.ink, 'stroke-width': 1.5 }, svg);
    el('text', { x: sx(base), y: m.t - 11, 'text-anchor': 'middle', class: 'tor-base' }, svg).textContent = 'база: ' + fmt(base);
  }

  /* Поток в скважине: пузыри на схеме, по режимам течения. Размер пузырей условный, но скорость движения и доля газа берутся
     из профиля: где газа больше, пузыри крупнее, где поток быстрее, они бегут быстрее. Положение каждого пузыря зависит только от
     накопленной фазы, поэтому при перерисовке схемы (тянут ползунок) картинка не прыгает. */
  const Flow = (() => {
    const hash = i => { const s = Math.sin(i * 127.1 + 311.7) * 43758.5453; return s - Math.floor(s); };
    const phase = {};
    let jobs = [], raf = 0, last = 0, on = true, clock = 0;
    const GASCORE = { an105: 1, an101: 1 };

    /* o: { key, cx, w, y0, y1 (верх и низ в пикселях), yOf(h), hOf(y), prof: { h, v, a }, segs, edges (границы режимов, пиксели) } */
    function section(svg, o) {
      const len = o.y1 - o.y0;
      if (!(len > 12) || !o.segs.length) return null;
      const N = 140, tab = [];
      let T = 0;
      for (let i = 0; i <= N; i++) {
        const y = o.y1 - len * i / N, h = Math.max(o.prof.h[0], Math.min(o.prof.h[o.prof.h.length - 1], o.hOf(y)));
        const vm = interp(o.prof.h, o.prof.v, h) || 0, a = interp(o.prof.h, o.prof.a, h) || 0;
        const v = Math.max(9, Math.min(110, 26 * Math.sqrt(vm)));   // пикселей в секунду
        if (i) T += len / N / ((v + tab[i - 1].v) / 2);
        const sg = o.segs.find(s => h <= s.h1) || o.segs[o.segs.length - 1];
        tab.push({ y, v, a, t: T, code: sg.code });
      }
      const at = f => {
        const t = f * T;
        let lo = 0, hi = N;
        while (hi - lo > 1) { const m = (lo + hi) >> 1; if (tab[m].t <= t) lo = m; else hi = m; }
        const A = tab[lo], B = tab[hi], k = (t - A.t) / (B.t - A.t || 1), y = A.y + (B.y - A.y) * k;
        const near = o.edges.length ? Math.min(...o.edges.map(q => Math.abs(q - y))) : 1e9;
        return { y, v: A.v, a: A.a, code: k < .5 ? A.code : B.code, edge: Math.min(1, near / 16) };
      };
      const id = 'flow-' + o.key, g = el('g', { 'clip-path': `url(#${id})` }, svg);
      el('rect', { x: o.cx - o.w / 2, y: o.y0, width: o.w, height: len }, el('clipPath', { id }, g));
      el('rect', { x: o.cx - o.w / 2, y: o.y0, width: o.w, height: len, fill: PAL.flow }, g);
      const cores = o.segs.filter(s => GASCORE[s.code]).map(s => ({ a: s === o.segs[0] ? o.y0 - 4 : o.yOf(s.h0), b: Math.min(o.y1, o.yOf(s.h1)), p: el('path', { fill: PAL.panel, stroke: PAL.flowEdge, 'stroke-width': .8 }, g) }));
      const nb = Math.min(100, Math.round(len * o.w / 190)), ns = Math.max(4, Math.round(len / 46));
      const dots = Array.from({ length: nb }, () => el('circle', { r: 0 }, g));
      const slugs = Array.from({ length: ns }, () => el('path', { 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }, g));
      const f = v => v.toFixed(1);
      return dt => {
        const ph = phase[o.key] = ((phase[o.key] || 0) + dt / T) % 1;
        for (const c of cores) {   // кольцевой: газ в центре, пленка жидкости по стенке
          const k = o.w * .34, L = [], Rr = [];
          for (let y = c.a; y <= c.b; y += 5) {
            const e = k + 1.5 * Math.sin(y / 9 + clock * 7) + .8 * Math.sin(y / 4.3 + clock * 11);
            L.push(`${f(o.cx - e)} ${f(y)}`); Rr.unshift(`${f(o.cx + e)} ${f(y)}`);
          }
          c.p.setAttribute('d', L.length > 1 ? `M${L.concat(Rr).join('L')}Z` : '');
        }
        dots.forEach((d, i) => {
          const q = at((hash(i) + ph) % 1), z = hash(i + 700);
          const core = GASCORE[q.code], dens = q.code === 'liq' ? 0 : q.code === 'an104' ? 1 : q.code === 'an103' ? .5 : core ? .45 : .3 + 1.5 * q.a;
          if (hash(i + 900) > dens || !dens) { d.setAttribute('r', 0); return; }
          const r = core ? .8 + .7 * z : q.code === 'an104' ? .9 + .5 * z : q.code === 'an103' ? 1 + 1.1 * z : 1 + 3.4 * Math.sqrt(q.a) * (.45 + .75 * z);
          const x = o.cx + (hash(i + 400) * 2 - 1) * ((core ? o.w * .3 : o.w / 2) - r - 2) + Math.sin(q.y / 13 + i) * .9;
          d.setAttribute('cx', f(x)); d.setAttribute('cy', f(q.y)); d.setAttribute('r', f(r));
          d.setAttribute('fill', core ? PAL.flowEdge : PAL.panel); d.setAttribute('stroke', core ? 'none' : PAL.flowEdge); d.setAttribute('stroke-width', .7);
        });
        slugs.forEach((s, j) => {
          const q = at((j / ns + ph) % 1);
          if (q.code === 'an103') {   // пробковый: крупный газовый снаряд, между снарядами жидкость с мелкими пузырями
            const gap = q.v * T / ns, L = Math.max(9, Math.min(gap - 9, gap * q.a * 1.15)) * (.35 + .65 * q.edge), R = o.w * .35 * (.45 + .55 * q.edge);
            const n = Math.min(R * 1.5, L * .8), t = q.y - L / 2, x = o.cx, k = Math.min(3, L * .2);
            s.setAttribute('d', `M${f(x - R)} ${f(t + n)}C${f(x - R)} ${f(t + n * .35)} ${f(x - R * .55)} ${f(t)} ${f(x)} ${f(t)}S${f(x + R)} ${f(t + n * .35)} ${f(x + R)} ${f(t + n)}V${f(t + L - k)}Q${f(x + R)} ${f(t + L)} ${f(x + R - k)} ${f(t + L)}H${f(x - R + k)}Q${f(x - R)} ${f(t + L)} ${f(x - R)} ${f(t + L - k)}Z`);
            s.setAttribute('fill', PAL.panel); s.setAttribute('stroke', PAL.flowEdge); s.setAttribute('stroke-width', 1); s.setAttribute('opacity', 1);
          } else if (q.code === 'liq') {   // свободного газа нет: только стрелки, куда и как быстро течет жидкость
            s.setAttribute('d', `M${f(o.cx - 4.5)} ${f(q.y + 2.5)}l4.5 -5l4.5 5`);
            s.setAttribute('fill', 'none'); s.setAttribute('stroke', PAL.flowEdge); s.setAttribute('stroke-width', 1.6); s.setAttribute('opacity', (q.edge * .8).toFixed(2));
          } else s.setAttribute('d', '');
        });
      };
    }
    function tick(now) {
      raf = 0;
      jobs = jobs.filter(j => j.svg.isConnected);
      if (!jobs.length || !on) { last = 0; return; }
      if (!jobs.some(j => j.svg.getClientRects().length)) { last = 0; setTimeout(kick, 600); return; }   // вкладка закрыта: не тратим процессор
      const dt = last ? Math.min(.05, (now - last) / 1000) : 0;
      last = now; clock += dt;
      for (const j of jobs) j.step(dt);
      kick();
    }
    function kick() { if (on && jobs.length && !raf) raf = requestAnimationFrame(tick); }
    return {
      reset(host) { jobs = jobs.filter(j => !host.contains(j.svg)); },
      add(svg, o) { const step = section(svg, o); if (step) { step(0); jobs.push({ svg, step }); kick(); } },
      run(v) { on = v; last = 0; kick(); },
    };
  })();

  /* Схема конструкции скважины. Глубины в масштабе, поперечные размеры и длина насоса условные.
     d: { lift, h_perf, h_pump, d_tub, d_cas, working, h_dyn, gasSep, flow: { segs, h, v, a, nt }, labels: [{h|above, at: 'cas'|'tub', title, lines, color}], height } */
  function well(host, d) {
    Flow.reset(host);
    host.innerHTML = '';
    host.classList.add('chart');
    const W = Math.max(380, Math.round(host.clientWidth || 460));
    const H = d.height === 'fit' ? Math.max(340, host.clientHeight - 2) : (d.height || 560);
    const m = { l: 46, t: 60, b: 16 };
    const hmax = d.h_perf * 1.07, ph = H - m.t - m.b;
    const y = h => m.t + h / hmax * ph;
    const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img' });
    host.appendChild(svg);
    const INK = PAL.ink, STEEL = PAL.ink2;
    const kw = Math.max(1, Math.min(1.9, W / 400));   // в широкой карточке ствол рисуем шире, чтобы схема не терялась в пустоте
    const casW = Math.max(62, Math.min(88, d.d_cas * 0.5)) * kw;
    const tubW = Math.max(24, Math.min(casW / kw - 30, d.d_tub * 0.5)) * kw;
    const cx = m.l + 20 + casW / 2, xr = cx + casW / 2, xlab = xr + 36;
    const esp = d.lift === 'esp';
    const hTub = esp ? d.h_pump : d.h_perf * 0.985;
    const yb = H - m.b - 2, y0 = y(0), yp = y(d.h_perf);
    const rb = Math.max(16, ph * 0.04);

    // порода, пласт, поверхность
    el('rect', { x: m.l, y: y0, width: xlab - 14 - m.l, height: yb + 2 - y0, fill: PAL.rock }, svg);
    el('rect', { x: m.l, y: yp - rb / 2, width: xlab - 14 - m.l, height: rb, fill: PAL.rock2 }, svg);
    el('line', { x1: m.l, x2: xlab - 14, y1: y0, y2: y0, stroke: STEEL, 'stroke-width': 2 }, svg);
    for (let x = m.l + 6; x < xlab - 16; x += 9) if (Math.abs(x - cx) > casW / 2 + 6) el('line', { x1: x, x2: x - 5, y1: y0, y2: y0 + 6, stroke: PAL.mute, 'stroke-width': 1 }, svg);
    // шкала глубин
    for (const v of ticks(0, d.h_perf, Math.max(4, Math.round(ph / 70)))) {
      el('line', { x1: m.l - 5, x2: m.l, y1: y(v), y2: y(v), stroke: PAL.mute }, svg);
      el('text', { x: m.l - 8, y: y(v) + 4, 'text-anchor': 'end', class: 'tick' }, svg).textContent = fmt(v);
    }
    el('text', { x: 11, y: m.t - 14, class: 'axis-label' }, svg).textContent = 'Глубина, м';

    // колонна и затруб
    el('rect', { x: cx - casW / 2, y: y0, width: casW, height: yb - y0, fill: PAL.panel }, svg);
    const yLiq = (esp && d.working && d.h_dyn != null) ? y(d.h_dyn) : y0;
    el('rect', { x: cx - casW / 2, y: yLiq, width: casW, height: yb - yLiq, fill: PAL.iprSoft }, svg);
    for (const x of [cx - casW / 2, xr]) el('line', { x1: x, x2: x, y1: y0 - 4, y2: yb, stroke: STEEL, 'stroke-width': 3 }, svg);
    el('line', { x1: cx - casW / 2, x2: xr, y1: yb, y2: yb, stroke: STEEL, 'stroke-width': 3 }, svg);
    if (esp && d.working && d.h_dyn != null) {
      for (const [a, b] of [[cx - casW / 2 + 2, cx - tubW / 2 - 1], [cx + tubW / 2 + 1, xr - 2]]) el('line', { x1: a, x2: b, y1: yLiq, y2: yLiq, stroke: PAL.ipr, 'stroke-width': 2 }, svg);
    }
    // режимы течения: цветная полоса слева от ствола и границы
    const fl = d.flow, segs = fl ? fl.segs : [];
    segs.forEach((s, i) => {
      el('rect', { x: m.l + 5, y: y(s.h0) + (i ? 1 : 0), width: 6, height: Math.max(1, y(s.h1) - y(s.h0) - (i ? 1 : 0)), fill: s.color, rx: 1.5 }, svg);
      if (i) el('line', { x1: m.l + 5, x2: cx - (esp && s.h0 >= d.h_pump ? casW : tubW) / 2, y1: y(s.h0), y2: y(s.h0), stroke: PAL.ink3, 'stroke-width': 1, 'stroke-dasharray': '2 3' }, svg);
    });
    const part = (key, a, b, w, y0, y1, n0, n1) => {   // участок трубы между глубинами a и b
      const ss = segs.filter(s => s.h1 > a + 1e-6 && s.h0 < b - 1e-6);
      Flow.add(svg, { key, cx, w, y0, y1, yOf: y, hOf: q => Math.max(0, (q - m.t) / ph * hmax), segs: ss, edges: ss.slice(1).map(s => y(s.h0)),
        prof: { h: fl.h.slice(n0, n1), v: fl.v.slice(n0, n1), a: fl.a.slice(n0, n1) } });
      for (const s of ss) {
        const top = Math.max(y0, y(s.h0)), r = el('rect', { x: m.l + 3, y: top, width: cx + w / 2 - m.l - 3, height: Math.max(0, Math.min(y1, y(s.h1)) - top), fill: 'transparent' }, svg);
        el('title', {}, r).textContent = s.tip;
      }
    };
    if (fl && esp) part('cas', d.h_pump, d.h_perf, casW - 3, y(d.h_pump), yb - 2, fl.nt, fl.h.length);   // под насосом поток идет по колонне
    // перфорация и приток
    for (const k of [-1, 0, 1]) for (const sgn of [-1, 1]) {
      const xw = cx + sgn * casW / 2;
      el('line', { x1: xw - sgn * 3, x2: xw + sgn * 13, y1: yp + k * 4.5, y2: yp + k * 4.5, stroke: INK, 'stroke-width': 1.6 }, svg);
    }
    if (d.working) for (const sgn of [-1, 1]) {
      const xt = cx + sgn * (casW / 2 - 6);
      el('path', { d: `M${xt - sgn * 9} ${yp - 4}L${xt} ${yp}L${xt - sgn * 9} ${yp + 4}Z`, fill: PAL.ipr }, svg);
    }
    // НКТ
    const yTub = y(hTub);
    el('rect', { x: cx - tubW / 2, y: y0 - 34, width: tubW, height: yTub - y0 + 34, fill: PAL.panel, stroke: INK, 'stroke-width': 2 }, svg);
    if (!esp) el('line', { x1: cx - tubW / 2 + 1, x2: cx + tubW / 2 - 1, y1: yTub, y2: yTub, stroke: PAL.panel, 'stroke-width': 3 }, svg);
    if (fl) part('tub', 0, esp ? d.h_pump : d.h_perf, tubW - 2, y0 - 33, yTub - (esp ? 1 : 0), 0, esp ? fl.nt : fl.h.length);
    // УЭЦН: насос, газосепаратор, прием, гидрозащита, двигатель
    let yMotorTop = null;
    if (esp) {
      const avail = yp - rb / 2 - yTub - 6;
      const tot = Math.max(40, Math.min(104, avail));
      const aw = Math.min(casW - 12, tubW + 14);
      const parts = [['pump', 0.42, PAL.pump]];
      if (d.gasSep) parts.push(['sep', 0.13, PAL.pumpLight]);
      parts.push(['intake', 0.07, INK], ['prot', 0.12, PAL.base], ['motor', 0.30, PAL.ink2]);
      const sum = parts.reduce((a, p) => a + p[1], 0);
      let yy = yTub;
      el('line', { x1: cx - tubW / 2 - 5, x2: cx - tubW / 2 - 5, y1: y0 - 6, y2: yTub + tot * 0.66, stroke: PAL.warn, 'stroke-width': 1.6 }, svg);
      for (const [kind, share, color] of parts) {
        const hh = tot * share / sum;
        if (kind === 'motor') yMotorTop = yy;
        el('rect', { x: cx - aw / 2, y: yy, width: aw, height: hh, fill: color, stroke: PAL.panel, 'stroke-width': 1, rx: kind === 'motor' ? 4 : 1.5 }, svg);
        if (kind === 'intake') for (let x = cx - aw / 2 + 4; x < cx + aw / 2 - 2; x += 5) el('line', { x1: x, x2: x, y1: yy + 1.5, y2: yy + hh - 1.5, stroke: PAL.panel, 'stroke-width': 1.2 }, svg);
        if (kind === 'pump') for (let k = 1; k < 5; k++) el('line', { x1: cx - aw / 2 + 3, x2: cx + aw / 2 - 3, y1: yy + hh * k / 5, y2: yy + hh * k / 5, stroke: PAL.panel, 'stroke-width': 1, opacity: 0.55 }, svg);
        yy += hh;
      }
    }
    // устьевая арматура
    el('rect', { x: cx - casW / 2 - 5, y: y0 - 7, width: casW + 10, height: 7, fill: STEEL, rx: 1.5 }, svg);
    el('rect', { x: cx - tubW / 2 - 5, y: y0 - 41, width: tubW + 10, height: 8, fill: INK, rx: 2 }, svg);
    const yf = y0 - 22, xv = xr + 12;
    el('line', { x1: cx + tubW / 2, x2: xlab - 16, y1: yf, y2: yf, stroke: INK, 'stroke-width': 3 }, svg);
    el('path', { d: `M${xv - 7} ${yf - 6}L${xv + 7} ${yf + 6}L${xv + 7} ${yf - 6}L${xv - 7} ${yf + 6}Z`, fill: PAL.panel, stroke: INK, 'stroke-width': 1.6 }, svg);
    el('path', { d: `M${xlab - 16} ${yf - 5}L${xlab - 7} ${yf}L${xlab - 16} ${yf + 5}Z`, fill: INK }, svg);

    // подписи с выносками
    const labels = (d.labels || []).map(L => {
      const ya = L.above ? yf : (L.pumpBody && yMotorTop != null ? (yTub + yMotorTop) / 2 : y(L.h));
      const xa = L.above ? xlab - 7 : (L.at === 'tub' ? cx + tubW / 2 : L.at === 'pump' ? cx + Math.min(casW - 12, tubW + 14) / 2 : xr + (L.perf ? 13 : 1));
      return Object.assign({ ya, xa, hgt: 17 + 14 * (L.lines || []).length }, L);
    }).sort((a, b) => a.ya - b.ya);
    let cur = 6;
    for (const L of labels) { L.ty = Math.max(L.ya - 9, cur); cur = L.ty + L.hgt + 7; }
    for (let i = labels.length - 1, lim = H - 4; i >= 0; i--) {
      if (labels[i].ty + labels[i].hgt > lim) labels[i].ty = lim - labels[i].hgt;
      lim = labels[i].ty - 7;
    }
    for (const L of labels) {
      if (!L.above) {
        el('path', { d: `M${L.xa + 2} ${L.ya}H${xlab - 20}L${xlab - 6} ${L.ty + 7}`, fill: 'none', stroke: PAL.ink3, 'stroke-width': 1 }, svg);
        el('circle', { cx: L.xa + 2, cy: L.ya, r: 2.4, fill: L.color || INK }, svg);
      }
      el('text', { x: xlab, y: L.ty + 11, class: 'well-title', fill: L.color || INK }, svg).textContent = L.title;
      (L.lines || []).forEach((t, i) => { el('text', { x: xlab, y: L.ty + 26 + 14 * i, class: 'well-sub' }, svg).textContent = t; });
    }
  }

  return { draw, tornado, well, regimeMap, fmt, interp, flowRun: Flow.run };
})();
