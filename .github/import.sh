#!/usr/bin/env bash
# Новая версия стенда из архива: проект целиком в ветку main, папку site/ в ветку gh-pages (её показывает GitHub Pages).
# Ссылка на архив и его SHA-256 лежат в .github/import.json, после загрузки ссылка оттуда убирается.
# Запускается из .github/workflows/import.yml. С аргументом log кладёт журнал неудачного запуска в ветку import-log.
set -euo pipefail
BOT_NAME='github-actions[bot]'
BOT_MAIL='41898282+github-actions[bot]@users.noreply.github.com'
REMOTE="https://x-access-token:${GH_TOKEN}@github.com/${GITHUB_REPOSITORY}.git"

if [ "${1:-}" = log ]; then
  rm -rf /tmp/log && mkdir -p /tmp/log && cd /tmp/log
  cp /tmp/import.log import.log 2>/dev/null || echo 'Журнала нет' > import.log
  git init -q -b import-log && git add -A
  git -c user.name="$BOT_NAME" -c user.email="$BOT_MAIL" commit -q -m 'Журнал неудачной загрузки'
  git push -q -f "$REMOTE" import-log
  exit 0
fi

git fetch -q origin main && git checkout -q -B main origin/main   # работаем с последним main, даже если запуск старше
cfg=.github/import.json
if [ ! -f "$cfg" ]; then echo "Нет $cfg, загружать нечего"; exit 0; fi
url=$(jq -r '.url // empty' "$cfg")
sha=$(jq -r '.sha256 // empty' "$cfg")
ver=$(jq -r '.version // "?"' "$cfg")
if [ -z "$url" ]; then echo "Ссылки нет: версия $ver уже загружена"; exit 0; fi

curl -fsSL --retry 3 --retry-delay 5 -o /tmp/release.zip "$url"
echo "$sha  /tmp/release.zip" | sha256sum -c -
rm -rf /tmp/r && mkdir /tmp/r && unzip -q /tmp/release.zip -d /tmp/r
src=$(dirname "$(find /tmp/r -maxdepth 3 -name run.py | head -n 1)")
test -f "$src/run.py" && test -f "$src/site/index.html"

# main: проект целиком, .git и .github не трогаем
git config user.name "$BOT_NAME" && git config user.email "$BOT_MAIL"
find . -mindepth 1 -maxdepth 1 ! -name .git ! -name .github -exec rm -rf {} +
cp -a "$src"/. .
jq --arg v "$ver" '{version: $v, sha256: .sha256}' "$cfg" > /tmp/cfg.json && mv /tmp/cfg.json "$cfg"
git add -A
git commit -q -m "Мехдобыч $ver: проект целиком" || echo "В main без изменений"
git push -q origin HEAD:main

# gh-pages: только сайт, одна свежая версия без истории
rm -rf /tmp/pages && cp -a "$src/site" /tmp/pages && cd /tmp/pages
git init -q -b gh-pages && git add -A
git -c user.name="$BOT_NAME" -c user.email="$BOT_MAIL" commit -q -m "Сайт $ver"
git push -q -f "$REMOTE" gh-pages
echo "Готово: версия $ver в main и gh-pages"
