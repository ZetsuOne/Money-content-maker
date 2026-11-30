# Money content maker

**Language:** English | [Русский](README_RU.md)

Desktop pipeline: **premise → knowledge-base script → canon audit → video prompts** for any text-to-video generator.

The setting is not hard-coded. You choose it in the window, and facts come from the knowledge base connected through MCP in [LM Studio](https://lmstudio.ai/).

The window is a local page on `127.0.0.1`. It opens in Edge or Chrome. The program itself is pure Python from the standard library.

## Requirements

- Windows
- For a source run: Python 3.10+
- LM Studio with the local API (`http://localhost:1234`)
- An MCP knowledge base (default `mcp/sqlite-rag`) with:
  - `search_knowledge_base`
  - `list_series`

## Install

Run `Money content maker Setup.exe`. It installs per user into `%LocalAppData%\Programs\Money content maker` and adds a Start menu shortcut. No administrator rights.

Settings, the API token, and generated projects stay in that folder. They are created on first launch and are not part of this repository.

## Run from source

```bash
cd Money-content-maker
python app.py
```

Optional settings file:

```bash
copy config.example.json config.json
```

PowerShell: `Copy-Item config.example.json config.json`.

## Pipeline

Each video gets its own folder: `projects/YYYY-MM-DD_HHMMSS_topic/`.

| Stage | Button | Files |
|------|--------|-------|
| 1 | Draft | `draft.md` |
| 2 | Canon audit, then **Confirm changes** | `audit_report.json`, then `canon_script.md` |
| 3 | Video prompts | `video_prompts.json`, `video_prompts.txt`, `clean_prompts_en.txt`, `voiceover_ru.txt` |

The audit is split into parts of about 100 words so a short context window can still check the whole script. Fixes are written into the canon only after confirmation. **Open folder** reveals the current project in Explorer.

### LLM roles

1. **Screenwriter** — voice-over grounded in `search_knowledge_base`.
2. **Archivist** — checks facts against the database and marks them `TRUE`, `HERESY`, or `UNVERIFIED`. Errors are shown as **was → became** plus a source quote.
3. **Storyboard director** — one English paragraph per shot: Camera, Location, Characters, Action. Character names are not copied into the prompt.

## Settings

Saved in `config.json` next to the program. `config.example.json` in this repository is empty of personal values.

- **LM Studio model** — empty means the model loaded right now
- **MCP ID** — for example `mcp/sqlite-rag`
- **API token** — optional; otherwise `LM_STUDIO_API_KEY` or a local `lm_token.txt`
- **Setting / universe**
- **Series** — one cycle, or **Whole database**
- **Script size** — 150 / 450 / 800, or any word count from 50
- **Shot length** — `5-10`, `10-20`, a number of seconds, or a range such as `8-12`

## Not in the GitHub repository

These paths are local and must stay that way:

- `config.json` — your model, setting, and last project
- `lm_token.txt` — LM Studio token
- `projects/` and `output/` — generated scripts and prompts
- `dist/`, `build/`, and `*.exe` — built programs, including the installer

## Build

```bash
pip install pyinstaller
pyinstaller --noconfirm "MoneyContentMaker.spec"
```

The portable program is `dist/Money content maker.exe`. The installer is compiled with [Inno Setup](https://jrsoftware.org/isinfo.php):

```text
ISCC.exe installer.iss
```

## License

[MIT](LICENSE). Copyright (c) 2026 ZetsuOne.
