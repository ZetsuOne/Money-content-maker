"""Тёмный интерфейс Money content maker. Страница встроена в процесс, без внешних файлов."""

import json


def render_page(presets: dict) -> str:
    payload = json.dumps(presets, ensure_ascii=False)
    return PAGE.replace("__PRESETS_JSON__", payload)


PAGE = r"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark">
<title>Money content maker</title>
<style>
  :root {
    --bg: #101114;
    --card: #1a1e27;
    --card-2: #222735;
    --input: #10131a;
    --line: rgba(255,255,255,.08);
    --line-strong: #3a4154;
    --text: #e8ebf2;
    --muted: #939aab;
    --faint: #6e7588;
    --blue: #8ea2ff;
    --blue-deep: #5d78f6;
    --amber: #e2a84b;
    --green: #3dbe86;
    --red: #ef6d6d;
    --shadow: 0 16px 40px rgba(0,0,0,.28);
    --radius: 14px;
  }
  * { box-sizing: border-box; }
  html, body { height: 100%; }
  body {
    margin: 0;
    color: var(--text);
    font: 14px/1.45 "Segoe UI", system-ui, sans-serif;
    background:
      radial-gradient(1100px 420px at 0% -10%, rgba(142,162,255,.16), transparent 55%),
      radial-gradient(800px 300px at 100% 0%, rgba(226,168,75,.08), transparent 46%),
      var(--bg);
  }
  button, input { font: inherit; color: inherit; }
  button { cursor: pointer; }
  button:disabled { cursor: default; opacity: .45; }
  #app {
    height: 100%;
    display: grid;
    grid-template-columns: 392px minmax(0, 1fr);
    grid-template-rows: auto minmax(0, 1fr);
    gap: 14px;
    padding: 16px 18px 16px;
  }
  header {
    grid-column: 1 / -1;
    display: flex;
    align-items: center;
    gap: 14px;
    min-width: 0;
  }
  .mark {
    width: 38px;
    height: 38px;
    border-radius: 11px;
    background: linear-gradient(160deg, #8ea2ff, #3d4f93 55%, #e2a84b);
    box-shadow: inset 0 0 0 1px rgba(255,255,255,.25);
    flex: none;
  }
  header h1 {
    margin: 0;
    font-size: 18px;
    letter-spacing: .01em;
    font-weight: 650;
  }
  header p { margin: 2px 0 0; color: var(--muted); font-size: 12px; }
  .head-side {
    margin-left: auto;
    display: flex;
    align-items: center;
    gap: 10px;
    min-width: 0;
  }
  .project, .status {
    display: flex;
    align-items: center;
    gap: 8px;
    min-width: 0;
    padding: 7px 10px;
    border-radius: 999px;
    background: rgba(16,19,26,.72);
    border: 1px solid var(--line);
  }
  .project span, .status { color: var(--muted); }
  .project b {
    font-weight: 550;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    max-width: 360px;
  }
  .dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--faint);
    flex: none;
  }
  body.is-busy .dot { background: var(--amber); box-shadow: 0 0 0 4px rgba(226,168,75,.15); }
  body.is-ready .dot { background: var(--green); }
  .side, .workspace {
    min-height: 0;
    display: flex;
    flex-direction: column;
    gap: 12px;
  }
  .side { overflow: auto; padding-right: 2px; }
  .card {
    background: rgba(26,30,39,.92);
    border: 1px solid var(--line);
    border-radius: var(--radius);
    box-shadow: var(--shadow);
  }
  .settings, .idea { padding: 12px; }
  .settings { display: flex; flex-direction: column; gap: 10px; }
  .field { display: flex; flex-direction: column; gap: 5px; min-width: 0; }
  .field.row { flex-direction: row; align-items: end; gap: 8px; }
  .field-hint { color: var(--muted); font-size: 11px; }
  .field span, .idea-label {
    color: var(--faint);
    font-size: 11px;
    letter-spacing: .08em;
    text-transform: uppercase;
  }
  .idea-label { display: block; margin-bottom: 6px; }
  input[type="text"], input[type="password"], textarea {
    width: 100%;
    border: 1px solid var(--line-strong);
    background: var(--input);
    border-radius: 10px;
    padding: 9px 11px;
    outline: none;
  }
  textarea { resize: vertical; min-height: 92px; line-height: 1.5; }
  input:focus, textarea:focus { border-color: #6d82d8; }
  .combo { position: relative; flex: 1; min-width: 0; }
  .combo input { padding-right: 34px; }
  .chev {
    position: absolute;
    right: 4px;
    top: 4px;
    bottom: 4px;
    width: 28px;
    border: 0;
    border-radius: 8px;
    background: transparent;
    color: var(--muted);
  }
  .chev:hover { background: rgba(255,255,255,.05); color: var(--text); }
  .menu {
    position: fixed;
    z-index: 40;
    max-height: 260px;
    overflow: auto;
    padding: 6px;
    border-radius: 12px;
    background: #1c212c;
    border: 1px solid #46506a;
    box-shadow: var(--shadow);
  }
  .menu button {
    display: block;
    width: 100%;
    text-align: left;
    border: 0;
    border-radius: 8px;
    background: transparent;
    padding: 8px 10px;
    color: var(--text);
    white-space: normal;
    word-break: break-word;
    line-height: 1.35;
  }
  .menu button:hover, .menu button.active { background: #313a50; }
  .menu button.current { color: var(--blue); }
  .menu .empty {
    padding: 8px 10px;
    color: var(--muted);
  }
  .check {
    display: flex;
    align-items: center;
    gap: 8px;
    color: var(--text);
    font-size: 13px;
  }
  .check input { accent-color: var(--blue-deep); width: 15px; height: 15px; }
  .actions {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    position: sticky;
    bottom: 0;
    z-index: 5;
    padding-top: 8px;
    background: #101114;
  }
  .btn {
    border: 0;
    border-radius: 10px;
    padding: 9px 12px;
    font-weight: 650;
    color: #12141b;
  }
  .btn.blue { background: var(--blue); }
  .btn.amber { background: var(--amber); }
  .btn.green { background: var(--green); }
  .btn.ghost {
    background: var(--card-2);
    color: var(--text);
    border: 1px solid var(--line);
    font-weight: 550;
  }
  .btn:hover:not(:disabled) { filter: brightness(1.06); }
  .workspace { padding: 10px 10px 12px; }
  .tabs { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 10px; }
  .tabs button {
    border: 1px solid transparent;
    background: transparent;
    color: var(--muted);
    border-radius: 999px;
    padding: 7px 12px;
  }
  .tabs button[aria-selected="true"] {
    background: var(--card-2);
    color: white;
    border-color: var(--line);
  }
  .panel { flex: 1; min-height: 0; display: none; flex-direction: column; }
  .panel.active { display: flex; }
  .scroll {
    flex: 1;
    min-height: 0;
    overflow: auto;
    border-radius: 12px;
    background: #10131a;
    border: 1px solid var(--line);
  }
  #log { padding: 10px 12px; font: 12.5px/1.5 Consolas, "Cascadia Mono", monospace; }
  .log-line { white-space: pre-wrap; word-break: break-word; }
  .log-line.bad { color: #ff9b9b; }
  .log-line.mark { color: var(--blue); }
  .log-line.ok { color: #8ee0b8; }
  .log-line.warn { color: #f0cb8a; }
  .doc {
    margin: 0;
    padding: 16px 18px 22px;
    white-space: pre-wrap;
    word-break: break-word;
    font: 15px/1.6 "Segoe UI", sans-serif;
  }
  .mono { font: 12.5px/1.55 Consolas, "Cascadia Mono", monospace; }
  .empty {
    margin: auto;
    padding: 28px 16px;
    text-align: center;
    color: var(--muted);
  }
  .toolbar {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-bottom: 8px;
  }
  .audit-banner {
    margin-bottom: 10px;
    padding: 10px 12px;
    border-radius: 10px;
    background: #12151c;
    border: 1px solid var(--line);
    color: var(--muted);
  }
  .audit-banner.ok { color: #b7ecd2; border-color: rgba(61,190,134,.35); }
  .audit-banner.bad { color: #f3d7a4; border-color: rgba(226,168,75,.4); }
  .audit-actions {
    display: flex;
    align-items: center;
    gap: 12px;
    margin-bottom: 12px;
  }
  .audit-actions p { margin: 0; color: var(--muted); font-size: 12px; }
  .btn.tiny { padding: 5px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; }
  .card-list { display: flex; flex-direction: column; gap: 12px; padding: 2px; }
  .heresy {
    padding: 12px;
    border-radius: 12px;
    background: #12151c;
    border: 1px solid var(--line);
  }
  .heresy .idx {
    color: var(--faint);
    font-size: 11px;
    letter-spacing: .08em;
    margin-bottom: 8px;
  }
  .compare {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 28px minmax(0, 1fr);
    gap: 8px;
    align-items: stretch;
  }
  .pane {
    min-width: 0;
    padding: 10px 12px;
    border-radius: 10px;
    background: #0e1117;
  }
  .pane.was { box-shadow: inset 3px 0 0 var(--red); }
  .pane.now { box-shadow: inset 3px 0 0 var(--green); }
  .pane small {
    display: block;
    margin-bottom: 6px;
    color: var(--faint);
    letter-spacing: .08em;
    font-size: 10px;
  }
  .pane p { margin: 0; white-space: pre-wrap; word-break: break-word; }
  .arrow {
    display: grid;
    place-items: center;
    color: var(--muted);
    font-size: 18px;
  }
  .evidence {
    margin-top: 10px;
    color: var(--muted);
    font-size: 12.5px;
    white-space: pre-wrap;
    word-break: break-word;
  }
  .evidence b { color: var(--faint); font-weight: 600; letter-spacing: .06em; font-size: 10px; }
  .notes { margin-top: 14px; color: var(--muted); }
  .notes li { margin: 6px 0; }
  #toasts {
    position: fixed;
    right: 16px;
    bottom: 16px;
    display: flex;
    flex-direction: column;
    gap: 8px;
    z-index: 50;
  }
  .toast {
    max-width: 360px;
    padding: 10px 12px;
    border-radius: 10px;
    background: #262c3a;
    border: 1px solid var(--line-strong);
    box-shadow: var(--shadow);
  }
  .toast.err { border-color: rgba(239,109,109,.7); }
  .toast.ok { border-color: rgba(61,190,134,.7); }
  ::-webkit-scrollbar { width: 10px; height: 10px; }
  ::-webkit-scrollbar-thumb { background: #343b4c; border-radius: 99px; }
  @media (max-width: 980px) {
    body { overflow: auto; }
    #app { height: auto; grid-template-columns: 1fr; }
    .compare { grid-template-columns: 1fr; }
    .arrow { transform: rotate(90deg); }
  }
</style>
</head>
<body>
<div id="app">
  <header>
    <div class="mark" aria-hidden="true"></div>
    <div>
      <h1>Money content maker</h1>
      <p>Сценарий по базе знаний, аудит канона, видеопромпты</p>
    </div>
    <div class="head-side">
      <div class="project" title="Папка проекта">
        <span>Проект</span><b id="project">ещё не создан</b>
        <button type="button" class="btn ghost tiny" id="btnOpenProject" disabled>Открыть папку</button>
      </div>
      <div class="status"><i class="dot"></i><span id="status">ожидание</span></div>
    </div>
  </header>

  <div class="side">
    <section class="card settings">
      <label class="field"><span>Модель LM Studio</span>
        <div class="combo" id="modelCombo">
          <input id="model" type="text" autocomplete="off" spellcheck="false" placeholder="авто — загруженная модель">
          <button type="button" class="chev" aria-label="Список моделей">▾</button>
          <div class="menu" hidden></div>
        </div>
      </label>
      <div class="field row">
        <button type="button" class="btn ghost" id="btnModels">Обновить модели</button>
      </div>
      <label class="field"><span>MCP ID</span>
        <input id="mcp" type="text" autocomplete="off" spellcheck="false">
      </label>
      <label class="field"><span>LM Studio API Token</span>
        <input id="apiKey" type="password" autocomplete="off" spellcheck="false">
      </label>
      <label class="field"><span>Сеттинг / вселенная</span>
        <input id="setting" type="text" autocomplete="off">
      </label>
      <label class="field"><span>Серия / цикл</span>
        <div class="combo" id="seriesCombo">
          <input id="series" type="text" autocomplete="off" placeholder="Вся база">
          <button type="button" class="chev" aria-label="Список циклов">▾</button>
          <div class="menu" hidden></div>
        </div>
      </label>
      <button type="button" class="btn ghost" id="btnSeries">Загрузить циклы из БД</button>
      <label class="field"><span>Размер сценария, слов</span>
        <div class="combo" id="wordsCombo">
          <input id="words" type="text" inputmode="numeric" autocomplete="off" spellcheck="false" placeholder="своё число слов, минимум 50">
          <button type="button" class="chev" aria-label="Объём сценария">▾</button>
          <div class="menu" hidden></div>
        </div>
        <small class="field-hint">Пресет или своё число слов</small>
      </label>
      <label class="field"><span>Длительность 1 сцены, сек</span>
        <div class="combo" id="durationCombo">
          <input id="duration" type="text" autocomplete="off" spellcheck="false" placeholder="число секунд или диапазон, например 8">
          <button type="button" class="chev" aria-label="Длительность сцены">▾</button>
          <div class="menu" hidden></div>
        </div>
        <small class="field-hint">Пресет, своё число секунд или диапазон вроде 8-12</small>
      </label>
      <label class="check"><input id="skipAudit" type="checkbox">Пропустить аудит и сразу собрать канон</label>
    </section>

    <section class="card idea">
      <label class="idea-label" for="topic">Завязка сценария</label>
      <textarea id="topic" placeholder="Кто участвует, что произошло и какой момент раскрыть. Факты модель берёт из базы знаний."></textarea>
    </section>

    <div class="actions">
      <button type="button" class="btn blue" id="btnDraft">1. Черновик</button>
      <button type="button" class="btn amber" id="btnAudit">2. Аудит канона</button>
      <button type="button" class="btn green" id="btnPrompts">3. Видеопромпты</button>
      <button type="button" class="btn ghost" id="btnReload">Обновить</button>
    </div>
  </div>

  <section class="card workspace">
    <div class="tabs" role="tablist">
      <button type="button" role="tab" data-tab="log" aria-selected="true">Лог процесса</button>
      <button type="button" role="tab" data-tab="draft">Черновик</button>
      <button type="button" role="tab" data-tab="audit">Аудит</button>
      <button type="button" role="tab" data-tab="canon">Канон</button>
      <button type="button" role="tab" data-tab="video">Видеопромпты</button>
    </div>

    <div class="panel active" data-panel="log">
      <div class="scroll" id="log"></div>
    </div>
    <div class="panel" data-panel="draft">
      <div class="scroll" id="draftScroll">
        <div class="empty" id="draftEmpty">Черновик появится после первого этапа.</div>
        <pre class="doc" id="draft" hidden></pre>
      </div>
    </div>
    <div class="panel" data-panel="audit">
      <div class="scroll" id="auditScroll" style="padding:12px"></div>
    </div>
    <div class="panel" data-panel="canon">
      <div class="scroll">
        <div class="empty" id="canonEmpty">Канон появится после аудита.</div>
        <pre class="doc" id="canon" hidden></pre>
      </div>
    </div>
    <div class="panel" data-panel="video">
      <div class="toolbar">
        <button type="button" class="btn blue" id="btnCopyVideo">Копировать только video промпт</button>
        <button type="button" class="btn green" id="btnCopyVoice">Копировать озвучку</button>
      </div>
      <div class="scroll">
        <div class="empty" id="videoEmpty">Промпты появятся после третьего этапа.</div>
        <pre class="doc mono" id="video" hidden></pre>
      </div>
    </div>
  </section>
</div>
<div id="toasts"></div>
<script>
const PRESETS = __PRESETS_JSON__;
const state = { after: 0, rev: -1, events: 0, cleanEn: "", voiceover: "", booted: false };

function $(id) { return document.getElementById(id); }

function bindCombo(root, options) {
  const input = root.querySelector("input");
  const menu = root.querySelector(".menu");
  const chev = root.querySelector(".chev");
  let items = options.slice();
  let rendered = items.slice();
  let cursor = -1;

  function render(filter) {
    const query = (filter || "").trim().toLowerCase();
    const shown = query ? items.filter((item) => item.toLowerCase().includes(query)) : items;
    rendered = shown;
    menu.replaceChildren();
    cursor = -1;
    if (!shown.length) {
      const note = document.createElement("div");
      note.className = "empty";
      note.textContent = "Нет вариантов";
      menu.appendChild(note);
      return;
    }
    shown.forEach((item, index) => {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = item || "авто — загруженная модель";
      if (item === input.value) button.classList.add("current");
      button.addEventListener("mousedown", (event) => {
        event.preventDefault();
        choose(item);
      });
      button.dataset.index = String(index);
      menu.appendChild(button);
    });
  }

  function place() {
    const rect = root.getBoundingClientRect();
    menu.hidden = false;
    menu.style.left = rect.left + "px";
    menu.style.top = (rect.bottom + 6) + "px";
    menu.style.width = rect.width + "px";
    root.classList.add("open");
  }

  function open(filter) {
    render(filter);
    place();
  }

  function close() {
    menu.hidden = true;
    root.classList.remove("open");
    cursor = -1;
  }

  function choose(value) {
    input.value = value;
    close();
    scheduleSave();
  }

  chev.addEventListener("click", (event) => {
    event.stopPropagation();
    if (menu.hidden) open("");
    else close();
  });
  input.addEventListener("focus", () => open(""));
  input.addEventListener("input", () => {
    open(input.value);
    scheduleSave();
  });
  input.addEventListener("keydown", (event) => {
    const buttons = [...menu.querySelectorAll("button")];
    if (event.key === "Escape") {
      close();
      return;
    }
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (menu.hidden) open("");
      if (!buttons.length) return;
      cursor = event.key === "ArrowDown" ? cursor + 1 : cursor - 1;
      if (cursor < 0) cursor = buttons.length - 1;
      if (cursor >= buttons.length) cursor = 0;
      buttons.forEach((button, index) => button.classList.toggle("active", index === cursor));
      buttons[cursor].scrollIntoView({ block: "nearest" });
    }
    if (event.key === "Enter" && !menu.hidden && buttons[cursor]) {
      event.preventDefault();
      choose(rendered[cursor] ?? "");
    }
  });
  document.addEventListener("click", (event) => {
    if (!root.contains(event.target)) close();
  });
  window.addEventListener("resize", () => { if (!menu.hidden) place(); });

  return {
    get: () => input.value.trim(),
    set: (value) => { input.value = value || ""; },
    setOptions: (next) => {
      items = next.slice();
      if (!menu.hidden) render("");
    },
  };
}

const WHOLE_DB = "Вся база";

function withWholeDb(list) {
  const rest = (list || []).filter((item) => item && item !== WHOLE_DB);
  return [WHOLE_DB, ...rest];
}

const combos = {
  model: bindCombo($("modelCombo"), []),
  series: bindCombo($("seriesCombo"), [WHOLE_DB]),
  words: bindCombo($("wordsCombo"), PRESETS.words || []),
  duration: bindCombo($("durationCombo"), PRESETS.shots || []),
};

function toast(text, level) {
  const node = document.createElement("div");
  node.className = "toast " + (level || "");
  node.textContent = text;
  $("toasts").appendChild(node);
  while ($("toasts").children.length > 4) $("toasts").firstChild.remove();
  setTimeout(() => node.remove(), 3400);
}

let saveTimer = 0;
function scheduleSave() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(saveConfig, 350);
}

function formPayload() {
  return {
    model: combos.model.get(),
    mcp_id: $("mcp").value.trim(),
    api_key: $("apiKey").value,
    setting: $("setting").value.trim(),
    series: combos.series.get(),
    script_words: combos.words.get(),
    shot_duration: combos.duration.get(),
    skip_audit: $("skipAudit").checked,
    topic: $("topic").value.trim(),
  };
}

async function saveConfig() {
  await fetch("/api/config", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(formPayload()),
  });
}

function showTab(name) {
  document.querySelectorAll(".tabs button").forEach((button) => {
    button.setAttribute("aria-selected", button.dataset.tab === name ? "true" : "false");
  });
  document.querySelectorAll(".panel").forEach((panel) => {
    panel.classList.toggle("active", panel.dataset.panel === name);
  });
}

document.querySelectorAll(".tabs button").forEach((button) => {
  button.addEventListener("click", () => showTab(button.dataset.tab));
});

function setBusy(busy, label) {
  document.body.classList.toggle("is-busy", Boolean(busy));
  document.body.classList.toggle("is-ready", !busy);
  ["btnDraft", "btnAudit", "btnPrompts", "btnSeries", "btnReload"].forEach((id) => {
    $(id).disabled = Boolean(busy);
  });
  const confirm = $("btnConfirmAudit");
  if (confirm) confirm.disabled = Boolean(busy);
  $("btnModels").disabled = Boolean(busy || state.modelsLoading);
  $("status").textContent = busy ? (label || "работаю") : (state.modelsLoading ? "список моделей" : "ожидание");
}

function appendLogs(lines) {
  if (!lines || !lines.length) return;
  const box = $("log");
  const stuck = box.scrollHeight - box.scrollTop - box.clientHeight < 48;
  for (const line of lines) {
    const row = document.createElement("div");
    row.className = "log-line " + logClass(line);
    row.textContent = line;
    box.appendChild(row);
  }
  if (stuck) box.scrollTop = box.scrollHeight;
}

function logClass(line) {
  const text = line.toLowerCase();
  if (text.includes("ошиб") || text.includes("[процесс") || text.includes("error")) return "bad";
  if (line.startsWith("===") || /^\[\d+\//.test(line)) return "mark";
  if (line.includes("СТАЛО") || line.includes("очищен") || line.includes("заверш")) return "ok";
  if (line.includes("БЫЛО") || line.includes("снята")) return "warn";
  return "";
}

function fillDoc(id, text) {
  const node = $(id);
  const empty = $(id + "Empty");
  const has = Boolean((text || "").trim());
  node.textContent = text || "";
  node.hidden = !has;
  if (empty) empty.hidden = has;
}

function renderAudit(audit) {
  const root = $("auditScroll");
  root.replaceChildren();
  if (!audit) {
    const empty = document.createElement("div");
    empty.className = "empty";
    empty.textContent = "Отчёт аудита появится после второго этапа.";
    root.appendChild(empty);
    return;
  }
  const banner = document.createElement("div");
  banner.className = "audit-banner " + (audit.items && audit.items.length ? "bad" : "ok");
  banner.textContent = audit.summary || "Отчёт пуст.";
  if (!audit.skipped) {
    const bar = document.createElement("div");
    bar.className = "audit-actions";
    const button = document.createElement("button");
    button.type = "button";
    button.className = "btn amber";
    button.id = "btnConfirmAudit";
    button.textContent = (audit.items && audit.items.length) ? "Подтвердить изменения" : "Принять текст как канон";
    button.addEventListener("click", () => {
      post("/api/confirm").then((data) => { if (data) showTab("log"); });
    });
    const hint = document.createElement("p");
    hint.textContent = "Канон запишется только после этой кнопки.";
    bar.append(button, hint);
    root.appendChild(bar);
  }
  root.appendChild(banner);
  const list = document.createElement("div");
  list.className = "card-list";
  (audit.items || []).forEach((item, index) => {
    const card = document.createElement("article");
    card.className = "heresy";
    const idx = document.createElement("div");
    idx.className = "idx";
    idx.textContent = "ОШИБКА " + String(index + 1).padStart(2, "0");
    const compare = document.createElement("div");
    compare.className = "compare";
    compare.append(pane("БЫЛО", item.was, "was"), arrow(), pane("СТАЛО", item.became, "now"));
    card.append(idx, compare);
    if (item.evidence) {
      const source = document.createElement("div");
      source.className = "evidence";
      const title = document.createElement("b");
      title.textContent = "ИСТОЧНИК ИЗ БАЗЫ";
      const quote = document.createElement("div");
      quote.textContent = item.evidence;
      source.append(title, quote);
      card.appendChild(source);
    }
    list.appendChild(card);
  });
  root.appendChild(list);
  if (audit.notes && audit.notes.length) {
    const notes = document.createElement("ul");
    notes.className = "notes";
    audit.notes.forEach((note) => {
      const li = document.createElement("li");
      li.textContent = (note.status ? note.status + ": " : "") + (note.text || "");
      notes.appendChild(li);
    });
    root.appendChild(notes);
  }
}

function pane(label, text, kind) {
  const node = document.createElement("div");
  node.className = "pane " + kind;
  const small = document.createElement("small");
  small.textContent = label;
  const paragraph = document.createElement("p");
  paragraph.textContent = text || "—";
  node.append(small, paragraph);
  return node;
}

function arrow() {
  const node = document.createElement("div");
  node.className = "arrow";
  node.textContent = "→";
  return node;
}

function renderOutputs(outputs) {
  if (!outputs) return;
  fillDoc("draft", outputs.draft || "");
  fillDoc("canon", outputs.canon || "");
  fillDoc("video", outputs.video || "");
  state.cleanEn = outputs.clean_en || "";
  state.voiceover = outputs.voiceover || "";
  renderAudit(outputs.audit);
}

function sameList(prev, next) {
  if (!prev || prev.length !== next.length) return false;
  return prev.every((item, index) => item === next[index]);
}

let modelOptions = [];
let seriesOptions = [];

function apply(data) {
  if (data.logs && data.logs.length) appendLogs(data.logs);
  state.after = data.next;
  state.rev = data.revision;
  state.events = data.event_next;
  state.modelsLoading = Boolean(data.models_loading);
  if (data.project) {
    $("project").textContent = data.project;
    $("btnOpenProject").disabled = data.project === "ещё не создан";
  }
  if (data.models && !sameList(modelOptions, data.models)) {
    modelOptions = data.models.slice();
    combos.model.setOptions(["", ...modelOptions]);
  }
  if (data.series && data.series.length && !sameList(seriesOptions, withWholeDb(data.series))) {
    seriesOptions = withWholeDb(data.series);
    combos.series.setOptions(seriesOptions);
  }
  if (data.outputs) renderOutputs(data.outputs);
  setBusy(data.busy, data.busy_label);
  (data.events || []).forEach(handleEvent);
}

function handleEvent(event) {
  if (event.kind === "focus" && event.tab) showTab(event.tab);
  if (event.kind === "toast" && event.text) toast(event.text, event.level || "");
  if (event.kind === "fill" && event.field === "series" && !combos.series.get()) {
    combos.series.set(event.value || "");
  }
}

function applyConfig(config) {
  combos.model.set(config.model || "");
  $("mcp").value = config.mcp_id || "mcp/sqlite-rag";
  $("apiKey").value = config.api_key || "";
  $("setting").value = config.setting || "";
  combos.series.set(config.series || WHOLE_DB);
  combos.words.set(config.script_words || "450");
  combos.duration.set(config.shot_duration || "5-10");
  $("skipAudit").checked = Boolean(config.skip_audit);
}

async function post(url) {
  let response;
  try {
    response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(formPayload()),
    });
  } catch (error) {
    toast("Нет связи с окном приложения", "err");
    return null;
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok || data.ok === false) {
    toast(data.error || "Не удалось выполнить запрос", "err");
    return null;
  }
  return data;
}

async function loop() {
  let failures = 0;
  while (true) {
    try {
      const response = await fetch(`/api/poll?after=${state.after}&rev=${state.rev}&events=${state.events}`, { cache: "no-store" });
      if (!response.ok) throw new Error("poll");
      apply(await response.json());
      failures = 0;
    } catch (error) {
      failures += 1;
      if (failures === 3) $("status").textContent = "нет связи";
      await new Promise((resolve) => setTimeout(resolve, 700));
    }
  }
}

async function boot() {
  const response = await fetch("/api/bootstrap", { cache: "no-store" });
  const data = await response.json();
  applyConfig(data.config || {});
  apply(data);
  state.booted = true;
  ["mcp", "apiKey", "setting", "skipAudit"].forEach((id) => {
    $(id).addEventListener("input", scheduleSave);
    $(id).addEventListener("change", scheduleSave);
  });
  loop();
}

async function copyText(text, emptyHint) {
  if (!(text || "").trim()) {
    toast(emptyHint, "warn");
    return;
  }
  try {
    await navigator.clipboard.writeText(text);
  } catch (error) {
    const area = document.createElement("textarea");
    area.value = text;
    document.body.appendChild(area);
    area.select();
    document.execCommand("copy");
    area.remove();
  }
  toast("Скопировано", "ok");
}

$("btnModels").addEventListener("click", () => post("/api/models"));
$("btnSeries").addEventListener("click", async () => {
  if (await post("/api/series")) showTab("log");
});
$("btnDraft").addEventListener("click", async () => {
  if (await post("/api/draft")) showTab("log");
});
$("btnAudit").addEventListener("click", async () => {
  if (await post("/api/audit")) showTab("log");
});
$("btnPrompts").addEventListener("click", async () => {
  if (await post("/api/prompts")) showTab("log");
});
$("btnReload").addEventListener("click", () => post("/api/reload"));
$("btnOpenProject").addEventListener("click", () => post("/api/open-project"));
$("btnCopyVideo").addEventListener("click", () => {
  copyText(state.cleanEn, "Файл clean_prompts_en.txt ещё не создан.");
});
$("btnCopyVoice").addEventListener("click", () => {
  copyText(state.voiceover, "Файл voiceover_ru.txt ещё не создан.");
});
setInterval(() => {
  fetch("/api/heartbeat", { method: "POST" }).catch(() => {});
}, 2000);
window.addEventListener("pagehide", () => {
  try {
    navigator.sendBeacon("/api/shutdown");
  } catch (error) {
    fetch("/api/shutdown", { method: "POST", keepalive: true }).catch(() => {});
  }
});
fetch("/api/heartbeat", { method: "POST" }).catch(() => {});
boot().catch(() => toast("Не удалось открыть состояние окна", "err"));
</script>
</body>
</html>
"""
