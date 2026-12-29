# Обновление unfpy до 682265d

- Было: неизвестен: копия 0.2.5 из архива
- Стало: 682265d25c572f36d73296ff2ac0806d4bedc8c2, 2026-10-11, Pull request 'fix_ipr_q_max_calculation' (#3) from fix_ipr_q_max_calculation into master
- Проверки tests/check.py: прошли 168, не прошли 0, код выхода 0

## Изменённые файлы unfpy

```
без изменений
```

## Последние коммиты unfpy

```
682265d 2026-10-11 Pull request 'fix_ipr_q_max_calculation' (#3) from fix_ipr_q_max_calculation into master
7301e6d 2026-09-07 fix(ipr)  в файле unfpy/unfpy/reservoir/ipr.py исправил строки 53-55. до изменений q_oil_max и q_wat_max пересчитывались без учета поправки вогеля, соответственно кривая ipr строилась неверно, заменил на расчет с поправкой вогеля, проверил в тестах - тестовая точка лежит на кривой
61ff968 2026-06-14 v0.2.5: актуализация документации, скилл doc-health для аудита
2b8ce3b 2026-06-14 возврат к проекту мелкие изменения в документации
80e01f4 2026-06-03 refactor: вынос расчётной математики в njit-ядро — pump, motor, ambient, gas_separator, natural_separation (A1–B3)
e14dc64 2026-06-02 docs: трёхуровневая архитектура (L1 njit / L2 классы / L3 API) — AGENTS.md + architecture.md
839c5b2 2026-06-02 docs: инструкция добавления нового набора PVT-корреляций в AGENTS.md
faaf0fc 2026-06-02 cleanup: удаление FluidBase/FluidStanding/FluidMcCain/FluidStraightLine, обновление документации
e0f87f4 2026-06-02 refactor: единый Feed без вложенного FluidBase — убраны .fluid. проникновения во всех модулях
5decc0f 2026-06-02 refactor: eager calc в FluidBase + njit-функции feed_calc_Standing/McCain/Simple
19a85bb 2026-06-02 docs: обновление документации — njit-оптимизация, dispatch-слой, инструкция корреляций
3a026c4 2026-06-02 feat: njit-оптимизация корреляций штуцера + dispatch-слой для массовых расчётов
5eedef2 2026-06-02 refactor: дедубликация choke API, унификация единиц, инструкция API-паттернов
641ccc4 2026-06-01 choke: рефакторинг — Strategy pattern, корреляция Sachdeva, API-функции, reference-тесты, документация
7124d37 2026-05-29 reference-тесты PVT: полный охват — 107 тестов, 808 точек
```

## Что не прошло

```
всё прошло
  OK   неизвестный метод в версии для браузера: понятная ошибка, а не падение

ВСЁ В ПОРЯДКЕ
```
