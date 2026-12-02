# Machining

Десктопное приложение для расчёта сил резания и геометрии стружки. В редакторе можно менять материалы, инструменты и режимы в SQLite, а на вкладке «Графики» — сравнивать теоретические и эмпирические силы при переборе выбранного параметра.

## Документация

| Документ | Разделы |
| --- | --- |
| [Руководство пользователя](docs/guide.md) | [Интерфейс](docs/guide.md#интерфейс), [редактирование таблиц](docs/guide.md#редактирование-таблиц), [сохранение и отмена](docs/guide.md#сохранение-и-отмена), [графики](docs/guide.md#графики), [ошибки и что делать](docs/guide.md#ошибки-и-что-делать) |
| [Теоретические силы резания](docs/theoretical-forces.md) | [Обозначения](docs/theoretical-forces.md#обозначения), [итоговые формулы](docs/theoretical-forces.md#итоговые-формулы), [проверки расчёта](docs/theoretical-forces.md#проверки-расчёта), [контрольные режимы](docs/theoretical-forces.md#контрольные-режимы) |
| [Будущие доработки](docs/future.md) | [Механика резания](docs/future.md#1-механика-резания-самое-важное), [справочные данные](docs/future.md#2-справочные-данные), [приоритеты](docs/future.md#итог-приоритет) |

Заметка о силах содержит исходные формулы и вывод для условия `i₀ = 90° − β₁`, включая аналитическое решение без износа. В текущем коде `i₀` вычисляется из `β₁` и доступен как результат на графике.

## Запуск и сборка на Windows

**Готовая сборка:** скачайте ZIP для Windows x64 из [GitHub Releases](https://github.com/boychenkoaa/Machining/releases), распакуйте архив целиком и запустите `dist/desktop/desktop.exe`. Не переносите EXE отдельно от папок сборки и базы.

**Запуск из исходников** (проверено на Python 3.13), команды из корня проекта в PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install pandas matplotlib tksheet pyinstaller
.\.venv\Scripts\python.exe src\desktop.py
```

Для сборки запустите `build.bat`. Он создаёт `dist/desktop/desktop.exe` и копирует исходную `data/turning.db` в `dist/data/turning.db`. Если вы правили базу из собранного приложения, сохраните её копию перед пересборкой. Версия EXE формируется из даты сборки в формате `YYMMDD`.

## Тесты

```powershell
$env:PYTHONPATH = 'src'
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
