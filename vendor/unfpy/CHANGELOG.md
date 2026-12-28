# Changelog

## [0.2.5] - 2026-06-14
- Скилл doc-health: процедура аудита (docs/ai/doc-health.md) + checks.sh + Zed-skill
- Актуализация документации: битые ссылки, замена units-reference.md → symbols_units.md
- Починены сниппеты в api-patterns.md, переписан docs/README.md под реальную структуру
- Удалён устаревший дубликат unfpy/unfpy/AGENTS.md (защита от регрессии в checks.sh)
- Актуализирован todo_ideas.md: отвергнуты DRY-фабрики, добавлена стратегия валидации L3

## [0.2.4] - 2026-05-28
- Исправлена диагностика: тип параметра в docs_command и удалён неиспользованный импорт в feed

## [0.2.2] - 2025-05-08

- Рефакторинг PVT: разделение на Fluid (свойства флюида) и Feed (свойства потока)
- Новые классы: FluidBase, FluidStanding, FluidMcCain, FluidStraightLine, Feed
- PVT = Feed (алиас для обратной совместимости)
- Версия теперь читается из pyproject.toml через importlib.metadata
