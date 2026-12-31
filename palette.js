/* Палитра стенда. Все цвета интерфейса и графиков задаются только здесь:
   стили берут их как var(--имя), графики как PAL.имя. Чтобы перекрасить стенд, достаточно поправить этот файл. */
'use strict';
const PAL = {
  // серый ряд: от фона к тексту
  panel: '#ffffff', bg: '#ebf0f1', soft: '#f1f5f5', soft2: '#e3eaeb', line: '#d9e1e3', line2: '#c2ced1',
  mute: '#a3b1b5', base: '#91a0a5', ink3: '#5f7076', mid: '#5a6b71', ink2: '#42545a', inkHover: '#24393f', ink: '#12262c',
  // сущности: один цвет на всех вкладках
  ipr: '#2459c9', iprSoft: '#dde7f7',        // пласт, приток
  vlp: '#dc5a14',                            // лифт, НКТ
  pump: '#0b8a6a', pumpSoft: '#e3f1ec', pumpLight: '#6fc3ad',   // насос
  ann: '#7a5200', annSoft: '#c9a44a',        // затруб (темный, чтобы не сливался с лифтом при дальтонизме)
  eff: '#b5379a',                            // КПД (малиновый, чтобы не сливался с пластом при дальтонизме)
  plum: '#8e2f8a', plumSoft: '#b9a6c4', plumDim: '#8a7699',     // штуцер
  motor: '#b0572a', amber: '#e0a100',        // ПЭД, потери
  oil: '#9a5b22', oilSoft: '#c9b79f', water: '#2d8fd2', gas: '#5f6b7a',
  tLin: '#2a78b8',                           // линейная модель температуры
  flow: '#a5c4e8', flowEdge: '#4b78b0',     // жидкость в трубе и контур пузырей на схеме скважины
  rock: '#f5f2ea', rock2: '#ecd9a0',         // порода на схеме скважины
  sepAnn: '#2459c9', sepGs: '#22a39f', sepPump: '#dc5a14',      // куда уходит газ на приеме
  // состояния: всегда вместе со значком или подложкой
  ok: '#0b8a6a', warn: '#9a6700', bad: '#c9352b', info: '#2459c9',
  okBg: '#f1f9f6', warnBg: '#fdf8ea', badBg: '#fdf1f0', infoBg: '#f6f8fc',
  // выделение выбранного: активная вкладка, главная плитка, переключатели, ползунки.
  // Цвет свой, не из сущностей: синий на графиках означает только пласт
  accent: '#0d5c6e', accentSoft: '#dfeef1', accentLine: '#9fc7d0',
  // семейство кривых (чувствительность, сравнение вариантов)
  fam: ['#1b4fb8', '#2d8fd2', '#22a39f', '#7ab648', '#e0a100', '#e2711d', '#c9352b', '#8e2f8a', '#55606e'],
};
(function () {
  const st = document.documentElement.style;
  for (const [k, v] of Object.entries(PAL)) if (typeof v === 'string') st.setProperty('--' + k.replace(/([A-Z])/g, '-$1').replace(/(\d+)/g, '-$1').toLowerCase(), v);
})();
