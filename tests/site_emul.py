"""Версия для браузера без браузера: распаковывает site/stand.zip во временную папку и выполняет тот же код запуска,
что worker.js, в условиях, похожих на Pyodide: нет numba, click и http.server. Сам Pyodide здесь не запускается.

Запуск:  python tests/site_emul.py [папка site]
На вход построчно JSON {"path": ..., "body": {...}}, на выход построчно ответы call_json."""

import json
import os
import re
import sys
import tempfile
import zipfile


def boot(site_dir: str):
    tmp = tempfile.mkdtemp(prefix='mehsite_')
    with zipfile.ZipFile(os.path.join(site_dir, 'stand.zip')) as z:
        z.extractall(tmp)
    os.chdir(tmp)
    for name in ('numba', 'click', 'http.server', 'socketserver'):
        sys.modules[name] = None  # импорт такого модуля даст ImportError, как в браузере
    src = open(os.path.join(site_dir, 'worker.js'), encoding='utf-8').read()
    code = re.search(r'const BOOT = `(.*?)`;', src, re.S).group(1)
    ns: dict = {}
    exec(code, ns)
    import stand
    assert os.path.realpath(stand.__file__).startswith(os.path.realpath(tmp)), 'stand взят не из архива: ' + stand.__file__
    return ns['call_json']


if __name__ == '__main__':
    site = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'site')
    call = boot(site)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        req = json.loads(line)
        print(call(req['path'], json.dumps(req['body']) if req.get('body') is not None else ''), flush=True)
