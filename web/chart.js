/* Мини-библиотека графиков на SVG. Без зависимостей, работает офлайн. */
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
    return v.toLocaleString('ru-RU', { minimumFractionDigits: 0, maximumFractionDigits: d });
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
    const hr = host.getBoundingClientRect(), cx = ev.clientX - hr.left, cy = ev.clientY - hr.top, gap = 14, pad = 4;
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

  /* cfg: { xLabel, yLabel, y2Label, xMin, xMax, yMin, yMax, y2Min, y2Max, invertY, hover: 'x'|'y'|false,
            series: [{name, color, x, y, dash, width, axis, opacity, legend, unit}],
            bands: [{x0, x1, color, label}], hlines: [{y, color, dash, label}], vlines: [{x, color, dash, label, row}],
            markers: [{x, y, color, hollow, label, axis}], xUnit, yUnit, height } */
  function draw(host, cfg) {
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
      dot.style.borderColor = mk.color;
      dot.style.background = mk.hollow ? PAL.panel : mk.color;
      it.appendChild(dot);
      it.appendChild(document.createTextNode(mk.label));
      lg.appendChild(it);
    }
    host.appendChild(lg);
    // высота 'fit': занять всё место, что осталось в контейнере под легендой
    const H = cfg.height === 'fit' ? Math.max(150, host.clientHeight - lg.offsetHeight - 2) : (cfg.height || 380);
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
    const cid = 'clip' + Math.random().toString(36).slice(2);
    const defs = el('defs', {}, svg);
    el('rect', { x: m.l, y: m.t, width: pw, height: ph }, el('clipPath', { id: cid }, defs));

    // полосы
    const topLabels = [];   // подписи полос рисуются поверх кривых, иначе линия того же цвета съедает буквы
    for (const b of cfg.bands || []) {
      const a = Math.max(x0, Math.min(x1, b.x0)), c = Math.max(x0, Math.min(x1, b.x1));
      el('rect', { x: sx(a), y: m.t, width: Math.max(0, sx(c) - sx(a)), height: ph, fill: b.color, opacity: 0.13 }, svg);
      if (b.label && sx(c) - sx(a) > 4) {
        const wide = sx(c) - sx(a) > b.label.length * 6.6;
        const t = el('text', { x: wide ? (sx(a) + sx(c)) / 2 : sx(c) - 5, y: m.t + 13, 'text-anchor': wide ? 'middle' : 'end', class: 'band-label', fill: b.color }, svg); t.textContent = b.label; topLabels.push(t);
      }
    }
    for (const b of cfg.ybands || []) {
      const lo = Math.max(y0, Math.min(y1, Math.min(b.y0, b.y1))), hi = Math.max(y0, Math.min(y1, Math.max(b.y0, b.y1)));
      const ya = Math.min(sy(lo), sy(hi)), hh = Math.abs(sy(hi) - sy(lo));
      if (hh < 1) continue;
      el('rect', { x: m.l, y: ya, width: pw, height: hh, fill: b.color, opacity: 0.13 }, svg);
      if (b.label && hh >= 16) { const t = el('text', { x: m.l + 7, y: ya + 13, class: 'band-label', fill: b.color }, svg); t.textContent = b.label; topLabels.push(t); }  // в тонкой полосе подпись не помещается
    }
    // сетка и подписи
    for (const v of yt) {
      if (v < y0 - 1e-9 || v > y1 + 1e-9) continue;
      el('line', { x1: m.l, x2: m.l + pw, y1: sy(v), y2: sy(v), class: 'grid' }, svg);
      if (logY && yt.length * 16 > ph && Math.abs(Math.log10(v) - Math.round(Math.log10(v))) > 1e-6) continue;
      el('text', { x: m.l - 8, y: sy(v) + 4, 'text-anchor': 'end', class: 'tick' }, svg).textContent = fmt(v);
    }
    for (const v of xt) {
      if (v < x0 - 1e-9 || v > x1 + 1e-9) continue;
      el('line', { x1: sx(v), x2: sx(v), y1: m.t, y2: m.t + ph, class: 'grid' }, svg);
      el('text', { x: sx(v), y: m.t + ph + 17, 'text-anchor': 'middle', class: cats ? 'tick cat' : 'tick' }, svg).textContent = cats ? cats[v] : fmt(v);
    }
    if (hasY2) for (const v of zt) {
      if (v < z0 - 1e-9 || v > z1 + 1e-9) continue;
      el('text', { x: m.l + pw + 8, y: sz(v) + 4, 'text-anchor': 'start', class: 'tick' }, svg).textContent = fmt(v);
    }
    el('rect', { x: m.l, y: m.t, width: pw, height: ph, class: 'frame' }, svg);
    if (cfg.xLabel) el('text', { x: m.l + pw / 2, y: H - 8, 'text-anchor': 'middle', class: 'axis-label' }, svg).textContent = cfg.xLabel;
    if (cfg.yLabel) el('text', { x: 14, y: m.t + ph / 2, 'text-anchor': 'middle', class: 'axis-label', transform: `rotate(-90 14 ${m.t + ph / 2})` }, svg).textContent = cfg.yLabel;
    if (hasY2 && cfg.y2Label) el('text', { x: W - 10, y: m.t + ph / 2, 'text-anchor': 'middle', class: 'axis-label', transform: `rotate(90 ${W - 10} ${m.t + ph / 2})` }, svg).textContent = cfg.y2Label;

    const g = el('g', { 'clip-path': `url(#${cid})` }, svg);
    // опорные линии
    for (const h of cfg.hlines || []) {
      if (h.y == null || h.y < Math.min(y0, y1) || h.y > Math.max(y0, y1)) continue;
      el('line', { x1: m.l, x2: m.l + pw, y1: sy(h.y), y2: sy(h.y), stroke: h.color || PAL.ink3, 'stroke-dasharray': h.dash || '4 4', 'stroke-width': 1.2 }, g);
      if (h.label) el('text', { x: m.l + pw - 6, y: sy(h.y) - 5, 'text-anchor': 'end', class: 'ref-label', fill: h.color || PAL.ink2 }, g).textContent = h.label;
    }
    for (const v of cfg.vlines || []) {
      if (v.x == null || v.x < x0 || v.x > x1) continue;
      el('line', { x1: sx(v.x), x2: sx(v.x), y1: m.t, y2: m.t + ph, stroke: v.color || PAL.ink3, 'stroke-dasharray': v.dash || '4 4', 'stroke-width': 1.2 }, g);
      if (v.label) {
        const right = sx(v.x) + 8 + v.label.length * 6.3 > m.l + pw;   // подпись не помещается справа от линии: ставим слева
        el('text', { x: sx(v.x) + (right ? -5 : 5), y: cfg.invertY ? m.t + 14 + 14 * (v.row || 0) : m.t + ph - 7 - 14 * (v.row || 0), 'text-anchor': right ? 'end' : 'start', class: 'ref-label', fill: v.color || PAL.ink2 }, g).textContent = v.label;
      }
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
      el('circle', { cx: cxp, cy: cyp, r: mk.r || 6.5, fill: mk.hollow ? PAL.panel : mk.color, stroke: mk.hollow ? mk.color : PAL.panel, 'stroke-width': 2.2, class: mk.pulse ? 'pulse' : '' }, svg);
      if (mk.note) {
        const anchor = cxp > m.l + pw - 44 ? 'end' : cxp < m.l + 44 ? 'start' : 'middle';
        const below = cyp - 14 < m.t + 10;
        el('text', { x: cxp + (anchor === 'end' ? 4 : anchor === 'start' ? -4 : 0), y: cyp + (below ? 20 : -11), 'text-anchor': anchor, class: 'mk-note', fill: mk.noteColor || mk.color }, svg).textContent = mk.note;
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
    const cw = pw / mp.nx, chh = ph / mp.ny, g = el('g', { opacity: 0.2 }, svg);   // прозрачность у группы: нахлёст прямоугольников не даёт полос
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
    const tick = k => (Math.pow(10, k)).toLocaleString('ru-RU', { maximumFractionDigits: 3 });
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
    const rowH = 34, W = Math.max(420, Math.round(host.clientWidth || 760)), m = { l: Math.min(230, W * 0.34), r: 70, t: 30, b: 40 };
    const H = m.t + m.b + rowH * Math.max(1, rows.length);
    const pw = W - m.l - m.r;
    const vals = [base];
    rows.forEach(r => vals.push(r.vLo, r.vHi));
    let lo = Math.min(...vals), hi = Math.max(...vals);
    const pad = (hi - lo) * 0.08 || 1;
    lo = Math.max(0, lo - pad); hi = hi + pad;
    const sx = v => m.l + (v - lo) / (hi - lo) * pw;
    const svg = el('svg', { viewBox: `0 0 ${W} ${H}` });
    host.appendChild(svg);
    for (const v of ticks(lo, hi, 7)) {
      el('line', { x1: sx(v), x2: sx(v), y1: m.t, y2: H - m.b, class: 'grid' }, svg);
      el('text', { x: sx(v), y: H - m.b + 16, 'text-anchor': 'middle', class: 'tick' }, svg).textContent = fmt(v);
    }
    el('text', { x: m.l + pw / 2, y: H - 6, 'text-anchor': 'middle', class: 'axis-label' }, svg).textContent = opts.xLabel || '';
    rows.forEach((r, i) => {
      const y = m.t + i * rowH + 6, h = rowH - 12;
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

  /* Схема конструкции скважины. Глубины в масштабе, поперечные размеры и длина насоса условные.
     d: { lift, h_perf, h_pump, d_tub, d_cas, working, h_dyn, gasSep, labels: [{h|above, at: 'cas'|'tub', title, lines, color}], height } */
  function well(host, d) {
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
    const casW = Math.max(62, Math.min(88, d.d_cas * 0.5));
    const tubW = Math.max(20, Math.min(casW - 30, d.d_tub * 0.4));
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
    // УЭЦН: насос, газосепаратор, приём, гидрозащита, двигатель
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
    // поток в НКТ
    if (d.working) el('line', { x1: cx, x2: cx, y1: yTub - 3, y2: y0 - 30, stroke: PAL.vlp, class: 'well-flow' }, svg);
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

  return { draw, tornado, well, regimeMap, fmt, interp };
})();
