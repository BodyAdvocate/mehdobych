#!/usr/bin/env python3
"""Запуск стенда: python run.py  (откроется вкладка браузера http://127.0.0.1:8765)."""

import argparse
import sys
import threading
import time
import webbrowser

if sys.version_info < (3, 10):
    sys.exit('Нужен Python 3.10 или новее.')

try:
    import numpy  # noqa: F401
    import scipy  # noqa: F401
except ImportError:
    sys.exit('Не хватает библиотек. Выполните:  pip install -r requirements.txt')


def main() -> None:
    ap = argparse.ArgumentParser(description='Стенд мехдобычи: IPR / VLP / ЭЦН')
    ap.add_argument('--port', type=int, default=8765)
    ap.add_argument('--no-browser', action='store_true', help='не открывать браузер')
    args = ap.parse_args()

    from stand import __version__, engine, server
    from stand._unfpy import HAS_NUMBA, UNFPY_VERSION

    print(f'Мехдобыч, стенд мехдобычи {__version__}  |  ядро unfpy {UNFPY_VERSION}  |  numba: {"есть" if HAS_NUMBA else "нет (работает, но медленнее)"}')
    print('Прогрев расчетного ядра (первый запуск с numba может занять до минуты)...', flush=True)
    t0 = time.time()
    engine.warmup()
    print(f'Готово за {time.time() - t0:.1f} с.')

    srv = server.make_server(args.port)
    url = f'http://127.0.0.1:{srv.server_address[1]}'
    print(f'Стенд открыт: {url}\nОстановить: Ctrl+C', flush=True)
    if not args.no_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print('\nОстановлено.')


if __name__ == '__main__':
    main()
