import argparse
import json
import re
import urllib.request
from pathlib import Path

LM_CHAT_URL = "http://localhost:1234/api/v1/chat"


def call_lm_mcp(
    prompt: str,
    system_prompt: str,
    model: str = "",
    temperature: float = 0.1,
    use_mcp: bool = True,
    mcp_id: str = "mcp/sqlite-rag",
) -> str:
    payload: dict = {
        "input": prompt,
        "system_prompt": system_prompt,
        "temperature": temperature,
    }
    if model:
        payload["model"] = model
    if use_mcp and mcp_id:
        payload["integrations"] = [mcp_id]

    req = urllib.request.Request(
        LM_CHAT_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=300) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    # Новый формат LM Studio /api/v1/chat: output[] с type=message
    outputs = data.get("output", [])
    text_parts = [
        item.get("content", "")
        for item in outputs
        if item.get("type") == "message" and item.get("content")
    ]
    if text_parts:
        return "\n".join(text_parts)
    # Фоллбэк: классический OpenAI-like choices
    if "choices" in data:
        return data["choices"][0]["message"]["content"]
    return json.dumps(data, ensure_ascii=False)


def extract_json(text: str):
    match = re.search(r"(\{.*\}|\[.*\])", text, re.DOTALL)
    if not match:
        raise ValueError(f"Модель не вернула валидный JSON:\n{text[:500]}")
    return json.loads(match.group(1))


def list_series(model: str = "", mcp_id: str = "mcp/sqlite-rag") -> list[str]:
    """Загрузить список циклов/серий из активной БД через MCP list_series."""
    system_prompt = (
        "Ты — помощник по базе знаний. "
        "ОБЯЗАТЕЛЬНО вызови инструмент list_series, чтобы получить список доступных серий/циклов. "
        "Верни СТРОГО JSON-массив строк с названиями серий без markdown-обёрток и комментариев. "
        "Если инструмент вернул объекты — возьми из них поле с названием (name/title/series)."
    )
    raw = call_lm_mcp(
        prompt="Верни полный список серий/циклов из базы знаний.",
        system_prompt=system_prompt,
        model=model,
        temperature=0.1,
        use_mcp=True,
        mcp_id=mcp_id,
    )
    data = extract_json(raw)
    if isinstance(data, list):
        result = []
        for item in data:
            if isinstance(item, str):
                result.append(item)
            elif isinstance(item, dict):
                name = item.get("name") or item.get("title") or item.get("series") or ""
                if name:
                    result.append(str(name))
        return result
    if isinstance(data, dict):
        for key in ("series", "items", "results", "data"):
            if isinstance(data.get(key), list):
                return [str(x) if not isinstance(x, dict) else str(
                    x.get("name") or x.get("title") or x.get("series") or x
                ) for x in data[key]]
    raise ValueError(f"Не удалось разобрать список серий:\n{raw[:500]}")


def extract_claims(draft_text: str, model: str, setting: str = "") -> list[str]:
    setting_hint = f" Сеттинг/вселенная: {setting}." if setting else ""
    system_prompt = (
        "Ты — Архивариус-фактчекер по подключённой базе знаний."
        f"{setting_hint} "
        "Разбей текст сценария на отдельные проверяемые фактические утверждения "
        "(имена персонажей, фракции, локации, события, титулы, предметы, хронология, "
        "отношения между персонажами и другие лорные детали). "
        "Верни СТРОГО JSON-массив строк без markdown-обёрток и комментариев."
    )
    raw = call_lm_mcp(
        prompt=draft_text,
        system_prompt=system_prompt,
        model=model,
        temperature=0.1,
        use_mcp=False,
    )
    return extract_json(raw)


def verify_claim(claim: str, model: str, mcp_id: str, setting: str = "") -> dict:
    setting_hint = f" Сеттинг/вселенная: {setting}." if setting else ""
    system_prompt = (
        "Ты — Архивариус-фактчекер."
        f"{setting_hint} "
        "У тебя есть доступ к базе знаний через инструмент search_knowledge_base.\n"
        "ОБЯЗАТЕЛЬНО вызови search_knowledge_base для проверки УТВЕРЖДЕНИЯ перед вынесением вердикта.\n"
        "Правила вердикта:\n"
        "- TRUE: факт прямо подтверждается найденными отрывками из источников.\n"
        "- HERESY: факт противоречит источникам (перепутаны имена, фракции, события, детали).\n"
        "- UNVERIFIED: в базе знаний не нашлось фрагментов, подтверждающих или опровергающих факт.\n"
        "Верни СТРОГО JSON-объект:\n"
        "{\n"
        '  "status": "TRUE|HERESY|UNVERIFIED",\n'
        '  "was": "точная цитата/формулировка из проверяемого утверждения (для HERESY обязательно)",\n'
        '  "became": "как правильно по канону (для HERESY обязательно, иначе пустая строка)",\n'
        '  "evidence": "ИСТОЧНИК ИЗ БАЗЫ: название книги/источника и цитата",\n'
        '  "correction": "краткая правка для редактора (или пустая строка)"\n'
        "}"
    )
    raw = call_lm_mcp(
        prompt=f"Проверь по базе знаний следующее утверждение:\n{claim}",
        system_prompt=system_prompt,
        model=model,
        temperature=0.1,
        use_mcp=True,
        mcp_id=mcp_id,
    )
    result = extract_json(raw)
    result["claim"] = claim
    # Нормализация полей для GUI «БЫЛО / СТАЛО»
    if result.get("status") == "HERESY":
        if not result.get("was"):
            result["was"] = claim
        if not result.get("became") and result.get("correction"):
            result["became"] = result["correction"]
    return result


def rewrite_canon(
    draft_text: str,
    audit_results: list[dict],
    model: str,
    setting: str = "",
) -> str:
    heresies = [r for r in audit_results if r.get("status") == "HERESY"]
    if not heresies:
        return draft_text

    setting_hint = f" Сеттинг/вселенная: {setting}." if setting else ""
    system_prompt = (
        "Ты — редактор канона по подключённой базе знаний."
        f"{setting_hint} "
        "Перепиши исходный сценарий, исправив ТОЛЬКО выявленные ошибки (HERESY) "
        "согласно списку правок (поле became / correction). "
        "Сохрани стиль, драматургию и структуру текста. Верни только готовый текст сценария."
    )
    # Наглядные пары БЫЛО -> СТАЛО для редактора
    fixes = []
    for h in heresies:
        fixes.append({
            "was": h.get("was") or h.get("claim", ""),
            "became": h.get("became") or h.get("correction", ""),
            "evidence": h.get("evidence", ""),
        })
    prompt = (
        f"ИСХОДНЫЙ ТЕКСТ:\n{draft_text}\n\n"
        f"ПРАВКИ (БЫЛО -> СТАЛО):\n{json.dumps(fixes, ensure_ascii=False, indent=2)}"
    )
    return call_lm_mcp(
        prompt=prompt,
        system_prompt=system_prompt,
        model=model,
        temperature=0.2,
        use_mcp=False,
    )


def run_audit(
    draft_path: str = "output/draft.md",
    report_path: str = "output/audit_report.json",
    canon_path: str = "output/canon_script.md",
    model: str = "",
    mcp_id: str = "mcp/sqlite-rag",
    setting: str = "",
):
    draft_text = Path(draft_path).read_text(encoding="utf-8")
    print("[1/3] Извлечение фактов из черновика...")
    claims = extract_claims(draft_text, model=model, setting=setting)
    print(f"Найдено утверждений для проверки: {len(claims)}")

    audit_results = []
    for idx, claim in enumerate(claims, 1):
        print(f"[2/3] Проверка ({idx}/{len(claims)}): {claim}")
        res = verify_claim(claim, model=model, mcp_id=mcp_id, setting=setting)
        status = res.get("status")
        print(f"   -> Вердикт: {status}")
        if status == "HERESY":
            print(f"   БЫЛО:  {res.get('was') or claim}")
            print(f"   СТАЛО: {res.get('became') or res.get('correction', '')}")
            print(f"   ИСТОЧНИК: {res.get('evidence', '')}")
        audit_results.append(res)

    Path(report_path).parent.mkdir(parents=True, exist_ok=True)
    Path(report_path).write_text(
        json.dumps(audit_results, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print("[3/3] Сборка каноничного текста...")
    canon_text = rewrite_canon(draft_text, audit_results, model=model, setting=setting)
    Path(canon_path).write_text(canon_text, encoding="utf-8")
    print("Аудит канона завершён.")


def main():
    parser = argparse.ArgumentParser(description="Аудит сценария по базе знаний (MCP)")
    parser.add_argument("--draft", default="output/draft.md")
    parser.add_argument("--report", default="output/audit_report.json")
    parser.add_argument("--canon", default="output/canon_script.md")
    parser.add_argument("--model", default="")
    parser.add_argument("--mcp", default="mcp/sqlite-rag")
    parser.add_argument("--setting", default="")
    args = parser.parse_args()
    run_audit(
        args.draft,
        args.report,
        args.canon,
        args.model,
        args.mcp,
        args.setting,
    )


if __name__ == "__main__":
    main()
