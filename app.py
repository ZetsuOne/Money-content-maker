import json
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, scrolledtext, ttk

import check_lore
import make_prompts

CONFIG_PATH = Path("config.json")
OUTPUT_DIR = Path("output")

SCRIPT_SIZE_PRESETS = ("150", "450", "800")
SHOT_DURATION_PRESETS = ("5-8", "15-30", "60-180", "300")


def load_config() -> dict:
    defaults = {
        "model": "",
        "mcp_id": "mcp/sqlite-rag",
        "setting": "",
        "series": "",
        "script_words": "450",
        "shot_duration": "5-8",
    }
    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                defaults.update({k: data[k] for k in defaults if k in data})
        except Exception:
            pass
    return defaults


def save_config(cfg: dict):
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


class LoreToVideoApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Lore-to-Video | Универсальный пайплайн")
        self.geometry("1180x820")
        self.cfg = load_config()
        OUTPUT_DIR.mkdir(exist_ok=True)
        self._build_ui()

    def _build_ui(self):
        # --- Строка 1: модель / MCP ---
        row1 = ttk.Frame(self, padding=(10, 10, 10, 4))
        row1.pack(fill=tk.X)

        ttk.Label(row1, text="Модель LM Studio (пусто = текущая):").pack(side=tk.LEFT)
        self.model_var = tk.StringVar(value=self.cfg.get("model", ""))
        ttk.Entry(row1, textvariable=self.model_var, width=28).pack(side=tk.LEFT, padx=(5, 15))

        ttk.Label(row1, text="MCP ID:").pack(side=tk.LEFT)
        self.mcp_var = tk.StringVar(value=self.cfg.get("mcp_id", "mcp/sqlite-rag"))
        ttk.Entry(row1, textvariable=self.mcp_var, width=22).pack(side=tk.LEFT, padx=(5, 0))

        # --- Строка 2: сеттинг / серия ---
        row2 = ttk.Frame(self, padding=(10, 4, 10, 4))
        row2.pack(fill=tk.X)

        ttk.Label(row2, text="Сеттинг / Вселенная:").pack(side=tk.LEFT)
        self.setting_var = tk.StringVar(value=self.cfg.get("setting", ""))
        ttk.Entry(row2, textvariable=self.setting_var, width=28).pack(side=tk.LEFT, padx=(5, 15))
        self.setting_var.set(self.setting_var.get() or "Warhammer 40,000")

        ttk.Label(row2, text="Серия / Цикл:").pack(side=tk.LEFT)
        self.series_var = tk.StringVar(value=self.cfg.get("series", ""))
        self.series_combo = ttk.Combobox(row2, textvariable=self.series_var, width=28)
        self.series_combo.pack(side=tk.LEFT, padx=(5, 8))

        self.btn_series = ttk.Button(
            row2, text="Загрузить циклы из БД", command=self.load_series_list
        )
        self.btn_series.pack(side=tk.LEFT)

        # --- Строка 3: объём / длительность ---
        row3 = ttk.Frame(self, padding=(10, 4, 10, 8))
        row3.pack(fill=tk.X)

        ttk.Label(row3, text="Размер сценария (слов):").pack(side=tk.LEFT)
        self.script_words_var = tk.StringVar(value=str(self.cfg.get("script_words", "450")))
        self.script_words_combo = ttk.Combobox(
            row3,
            textvariable=self.script_words_var,
            values=SCRIPT_SIZE_PRESETS,
            width=10,
        )
        self.script_words_combo.pack(side=tk.LEFT, padx=(5, 15))

        ttk.Label(row3, text="Длительность 1 сцены (сек):").pack(side=tk.LEFT)
        self.shot_duration_var = tk.StringVar(value=str(self.cfg.get("shot_duration", "5-8")))
        self.shot_duration_combo = ttk.Combobox(
            row3,
            textvariable=self.shot_duration_var,
            values=SHOT_DURATION_PRESETS,
            width=12,
        )
        self.shot_duration_combo.pack(side=tk.LEFT, padx=(5, 0))

        # --- Завязка ---
        prompt_frame = ttk.LabelFrame(self, text="1. Завязка сценария (Идея / Тема ролика)", padding=10)
        prompt_frame.pack(fill=tk.X, padx=10, pady=5)

        self.prompt_input = tk.Text(prompt_frame, height=4, font=("Segoe UI", 10))
        self.prompt_input.pack(fill=tk.X)
        self.prompt_input.insert(
            "1.0",
            "Предательство Хоруса на Истваане III и последний бой Гарвеля Локена.",
        )

        # --- Кнопки этапов ---
        btn_bar = ttk.Frame(self, padding=10)
        btn_bar.pack(fill=tk.X)

        self.btn_draft = ttk.Button(
            btn_bar, text="1. Сгенерировать черновик (RAG)", command=self.run_stage_1
        )
        self.btn_draft.pack(side=tk.LEFT, padx=(0, 10))

        self.btn_audit = ttk.Button(
            btn_bar, text="2. Аудит канона (фактчекер)", command=self.run_stage_2
        )
        self.btn_audit.pack(side=tk.LEFT, padx=(0, 10))

        self.btn_prompts = ttk.Button(
            btn_bar, text="3. Раскадровка → видеопромпты", command=self.run_stage_3
        )
        self.btn_prompts.pack(side=tk.LEFT, padx=(0, 10))

        ttk.Button(btn_bar, text="Обновить вкладки", command=self.reload_outputs).pack(side=tk.RIGHT)

        # --- Вкладки ---
        tabs = ttk.Notebook(self)
        tabs.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))

        self.tab_log = scrolledtext.ScrolledText(tabs, font=("Consolas", 9))
        self.tab_draft = scrolledtext.ScrolledText(tabs, font=("Segoe UI", 10))
        self.tab_audit = scrolledtext.ScrolledText(tabs, font=("Consolas", 10))
        self.tab_canon = scrolledtext.ScrolledText(tabs, font=("Segoe UI", 10))
        self.tab_video = scrolledtext.ScrolledText(tabs, font=("Consolas", 10))

        tabs.add(self.tab_log, text="Лог процесса")
        tabs.add(self.tab_draft, text="Черновик (draft.md)")
        tabs.add(self.tab_audit, text="Аудит (БЫЛО / СТАЛО)")
        tabs.add(self.tab_canon, text="Канон (canon_script.md)")
        tabs.add(self.tab_video, text="Видеопромпты")

        self.tabs = tabs
        self.reload_outputs()

    def log(self, msg: str):
        self.after(0, lambda: (self.tab_log.insert(tk.END, msg + "\n"), self.tab_log.see(tk.END)))

    def _parse_script_words(self) -> int:
        raw = self.script_words_var.get().strip()
        try:
            n = int(raw)
            if n < 50:
                raise ValueError
            return n
        except ValueError:
            raise ValueError("Размер сценария должен быть целым числом слов (минимум 50).")

    def _save_ui_cfg(self):
        save_config({
            "model": self.model_var.get().strip(),
            "mcp_id": self.mcp_var.get().strip(),
            "setting": self.setting_var.get().strip(),
            "series": self.series_var.get().strip(),
            "script_words": self.script_words_var.get().strip(),
            "shot_duration": self.shot_duration_var.get().strip(),
        })

    def _set_buttons(self, state: str):
        for b in (self.btn_draft, self.btn_audit, self.btn_prompts, self.btn_series):
            self.after(0, lambda btn=b: btn.config(state=state))

    def load_series_list(self):
        self._save_ui_cfg()
        self._set_buttons(tk.DISABLED)
        self.tabs.select(self.tab_log)

        def worker():
            try:
                self.log("=== Загрузка списка циклов через MCP list_series ===")
                series = check_lore.list_series(
                    model=self.model_var.get().strip(),
                    mcp_id=self.mcp_var.get().strip() or "mcp/sqlite-rag",
                )
                self.log(f"Найдено серий: {len(series)}")
                for name in series:
                    self.log(f"  • {name}")

                def apply():
                    self.series_combo["values"] = series
                    if series and not self.series_var.get().strip():
                        self.series_var.set(series[0])
                    self._save_ui_cfg()

                self.after(0, apply)
            except Exception as e:
                self.log(f"[ОШИБКА list_series]: {e}")
                self.after(0, lambda: messagebox.showerror("Список циклов", str(e)))
            finally:
                self._set_buttons(tk.NORMAL)

        threading.Thread(target=worker, daemon=True).start()

    def run_stage_1(self):
        topic = self.prompt_input.get("1.0", tk.END).strip()
        if not topic:
            messagebox.showwarning("Пустой запрос", "Введи тему или завязку для сценария.")
            return
        try:
            words = self._parse_script_words()
        except ValueError as e:
            messagebox.showwarning("Размер сценария", str(e))
            return

        self._save_ui_cfg()
        self._set_buttons(tk.DISABLED)
        self.tabs.select(self.tab_log)

        def worker():
            try:
                self.log("=== ЭТАП 1: Генерация черновика с опорой на RAG ===")
                setting = self.setting_var.get().strip()
                series = self.series_var.get().strip()
                setting_hint = f" Сеттинг/вселенная: «{setting}»." if setting else ""
                series_hint = (
                    f" Ищи преимущественно в серии/цикле «{series}»." if series else ""
                )
                system_prompt = (
                    "Ты — Сценарист по базе знаний."
                    f"{setting_hint}{series_hint} "
                    "ОБЯЗАТЕЛЬНО используй инструмент search_knowledge_base для поиска фактов, "
                    "цитат и деталей перед написанием текста. "
                    f"Напиши атмосферный, динамичный закадровый сценарий на русском языке "
                    f"(ориентир ~{words} слов) с опорой на найденные факты."
                )
                draft = check_lore.call_lm_mcp(
                    prompt=f"Тема ролика: {topic}",
                    system_prompt=system_prompt,
                    model=self.model_var.get().strip(),
                    temperature=0.65,
                    use_mcp=True,
                    mcp_id=self.mcp_var.get().strip() or "mcp/sqlite-rag",
                )
                (OUTPUT_DIR / "draft.md").write_text(draft, encoding="utf-8")
                self.log(f"Черновик сохранён в output/draft.md (~{words} слов в запросе)")
                self.after(0, lambda: (self.reload_outputs(), self.tabs.select(self.tab_draft)))
            except Exception as e:
                self.log(f"[ОШИБКА ЭТАПА 1]: {e}")
            finally:
                self._set_buttons(tk.NORMAL)

        threading.Thread(target=worker, daemon=True).start()

    def _spawn_worker(self, worker_name: str, extra_args: list[str], target_tab):
        self._save_ui_cfg()
        self._set_buttons(tk.DISABLED)
        self.tabs.select(self.tab_log)

        def runner():
            try:
                if getattr(sys, "frozen", False):
                    cmd = [sys.executable, "--worker", worker_name, *extra_args]
                else:
                    script = "check_lore.py" if worker_name == "check" else "make_prompts.py"
                    cmd = [sys.executable, "-u", script, *extra_args]

                self.log(f"Запуск: {' '.join(cmd)}")
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                for line in proc.stdout:
                    self.log(line.rstrip())
                proc.wait()
                if proc.returncode != 0:
                    self.log(f"[Процесс завершился с кодом {proc.returncode}]")
                self.after(0, lambda: (self.reload_outputs(), self.tabs.select(target_tab)))
            except Exception as e:
                self.log(f"[ОШИБКА ПРОЦЕССА]: {e}")
            finally:
                self._set_buttons(tk.NORMAL)

        threading.Thread(target=runner, daemon=True).start()

    def run_stage_2(self):
        if not (OUTPUT_DIR / "draft.md").exists():
            messagebox.showwarning(
                "Нет черновика",
                "Сначала выполни Этап 1 или положи текст в output/draft.md",
            )
            return
        args = []
        if self.model_var.get().strip():
            args.extend(["--model", self.model_var.get().strip()])
        if self.mcp_var.get().strip():
            args.extend(["--mcp", self.mcp_var.get().strip()])
        if self.setting_var.get().strip():
            args.extend(["--setting", self.setting_var.get().strip()])
        self._spawn_worker("check", args, self.tab_audit)

    def run_stage_3(self):
        if not (OUTPUT_DIR / "canon_script.md").exists():
            messagebox.showwarning(
                "Нет каноничного текста",
                "Сначала выполни Этап 2 (Аудит канона).",
            )
            return
        shot = self.shot_duration_var.get().strip() or "5-8"
        try:
            make_prompts.parse_shot_duration(shot)
        except ValueError as e:
            messagebox.showwarning("Длительность сцены", str(e))
            return

        args = ["--shot-duration", shot]
        if self.model_var.get().strip():
            args.extend(["--model", self.model_var.get().strip()])
        if self.setting_var.get().strip():
            args.extend(["--setting", self.setting_var.get().strip()])
        self._spawn_worker("prompts", args, self.tab_video)

    def _format_audit_report(self, items: list) -> str:
        lines = []
        heresies = [x for x in items if x.get("status") == "HERESY"]
        trues = [x for x in items if x.get("status") == "TRUE"]
        unverified = [x for x in items if x.get("status") == "UNVERIFIED"]
        other = [
            x for x in items
            if x.get("status") not in ("HERESY", "TRUE", "UNVERIFIED")
        ]

        lines.append(
            f"Итого: TRUE={len(trues)} | HERESY={len(heresies)} | "
            f"UNVERIFIED={len(unverified)} | прочее={len(other)}\n"
        )
        lines.append("=" * 72)

        if heresies:
            lines.append("\n### ОШИБКИ (HERESY) — БЫЛО / СТАЛО\n")
            for i, item in enumerate(heresies, 1):
                was = item.get("was") or item.get("claim", "")
                became = item.get("became") or item.get("correction", "")
                evidence = item.get("evidence", "")
                lines.append(f"[{i}] HERESY")
                lines.append(f"  Утверждение: {item.get('claim', '')}")
                lines.append(f"  БЫЛО:   {was}")
                lines.append(f"  СТАЛО:  {became}")
                lines.append(f"  ИСТОЧНИК ИЗ БАЗЫ: {evidence}")
                lines.append("")

        if trues:
            lines.append("\n### ПОДТВЕРЖДЕНО (TRUE)\n")
            for i, item in enumerate(trues, 1):
                lines.append(f"[{i}] {item.get('claim', '')}")
                if item.get("evidence"):
                    lines.append(f"     Источник: {item['evidence']}")
                lines.append("")

        if unverified:
            lines.append("\n### НЕ ПРОВЕРЕНО (UNVERIFIED)\n")
            for i, item in enumerate(unverified, 1):
                lines.append(f"[{i}] {item.get('claim', '')}")
                if item.get("evidence"):
                    lines.append(f"     Примечание: {item['evidence']}")
                lines.append("")

        if other:
            lines.append("\n### ПРОЧЕЕ\n")
            for i, item in enumerate(other, 1):
                lines.append(
                    f"[{i}] [{item.get('status', 'UNKNOWN')}] {item.get('claim', '')}"
                )
                lines.append("")

        return "\n".join(lines)

    def reload_outputs(self):
        files = [
            (OUTPUT_DIR / "draft.md", self.tab_draft),
            (OUTPUT_DIR / "canon_script.md", self.tab_canon),
            (OUTPUT_DIR / "video_prompts.txt", self.tab_video),
        ]
        for path, widget in files:
            widget.delete("1.0", tk.END)
            if path.exists():
                widget.insert("1.0", path.read_text(encoding="utf-8"))

        self.tab_audit.delete("1.0", tk.END)
        audit_path = OUTPUT_DIR / "audit_report.json"
        if audit_path.exists():
            try:
                items = json.loads(audit_path.read_text(encoding="utf-8"))
                if isinstance(items, list):
                    self.tab_audit.insert("1.0", self._format_audit_report(items))
                else:
                    self.tab_audit.insert("1.0", audit_path.read_text(encoding="utf-8"))
            except Exception:
                self.tab_audit.insert("1.0", audit_path.read_text(encoding="utf-8"))


def main():
    if "--worker" in sys.argv:
        idx = sys.argv.index("--worker")
        mode = sys.argv[idx + 1]
        sys.argv = [sys.argv[0]] + sys.argv[idx + 2:]
        if mode == "check":
            check_lore.main()
        elif mode == "prompts":
            make_prompts.main()
        else:
            raise SystemExit(f"Неизвестный worker: {mode}")
        return

    app = LoreToVideoApp()
    app.mainloop()


if __name__ == "__main__":
    main()
