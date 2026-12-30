"""Собирает папку site/: версию стенда, которая работает прямо в браузере без сервера (Pyodide).

Запуск из корня проекта:  python tools/build_site.py
Содержимое site/ можно выложить на любой статический хостинг (GitVerse Pages, GitHub Pages).
Интерфейс тот же, что у локальной версии: файлы берутся из web/. Расчет упакован в site/stand.zip."""

import os
import re
import shutil
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB_FILES = ['index.html', 'app.js', 'chart.js', 'palette.js', 'style.css', 'fonts.css']
BROWSER_FILES = ['local.js', 'worker.js']
SKIP_PY = {'server.py'}  # в браузере сервера нет


def version() -> str:
    src = open(os.path.join(ROOT, 'stand', '__init__.py'), encoding='utf-8').read()
    return re.search(r'__version__ = "([^"]+)"', src).group(1)


def zip_entries():
    """Что кладем в stand.zip: (путь в архиве, путь на диске). Порядок постоянный."""
    out = []
    for base in ('stand', os.path.join('vendor', 'unfpy')):
        for d, dirs, files in os.walk(os.path.join(ROOT, base)):
            dirs[:] = sorted(x for x in dirs if x != '__pycache__')
            for f in sorted(files):
                if f.endswith(('.pyc', '.nbi', '.nbc')) or (base == 'stand' and f in SKIP_PY):
                    continue
                full = os.path.join(d, f)
                out.append(('mehstend/' + os.path.relpath(full, ROOT).replace(os.sep, '/'), full))
    out.append(('mehstend/vendor/UNFPY_LICENSE', os.path.join(ROOT, 'vendor', 'UNFPY_LICENSE')))
    return out


def site_index(ver: str) -> str:
    """index.html для сайта: тот же, что в web/, плюс загрузчик расчета и номер версии в адресах файлов (чтобы не залипал кэш)."""
    s = open(os.path.join(ROOT, 'web', 'index.html'), encoding='utf-8').read()
    anchor = '<script src="chart.js"></script>'
    assert s.count(anchor) == 1, 'в web/index.html не найдено подключение chart.js'
    s = s.replace(anchor, f'<script src="local.js" data-v="{ver}"></script>\n' + anchor)
    for f in ('style.css', 'fonts.css', 'palette.js', 'chart.js', 'app.js', 'local.js'):
        s = s.replace(f'"{f}"', f'"{f}?v={ver}"')
    return s


def build(out_dir: str) -> None:
    ver = version()
    if os.path.isdir(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(out_dir)
    for f in WEB_FILES[1:]:
        shutil.copyfile(os.path.join(ROOT, 'web', f), os.path.join(out_dir, f))
    for f in BROWSER_FILES:
        shutil.copyfile(os.path.join(ROOT, 'browser', f), os.path.join(out_dir, f))
    with open(os.path.join(out_dir, 'index.html'), 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(site_index(ver))
    open(os.path.join(out_dir, '.nojekyll'), 'w').close()  # сайт уже готов, сборщику страниц с ним делать нечего
    with zipfile.ZipFile(os.path.join(out_dir, 'stand.zip'), 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name, full in zip_entries():
            info = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))  # постоянная дата: архив не меняется без изменений в коде
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            with open(full, 'rb') as fh:
                z.writestr(info, fh.read())


if __name__ == '__main__':
    out = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(ROOT, 'site')
    build(out)
    size = sum(os.path.getsize(os.path.join(out, f)) for f in os.listdir(out))
    print(f'Готово: {out}  (версия {version()}, {len(os.listdir(out))} файлов, {size / 1024:.0f} КБ)')
