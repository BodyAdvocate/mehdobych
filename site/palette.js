/* Палитра стенда. Все цвета интерфейса и графиков задаются только здесь:
   стили берут их как var(--имя), графики как PAL.имя. Чтобы перекрасить стенд, достаточно поправить этот файл. */
'use strict';
const PAL = {
  // серый ряд: от фона к тексту
  panel: '#ffffff', bg: '#f3f5f8', soft: '#f0f2f5', soft2: '#e8ebf0', line: '#dfe3e9', line2: '#cdd3db',
  mute: '#aab4bf', base: '#9aa3ad', ink3: '#8b96a3', mid: '#6b7785', ink2: '#53606e', inkHover: '#2c3a4a', ink: '#1d2733',
  // сущности: один цвет на всех вкладках
  ipr: '#2459c9', iprSoft: '#dde7f7',        // пласт, приток
  vlp: '#dc5a14',                            // лифт, НКТ
  pump: '#0b8a6a', pumpSoft: '#e3f1ec', pumpLight: '#6fc3ad',   // насос
  ann: '#7a5200', annSoft: '#c9a44a',        // затруб (тёмный, чтобы не сливался с лифтом при дальтонизме)
  eff: '#b5379a',                            // КПД (малиновый, чтобы не сливался с пластом при дальтонизме)
  plum: '#8e2f8a', plumSoft: '#b9a6c4', plumDim: '#8a7699',     // штуцер
  motor: '#b0572a', amber: '#e0a100',        // ПЭД, потери
  oil: '#9a5b22', oilSoft: '#c9b79f', water: '#2d8fd2', gas: '#5f6b7a',
  tLin: '#2a78b8',                           // линейная модель температуры
  rock: '#f5f2ea', rock2: '#ecd9a0',         // порода на схеме скважины
  sepAnn: '#2459c9', sepGs: '#22a39f', sepPump: '#dc5a14',      // куда уходит газ на приёме
  // состояния: всегда вместе со значком или подложкой
  ok: '#0b8a6a', warn: '#c98a00', bad: '#c9352b', info: '#2459c9',
  okBg: '#f1f9f6', warnBg: '#fdf8ea', badBg: '#fdf1f0', infoBg: '#f6f8fc',
  // выделение выбранного: активная вкладка, главная плитка, переключатели, ползунки
  accent: '#2459c9', accentSoft: '#e7eefb', accentLine: '#b7c9f0',
  // семейство кривых (чувствительность, сравнение вариантов)
  fam: ['#1b4fb8', '#2d8fd2', '#22a39f', '#7ab648', '#e0a100', '#e2711d', '#c9352b', '#8e2f8a', '#55606e'],
};
(function () {
  const st = document.documentElement.style;
  for (const [k, v] of Object.entries(PAL)) if (typeof v === 'string') st.setProperty('--' + k.replace(/([A-Z])/g, '-$1').replace(/(\d+)/g, '-$1').toLowerCase(), v);
})();
