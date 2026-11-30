# Lore-to-Video

Универсальный десктопный пайплайн: **завязка → сценарий по базе знаний → аудит канона → видеопромпты** (Wan / LTX и аналоги).

Сеттинг не зашит в код: он задаётся полем в GUI и содержимым базы знаний, подключённой через MCP в [LM Studio](https://lmstudio.ai/).

Стек — **чистый Python (stdlib only)**: `tkinter`, `urllib`, `json`, `subprocess`, `threading`, `pathlib`, `argparse`. Удобно собирать в один `.exe` через PyInstaller.

## Требования

- Python 3.10+
- Запущенный LM Studio с локальным API (`http://localhost:1234`)
- MCP-интеграция базы знаний (по умолчанию `mcp/sqlite-rag`) с инструментами:
  - `search_knowledge_base`
  - `list_series`

## Быстрый старт

```bash
cd Money-content-maker
python app.py
```

Опционально скопируйте пример настроек:

```bash
copy config.example.json config.json
```

На Windows в PowerShell также можно: `Copy-Item config.example.json config.json`.

## Пайплайн (3 этапа)

| Этап | Кнопка в GUI | Результат в `output/` |
|------|----------------|------------------------|
| 1 | Сгенерировать черновик (RAG) | `draft.md` |
| 2 | Аудит канона (фактчекер) | `audit_report.json`, `canon_script.md` |
| 3 | Раскадровка → видеопромпты | `video_prompts.json`, `video_prompts.txt` |

Модули обмениваются файлами через папку `output/`. Этапы 2 и 3 запускаются отдельными процессами (удобно для сборки в `.exe`).

### Роли LLM

1. **Сценарист по базе знаний** — пишет закадровый текст с опорой на `search_knowledge_base`.
2. **Архивариус-фактчекер** — дробит черновик на утверждения и помечает `TRUE` / `HERESY` / `UNVERIFIED`; для ошибок показывает **БЫЛО → СТАЛО** + источник из базы.
3. **Режиссёр визуальной раскадровки** — переводит лор в физические EN-промпты по формуле:

```text
[Shot & Camera movement] + [Subject & physical motion] + [Environment & lighting]
```

## Настройки GUI (сохраняются в `config.json`)

- **Модель LM Studio** — пусто = текущая загруженная модель
- **MCP ID** — например `mcp/sqlite-rag`
- **Сеттинг / Вселенная** — контекст для промптов (напр. `Warhammer 40,000`)
- **Серия / Цикл** — опционально; список можно подтянуть кнопкой «Загрузить циклы из БД» (`list_series`)
- **Размер сценария (слов)** — пресеты `150` / `450` / `800` или своё число
- **Длительность 1 сцены (сек)** — `5-8` (короткие шоты), `15-30`, `60-180`, `300` (крупные сцены с таймкодами) или свой диапазон

## CLI

```bash
# Аудит канона
python check_lore.py --draft output/draft.md --model "" --mcp mcp/sqlite-rag --setting "My Setting"

# Раскадровка
python make_prompts.py --canon output/canon_script.md --shot-duration 5-8 --setting "My Setting"
```

Внутри собранного `.exe` те же этапы доступны через:

```text
app.exe --worker check ...
app.exe --worker prompts ...
```

## Сборка в .exe

```bash
pip install pyinstaller
pyinstaller --onefile --windowed app.py
```

Готовый бинарник появится в `dist/`.

## Структура

```text
Money-content-maker/
├── app.py                 # tkinter GUI + оркестрация этапов
├── check_lore.py          # этап 2: фактчек + rewrite канона
├── make_prompts.py        # этап 3: видеопромпты
├── config.example.json    # пример настроек
├── config.json            # локальные настройки (не в git)
└── output/                # артефакты пайплайна (не в git)
```

## Лицензия

Пока не указана — добавьте `LICENSE` перед публичным релизом, если нужно.
