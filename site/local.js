/* Мехдобыч в браузере: вместо запросов к серверу интерфейс зовёт расчёт в соседних потоках (Web Worker, worker.js).
   Этот файл подключается только в папке site/. Локальная версия (python run.py) работает без него.

   Потоков один или два. Python в потоке нельзя прервать на середине расчёта, поэтому второй поток нужен, чтобы
   последний вариант параметров начинал считаться сразу, пока первый досчитывает устаревший. В очереди от каждой
   «полосы» (пересчёт вкладки, сводка по флюиду, торнадо, семейство) держится только последний запрос, прежний
   отменяется. Каждый поток загружает свой Python, поэтому второй запускается после первого и только там, где
   4 ядра и 4 ГБ памяти или больше, и не на телефоне. Число потоков можно задать в адресе: ?workers=1 или ?workers=2. */
'use strict';
(function () {
  const VER = (document.currentScript && document.currentScript.dataset.v) || '';
  const box = document.createElement('div');
  box.id = 'boot';
  box.setAttribute('role', 'status');
  box.style.cssText = 'position:fixed;inset:0;z-index:50;display:grid;place-items:center;background:var(--bg);font:14px/1.45 "Segoe UI",system-ui,sans-serif;color:var(--ink)';
  box.innerHTML = '<div style="width:min(440px,86vw);background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:22px 24px">'
    + '<div style="font-size:20px;font-weight:650">Мехдобыч</div>'
    + '<div id="boot-text" style="margin-top:10px;color:var(--ink-2)">Запускаю расчётное ядро</div>'
    + '<div style="margin-top:10px;height:6px;border-radius:3px;background:var(--soft-2);overflow:hidden"><div id="boot-bar" style="height:100%;width:4%;background:var(--accent);transition:width .4s"></div></div>'
    + '<div id="boot-note" style="margin-top:12px;font-size:12px;color:var(--ink-3)">Стенд считает прямо в браузере, без сервера. В первый раз загружается около 30 МБ, это может занять до минуты. Дальше страница открывается из кэша.</div></div>';
  document.body.appendChild(box);
  const text = t => { box.querySelector('#boot-text').textContent = t; };
  const bar = w => { box.querySelector('#boot-bar').style.width = w + '%'; };
  const fail = msg => {
    if (!box.isConnected) document.body.appendChild(box);
    text('Не получилось запустить расчёт');
    box.querySelector('#boot-bar').style.background = 'var(--bad)';
    box.querySelector('#boot-note').textContent = msg;
  };

  let okReady, noReady;
  const ready = new Promise((a, b) => { okReady = a; noReady = b; });
  ready.catch(() => {});

  const WANT = (() => {
    const q = Number(new URLSearchParams(location.search).get('workers'));
    if (q === 1 || q === 2) return q;
    const cores = navigator.hardwareConcurrency || 2, mem = navigator.deviceMemory;
    const phone = /Mobi|Android|iPhone|iPad/i.test(navigator.userAgent || '');
    return cores >= 4 && !(mem < 4) && !phone ? 2 : 1;
  })();
  const pool = [];    // потоки расчёта: { w, ready, job }
  const queue = [];   // запросы, которые ждут свободный поток
  let seq = 0, booted = false;

  const live = () => pool.filter(s => s.ready);
  const notify = () => window.dispatchEvent(new CustomEvent('stand-workers', { detail: live().length }));
  const superseded = () => { const e = new Error('запрос заменён более новым'); e.superseded = true; return e; };

  // свободному потоку отдаём самый старый запрос из очереди; первый поток в приоритете, у него тёплый кэш
  function pump() {
    for (const s of pool) {
      if (!queue.length) return;
      if (!s.ready || s.job) continue;
      const job = queue.shift();
      s.job = job;
      s.w.postMessage({ id: job.id, path: job.path, body: job.body });
    }
  }
  // поток сломался: его запрос отдаём с ошибкой, остальные потоки считают дальше
  function drop(s, why) {
    const i = pool.indexOf(s);
    if (i >= 0) pool.splice(i, 1);
    try { s.w.terminate(); } catch (e) { /* уже остановлен */ }
    if (s.job) { s.job.rej(new Error(why)); s.job = null; }
    notify();
    if (!pool.length && booted) {
      fail('Поток расчёта остановился (' + why + '). Обновите страницу.');
      while (queue.length) queue.shift().rej(new Error(why));
      return;
    }
    pump();
  }
  function spawn(main) {
    const s = { w: new Worker('worker.js?v=' + VER), ready: false, job: null };
    pool.push(s);
    s.w.onmessage = ev => {
      const m = ev.data;
      if (m.type === 'stage') { if (main) { text(m.text + '…'); bar(m.n * 22); } return; }
      if (m.type === 'ready') {
        s.ready = true;
        if (main) {
          booted = true;
          bar(100);
          setTimeout(() => box.remove(), 250);
          okReady(m);
          if (WANT > 1) setTimeout(() => spawn(false), 1500);   // второй поток поднимаем, когда первый уже считает
        }
        notify();
        pump();
        return;
      }
      if (m.type === 'fail') {
        if (main) { fail(m.error + '. Обновите страницу. Если не помогло, проверьте интернет: Python для браузера загружается с cdn.jsdelivr.net.'); noReady(new Error(m.error)); }
        else drop(s, m.error);   // второй поток не поднялся: считаем в одном
        return;
      }
      const job = s.job;
      if (!job || job.id !== m.id) return;
      s.job = null;
      const r = JSON.parse(m.json);
      if (r.ok) {
        // сколько шёл расчёт и был ли ответ из кэша: по этому интерфейс решает, считать ли на ходу ползунка
        if (r.data && typeof r.data === 'object' && r.ms != null) Object.defineProperty(r.data, '_calc', { value: { ms: r.ms, cached: !!r.cached } });
        job.res(r.data);
      } else { if (r.trace) console.error(r.trace); job.rej(new Error(r.error)); }
      pump();
    };
    s.w.onerror = ev => {
      const m = ev.message || 'ошибка в потоке расчёта';
      if (main && !s.ready) { fail(m); noReady(new Error(m)); return; }
      drop(s, m);
    };
  }

  if (location.protocol === 'file:') {
    const m = 'Страница открыта как файл с диска, так браузер не даёт запустить расчёт. Откройте её с сайта или запустите в этой папке «python -m http.server» и зайдите на http://localhost:8000';
    fail(m); noReady(new Error(m));
  } else {
    spawn(true);
  }

  window.StandLocal = {
    version: VER,
    workers: () => live().length,   // сколько потоков готово считать
    // тот же вызов, что запрос к серверу: путь метода и тело, в ответ готовый объект.
    // lane: из запросов этой полосы в очереди остаётся только последний, прежний получает ошибку с полем superseded
    call: async (path, body, lane) => {
      await ready;
      return new Promise((res, rej) => {
        if (lane) for (let i = queue.length - 1; i >= 0; i--) if (queue[i].lane === lane) queue.splice(i, 1)[0].rej(superseded());
        queue.push({ id: ++seq, path, body: body ? JSON.stringify(body) : '', lane, res, rej });
        pump();
      });
    },
    ready,
  };
})();
