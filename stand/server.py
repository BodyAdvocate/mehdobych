"""Локальный HTTP-сервер стенда: раздаёт интерфейс и считает по запросу. Только стандартная библиотека."""

from __future__ import annotations

import json
import os
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from stand import engine

WEB_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'web')
MIME = {'.html': 'text/html; charset=utf-8', '.js': 'application/javascript; charset=utf-8',
        '.css': 'text/css; charset=utf-8', '.svg': 'image/svg+xml', '.ico': 'image/x-icon'}

# сами расчётные методы живут в stand/api.py: ими же пользуется версия для браузера
from stand.api import CACHE_SIZE, _cache, _cached, _lock, api, api_timed, clean  # noqa: E402,F401


class Handler(BaseHTTPRequestHandler):
    server_version = 'MehStend'

    def log_message(self, fmt, *args):  # тишина в консоли
        pass

    def _send(self, code: int, data: bytes, ctype: str, extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def _json(self, code: int, obj, extra: dict | None = None) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode('utf-8'), 'application/json; charset=utf-8', extra)

    def do_GET(self):
        path = self.path.split('?')[0]
        if path == '/api/meta':
            return self._json(200, clean(engine.meta()))
        if path == '/':
            path = '/index.html'
        full = os.path.normpath(os.path.join(WEB_DIR, path.lstrip('/')))
        if not full.startswith(WEB_DIR) or not os.path.isfile(full):
            return self._send(404, b'not found', 'text/plain')
        with open(full, 'rb') as f:
            data = f.read()
        self._send(200, data, MIME.get(os.path.splitext(full)[1], 'application/octet-stream'))

    def do_POST(self):
        path = self.path.split('?')[0]
        try:
            n = int(self.headers.get('Content-Length', '0'))
            body = json.loads(self.rfile.read(n).decode('utf-8') or '{}')
            data, cached, ms = api_timed(path, body)
            # интерфейсу: сколько шёл расчёт и был ли ответ из кэша (по этому он решает, считать ли на ходу ползунка)
            self._json(200, data, {'X-Stand-Ms': f'{ms:.1f}', 'X-Stand-Cached': '1' if cached else '0'})
        except KeyError:
            self._json(404, {'error': 'нет такого метода'})
        except Exception as e:  # расчёт не должен ронять сервер
            traceback.print_exc()
            self._json(500, {'error': f'{type(e).__name__}: {e}'})


def make_server(port: int = 8765, host: str = '127.0.0.1') -> ThreadingHTTPServer:
    last = None
    for p in range(port, port + 20):
        try:
            return ThreadingHTTPServer((host, p), Handler)
        except OSError as e:
            last = e
    raise last
