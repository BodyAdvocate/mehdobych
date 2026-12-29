#!/usr/bin/env bash
# Новая версия стенда из архива: проект целиком в ветку main, папку site/ в ветку gh-pages (её показывает GitHub Pages).
# Ссылка на архив и его SHA-256 лежат в .github/import.json, после загрузки ссылка оттуда убирается.
# Второй режим, "unfpy_rev" в import.json без ссылки: unfpy берётся с GitVerse на этом коммите и кладётся в vendor/unfpy,
# сайт пересобирается, гоняются все проверки tests/check.py. Отчёт и разница с прежней копией уходят в ветку unfpy-<коммит>.
# С "apply": true и без единой упавшей проверки обновление сразу идёт в main и gh-pages.
# Запускается из .github/workflows/import.yml. С аргументом log кладёт журнал неудачного запуска в ветку import-log.
set -euo pipefail
BOT_NAME='github-actions[bot]'
BOT_MAIL='41898282+github-actions[bot]@users.noreply.github.com'
REMOTE="https://x-access-token:${GH_TOKEN}@github.com/${GITHUB_REPOSITORY}.git"
UNFPY_GIT="${UNFPY_GIT:-https://gitverse.ru/khabibullinra/unfpy.git}"
CHECK_CMD="${CHECK_CMD:-python3 tests/check.py}"

pages() {   # папка $1 одной свежей версией без истории в ветку gh-pages
  rm -rf /tmp/pages && cp -a "$1" /tmp/pages && rm -rf /tmp/pages/.git
  (cd /tmp/pages && git init -q -b gh-pages && git add -A \
    && git -c user.name="$BOT_NAME" -c user.email="$BOT_MAIL" commit -q -m "$2" \
    && git push -q -f "$REMOTE" gh-pages)
}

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
rev=$(jq -r '.unfpy_rev // empty' "$cfg")
git config user.name "$BOT_NAME" && git config user.email "$BOT_MAIL"

if [ -z "$url" ] && [ -n "$rev" ]; then
  apply=$(jq -r '.apply // false' "$cfg")
  rm -rf /tmp/unfpy && git clone -q "$UNFPY_GIT" /tmp/unfpy && git -C /tmp/unfpy checkout -q "$rev"
  full=$(git -C /tmp/unfpy rev-parse HEAD)
  short=${full:0:7}
  old=$(cat vendor/UNFPY_COMMIT 2>/dev/null || echo 'неизвестен: копия 0.2.5 из архива')
  if [ "$full" = "$old" ]; then echo "unfpy уже на $short"; exit 0; fi
  diff -ruN -x __pycache__ vendor/unfpy /tmp/unfpy/unfpy > /tmp/unfpy.diff || true
  vend() {
    rm -rf vendor/unfpy && cp -a /tmp/unfpy/unfpy vendor/unfpy
    find vendor/unfpy -name __pycache__ -prune -exec rm -rf {} +
    echo "$full" > vendor/UNFPY_COMMIT
  }
  vend
  python3 -m pip install -q -r requirements.txt
  python3 tools/build_site.py
  set +e; timeout 780 $CHECK_CMD > /tmp/check.txt 2>&1; rc=$?; set -e
  ok=$(grep -c '^  OK' /tmp/check.txt || true)
  bad=$(grep -c '^  FAIL' /tmp/check.txt || true)
  {
    echo "# Обновление unfpy до $short"
    echo
    echo "- Было: $old"
    echo "- Стало: $full, $(git -C /tmp/unfpy log -1 --format='%cd, %s' --date=short)"
    echo "- Проверки tests/check.py: прошли $ok, не прошли $bad, код выхода $rc"
    echo
    echo "## Изменённые файлы unfpy"
    echo
    echo '```'
    grep -E '^diff ' /tmp/unfpy.diff | sed -E 's|^diff -ruN -x __pycache__ vendor/unfpy/([^ ]*) .*|\1|' || echo 'без изменений'
    echo '```'
    echo
    echo "## Последние коммиты unfpy"
    echo
    echo '```'
    git -C /tmp/unfpy log --format='%h %cd %s' --date=short -n 15
    echo '```'
    echo
    echo "## Что не прошло"
    echo
    echo '```'
    grep -E '^  FAIL' /tmp/check.txt || echo 'всё прошло'
    tail -n 3 /tmp/check.txt
    echo '```'
  } > /tmp/UNFPY_UPDATE.md
  find . -name __pycache__ -prune -exec rm -rf {} +
  br="unfpy-$short"
  git checkout -q -B "$br"
  cp /tmp/UNFPY_UPDATE.md UNFPY_UPDATE.md && cp /tmp/unfpy.diff UNFPY_UPDATE.diff
  git add -A && git commit -q -m "unfpy $short с GitVerse: проверки $ok из $((ok + bad))"
  git push -q -f origin "$br"
  echo "Отчёт в ветке $br: прошли $ok, не прошли $bad"
  if [ "$apply" = true ] && [ "$rc" = 0 ] && [ "$bad" = 0 ]; then
    git checkout -q main
    vend
    python3 tools/build_site.py
    find . -name __pycache__ -prune -exec rm -rf {} +
    jq 'del(.unfpy_rev) | del(.apply)' "$cfg" > /tmp/cfg.json && mv /tmp/cfg.json "$cfg"
    git add -A && git commit -q -m "unfpy $short с GitVerse: все $ok проверок прошли"
    git push -q origin HEAD:main
    pages site "Сайт с unfpy $short"
    echo "Применено в main и gh-pages"
  fi
  exit 0
fi

if [ -z "$url" ]; then echo "Ссылки нет: версия $ver уже загружена"; exit 0; fi

curl -fsSL --retry 3 --retry-delay 5 -o /tmp/release.zip "$url"
echo "$sha  /tmp/release.zip" | sha256sum -c -
rm -rf /tmp/r && mkdir /tmp/r && unzip -q /tmp/release.zip -d /tmp/r
src=$(dirname "$(find /tmp/r -maxdepth 3 -name run.py | head -n 1)")
test -f "$src/run.py" && test -f "$src/site/index.html"

# unfpy в main ведёт режим unfpy_rev: если в архиве нет vendor/UNFPY_COMMIT, копия unfpy остаётся из main
keep=0
if [ -f vendor/UNFPY_COMMIT ] && [ ! -f "$src/vendor/UNFPY_COMMIT" ]; then
  rm -rf /tmp/keep && mkdir -p /tmp/keep && cp -a vendor/unfpy vendor/UNFPY_COMMIT /tmp/keep/ && keep=1
fi
# main: проект целиком, .git и .github не трогаем
find . -mindepth 1 -maxdepth 1 ! -name .git ! -name .github -exec rm -rf {} +
cp -a "$src"/. .
if [ "$keep" = 1 ]; then
  rm -rf vendor/unfpy && cp -a /tmp/keep/unfpy vendor/unfpy && cp /tmp/keep/UNFPY_COMMIT vendor/UNFPY_COMMIT
  python3 tools/build_site.py
  find . -name __pycache__ -prune -exec rm -rf {} +
  echo "unfpy оставлен из main: $(cat vendor/UNFPY_COMMIT)"
fi
jq --arg v "$ver" '{version: $v, sha256: .sha256}' "$cfg" > /tmp/cfg.json && mv /tmp/cfg.json "$cfg"
git add -A
git commit -q -m "Мехдобыч $ver: проект целиком" || echo "В main без изменений"
git push -q origin HEAD:main

# gh-pages: только сайт, одна свежая версия без истории
pages site "Сайт $ver"
echo "Готово: версия $ver в main и gh-pages"
