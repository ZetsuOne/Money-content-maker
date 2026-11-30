"""Money content maker. Окно — локальная тёмная страница."""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import check_lore
import make_prompts
import ui_template

SCRIPT_SIZE_PRESETS = ("150", "450", "800")
SHOT_DURATION_PRESETS = ("5-10", "10-20")
_RETIRED_SHOTS = {
    "5-8": "5-10",
    "15-30": "10-20",
    "60-180": "5-10",
    "300": "5-10",
}


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


BASE_DIR = app_dir()
CONFIG_PATH = BASE_DIR / "config.json"
PROJECTS_DIR = BASE_DIR / "projects"


def load_config() -> dict:
    defaults = {
        "model": "",
        "mcp_id": "mcp/sqlite-rag",
        "setting": "",
        "series": "",
        "script_words": "450",
        "shot_duration": "5-10",
        "api_key": "",
        "project_dir": "",
        "skip_audit": False,
    }
    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                defaults.update({key: data[key] for key in defaults if key in data})
        except Exception:
            pass
    retired = _RETIRED_SHOTS.get(str(defaults.get("shot_duration") or "").strip())
    if retired:
        defaults["shot_duration"] = retired
        save_config(defaults)
    return defaults


def save_config(cfg: dict):
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def slugify(text: str) -> str:
    cleaned = re.sub(r"[^\w\s\-]+", "", text, flags=re.UNICODE)
    cleaned = re.sub(r"[\s_]+", "-", cleaned).strip("-")
    return cleaned[:42] or "rolik"


def allocate_project_dir(topic: str) -> Path:
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime_stamp()
    folder = PROJECTS_DIR / f"{stamp}_{slugify(topic)}"
    suffix = 2
    while folder.exists():
        folder = PROJECTS_DIR / f"{stamp}_{slugify(topic)}-{suffix}"
        suffix += 1
    folder.mkdir()
    return folder


def datetime_stamp() -> str:
    from datetime import datetime

    return datetime.now().strftime("%Y-%m-%d_%H%M%S")


def parse_script_words(raw: str) -> int:
    try:
        words = int(str(raw).strip())
    except ValueError:
        words = 0
    if words < 50:
        raise ValueError("Размер сценария должен быть целым числом слов (минимум 50).")
    return words


def screenwriter_system_prompt(words: int, setting: str, series: str) -> str:
    hints = []
    if setting.strip():
        hints.append(f"Сеттинг/вселенная: «{setting.strip()}».")
    chosen_series = check_lore.normalize_series(series)
    if chosen_series:
        hints.append(f"Ищи только в серии/цикле «{chosen_series}».")
    else:
        hints.append("Ищи по всей базе знаний и не ограничивайся одним циклом.")
    hint = (" " + " ".join(hints)) if hints else ""
    return (
        "Ты — Сценарист по базе знаний."
        f"{hint} "
        "Перед текстом ОБЯЗАТЕЛЬНО сделай несколько отдельных вызовов search_knowledge_base. "
        "Один общий расплывчатый запрос запрещён. Минимум четыре точечных поиска, если тема это даёт: "
        "1) персонажи и их роли; 2) оружие, доспехи и техника; 3) место битвы; 4) хронология и эпоха. "
        "Каждое конкретное имя, титул, фракция и название битвы из запроса пользователя — ещё один отдельный вызов "
        "с точной формулировкой, без фраз вроде «всё о войне» или «лор вселенной». "
        "Каждый факт (кто с кем, где, чем и когда) бери только из найденных фрагментов. "
        "Не добавляй того, чего нет в результатах поиска. "
        f"Затем напиши атмосферный закадровый текст диктора на чистом литературном русском примерно на {words} слов. "
        "ЖЁСТКИЙ ЗАПРЕТ АНГЛИЦИЗМОВ: никаких английских слов и никаких вставок латиницей. "
        "Нельзя писать carnage, battle, heresy и любые другие английские слова, "
        "а также скобки вроде «резня (carnage)» или «(Horus Heresy)». "
        "Имена и термины передавай по-русски так, как они звучат в русскоязычных фрагментах базы. "
        "ЖЁСТКИЙ ЗАПРЕТ РЕЖИССЁРСКИХ РЕМАРОК: никаких пометок о музыке, звуках, паузах, тембре и камере. "
        "Нельзя писать (Музыка:...), (Пауза), (Голос...), (Звук:...) и любые похожие скобки. "
        "На выходе только текст для синтеза речи: без заголовков, нумерации шотов, таймкодов, списков и markdown."
    )


def generate_draft(topic: str, words: int, model: str, mcp_id: str, setting: str, series: str) -> str:
    raw = check_lore.call_lm_mcp(
        prompt=(
            f"Тема ролика:\n{topic}\n\n"
            "Сначала разложи тему на поисковые якоря и для каждого вызови search_knowledge_base отдельно. "
            "Обязательные группы, если они есть в теме: персонажи; оружие и техника; место битвы; хронология и эпоха. "
            "Каждое имя, битва, титул и фракция из текста — тоже отдельным точечным вызовом. "
            "Не начинай закадровый текст, пока эти поиски не сделаны."
        ),
        system_prompt=screenwriter_system_prompt(words, setting, series),
        model=model,
        temperature=0.65,
        use_mcp=True,
        mcp_id=mcp_id or "mcp/sqlite-rag",
    )
    cleaned = check_lore.clean_spoken_russian(raw)
    if cleaned != (raw or "").strip():
        check_lore.log("Черновик очищен: ремарки, латинские скобки и англицизмы убраны.")
    return cleaned


def run_draft_cli():
    check_lore.configure_stdio()
    parser = argparse.ArgumentParser(description="Черновик сценария по базе знаний")
    parser.add_argument("--topic", required=True)
    parser.add_argument("--words", type=int, required=True)
    parser.add_argument("--model", default="")
    parser.add_argument("--mcp", default="mcp/sqlite-rag")
    parser.add_argument("--setting", default="")
    parser.add_argument("--series", default="")
    parser.add_argument("--api-key", default="")
    parser.add_argument("--out", default="output/draft.md")
    args = parser.parse_args()
    check_lore.set_api_key(args.api_key)
    draft = generate_draft(
        topic=args.topic,
        words=args.words,
        model=args.model,
        mcp_id=args.mcp,
        setting=args.setting,
        series=args.series,
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(draft, encoding="utf-8")
    check_lore.log(f"Черновик сохранён в {out} (в запросе ~{args.words} слов)")


def present_audit(data) -> dict:
    """Карточки БЫЛО → СТАЛО для вкладки аудита, включая старые отчёты."""
    empty = {"status": "", "summary": "Отчёт пуст.", "skipped": False, "items": [], "notes": []}
    if isinstance(data, dict) and any(key in data for key in ("status", "items", "heresies", "errors", "skipped")):
        raw_items = data.get("items") or data.get("heresies") or data.get("errors") or []
        if not isinstance(raw_items, list):
            raw_items = []
        cards = []
        notes = []
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            status = str(item.get("status") or "").strip().upper()
            was = str(item.get("original_fragment") or item.get("was") or item.get("claim") or "").strip()
            became = str(item.get("fixed_fragment") or item.get("became") or item.get("correction") or "").strip()
            evidence = str(item.get("evidence") or "").strip()
            factual = status in {"HERESY", "FALSE", "WRONG", "INCORRECT"} or (not status and became)
            if factual and (was or became):
                cards.append({"was": was, "became": became, "evidence": evidence})
                continue
            if was:
                notes.append({"status": status or "NOTE", "text": was, "evidence": evidence})
        skipped = bool(data.get("skipped"))
        status = str(data.get("status") or ("HERESY" if cards else "ALL_OK"))
        if skipped:
            summary = "Аудит пропущен. Черновик перенесён в канон."
        elif not cards:
            summary = "Противоречий с каноном нет."
        else:
            summary = f"Фактических ошибок: {len(cards)}"
        checked = data.get("checked")
        if isinstance(checked, int) and checked > 0 and not skipped:
            summary = f"{summary} Проверено фактов: {checked}."
        parts = data.get("parts")
        if isinstance(parts, int) and parts > 1 and not skipped:
            summary = f"{summary} Частей текста: {parts}."
        extra_notes = data.get("notes")
        if isinstance(extra_notes, list):
            for note in extra_notes:
                if not isinstance(note, dict):
                    continue
                text = str(note.get("text") or "").strip()
                if not text:
                    continue
                notes.append({
                    "status": str(note.get("status") or "NOTE").strip().upper(),
                    "text": text,
                    "evidence": str(note.get("evidence") or "").strip(),
                })
        return {
            "status": status,
            "summary": summary,
            "skipped": skipped,
            "items": cards,
            "notes": notes,
        }
    if isinstance(data, list):
        items = [item for item in data if isinstance(item, dict)]
        cards = []
        notes = []
        counts = {"TRUE": 0, "HERESY": 0, "UNVERIFIED": 0}
        for item in items:
            status = str(item.get("status") or "").strip().upper()
            if status in counts:
                counts[status] += 1
            was = str(item.get("was") or item.get("claim") or "").strip()
            became = str(item.get("became") or item.get("correction") or "").strip()
            evidence = str(item.get("evidence") or "").strip()
            if status == "HERESY":
                cards.append({"was": was, "became": became, "evidence": evidence})
            elif was:
                notes.append({"status": status or "NOTE", "text": was, "evidence": evidence})
        summary = (
            f"TRUE={counts['TRUE']} · HERESY={counts['HERESY']} · UNVERIFIED={counts['UNVERIFIED']}"
        )
        return {
            "status": "HERESY" if cards else "ALL_OK",
            "summary": summary,
            "skipped": False,
            "items": cards,
            "notes": notes,
        }
    return empty


def _format_cmd(cmd: list[str]) -> str:
    hidden = False
    parts = []
    for part in cmd:
        if hidden:
            parts.append("***")
            hidden = False
            continue
        parts.append(part)
        if part == "--api-key":
            hidden = True
    return " ".join(parts)


def _dispatch_worker(argv: list[str]) -> bool:
    if "--worker" not in argv:
        return False
    index = argv.index("--worker")
    mode = argv[index + 1] if index + 1 < len(argv) else ""
    sys.argv = argv[:index] + argv[index + 2:]
    if mode == "draft":
        run_draft_cli()
    elif mode in {"check", "confirm"}:
        check_lore.main()
    elif mode == "prompts":
        make_prompts.main()
    else:
        raise SystemExit(f"Неизвестный worker: {mode}")
    return True


def _browser_candidates() -> list[Path]:
    roots = [
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
        os.environ.get("ProgramFiles", r"C:\Program Files"),
        os.environ.get("LocalAppData", ""),
    ]
    relative = (
        Path("Microsoft/Edge/Application/msedge.exe"),
        Path("Google/Chrome/Application/chrome.exe"),
    )
    found: list[Path] = []
    for root in roots:
        if not root:
            continue
        for rel in relative:
            found.append(Path(root) / rel)
    for name in ("msedge", "chrome", "msedge.exe", "chrome.exe"):
        located = shutil.which(name)
        if located:
            found.append(Path(located))
    return found


def _find_browser() -> Path | None:
    edge: list[Path] = []
    chrome: list[Path] = []
    for path in _browser_candidates():
        if not path.is_file():
            continue
        lowered = path.name.lower()
        if "msedge" in lowered:
            edge.append(path)
        elif "chrome" in lowered:
            chrome.append(path)
    if edge:
        return edge[0]
    if chrome:
        return chrome[0]
    return None


def launch_app_window(url: str) -> bool:
    browser = _find_browser()
    if browser is not None:
        try:
            subprocess.Popen(
                [str(browser), f"--app={url}", "--no-first-run", "--no-default-browser-check"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True
        except OSError:
            pass
    try:
        return bool(webbrowser.open(url))
    except Exception:
        return False


def _alert(text: str) -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.user32.MessageBoxW(0, text, "Money content maker", 0x00000040)
    except Exception:
        pass


class Studio:
    def __init__(self):
        self.cfg = load_config()
        PROJECTS_DIR.mkdir(exist_ok=True)
        saved = str(self.cfg.get("project_dir") or "").strip()
        self.project_dir = (BASE_DIR / saved) if saved else None
        if self.project_dir and not self.project_dir.is_dir():
            self.project_dir = None
        self.logs: list[str] = []
        self.log_base = 0
        self.events: list[dict] = []
        self.models: list[str] = []
        self.series: list[str] = []
        self.busy = False
        self.busy_label = ""
        self.models_loading = False
        self.revision = 0
        self.proc: subprocess.Popen | None = None
        self.started = time.time()
        self.last_beat = 0.0
        self.seen_client = False
        self.stopping = False
        self.stop_event = threading.Event()
        self.cv = threading.Condition()

    def log(self, msg: str) -> None:
        with self.cv:
            self.logs.append(str(msg))
            if len(self.logs) > 5000:
                extra = len(self.logs) - 4000
                del self.logs[:extra]
                self.log_base += extra
            self.cv.notify_all()

    def _project_config_value(self) -> str:
        if not self.project_dir:
            return ""
        try:
            return str(self.project_dir.resolve().relative_to(BASE_DIR))
        except ValueError:
            return str(self.project_dir)

    def project_label(self) -> str:
        return self._project_config_value() or "ещё не создан"

    def apply_config(self, data: dict) -> None:
        with self.cv:
            for key in ("model", "mcp_id", "setting", "series", "script_words", "shot_duration", "api_key"):
                if key in data:
                    self.cfg[key] = str(data.get(key) or "").strip()
            if "skip_audit" in data:
                self.cfg["skip_audit"] = bool(data.get("skip_audit"))
            self.cfg["project_dir"] = self._project_config_value()
            save_config(self.cfg)

    def _apply_api_key(self) -> None:
        check_lore.set_api_key(self.cfg.get("api_key", ""))

    def heartbeat(self) -> None:
        with self.cv:
            self.seen_client = True
            self.last_beat = time.time()

    def request_close(self) -> None:
        """Закрытие окна. Короткий запас, чтобы обновление страницы не убило сервер."""

        def later() -> None:
            time.sleep(4.0)
            with self.cv:
                recent = bool(self.last_beat) and time.time() - self.last_beat < 3.5
                stopping = self.stopping
            if recent or stopping:
                return
            self.stop()

        threading.Thread(target=later, daemon=True).start()

    def _set_project(self, folder: Path) -> None:
        with self.cv:
            self.project_dir = folder
            self.cfg["project_dir"] = self._project_config_value()
            save_config(self.cfg)
            self.cv.notify_all()

    def _model_args(self) -> list[str]:
        model = str(self.cfg.get("model") or "").strip()
        if not model:
            return []
        return ["--model", model]

    def _key_args(self) -> list[str]:
        key = str(self.cfg.get("api_key") or "").strip()
        if not key:
            return []
        return ["--api-key", key]

    def _series_args(self) -> list[str]:
        series = check_lore.normalize_series(str(self.cfg.get("series") or ""))
        if not series:
            return []
        return ["--series", series]

    def _worker_cmd(self, name: str, extra: list[str]) -> list[str]:
        if getattr(sys, "frozen", False):
            return [sys.executable, "--worker", name, *extra]
        if name == "draft":
            script = BASE_DIR / "app.py"
        elif name in {"check", "confirm"}:
            script = BASE_DIR / "check_lore.py"
        else:
            script = BASE_DIR / "make_prompts.py"
        return [sys.executable, "-u", str(script), "--worker", name, *extra] if name == "draft" else [
            sys.executable, "-u", str(script), *extra
        ]

    def begin_models(self, interactive: bool = False) -> None:
        with self.cv:
            if self.models_loading:
                return
            self.models_loading = True
            self.cv.notify_all()

        def runner():
            try:
                self._apply_api_key()
                models = check_lore.list_chat_model_ids()
                with self.cv:
                    self.models = models
                    self.cv.notify_all()
                self.log(f"Модели LM Studio: {len(models)}")
                for name in models:
                    self.log(f"  • {name}")
            except Exception as exc:
                self.log(f"[ОШИБКА списка моделей]: {exc}")
                if interactive:
                    self._push({"kind": "toast", "level": "err", "text": str(exc)})
            finally:
                with self.cv:
                    self.models_loading = False
                    self.cv.notify_all()

        threading.Thread(target=runner, daemon=True).start()

    def begin_series(self, data: dict) -> None:
        self.apply_config(data)
        self._acquire("Список циклов")

        def runner():
            failed = None
            try:
                self._apply_api_key()
                self.log("=== Загрузка списка циклов через MCP list_series ===")
                loaded = check_lore.list_series(
                    model=str(self.cfg.get("model") or "").strip(),
                    mcp_id=str(self.cfg.get("mcp_id") or "").strip() or "mcp/sqlite-rag",
                )
                label = check_lore.WHOLE_DB_LABEL
                names = [label]
                names.extend(name for name in loaded if name.casefold() != label.casefold())
                self.log(f"Найдено серий: {len(loaded)}. В списке первым пунктом — вся база.")
                for name in names:
                    self.log(f"  • {name}")
                with self.cv:
                    self.series = names
                    current = str(self.cfg.get("series") or "").strip()
                    if not current:
                        self.cfg["series"] = label
                        self.cfg["project_dir"] = self._project_config_value()
                        save_config(self.cfg)
                        self.events.append({"kind": "fill", "field": "series", "value": label})
                    self.cv.notify_all()
            except Exception as exc:
                failed = str(exc)
                self.log(f"[ОШИБКА list_series]: {exc}")
            finally:
                self._release(failed, focus="")

        threading.Thread(target=runner, daemon=True).start()

    def begin_draft(self, data: dict) -> None:
        self.apply_config(data)
        topic = str(data.get("topic") or "").strip()
        if not topic:
            raise ValueError("Введи тему или завязку для сценария.")
        words = parse_script_words(str(self.cfg.get("script_words") or ""))
        with self.cv:
            if self.busy:
                raise RuntimeError("Уже выполняется другой шаг.")
        folder = allocate_project_dir(topic)
        self._set_project(folder)
        self.log(f"Папка проекта: {self._project_config_value()}")
        args = [
            "--topic", topic,
            "--words", str(words),
            "--mcp", str(self.cfg.get("mcp_id") or "").strip() or "mcp/sqlite-rag",
            "--out", str(folder / "draft.md"),
            *self._model_args(),
            *self._key_args(),
        ]
        setting = str(self.cfg.get("setting") or "").strip()
        if setting:
            args.extend(["--setting", setting])
        args.extend(self._series_args())
        self._start_worker("draft", args, "Черновик", "draft")

    def begin_audit(self, data: dict) -> None:
        self.apply_config(data)
        folder = self._require_project()
        draft = folder / "draft.md"
        if not draft.is_file():
            raise ValueError("Сначала выполни этап 1 или положи текст в draft.md этой папки.")
        if self.cfg.get("skip_audit"):
            text = check_lore.finalize_canon_text(draft.read_text(encoding="utf-8"))
            (folder / "canon_script.md").write_text(text, encoding="utf-8")
            report = {"status": "ALL_OK", "items": [], "skipped": True}
            (folder / "audit_report.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            self.log("Аудит пропущен: draft.md перенесён в canon_script.md")
            with self.cv:
                self.events.append({"kind": "toast", "level": "ok", "text": "Аудит пропущен, канон собран из черновика."})
                self.events.append({"kind": "focus", "tab": "canon"})
                self.revision += 1
                self.cv.notify_all()
            return
        args = [
            "--draft", str(draft),
            "--report", str(folder / "audit_report.json"),
            "--canon", str(folder / "canon_script.md"),
            "--mcp", str(self.cfg.get("mcp_id") or "").strip() or "mcp/sqlite-rag",
            *self._model_args(),
            *self._key_args(),
        ]
        setting = str(self.cfg.get("setting") or "").strip()
        if setting:
            args.extend(["--setting", setting])
        args.extend(self._series_args())
        self._start_worker("check", args, "Аудит канона", "audit")

    def begin_prompts(self, data: dict) -> None:
        self.apply_config(data)
        folder = self._require_project()
        if not (folder / "canon_script.md").is_file():
            raise ValueError("Сначала подтверди изменения на вкладке «Аудит» или включи «Пропустить аудит».")
        shot = str(self.cfg.get("shot_duration") or "").strip() or "5-10"
        make_prompts.parse_shot_duration(shot)
        args = [
            "--canon", str(folder / "canon_script.md"),
            "--json-out", str(folder / "video_prompts.json"),
            "--txt-out", str(folder / "video_prompts.txt"),
            "--clean-en", str(folder / "clean_prompts_en.txt"),
            "--voiceover", str(folder / "voiceover_ru.txt"),
            "--shot-duration", shot,
            "--mcp", str(self.cfg.get("mcp_id") or "").strip() or "mcp/sqlite-rag",
            *self._model_args(),
            *self._key_args(),
        ]
        setting = str(self.cfg.get("setting") or "").strip()
        if setting:
            args.extend(["--setting", setting])
        args.extend(self._series_args())
        self._start_worker("prompts", args, "Видеопромпты", "video")

    def begin_confirm(self, data: dict) -> None:
        self.apply_config(data)
        folder = self._require_project()
        draft = folder / "draft.md"
        report_path = folder / "audit_report.json"
        if not draft.is_file() or not report_path.is_file():
            raise ValueError("Сначала выполни аудит канона.")
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"Отчёт аудита не читается: {exc}") from exc
        if isinstance(report, dict) and report.get("skipped"):
            raise ValueError("Аудит пропущен, канон уже собран из черновика.")
        args = [
            "--confirm",
            "--draft", str(draft),
            "--report", str(report_path),
            "--canon", str(folder / "canon_script.md"),
            *self._model_args(),
            *self._key_args(),
        ]
        setting = str(self.cfg.get("setting") or "").strip()
        if setting:
            args.extend(["--setting", setting])
        args.extend(self._series_args())
        self._start_worker("confirm", args, "Запись канона", "canon")

    def open_project_folder(self) -> None:
        folder = self._require_project().resolve()
        self.log(f"Открываю папку проекта: {folder}")
        if sys.platform == "win32":
            os.startfile(folder)
            return
        opener = "open" if sys.platform == "darwin" else "xdg-open"
        subprocess.Popen([opener, str(folder)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def begin_reload(self) -> None:
        with self.cv:
            self.revision += 1
            self.cv.notify_all()

    def _require_project(self) -> Path:
        if self.project_dir and self.project_dir.is_dir():
            return self.project_dir
        raise ValueError("Сначала сгенерируй черновик: для ролика создастся отдельная папка.")

    def _acquire(self, label: str) -> None:
        with self.cv:
            if self.busy:
                raise RuntimeError("Уже выполняется другой шаг.")
            self.busy = True
            self.busy_label = label
            self.cv.notify_all()

    def _push(self, event: dict) -> None:
        with self.cv:
            self.events.append(event)
            self.cv.notify_all()

    def _release(self, failed: str | None, focus: str) -> None:
        with self.cv:
            self.busy = False
            self.busy_label = ""
            self.proc = None
            if failed:
                self.events.append({"kind": "toast", "level": "err", "text": failed})
            elif focus:
                self.events.append({"kind": "focus", "tab": focus})
            self.revision += 1
            self.cv.notify_all()

    def _start_worker(self, name: str, extra: list[str], label: str, focus: str) -> None:
        self._acquire(label)
        titles = {
            "draft": "ЭТАП 1: Генерация черновика с опорой на RAG",
            "check": "ЭТАП 2: Аудит канона",
            "confirm": "Подтверждение правок и запись канона",
            "prompts": "ЭТАП 3: Раскадровка → видеопромпты",
        }

        def runner():
            failed = None
            try:
                self.log(f"=== {titles.get(name, name)} ===")
                cmd = self._worker_cmd(name, extra)
                code = self._run_proc(cmd)
                if code != 0:
                    failed = f"Процесс завершился с кодом {code}. Подробности в логе."
                    self.log(f"[Процесс завершился с кодом {code}]")
            except Exception as exc:
                failed = str(exc)
                self.log(f"[ОШИБКА ПРОЦЕССА]: {exc}")
            finally:
                self._release(failed, focus if not failed else "")

        threading.Thread(target=runner, daemon=True).start()

    def _run_proc(self, cmd: list[str]) -> int:
        self.log("Запуск: " + _format_cmd(cmd))
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        token = str(self.cfg.get("api_key") or "").strip()
        if token:
            env["LM_STUDIO_API_KEY"] = token
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=str(BASE_DIR),
            env=env,
            creationflags=flags,
        )
        with self.cv:
            if self.stopping:
                proc.terminate()
            else:
                self.proc = proc
        assert proc.stdout is not None
        for line in proc.stdout:
            self.log(line.rstrip())
        return proc.wait()

    def _read_outputs(self, folder: Path | None) -> dict:
        def read(name: str) -> str:
            if not folder:
                return ""
            path = folder / name
            if not path.is_file():
                return ""
            try:
                return path.read_text(encoding="utf-8")
            except OSError:
                return ""

        audit = None
        raw_audit = read("audit_report.json")
        if raw_audit:
            try:
                audit = present_audit(json.loads(raw_audit))
            except Exception:
                audit = {
                    "status": "",
                    "summary": raw_audit[:4000],
                    "skipped": False,
                    "items": [],
                    "notes": [],
                }
        return {
            "draft": read("draft.md"),
            "canon": read("canon_script.md"),
            "video": read("video_prompts.txt"),
            "clean_en": read("clean_prompts_en.txt"),
            "voiceover": read("voiceover_ru.txt"),
            "audit": audit,
        }

    def snapshot(self, after: int, rev: int, event_after: int) -> dict:
        with self.cv:
            dirty = (
                after < self.log_base + len(self.logs)
                or rev != self.revision
                or event_after < len(self.events)
            )
            if not dirty and not self.stopping:
                self.cv.wait(1.0)
            if after < self.log_base:
                after = self.log_base
            start = after - self.log_base
            chunk = self.logs[start:start + 400]
            next_after = after + len(chunk)
            events = self.events[event_after:event_after + 40]
            payload = {
                "logs": chunk,
                "next": next_after,
                "events": events,
                "event_next": event_after + len(events),
                "busy": self.busy,
                "busy_label": self.busy_label,
                "models_loading": self.models_loading,
                "project": self.project_label(),
                "models": list(self.models),
                "series": list(self.series),
                "revision": self.revision,
                "bye": self.stopping,
            }
            need_outputs = rev != self.revision
            folder = self.project_dir if self.project_dir and self.project_dir.is_dir() else None
        if need_outputs:
            payload["outputs"] = self._read_outputs(folder)
        return payload

    def bootstrap(self) -> dict:
        payload = self.snapshot(0, -1, 0)
        payload["config"] = {
            "model": self.cfg.get("model", ""),
            "mcp_id": self.cfg.get("mcp_id", "mcp/sqlite-rag"),
            "setting": self.cfg.get("setting", ""),
            "series": self.cfg.get("series", ""),
            "script_words": str(self.cfg.get("script_words", "450")),
            "shot_duration": str(self.cfg.get("shot_duration", "5-10")),
            "api_key": self.cfg.get("api_key", ""),
            "skip_audit": bool(self.cfg.get("skip_audit", False)),
        }
        return payload

    def watch(self) -> None:
        while not self.stop_event.is_set():
            if self.stop_event.wait(0.4):
                return
            with self.cv:
                seen = self.seen_client
                last = self.last_beat
                started = self.started
                stopping = self.stopping
            if stopping:
                return
            now = time.time()
            # Фоновая вкладка редко будит таймеры, поэтому запас больше минуты.
            # Мгновенный выход делает /api/shutdown после закрытия окна.
            if seen and last and now - last > 150:
                self.stop()
                return
            if not seen and now - started > 120:
                self.stop()
                return

    def stop(self) -> None:
        with self.cv:
            already = self.stopping
            self.stopping = True
            proc = None if already else self.proc
            self.cv.notify_all()
        self.stop_event.set()
        if proc and proc.poll() is None:
            proc.terminate()


class Handler(BaseHTTPRequestHandler):
    studio: Studio

    def log_message(self, fmt: str, *args) -> None:
        return

    def _local(self) -> bool:
        return self.client_address[0] in {"127.0.0.1", "::1"}

    def _send(self, code: int, payload, content_type: str = "application/json; charset=utf-8") -> None:
        if isinstance(payload, (dict, list)):
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        elif isinstance(payload, str):
            data = payload.encode("utf-8")
        else:
            data = payload
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        if length > 2_000_000:
            raise ValueError("Слишком большой запрос")
        raw = self.rfile.read(length)
        if not raw.strip():
            return {}
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Ожидался JSON-объект")
        return data

    def _query_int(self, name: str, default: int) -> int:
        parsed = urllib.parse.urlparse(self.path)
        raw = urllib.parse.parse_qs(parsed.query).get(name, [str(default)])[0]
        try:
            return int(raw)
        except (TypeError, ValueError):
            return default

    def _route(self) -> str:
        return urllib.parse.urlparse(self.path).path

    def do_GET(self) -> None:
        if not self._local():
            self._send(403, {"ok": False, "error": "Только localhost"})
            return
        try:
            path = self._route()
            if path == "/":
                page = ui_template.render_page({
                    "words": list(SCRIPT_SIZE_PRESETS),
                    "shots": list(SHOT_DURATION_PRESETS),
                })
                self._send(200, page, "text/html; charset=utf-8")
                return
            if path == "/favicon.ico":
                self._send(204, b"", "image/x-icon")
                return
            if path == "/api/bootstrap":
                self._send(200, self.studio.bootstrap())
                return
            if path == "/api/poll":
                payload = self.studio.snapshot(
                    self._query_int("after", 0),
                    self._query_int("rev", -1),
                    self._query_int("events", 0),
                )
                self._send(200, payload)
                return
            self._send(404, {"ok": False, "error": "Не найдено"})
        except Exception as exc:
            try:
                self._send(500, {"ok": False, "error": str(exc)})
            except Exception:
                pass

    def do_POST(self) -> None:
        if not self._local():
            self._send(403, {"ok": False, "error": "Только localhost"})
            return
        try:
            data = self._read_json()
            path = self._route()
            studio = self.studio
            if path == "/api/heartbeat":
                studio.heartbeat()
                self._send(200, {"ok": True})
                return
            if path == "/api/shutdown":
                studio.request_close()
                self._send(200, {"ok": True})
                return
            if path == "/api/config":
                studio.apply_config(data)
                self._send(200, {"ok": True})
                return
            if path == "/api/reload":
                studio.begin_reload()
                self._send(200, {"ok": True})
                return
            if path == "/api/models":
                studio.apply_config(data)
                studio.begin_models(interactive=True)
                self._send(200, {"ok": True})
                return
            if path == "/api/series":
                studio.begin_series(data)
                self._send(200, {"ok": True})
                return
            if path == "/api/draft":
                studio.begin_draft(data)
                self._send(200, {"ok": True})
                return
            if path == "/api/audit":
                studio.begin_audit(data)
                self._send(200, {"ok": True})
                return
            if path == "/api/confirm":
                studio.begin_confirm(data)
                self._send(200, {"ok": True})
                return
            if path == "/api/open-project":
                studio.open_project_folder()
                self._send(200, {"ok": True})
                return
            if path == "/api/prompts":
                studio.begin_prompts(data)
                self._send(200, {"ok": True})
                return
            self._send(404, {"ok": False, "error": "Не найдено"})
        except Exception as exc:
            try:
                self._send(400, {"ok": False, "error": str(exc)})
            except Exception:
                pass


def serve(open_browser: bool = True) -> None:
    studio = Studio()
    Handler.studio = studio
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}"
    studio.log(f"Окно: {url}")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    check_lore.log(f"Money content maker: {url}")
    time.sleep(0.15)
    if open_browser and not launch_app_window(url):
        _alert(f"Не удалось открыть Edge или Chrome.\nОткрой адрес вручную:\n{url}")
    studio.begin_models(interactive=False)
    watcher = threading.Thread(target=studio.watch, daemon=True)
    watcher.start()
    try:
        studio.stop_event.wait()
    except KeyboardInterrupt:
        studio.stop()
    server.shutdown()
    server.server_close()


def main():
    check_lore.configure_stdio()
    if _dispatch_worker(sys.argv):
        return
    serve(open_browser="--no-browser" not in sys.argv)


if __name__ == "__main__":
    main()
