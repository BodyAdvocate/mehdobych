/* Мехдобыч в браузере: расчетное ядро на Python (Pyodide) в отдельном потоке, чтобы страница не замирала.
   Сначала ищем Pyodide рядом с сайтом (папка pyodide/), если ее нет, берем с CDN. */
'use strict';
const VER = new URL(self.location.href).searchParams.get('v') || '';
const SOURCES = ['pyodide/', 'https://cdn.jsdelivr.net/pyodide/v0.27.7/full/'];
// тот же расчетный модуль, что у локального сервера: stand/api.py
const BOOT = `
import os, sys
sys.path.insert(0, os.path.join(os.getcwd(), 'mehstend'))
from stand.api import call_json
`;
const stage = (n, text) => self.postMessage({ type: 'stage', n, text });
let call = null;

async function boot() {
  stage(1, 'Загружаю Python');
  let base = null;
  for (const src of SOURCES) {
    const url = new URL(src, self.location.href).href;
    try { importScripts(url + 'pyodide.js'); if (typeof loadPyodide === 'function') { base = url; break; } } catch (e) { /* пробуем следующий источник */ }
  }
  if (!base) throw new Error('Не удалось загрузить Pyodide: нет папки pyodide/ рядом с сайтом и недоступен cdn.jsdelivr.net');
  const py = await loadPyodide({ indexURL: base });
  stage(2, 'Загружаю numpy и scipy');
  await py.loadPackage(['numpy', 'scipy']);
  stage(3, 'Загружаю расчетное ядро');
  const resp = await fetch('stand.zip?v=' + VER);
  if (!resp.ok) throw new Error('Нет файла stand.zip рядом с сайтом (' + resp.status + ')');
  py.unpackArchive(await resp.arrayBuffer(), 'zip');
  stage(4, 'Запускаю расчет');
  py.runPython(BOOT);
  call = py.globals.get('call_json');
  self.postMessage({ type: 'ready', pyodide: py.version || '' });
}

const started = boot().catch(e => { self.postMessage({ type: 'fail', error: String(e && e.message || e) }); throw e; });

self.onmessage = async ev => {
  const { id, path, body } = ev.data;
  try {
    await started;
    self.postMessage({ id, json: call(path, body || '') });
  } catch (e) {
    self.postMessage({ id, json: JSON.stringify({ ok: false, error: String(e && e.message || e) }) });
  }
};
