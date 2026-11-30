"""Аудит сценария по подключённой базе знаний (MCP через LM Studio)."""

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

LM_CHAT_URL = "http://localhost:1234/api/v1/chat"
LM_MODELS_URLS = (
    "http://localhost:1234/v1/models",
    "http://localhost:1234/api/v1/models",
)
REQUEST_TIMEOUT_SEC = 600
MODELS_TIMEOUT_SEC = 15
_auto_model_cache = ""
_api_key = ""


def _token_file_candidates() -> list[Path]:
    """lm_token.txt рядом со скриптами, а в .exe — рядом с файлом и на уровень выше."""
    candidates = [Path(__file__).resolve().parent / "lm_token.txt"]
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / "lm_token.txt")
        candidates.append(exe_dir.parent / "lm_token.txt")
    candidates.append(Path.cwd() / "lm_token.txt")
    unique: list[Path] = []
    seen: set[str] = set()
    for path in candidates:
        key = str(path).lower()
        if key not in seen:
            seen.add(key)
            unique.append(path)
    return unique


def get_api_key() -> str:
    """Ключ LM Studio: LM_STUDIO_API_KEY, иначе lm_token.txt, иначе «lm-studio»."""
    env_key = os.getenv("LM_STUDIO_API_KEY", "").strip()
    if env_key:
        return env_key
    for path in _token_file_candidates():
        try:
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if not text:
            continue
        return text.splitlines()[0].strip()
    return "lm-studio"


def set_api_key(api_key: str = "") -> None:
    """Явный ключ из GUI или --api-key. Пустая строка оставляет get_api_key()."""
    global _api_key
    _api_key = (api_key or "").strip()


def current_api_key() -> str:
    if _api_key:
        return _api_key
    return get_api_key()


def auth_headers(headers: dict | None = None) -> dict:
    merged = dict(headers or {})
    key = current_api_key()
    if key:
        merged["Authorization"] = f"Bearer {key}"
    return merged


def configure_stdio():
    """В windowed .exe stdout может быть None, а в дочернем процессе — pipe."""
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name, None)
        if stream is None:
            null_path = "nul" if sys.platform == "win32" else "/dev/null"
            setattr(sys, name, open(null_path, "w", encoding="utf-8"))
            continue
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def log(msg: str):
    print(msg, flush=True)


def _content_to_text(content) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, (int, float)):
        return str(content)
    if isinstance(content, list):
        parts = [_content_to_text(part) for part in content]
        return "\n".join(part for part in parts if part).strip()
    if isinstance(content, dict):
        for key in ("text", "content", "output_text"):
            if content.get(key) not in (None, "", []):
                return _content_to_text(content.get(key))
        return ""
    return str(content).strip()


def extract_assistant_text(data: dict, prefer_json: bool = False) -> str:
    """Достать текст ответа модели.

    Новый формат LM Studio: ``output[]`` с ``type=message``.
    Фоллбэк: OpenAI-совместимый ``choices[].message.content``.
    Берётся последнее сообщение: в ответе LM Studio итог стоит после tool call.
    Если оно короткое, а раньше есть длинный текст — берётся длинный (скрипт, а не «готово»).
    При ``prefer_json`` — последнее сообщение, в котором есть JSON.
    """
    if not isinstance(data, dict):
        return str(data)

    texts: list[str] = []
    output = data.get("output")
    if isinstance(output, str) and output.strip():
        texts.append(output.strip())
    elif isinstance(output, list):
        for item in output:
            if isinstance(item, str) and item.strip():
                texts.append(item.strip())
                continue
            if not isinstance(item, dict):
                continue
            item_type = item.get("type")
            if item_type not in (None, "message", "text", "output_text"):
                continue
            text = _content_to_text(item.get("content", item.get("text")))
            if text:
                texts.append(text)

    if not texts and isinstance(data.get("choices"), list):
        for choice in data["choices"]:
            if not isinstance(choice, dict):
                continue
            message = choice.get("message")
            if isinstance(message, dict):
                text = _content_to_text(message.get("content"))
                if text:
                    texts.append(text)
                    continue
            text = _content_to_text(choice.get("text"))
            if text:
                texts.append(text)

    if not texts:
        for key in ("content", "response", "text"):
            text = _content_to_text(data.get(key))
            if text:
                texts.append(text)
                break

    if not texts:
        err = data.get("error")
        if isinstance(err, dict):
            raise RuntimeError(err.get("message") or json.dumps(err, ensure_ascii=False))
        if err:
            raise RuntimeError(str(err))
        raise RuntimeError(
            "В ответе LM Studio нет текстового сообщения. "
            + json.dumps(data, ensure_ascii=False)[:800]
        )

    if prefer_json:
        for text in reversed(texts):
            if "{" in text or "[" in text:
                return text
    last = texts[-1]
    longest = max(texts, key=len)
    if len(last) < 80 and len(longest) > len(last) * 3:
        return longest
    return last


def _http_post_json(payload: dict) -> dict:
    req = urllib.request.Request(
        LM_CHAT_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers=auth_headers({"Content-Type": "application/json"}),
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_SEC) as resp:
            body = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"LM Studio вернул HTTP {exc.code}: {detail[:1000]}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(
            "Нет связи с LM Studio (http://localhost:1234). "
            "Запусти локальный сервер и загрузи модель. "
            f"Детали: {exc.reason}"
        ) from exc
    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"LM Studio вернул не-JSON: {body[:500]}") from exc
    if not isinstance(data, dict):
        raise RuntimeError("LM Studio вернул JSON, но это не объект.")
    return data


def _http_get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers=auth_headers(), method="GET")
    try:
        with urllib.request.urlopen(req, timeout=MODELS_TIMEOUT_SEC) as resp:
            body = resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code}: {detail[:400]}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"нет связи ({exc.reason})") from exc
    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        raise RuntimeError("ответ не JSON") from exc
    if not isinstance(data, dict):
        raise RuntimeError("ответ не объект")
    return data


def _model_identifier(entry: dict) -> str:
    for key in ("id", "key"):
        value = entry.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _is_chat_model_id(model_id: str, entry: dict | None = None) -> bool:
    lowered = model_id.lower()
    if not model_id or "embed" in lowered or "mmproj" in lowered:
        return False
    if entry is not None:
        model_type = str(entry.get("type") or "").lower()
        if model_type in {"embedding", "embeddings", "decision"} or "embed" in model_type:
            return False
    return True


def _loaded_identifiers(entry: dict) -> list[str]:
    found = []
    instances = entry.get("loaded_instances")
    if isinstance(instances, list):
        for instance in instances:
            if isinstance(instance, str) and instance.strip():
                found.append(instance.strip())
            elif isinstance(instance, dict):
                instance_id = _model_identifier(instance)
                if instance_id:
                    found.append(instance_id)
    state = str(entry.get("state") or entry.get("status") or "").strip().lower()
    if state in {"loaded", "active", "ready"} or entry.get("loaded") is True:
        model_id = _model_identifier(entry)
        if model_id:
            found.append(model_id)
    return found


def catalog_from_models_payload(data: dict) -> list[tuple[str, bool]]:
    """Список (id, загружена ли) чат-моделей из /v1/models или /api/v1/models."""
    rows = data.get("data")
    if not isinstance(rows, list):
        rows = data.get("models")
    if not isinstance(rows, list):
        return []

    ordered: list[tuple[str, bool]] = []
    index: dict[str, int] = {}
    for row in rows:
        if isinstance(row, str):
            entries = [(row.strip(), False)]
            source = None
        elif isinstance(row, dict):
            source = row
            loaded_ids = [item for item in _loaded_identifiers(row) if _is_chat_model_id(item, row)]
            entries = [(item, True) for item in loaded_ids]
            model_id = _model_identifier(row)
            if model_id and model_id not in loaded_ids:
                entries.append((model_id, False))
        else:
            continue
        for model_id, is_loaded in entries:
            if source is not None and not _is_chat_model_id(model_id, source):
                continue
            if source is None and not _is_chat_model_id(model_id):
                continue
            if model_id in index:
                position = index[model_id]
                if is_loaded:
                    ordered[position] = (model_id, True)
                continue
            index[model_id] = len(ordered)
            ordered.append((model_id, is_loaded))
    return ordered


def _fetch_model_catalogs() -> tuple[list[list[tuple[str, bool]]], list[str]]:
    catalogs = []
    errors = []
    for url in LM_MODELS_URLS:
        try:
            catalogs.append(catalog_from_models_payload(_http_get_json(url)))
        except Exception as exc:
            errors.append(f"{url}: {exc}")
    return catalogs, errors


def list_chat_model_ids() -> list[str]:
    """Чат-модели LM Studio: сначала загруженные, без embedding."""
    catalogs, errors = _fetch_model_catalogs()
    if not catalogs:
        raise RuntimeError(
            "Не удалось получить список моделей LM Studio. " + " | ".join(errors)
        )
    loaded: list[str] = []
    rest: list[str] = []
    seen: set[str] = set()
    for catalog in catalogs:
        for model_id, is_loaded in catalog:
            if model_id in seen:
                if is_loaded and model_id in rest:
                    rest.remove(model_id)
                    loaded.append(model_id)
                continue
            seen.add(model_id)
            if is_loaded:
                loaded.append(model_id)
            else:
                rest.append(model_id)
    models = loaded + rest
    if not models:
        raise RuntimeError("В LM Studio нет чат-моделей. Загрузи модель в LM Studio.")
    return models


def resolve_model(model: str) -> str:
    """Пустой model заменяется на id первой загруженной чат-модели.

    Сначала GET http://localhost:1234/v1/models. Если адрес недоступен или
    в ответе нет загруженной чат-модели, используется
    http://localhost:1234/api/v1/models. Модели с «embed» в id пропускаются.
    """
    global _auto_model_cache
    text = (model or "").strip()
    if text:
        return text
    if _auto_model_cache:
        return _auto_model_cache

    catalogs, errors = _fetch_model_catalogs()
    if not catalogs:
        raise RuntimeError(
            "Не удалось получить список моделей LM Studio (http://localhost:1234). "
            "Запусти сервер и загрузи чат-модель. " + " | ".join(errors)
        )
    for catalog in catalogs:
        for model_id, is_loaded in catalog:
            if is_loaded:
                _auto_model_cache = model_id
                log(f"Модель не задана, используется загруженная: {model_id}")
                return model_id
    for catalog in catalogs:
        if catalog:
            model_id = catalog[0][0]
            _auto_model_cache = model_id
            log(f"Модель не задана, в LM Studio не отмечена загруженная. Берётся: {model_id}")
            return model_id
    raise RuntimeError(
        "В LM Studio нет чат-модели. Загрузи модель или выбери её в списке. "
        + " | ".join(errors)
    )


def call_lm_mcp(
    prompt: str,
    system_prompt: str,
    model: str = "",
    temperature: float = 0.1,
    use_mcp: bool = True,
    mcp_id: str = "mcp/sqlite-rag",
    prefer_json: bool = False,
) -> str:
    payload: dict = {
        "input": prompt,
        "system_prompt": system_prompt,
        "temperature": temperature,
        # Каждый шаг пайплайна самодостаточен: не продолжаем прошлый чат.
        "store": False,
        "stream": False,
        "model": resolve_model(model),
    }
    if use_mcp and mcp_id:
        payload["integrations"] = [mcp_id]

    try:
        data = _http_post_json(payload)
    except RuntimeError as exc:
        message = str(exc)
        if "HTTP 400" in message and ("store" in message or "stream" in message):
            payload.pop("store", None)
            payload.pop("stream", None)
            data = _http_post_json(payload)
        else:
            raise
    return extract_assistant_text(data, prefer_json=prefer_json)


def _strip_fences(text: str) -> str:
    match = re.search(r"```(?:json|JSON|markdown|md|text)?\s*(.*?)```", text, re.DOTALL)
    if match:
        return match.group(1).strip()
    return text.strip()


def _relax_json(text: str) -> str:
    """Убрать висячие запятые — частый сбой локальных моделей."""
    return re.sub(r",\s*([}\]])", r"\1", text)


def extract_json(text: str):
    cleaned = _relax_json(_strip_fences(text))
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    decoder = json.JSONDecoder()
    # (длина фрагмента, индекс начала, объект). Берём самый длинный фрагмент,
    # чтобы внутренние скобки в цитатах не перебивали сам ответ.
    candidates = []
    for index, char in enumerate(cleaned):
        if char not in "[{":
            continue
        try:
            obj, end = decoder.raw_decode(cleaned[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(obj, (list, dict)):
            candidates.append((end, index, obj))
    if not candidates:
        raise ValueError(f"Модель не вернула валидный JSON:\n{text[:500]}")
    _span, _index, obj = max(candidates, key=lambda item: (item[0], -item[1]))
    return obj


def _setting_hint(setting: str) -> str:
    setting = (setting or "").strip()
    if not setting:
        return ""
    return f" Сеттинг/вселенная заданы пользователем: «{setting}». Опирайся на подключённую базу знаний этого сеттинга."


WHOLE_DB_LABEL = "Вся база"
MAX_AUDIT_CLAIMS = 60
MAX_CLAIMS_PER_CHUNK = 4
CLAIM_BATCH_SIZE = 4
AUDIT_CHUNK_WORDS = 100
AUDIT_CHUNK_SLACK = 35


def normalize_series(series: str) -> str:
    """Пустая строка и пункт «Вся база» означают поиск по всей базе, без фильтра цикла."""
    text = (series or "").strip()
    if not text or text.casefold() == WHOLE_DB_LABEL.casefold():
        return ""
    return text


def _series_hint(series: str) -> str:
    series = normalize_series(series)
    if not series:
        return (
            " Область поиска — вся подключённая база знаний. "
            "Не ограничивайся одним циклом и не отбрасывай фрагмент только потому, что он из другой серии."
        )
    return (
        f" Область поиска — только серия/цикл «{series}». "
        "Фрагменты других циклов не используй как доказательство."
    )


def _names_from_value(data) -> list[str]:
    if isinstance(data, list):
        names = []
        for item in data:
            if isinstance(item, str) and item.strip():
                names.append(item.strip())
            elif isinstance(item, dict):
                name = item.get("name") or item.get("title") or item.get("series") or ""
                if str(name).strip():
                    names.append(str(name).strip())
        return names
    if isinstance(data, dict):
        for key in ("series", "items", "results", "data", "names"):
            if isinstance(data.get(key), list):
                return _names_from_value(data[key])
    return []


def list_series(model: str = "", mcp_id: str = "mcp/sqlite-rag") -> list[str]:
    """Список циклов/серий из активной БД через MCP-инструмент list_series."""
    system_prompt = (
        "Ты — Архивариус-фактчекер по подключённой базе знаний. "
        "ОБЯЗАТЕЛЬНО вызови инструмент list_series и верни полный список серий/циклов. "
        "Ответ — СТРОГО JSON-массив строк с названиями, без markdown и комментариев. "
        "Если инструмент вернул объекты, возьми поле name, title или series."
    )
    raw = call_lm_mcp(
        prompt="Верни полный список серий/циклов из базы знаний.",
        system_prompt=system_prompt,
        model=model,
        temperature=0.1,
        use_mcp=True,
        mcp_id=mcp_id,
        prefer_json=True,
    )
    try:
        names = _names_from_value(extract_json(raw))
    except ValueError:
        names = []
        for line in raw.splitlines():
            line = re.sub(r"^[\s\-\*\d\.\)•]+", "", line).strip().strip("`\"'")
            if line and not line.startswith("{") and len(line) < 200:
                names.append(line)
    if not names:
        raise ValueError(f"Не удалось разобрать список серий:\n{raw[:500]}")
    # Сохраняем порядок, убираем дубли.
    unique = []
    seen = set()
    for name in names:
        if name not in seen:
            seen.add(name)
            unique.append(name)
    return unique


def _coerce_claims(data) -> list[dict]:
    if isinstance(data, dict):
        for key in ("claims", "items", "statements", "facts"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
        else:
            data = []
    claims = []
    if not isinstance(data, list):
        return claims
    for item in data:
        if isinstance(item, str) and item.strip():
            text = item.strip()
            claims.append({"claim": text, "fragment": text})
            continue
        if not isinstance(item, dict):
            continue
        text = item.get("claim") or item.get("text") or item.get("statement") or ""
        text = str(text).strip()
        if not text:
            continue
        fragment = str(item.get("fragment") or item.get("original_fragment") or text).strip()
        claims.append({"claim": text, "fragment": fragment or text})
    return claims


_ABBREV_TAIL = re.compile(
    r"(?:т\.\s*д|т\.\s*п|т\.\s*е|т\.\s*к|др|пр|им|см|рис|стр|гг|вв)\.$",
    re.IGNORECASE,
)


def _count_words(text: str) -> int:
    return len(re.findall(r"\w+", text or "", flags=re.UNICODE))


def _paragraph_spans(text: str) -> list[tuple[int, int]]:
    spans = []
    offset = 0
    for part in re.split(r"(\n[ \t]*\n)", text):
        if part and not re.fullmatch(r"\n[ \t]*\n", part):
            left = offset
            right = offset + len(part)
            while left < right and text[left].isspace():
                left += 1
            while right > left and text[right - 1].isspace():
                right -= 1
            if left < right:
                spans.append((left, right))
        offset += len(part)
    return spans


def _sentence_spans(text: str, start: int, end: int) -> list[tuple[int, int]]:
    spans = []
    index = start
    sent_start = start
    while index < end:
        char = text[index]
        if char in ".!?…":
            if index + 1 < end and text[index + 1] in ".!?…":
                index += 1
                continue
            if (
                char == "."
                and index > start
                and text[index - 1].isdigit()
                and index + 1 < end
                and text[index + 1].isdigit()
            ):
                index += 1
                continue
            if char == "." and _ABBREV_TAIL.search(text[sent_start:index + 1]):
                index += 1
                continue
            nxt = index + 1
            if nxt >= end or text[nxt].isspace():
                spans.append((sent_start, index + 1))
                while nxt < end and text[nxt].isspace():
                    nxt += 1
                sent_start = nxt
                index = nxt
                continue
        index += 1
    if sent_start < end and text[sent_start:end].strip():
        right = end
        while right > sent_start and text[right - 1].isspace():
            right -= 1
        spans.append((sent_start, right))
    return spans


def _hard_word_spans(text: str, start: int, end: int) -> list[tuple[int, int]]:
    tokens = list(re.finditer(r"\w+", text[start:end], flags=re.UNICODE))
    if not tokens:
        return [(start, end)] if start < end else []
    spans = []
    for offset in range(0, len(tokens), AUDIT_CHUNK_WORDS):
        group = tokens[offset:offset + AUDIT_CHUNK_WORDS]
        span_start = start if offset == 0 else start + group[0].start()
        span_end = start + group[-1].end()
        while span_end < end and not text[span_end].isspace() and not text[span_end].isalnum():
            span_end += 1
        spans.append((span_start, span_end))
    return spans


def _audit_units(text: str) -> list[tuple[int, int]]:
    """Абзац, если он короткий. Длинный абзац режется по предложениям, не по середине фразы."""
    units = []
    limit = AUDIT_CHUNK_WORDS + AUDIT_CHUNK_SLACK
    for start, end in _paragraph_spans(text):
        if _count_words(text[start:end]) <= limit:
            units.append((start, end))
            continue
        sentences = _sentence_spans(text, start, end)
        pieces = sentences or [(start, end)]
        for sent_start, sent_end in pieces:
            if _count_words(text[sent_start:sent_end]) > limit:
                units.extend(_hard_word_spans(text, sent_start, sent_end))
            else:
                units.append((sent_start, sent_end))
    return units


def audit_chunk_spans(text: str) -> list[tuple[int, int]]:
    """Куски исходного текста примерно по 100 слов. Каждый кусок — дословная подстрока."""
    units = _audit_units(text or "")
    if not units:
        return []
    packed = []
    cur_start, cur_end = units[0]
    cur_words = _count_words(text[cur_start:cur_end])
    for start, end in units[1:]:
        words = _count_words(text[start:end])
        # Короткие абзацы и фразы добираем примерно до 100 слов, не разрывая фразу.
        if cur_words >= 70 and cur_words + words > AUDIT_CHUNK_WORDS:
            packed.append((cur_start, cur_end))
            cur_start, cur_end, cur_words = start, end, words
        else:
            cur_end = end
            cur_words += words
    packed.append((cur_start, cur_end))
    return packed


def split_audit_chunks(text: str) -> list[str]:
    return [text[start:end] for start, end in audit_chunk_spans(text)]


def extract_claims(
    draft_text: str,
    model: str,
    setting: str = "",
    series: str = "",
    limit: int = MAX_CLAIMS_PER_CHUNK,
) -> list[dict]:
    """Ключевые факты одного фрагмента и дословный кусок, в котором факт сказан."""
    limit = max(1, int(limit))
    system_prompt = (
        "Ты — Архивариус-фактчекер."
        f"{_setting_hint(setting)}{_series_hint(series)} "
        "Перед тобой один фрагмент закадра, не весь сценарий. "
        "Выдели из него только проверяемые факты. "
        "Бери: полные имена и титулы, фракцию и чью сторону держит персонаж, место действия, "
        "эпоху и порядок событий, оружие, доспех и реликвии, кто с кем столкнулся и чем это кончилось. "
        "Один объект — один факт. Эпитеты, настроение, метафоры и оценки не выделяй. "
        "Не добавляй фактов, которых нет в этом фрагменте. "
        f"Верни не больше {limit} утверждений. Если фактов меньше или их нет — верни меньше или пустой массив. "
        "fragment копируй дословно из фрагмента, чтобы эту подстроку можно было найти и заменить. "
        "Верни СТРОГО JSON-массив без markdown:\n"
        '[{"claim": "один факт", "fragment": "дословный кусок фрагмента"}]'
    )
    raw = call_lm_mcp(
        prompt=draft_text,
        system_prompt=system_prompt,
        model=model,
        temperature=0.1,
        use_mcp=False,
        prefer_json=True,
    )
    claims = _coerce_claims(extract_json(raw))
    kept = []
    seen = set()
    for item in claims:
        key = item["claim"].casefold()
        if key in seen:
            continue
        seen.add(key)
        fragment = item["fragment"]
        if fragment and fragment not in draft_text:
            log(f"Фрагмент не дословный, правка пойдёт по формулировке факта: {item['claim'][:160]}")
        kept.append(item)
        if len(kept) >= limit:
            break
    return kept


def normalize_status(value) -> str:
    raw = str(value or "").strip().upper()
    if "UNVERIFIED" in raw:
        return "UNVERIFIED"
    if "HERESY" in raw or raw in {"FALSE", "WRONG", "INCORRECT"}:
        return "HERESY"
    if raw == "TRUE" or raw.startswith("TRUE"):
        return "TRUE"
    return "UNVERIFIED"


def _as_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()


def normalize_verdict(result: dict, claim: str) -> dict:
    if not isinstance(result, dict):
        result = {"status": "UNVERIFIED", "evidence": _as_text(result)}
    status = normalize_status(result.get("status"))
    was = _as_text(result.get("was"))
    became = _as_text(result.get("became"))
    correction = _as_text(result.get("correction"))
    evidence = _as_text(result.get("evidence"))
    source_title = _as_text(result.get("source_title") or result.get("source") or result.get("book"))
    source_quote = _as_text(result.get("source_quote") or result.get("quote"))
    if source_title or source_quote:
        pieces = []
        if source_title:
            pieces.append(source_title)
        if source_quote:
            pieces.append(f"«{source_quote}»")
        joined = ": ".join(pieces)
        if joined and joined not in evidence:
            evidence = f"{evidence} | {joined}".strip(" |") if evidence else joined
    if status == "HERESY":
        if not was:
            was = claim
        if not became and correction:
            became = correction
    return {
        "claim": claim,
        "status": status,
        "was": was,
        "became": became,
        "evidence": evidence,
        "correction": correction or became,
    }


def verify_claim(
    claim: str,
    model: str,
    mcp_id: str,
    setting: str = "",
    series: str = "",
) -> dict:
    system_prompt = (
        "Ты — Архивариус-фактчекер."
        f"{_setting_hint(setting)}{_series_hint(series)}\n"
        "У тебя есть база знаний через инструмент search_knowledge_base.\n"
        "ОБЯЗАТЕЛЬНО вызови search_knowledge_base и только потом вынеси вердикт.\n"
        "Правила:\n"
        "- TRUE: найденный фрагмент прямо подтверждает утверждение.\n"
        "- HERESY: фрагмент противоречит утверждению (другие имена, фракции, события, детали).\n"
        "- UNVERIFIED: в базе нет фрагмента, который подтверждает или опровергает утверждение.\n"
        "Для HERESY поле was — дословная цитата из проверяемого утверждения, "
        "became — как правильно по канону базы, "
        "evidence — ИСТОЧНИК ИЗ БАЗЫ: название книги/источника и дословная цитата.\n"
        "Верни СТРОГО один JSON-объект без markdown:\n"
        "{\n"
        '  "status": "TRUE|HERESY|UNVERIFIED",\n'
        '  "was": "дословная цитата из утверждения (для HERESY обязательно)",\n'
        '  "became": "как правильно по канону (для HERESY обязательно, иначе пустая строка)",\n'
        '  "evidence": "книга/источник и цитата из базы",\n'
        '  "correction": "краткая правка или пустая строка"\n'
        "}"
    )
    raw = call_lm_mcp(
        prompt=f"Проверь по базе знаний следующее утверждение:\n{claim}",
        system_prompt=system_prompt,
        model=model,
        temperature=0.1,
        use_mcp=True,
        mcp_id=mcp_id,
        prefer_json=True,
    )
    parsed = extract_json(raw)
    if isinstance(parsed, list):
        parsed = next((item for item in parsed if isinstance(item, dict)), {})
    return normalize_verdict(parsed, claim)


def _verdicts_from_batch(raw: str, claims: list[dict]) -> list[dict]:
    data = extract_json(raw)
    if isinstance(data, dict):
        for key in ("items", "results", "verdicts", "claims"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
    if not isinstance(data, list):
        raise ValueError("Пакет сверки вернулся не массивом.")
    by_index = {}
    for fallback, item in enumerate(data):
        if not isinstance(item, dict):
            continue
        try:
            index = int(item.get("n", fallback + 1)) - 1
        except (TypeError, ValueError):
            index = fallback
        by_index[index] = item
    if len(by_index) < len(claims):
        raise ValueError(
            f"В пакете сверки {len(by_index)} вердиктов на {len(claims)} фактов."
        )
    verdicts = []
    for index, claim in enumerate(claims):
        verdict = normalize_verdict(by_index.get(index, {}), claim["claim"])
        fragment = (claim.get("fragment") or "").strip()
        if verdict["status"] == "HERESY" and fragment:
            verdict["was"] = fragment
        verdicts.append(verdict)
    return verdicts


def verify_claims_batch(
    claims: list[dict],
    model: str,
    mcp_id: str,
    setting: str = "",
    series: str = "",
) -> list[dict]:
    """Несколько фактов за один заход. На каждый факт — свой поиск по базе."""
    payload = [
        {"n": index, "claim": item["claim"], "fragment": item.get("fragment") or item["claim"]}
        for index, item in enumerate(claims, 1)
    ]
    system_prompt = (
        "Ты — Архивариус-фактчекер."
        f"{_setting_hint(setting)}{_series_hint(series)}\n"
        "База знаний доступна через search_knowledge_base.\n"
        "На КАЖДОЕ утверждение из списка сделай отдельный вызов search_knowledge_base "
        "с точной формулировкой этого факта: имя, место, оружие или событие. "
        "Один общий запрос на весь пакет запрещён.\n"
        "Правила вердикта:\n"
        "- TRUE: фрагмент базы прямо подтверждает утверждение.\n"
        "- HERESY: фрагмент прямо противоречит — другие имена, сторона, место, эпоха, оружие или исход. "
        "Художественный синоним и эпитет — не HERESY.\n"
        "- UNVERIFIED: в базе нет фрагмента, который подтверждает или опровергает.\n"
        "Для HERESY поле was — дословное поле fragment из задания, "
        "became — тот же fragment целиком, где неверный факт заменён словами, которые ДОСЛОВНО есть в цитате. "
        "Не выдумывай имя, эпоху или термин, которых нет в цитате. "
        "evidence — название источника и дословная цитата чанка, без пересказа по памяти.\n"
        "Верни СТРОГО JSON-массив без markdown, по одному объекту на каждый n, в том же порядке:\n"
        "[\n"
        "  {\n"
        '    "n": 1,\n'
        '    "status": "TRUE|HERESY|UNVERIFIED",\n'
        '    "was": "для HERESY — fragment из задания, иначе пустая строка",\n'
        '    "became": "для HERESY — исправленный fragment, иначе пустая строка",\n'
        '    "evidence": "книга и дословная цитата, иначе пустая строка"\n'
        "  }\n"
        "]"
    )
    raw = call_lm_mcp(
        prompt="Проверь каждое утверждение отдельным поиском по базе:\n"
        + json.dumps(payload, ensure_ascii=False, indent=2),
        system_prompt=system_prompt,
        model=model,
        temperature=0.1,
        use_mcp=True,
        mcp_id=mcp_id,
        prefer_json=True,
    )
    try:
        return _verdicts_from_batch(raw, claims)
    except ValueError as exc:
        log(f"Пакет сверки не разобран ({exc}). Проверяю факты этого пакета по одному.")
        verdicts = []
        for item in claims:
            verdict = verify_claim(
                item["claim"],
                model=model,
                mcp_id=mcp_id,
                setting=setting,
                series=series,
            )
            fragment = (item.get("fragment") or "").strip()
            if verdict["status"] == "HERESY" and fragment:
                verdict["was"] = fragment
            verdicts.append(verdict)
        return verdicts


def audit_claims(
    draft_text: str,
    model: str = "",
    mcp_id: str = "mcp/sqlite-rag",
    setting: str = "",
    series: str = "",
) -> dict:
    """Сначала факты по частям текста, затем сверка с базой пакетами."""
    chunks = split_audit_chunks(draft_text)
    if not chunks:
        raise ValueError("В черновике нет текста для аудита.")
    log(
        f"[1/3] Текст разбит на {len(chunks)} частей примерно по {AUDIT_CHUNK_WORDS} слов. "
        "Проверяю каждую отдельно."
    )
    claims = []
    seen = set()
    for part_index, chunk in enumerate(chunks, 1):
        log(f"[1/3] Часть {part_index}/{len(chunks)} (~{_count_words(chunk)} слов)...")
        try:
            found = extract_claims(
                chunk,
                model=model,
                setting=setting,
                series=series,
                limit=MAX_CLAIMS_PER_CHUNK,
            )
        except ValueError as exc:
            log(f"  Часть пропущена, ответ не разобран: {exc}")
            continue
        if not found:
            log("  Проверяемых фактов в этой части нет.")
            continue
        for item in found:
            key = item["claim"].casefold()
            if key in seen:
                continue
            seen.add(key)
            claims.append(item)
            log(f"  • {item['claim']}")
            if len(claims) >= MAX_AUDIT_CLAIMS:
                break
        if len(claims) >= MAX_AUDIT_CLAIMS:
            log(f"Достигнут предел {MAX_AUDIT_CLAIMS} фактов, остальные части не дроблю на новые утверждения.")
            break
    if not claims:
        raise ValueError("Модель не выделила ни одного проверяемого утверждения.")
    log(f"Фактов к проверке: {len(claims)}")

    verdicts: list[dict] = []
    batches = [
        claims[index:index + CLAIM_BATCH_SIZE]
        for index in range(0, len(claims), CLAIM_BATCH_SIZE)
    ]
    for batch_index, batch in enumerate(batches, 1):
        log(f"[2/3] Сверка с базой, пакет {batch_index}/{len(batches)} ({len(batch)} фактов)...")
        batch_verdicts = verify_claims_batch(
            batch,
            model=model,
            mcp_id=mcp_id,
            setting=setting,
            series=series,
        )
        for verdict in batch_verdicts:
            status = verdict.get("status") or "UNVERIFIED"
            log(f"  {status}: {verdict.get('claim', '')[:180]}")
        verdicts.extend(batch_verdicts)

    raw_items = []
    notes = []
    for verdict in verdicts:
        status = verdict.get("status") or "UNVERIFIED"
        if status != "HERESY":
            notes.append({
                "status": status,
                "text": verdict.get("claim") or "",
                "evidence": verdict.get("evidence") or "",
            })
            continue
        raw_items.append({
            "status": "HERESY",
            "original_fragment": verdict.get("was") or verdict.get("claim") or "",
            "fixed_fragment": verdict.get("became") or verdict.get("correction") or "",
            "evidence": verdict.get("evidence") or "",
        })
    report = normalize_audit_report(
        {"status": "HERESY" if raw_items else "ALL_OK", "items": raw_items}
    )
    report["checked"] = len(claims)
    report["parts"] = len(chunks)
    report["notes"] = [note for note in notes if note.get("text")]
    return report


def strip_model_wrapping(text: str) -> str:
    cleaned = _strip_fences(text)
    lines = cleaned.splitlines()
    if lines and re.match(
        r"^(вот|ниже|исправленн|готовый|here's|here is)\b",
        lines[0].strip(),
        re.IGNORECASE,
    ):
        lines = lines[1:]
        if lines and not lines[0].strip():
            lines = lines[1:]
        cleaned = "\n".join(lines).strip()
    return cleaned.strip()


def rewrite_canon(
    draft_text: str,
    audit_results: list[dict],
    model: str,
    setting: str = "",
    series: str = "",
) -> str:
    heresies = [item for item in audit_results if item.get("status") == "HERESY"]
    if not heresies:
        return draft_text

    system_prompt = (
        "Ты — Архивариус-фактчекер."
        f"{_setting_hint(setting)}{_series_hint(series)} "
        "Перепиши исходный сценарий и исправь ТОЛЬКО ошибки со статусом HERESY "
        "по парам «БЫЛО -> СТАЛО». "
        "Не придумывай новые имена, эпохи и термины: в правке допустимы только слова из поля evidence. "
        "Художественные синонимы не трогай. "
        "Сохрани стиль, порядок сцен и все верные фрагменты. "
        "Не добавляй предисловий, списков правок, английских скобок и markdown-обёртки. "
        "Верни только готовый текст сценария."
    )
    fixes = [
        {
            "was": item.get("was") or item.get("claim", ""),
            "became": item.get("became") or item.get("correction", ""),
            "evidence": item.get("evidence", ""),
        }
        for item in heresies
    ]
    prompt = (
        f"ИСХОДНЫЙ ТЕКСТ:\n{draft_text}\n\n"
        "ПРАВКИ (БЫЛО -> СТАЛО + ИСТОЧНИК ИЗ БАЗЫ):\n"
        f"{json.dumps(fixes, ensure_ascii=False, indent=2)}"
    )
    rewritten = call_lm_mcp(
        prompt=prompt,
        system_prompt=system_prompt,
        model=model,
        temperature=0.2,
        use_mcp=False,
    )
    return strip_model_wrapping(rewritten) or draft_text


_ROMAN_RE = re.compile(
    r"M{0,4}(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})"
)
_LATIN_WORD_RE = re.compile(r"[A-Za-z]+")
_PAREN_RE = re.compile(r"[ \t]*\(([^()]*)\)")
_LOWER_LATIN_RE = re.compile(r"(?<![A-Za-z])[a-z]{3,}(?![A-Za-z])")
_REMARK_PAREN_RE = re.compile(
    r"\([^)\n]{0,120}(?:музык|пауз|голос|звук|тембр|шум|sfx|music|voice)[^)\n]{0,120}\)",
    re.IGNORECASE,
)
_REMARK_LINE_RE = re.compile(
    r"^\s*(музыка|пауза|звук|голос|тембр|sfx|music)\s*[:：].*$",
    re.IGNORECASE,
)
_TOKEN_RE = re.compile(r"[A-Za-zА-Яа-яЁё]{4,}")
_STOP_WORDS = {
    "этого", "этому", "этим", "этих", "этой", "этот", "эта",
    "была", "были", "было", "быть", "будут", "будет",
    "чтобы", "когда", "после", "перед", "между", "только", "также",
    "можно", "нельзя", "через", "словно", "будто", "очень",
    "свой", "своя", "свои", "своих", "своей", "свою",
    "всего", "всем", "всех", "который", "которая", "которые", "которого",
}


def _is_roman_numeral(word: str) -> bool:
    if not word or not re.fullmatch(r"[IVXLCDMivxlcdm]+", word):
        return False
    return bool(_ROMAN_RE.fullmatch(word.upper()))


def _paren_is_english(inner: str) -> bool:
    """Скобка — английское пояснение, если в ней есть латинское слово, и это не римская цифра."""
    for word in _LATIN_WORD_RE.findall(inner):
        if len(word) < 3 or _is_roman_numeral(word):
            continue
        return True
    return False


def strip_english_parentheses(text: str) -> str:
    """Убирает пояснения в скобках на английском. Русские скобки и «(XIII)» оставляет."""
    previous = None
    cleaned = text or ""
    while cleaned != previous:
        previous = cleaned

        def repl(match: re.Match) -> str:
            if _paren_is_english(match.group(1)):
                return ""
            return match.group(0)

        cleaned = _PAREN_RE.sub(repl, cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"[ \t]+([,.;:!?…])", r"\1", cleaned)
    cleaned = re.sub(r"\(\s*\)", "", cleaned)
    cleaned = re.sub(r"[ \t]+\n", "\n", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def clean_spoken_russian(text: str) -> str:
    """Чистый текст для озвучки: без ремарок, латинских скобок и строчных англицизмов."""
    cleaned = _REMARK_PAREN_RE.sub("", text or "")
    kept = []
    for line in cleaned.splitlines():
        if _REMARK_LINE_RE.match(line):
            continue
        kept.append(line)
    cleaned = strip_english_parentheses("\n".join(kept))
    cleaned = _LOWER_LATIN_RE.sub("", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"[ \t]+([,.;:!?…])", r"\1", cleaned)
    cleaned = re.sub(r"\(\s*\)", "", cleaned)
    cleaned = re.sub(r"[ \t]+\n", "\n", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def finalize_canon_text(text: str) -> str:
    """Пост-обработка canon: английские скобки и строчные англицизмы не доходят до озвучки."""
    cleaned = clean_spoken_russian(text)
    if cleaned != (text or "").strip():
        log("Пост-обработка canon: удалены английские скобки, ремарки и англицизмы.")
    return cleaned


def _content_prefixes(text: str) -> set[str]:
    folded = (text or "").casefold().replace("ё", "е")
    found = set()
    for word in _TOKEN_RE.findall(folded):
        if word in _STOP_WORDS:
            continue
        found.add(word[:4])
    return found


def revision_is_grounded(original: str, fixed: str, evidence: str) -> bool:
    """Правка держится только на словах, которые уже есть в цитате из базы."""
    if len((evidence or "").strip()) < 12:
        return False
    novel = _content_prefixes(fixed) - _content_prefixes(original)
    if not novel:
        return True
    return novel <= _content_prefixes(evidence)


def normalize_audit_report(data) -> dict:
    """Карточки HERESY или статус ALL_OK.

    Стилистику отбрасываем. Правку без дословной опоры в цитате базы тоже.
    """
    items = []
    status = ""
    if isinstance(data, dict):
        status = str(data.get("status") or "").strip().upper()
        raw_items = data.get("items") or data.get("heresies") or data.get("errors") or []
    elif isinstance(data, list):
        raw_items = data
    else:
        raise ValueError("Отчёт аудита должен быть JSON-объектом или массивом.")
    if not isinstance(raw_items, list):
        raw_items = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        item_status = str(item.get("status") or "HERESY").strip().upper()
        if item_status in {"TRUE", "UNVERIFIED", "ALL_OK", "OK"}:
            continue
        original = _as_text(
            item.get("original_fragment") or item.get("was") or item.get("claim")
        )
        fixed = clean_spoken_russian(
            _as_text(item.get("fixed_fragment") or item.get("became") or item.get("correction"))
        )
        evidence = _as_text(item.get("evidence"))
        if not original or not fixed or original == fixed:
            continue
        if not revision_is_grounded(original, fixed, evidence):
            log("Карточка HERESY снята: правка не опирается на дословный фрагмент базы.")
            log(f"  БЫЛО: {original[:180]}")
            log(f"  СТАЛО: {fixed[:180]}")
            continue
        items.append({
            "original_fragment": original,
            "fixed_fragment": fixed,
            "evidence": evidence,
        })
    if status in {"ALL_OK", "OK", "TRUE"} or not items:
        return {"status": "ALL_OK", "items": []}
    return {"status": "HERESY", "items": items}


def express_audit(
    draft_text: str,
    model: str = "",
    mcp_id: str = "mcp/sqlite-rag",
    setting: str = "",
    series: str = "",
) -> dict:
    """Один проход по ключевым фактам. temp=0.1, без памяти чата."""
    system_prompt = (
        "Ты — Архивариус-фактчекер."
        f"{_setting_hint(setting)}{_series_hint(series)}\n"
        "База знаний доступна через search_knowledge_base. Сделай несколько отдельных точечных поисков "
        "по именам, месту, оружию, фракциям и эпохе. Не ищи общими фразами и не ищи каждый эпитет.\n"
        "ЖЕЛЕЗНОЕ ПРАВИЛО: ты не имеешь права придумывать новые названия эпох, имена, оружие или термины. "
        "Любая правка в fixed_fragment опирается ТОЛЬКО на дословные факты из чанков search_knowledge_base. "
        "Если в чанке нет готовой замены — не выдумывай её и не ставь HERESY.\n"
        "Художественные синонимы, эпитеты и поэтические названия — НЕ ошибка. "
        "«Солнечная война» как поэтическое имя Ереси Хоруса — это не HERESY. "
        "Не заменяй образный синоним на «официальное» имя события.\n"
        "HERESY ставь ТОЛЬКО при реальной фактической ошибке, которую прямо опровергает цитата чанка: "
        "неверный участник битвы, неверная эпоха, выдуманное имя или выдуманное оружие.\n"
        "evidence — название источника и дословная цитата из чанка, без пересказа из памяти модели.\n"
        "fixed_fragment — тот же кусок черновика, где неверный факт заменён словами, "
        "которые ДОСЛОВНО есть в этой цитате. Без английских скобок и новых терминов от себя.\n"
        "Если противоречий нет, верни {\"status\":\"ALL_OK\",\"items\":[]}.\n"
        "Если есть, верни СТРОГО JSON без markdown:\n"
        "{\n"
        '  "status": "HERESY",\n'
        '  "items": [{\n'
        '    "original_fragment": "дословный фрагмент черновика",\n'
        '    "fixed_fragment": "тот же фрагмент, исправленный только словами из цитаты",\n'
        '    "evidence": "название книги и дословная цитата из чанка"\n'
        "  }]\n"
        "}\n"
        "original_fragment копируй из черновика дословно, чтобы его можно было заменить."
    )
    raw = call_lm_mcp(
        prompt=f"Проверь черновик закадра одним проходом:\n\n{draft_text}",
        system_prompt=system_prompt,
        model=model,
        temperature=0.1,
        use_mcp=True,
        mcp_id=mcp_id,
        prefer_json=True,
    )
    return normalize_audit_report(extract_json(raw))


def _replace_fragment(text: str, original: str, fixed: str) -> tuple[str, bool]:
    if original and original in text:
        return text.replace(original, fixed, 1), True
    parts = [part for part in re.split(r"\s+", original.strip()) if part]
    if not parts:
        return text, False
    pattern = r"\s+".join(re.escape(part) for part in parts)
    match = re.search(pattern, text)
    if not match:
        return text, False
    return text[:match.start()] + fixed + text[match.end():], True


def apply_heresy_fixes(
    draft_text: str,
    items: list[dict],
    model: str = "",
    setting: str = "",
    series: str = "",
) -> str:
    """Меняет только найденные фрагменты. Второй вызов модели — если цитата не совпала."""
    text = draft_text
    missed = []
    for item in items:
        updated, ok = _replace_fragment(
            text,
            item.get("original_fragment", ""),
            item.get("fixed_fragment", ""),
        )
        if ok:
            text = updated
            log(f"Заменён фрагмент: {item.get('original_fragment', '')[:120]}")
        else:
            missed.append(item)
            log(f"Фрагмент не найден дословно, отдан точечной правке: {item.get('original_fragment', '')[:120]}")
    if not missed:
        return text
    system_prompt = (
        "Ты — Архивариус-фактчекер."
        f"{_setting_hint(setting)}{_series_hint(series)} "
        "Перед тобой один фрагмент закадра, не весь сценарий. "
        "Замени в нём только перечисленную ошибку. "
        "Не добавляй имён, эпох и терминов, которых нет в цитате evidence. "
        "Художественные синонимы оставь как в исходнике. "
        "Остальные фразы фрагмента не трогай. "
        "Не добавляй ремарки, музыку, английские скобки и пояснения. "
        "Верни только этот фрагмент целиком, без предисловия."
    )
    for item in missed:
        needle = item.get("original_fragment") or item.get("fixed_fragment") or ""
        span = _best_audit_span(text, needle)
        if span is None:
            log("Правку некуда вставить, этот кусок оставлен как в черновике.")
            continue
        start, end = span
        excerpt = text[start:end]
        rewritten = call_lm_mcp(
            prompt=(
                f"ФРАГМЕНТ:\n{excerpt}\n\n"
                "ЗАМЕНИТЬ ТОЛЬКО ЭТО:\n"
                f"{json.dumps([item], ensure_ascii=False, indent=2)}"
            ),
            system_prompt=system_prompt,
            model=model,
            temperature=0.1,
            use_mcp=False,
        )
        cleaned = strip_model_wrapping(rewritten)
        if not cleaned or cleaned.strip() == excerpt.strip():
            log("Точечная правка не изменила фрагмент.")
            continue
        text = text[:start] + cleaned.strip() + text[end:]
        log("Фрагмент заменён точечной правкой, остальной текст не отправлялся модели.")
    return text


def _best_audit_span(text: str, needle: str) -> tuple[int, int] | None:
    """Кусок аудита, в котором больше всего слов из несовпавшей цитаты."""
    needle_tokens = _content_prefixes(needle)
    if not needle_tokens:
        return None
    best = None
    best_score = 0
    for start, end in audit_chunk_spans(text):
        score = len(needle_tokens & _content_prefixes(text[start:end]))
        if score > best_score:
            best_score = score
            best = (start, end)
    minimum = 1 if len(needle_tokens) <= 2 else 2
    if best_score < minimum:
        return None
    return best


def run_audit(
    draft_path: str = "output/draft.md",
    report_path: str = "output/audit_report.json",
    canon_path: str = "output/canon_script.md",
    model: str = "",
    mcp_id: str = "mcp/sqlite-rag",
    setting: str = "",
    series: str = "",
):
    draft_text = Path(draft_path).read_text(encoding="utf-8")
    report = audit_claims(
        draft_text,
        model=model,
        mcp_id=mcp_id,
        setting=setting,
        series=series,
    )
    report_file = Path(report_path)
    report_file.parent.mkdir(parents=True, exist_ok=True)
    report_file.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    canon_file = Path(canon_path)
    if canon_file.is_file():
        canon_file.unlink()
        log("Прежний canon_script.md снят: он запишется заново после подтверждения.")
    if report["status"] != "HERESY":
        log("[3/3] Противоречий нет. На вкладке «Аудит» нажми «Принять текст как канон».")
        return

    log(f"[3/3] HERESY: карточек {len(report['items'])}. Канон ещё не изменён.")
    for index, item in enumerate(report["items"], 1):
        log(f"[{index}] БЫЛО: {item['original_fragment']}")
        log(f"    СТАЛО: {item['fixed_fragment']}")
        log(f"    ИСТОЧНИК: {item['evidence']}")
    log("На вкладке «Аудит» нажми «Подтвердить изменения», чтобы записать правки в канон.")


def confirm_canon(
    draft_path: str = "output/draft.md",
    report_path: str = "output/audit_report.json",
    canon_path: str = "output/canon_script.md",
    model: str = "",
    setting: str = "",
    series: str = "",
):
    """Записать канон только после явного подтверждения карточек аудита."""
    draft_text = Path(draft_path).read_text(encoding="utf-8")
    report_file = Path(report_path)
    if not report_file.is_file():
        raise FileNotFoundError(f"Нет отчёта аудита: {report_file}")
    report = json.loads(report_file.read_text(encoding="utf-8"))
    if not isinstance(report, dict):
        raise ValueError("Отчёт аудита повреждён.")
    canon_file = Path(canon_path)
    canon_file.parent.mkdir(parents=True, exist_ok=True)
    items = report.get("items") if isinstance(report.get("items"), list) else []
    if report.get("status") != "HERESY" or not items:
        canon_file.write_text(finalize_canon_text(draft_text), encoding="utf-8")
        log("Подтверждено: черновик записан в canon_script.md без правок.")
        return
    log(f"Подтверждено карточек: {len(items)}. Записываю правки в канон...")
    for index, item in enumerate(items, 1):
        if not isinstance(item, dict):
            continue
        log(f"[{index}] БЫЛО: {item.get('original_fragment', '')}")
        log(f"    СТАЛО: {item.get('fixed_fragment', '')}")
    canon_text = apply_heresy_fixes(
        draft_text,
        [item for item in items if isinstance(item, dict)],
        model=model,
        setting=setting,
        series=series,
    )
    canon_file.write_text(finalize_canon_text(canon_text), encoding="utf-8")
    log("Изменения подтверждены: canon_script.md записан.")


def main():
    configure_stdio()
    parser = argparse.ArgumentParser(description="Аудит сценария по базе знаний (MCP)")
    parser.add_argument("--draft", default="output/draft.md")
    parser.add_argument("--report", default="output/audit_report.json")
    parser.add_argument("--canon", default="output/canon_script.md")
    parser.add_argument("--model", default="")
    parser.add_argument("--mcp", default="mcp/sqlite-rag")
    parser.add_argument("--setting", default="")
    parser.add_argument("--series", default="")
    parser.add_argument("--api-key", default="")
    parser.add_argument("--confirm", action="store_true")
    args = parser.parse_args()
    set_api_key(args.api_key)
    if args.confirm:
        confirm_canon(
            args.draft,
            args.report,
            args.canon,
            args.model,
            args.setting,
            args.series,
        )
        return
    run_audit(
        args.draft,
        args.report,
        args.canon,
        args.model,
        args.mcp,
        args.setting,
        args.series,
    )


if __name__ == "__main__":
    main()
