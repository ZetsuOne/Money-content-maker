"""Режиссёрская раскадровка каноничного сценария в видеопромпты."""

import argparse
import json
import re
import urllib.error
import urllib.request
from pathlib import Path

from check_lore import (
    _series_hint,
    _setting_hint,
    auth_headers,
    catalog_from_models_payload,
    call_lm_mcp,
    configure_stdio,
    extract_json,
    log,
    set_api_key,
)

LM_MODELS_URLS = (
    "http://localhost:1234/v1/models",
    "http://localhost:1234/api/v1/models",
)
MODELS_TIMEOUT_SEC = 15
WORDS_PER_SECOND = 2.3
_auto_model_cache = ""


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

    catalogs = []
    errors = []
    for url in LM_MODELS_URLS:
        req = urllib.request.Request(url, headers=auth_headers(), method="GET")
        try:
            with urllib.request.urlopen(req, timeout=MODELS_TIMEOUT_SEC) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            if not isinstance(payload, dict):
                raise RuntimeError("ответ не объект")
            catalogs.append(catalog_from_models_payload(payload))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            errors.append(f"{url}: HTTP {exc.code}: {detail[:300]}")
        except Exception as exc:
            errors.append(f"{url}: {exc}")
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


def parse_shot_duration(raw: str) -> tuple[int, int, int]:
    """Разобрать длительность шота.

    Возвращает (min_sec, max_sec, target_sec).
    «5-10» -> (5, 10, 7), «12» -> (12, 12, 12).
    """
    text = (raw or "").strip()
    if not text:
        return 5, 10, 7
    text = re.sub(r"\s+", "", text)
    text = re.sub(r"(секунд|сек|sec|s)$", "", text, flags=re.IGNORECASE)

    range_match = re.fullmatch(r"(\d+)[\-–—](\d+)", text)
    if range_match:
        lo, hi = int(range_match.group(1)), int(range_match.group(2))
        if lo > hi:
            lo, hi = hi, lo
        lo = max(1, lo)
        hi = max(lo, hi)
        target = max(lo, min(hi, (lo + hi) // 2))
        return lo, hi, target

    num_match = re.fullmatch(r"(\d+)", text)
    if num_match:
        seconds = max(1, int(num_match.group(1)))
        return seconds, seconds, seconds

    raise ValueError(
        f"Некорректная длительность сцены: {raw!r}. Ожидается число секунд или диапазон вроде 5-10."
    )


def shot_pacing(lo: int, hi: int) -> str:
    """short: клипы до 20 сек; long: сцены от 60 сек; иначе средний план."""
    if hi <= 20:
        return "short"
    if lo >= 60:
        return "long"
    return "medium"


def estimate_scene_count(text: str, target_sec: int) -> int:
    words = len(re.findall(r"\w+", text, flags=re.UNICODE))
    if not words:
        return 1
    per_scene = max(8, int(round(WORDS_PER_SECOND * max(1, target_sec))))
    return max(1, int(round(words / per_scene)))


_ABBREV_TAIL = re.compile(
    r"(?:т\.\s*д|т\.\s*п|т\.\s*е|т\.\s*к|др|пр|им|см|рис|стр|гг|вв)\.$",
    re.IGNORECASE,
)


def split_sentences(text: str) -> list[str]:
    """Делит закадр только по законченным предложениям: точка, ! и ?.

    Точка с запятой, двоеточие и запятая границу не создают.
    Точка в числе («3.14») и сокращения («т.д.», «т.е.») тоже остаются внутри фразы.
    """
    compact = re.sub(r"\s+", " ", (text or "")).strip()
    if not compact:
        return []
    sentences: list[str] = []
    start = 0
    index = 0
    length = len(compact)
    while index < length:
        char = compact[index]
        if char in ".!?…":
            # «?!», «...» и «…» — один конец, не три.
            if index + 1 < length and compact[index + 1] in ".!?…":
                index += 1
                continue
            if (
                char == "."
                and index > 0
                and compact[index - 1].isdigit()
                and index + 1 < length
                and compact[index + 1].isdigit()
            ):
                index += 1
                continue
            if char == "." and _ABBREV_TAIL.search(compact[start:index + 1]):
                index += 1
                continue
            nxt = index + 1
            if nxt >= length or compact[nxt].isspace():
                piece = compact[start:index + 1].strip()
                if piece:
                    sentences.append(piece)
                while nxt < length and compact[nxt].isspace():
                    nxt += 1
                start = nxt
                index = nxt
                continue
        index += 1
    tail = compact[start:].strip()
    if tail:
        sentences.append(tail)
    return sentences


def group_voiceover(sentences: list[str], target_sec: int) -> list[str]:
    """Собирает шоты из целых предложений. Середину фразы и точку с запятой не режет."""
    if not sentences:
        return []
    budget = max(8, int(round(WORDS_PER_SECOND * max(1, target_sec))))
    groups: list[list[str]] = []
    current: list[str] = []
    count = 0
    for sentence in sentences:
        words = max(1, len(re.findall(r"\w+", sentence, flags=re.UNICODE)))
        if current and count + words > int(budget * 1.35):
            groups.append(current)
            current = [sentence]
            count = words
        else:
            current.append(sentence)
            count += words
    if current:
        groups.append(current)
    return [" ".join(group) for group in groups]


_STYLE_TAIL_RE = re.compile(r"\s*Visual style reference\s*:.*$", re.IGNORECASE)


def polish_video_prompt(text: str) -> str:
    """Оставляет описание кадра. Название сеттинга и служебный хвост стиля убирает."""
    cleaned = (text or "").replace("\r", " ").replace("\n", " ")
    cleaned = _STYLE_TAIL_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\s*\+\s*", ". ", cleaned)
    cleaned = re.sub(r"[А-Яа-яЁё]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    cleaned = re.sub(r"\.\s*\.", ".", cleaned)
    cleaned = re.sub(r"\s+([,.;:!?])", r"\1", cleaned)
    cleaned = re.sub(r"\(\s*\)", "", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" ,;")
    return cleaned.strip()


def build_director_prompt(
    lo: int,
    hi: int,
    target: int,
    setting: str = "",
    scene_count: int = 1,
) -> str:
    setting = (setting or "").strip()
    setting_hint = (
        f" Сеттинг «{setting}» нужен только чтобы понять, какие материалы и силуэты видны в кадре. "
        "Название сеттинга, франшизы и студии в video_prompt_en не пиши."
        if setting
        else ""
    )
    pacing = shot_pacing(lo, hi)
    if pacing == "short":
        rhythm = (
            f"Клип длится {lo}-{hi} секунд (цель ~{target} сек). "
            "Одно действие и одно движение камеры, без склейки разных событий."
        )
    elif pacing == "long":
        step = max(10, target // 3)
        rhythm = (
            f"Клип длится {lo}-{hi} секунд (цель ~{target} сек). "
            "В предложении Action разметь фазы таймкодами от 0 до конца клипа, "
            f"например 0-{step}s, {step}-{step * 2}s, {step * 2}-{target}s."
        )
    else:
        rhythm = (
            f"Клип длится {lo}-{hi} секунд (цель ~{target} сек). "
            "Одно цельное действие с ясным началом и концом."
        )

    return (
        "Ты — Режиссёр раскадровки для text-to-video. Озвучка делается отдельным синтезом речи, "
        "поэтому в кадре никто не говорит и нет субтитров."
        f"{setting_hint}\n"
        f"{rhythm}\n"
        f"Шотов уже нарезано: {scene_count}. voiceover_ru не меняй и не переноси между scene_id.\n"
        "Каждый video_prompt_en — один английский абзац ровно из четырёх предложений, в этом порядке:\n"
        "Camera: крупность, фокусное расстояние и как камера движется от первого кадра к последнему.\n"
        "Location: что видно вокруг — архитектура, материалы, погода, источники света. "
        "Только то, что следует из закадра этого шота и визуального листа. "
        "Не придумывай другой зал, толпу, дождь, балкон или взрыв, если их нет в этой фразе.\n"
        "Characters: кто в кадре, через тело, лицо, одежду, доспех, ткань и оружие. "
        "Имена, титулы, названия фракций и рас писать нельзя. "
        "Если в визуальном листе есть приметы этого человека — используй их. "
        "Если примет нет, опиши только то, что прямо сказано в закадре, и не выдумывай другое лицо.\n"
        "Action: физическое движение тел, ткани, пыли, металла и жидкости за время клипа.\n"
        "Запрещены знак +, списки, переносы строк, русские буквы, скобки с переводом "
        "и фраза Visual style reference. Не дописывай в конец название сеттинга и общие слова про cinematic style.\n"
        "Верни СТРОГО JSON-массив без markdown:\n"
        '[{"scene_id": 1, "video_prompt_en": "Camera: ... Location: ... Characters: ... Action: ..."}]'
    )


def build_visual_sheet(
    canon_text: str,
    model: str,
    mcp_id: str,
    setting: str = "",
    series: str = "",
) -> str:
    """Видимые приметы людей, мест и предметов из базы. В промпт имена не попадают."""
    system_prompt = (
        "Ты собираешь визуальный лист для text-to-video."
        f"{_setting_hint(setting)}{_series_hint(series)} "
        "Найди в тексте имена людей, места и узнаваемые предметы. "
        "На каждого человека, место и предмет сделай отдельный вызов search_knowledge_base. "
        "Пиши по-английски и только то, что видно в кадре: рост и телосложение, лицо, шрамы, "
        "цвет и материал доспеха или одежды, оружие, архитектура, камень, металл, свет. "
        "Без биографии, без титулов вроде имён собственных и без пересказа сюжета. "
        "Если база не описывает внешность, для этого пункта напиши appearance not in sources "
        "и не выдумывай лицо, рост и цвет доспеха. "
        "Короткий список, не сценарий."
    )
    try:
        sheet = call_lm_mcp(
            prompt="Собери визуальный лист по этому закадру:\n\n" + canon_text,
            system_prompt=system_prompt,
            model=model,
            temperature=0.2,
            use_mcp=True,
            mcp_id=mcp_id or "mcp/sqlite-rag",
        )
    except Exception as exc:
        log(f"Визуальный лист пропущен: {exc}")
        return ""
    sheet = (sheet or "").strip()
    if len(sheet) > 4000:
        sheet = sheet[:4000].rsplit(" ", 1)[0]
    return sheet


def _chunks(items: list, size: int) -> list[list]:
    return [items[index:index + size] for index in range(0, len(items), size)]


def _prompts_from_response(raw: str) -> dict[int, str]:
    data = extract_json(raw)
    if isinstance(data, dict):
        for key in ("scenes", "shots", "items", "prompts"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
    found: dict[int, str] = {}
    if not isinstance(data, list):
        return found
    for fallback_id, scene in enumerate(data, 1):
        if not isinstance(scene, dict):
            continue
        try:
            scene_id = int(scene.get("scene_id", fallback_id))
        except (TypeError, ValueError):
            scene_id = fallback_id
        prompt = str(scene.get("video_prompt_en") or scene.get("prompt") or "").strip()
        if prompt:
            found[scene_id] = prompt
    return found


def generate_prompts(
    canon_text: str,
    shot_duration: str,
    model: str = "",
    setting: str = "",
    visual_sheet: str = "",
) -> list[dict]:
    lo, hi, target = parse_shot_duration(shot_duration)
    sentences = split_sentences(canon_text)
    voice_tracks = group_voiceover(sentences, target)
    if not voice_tracks:
        raise ValueError("В каноничном тексте нет фраз для озвучки.")
    model = resolve_model(model)
    system_prompt = build_director_prompt(
        lo,
        hi,
        target,
        setting=setting,
        scene_count=len(voice_tracks),
    )
    sheet_block = ""
    if visual_sheet.strip():
        sheet_block = (
            "ВИЗУАЛЬНЫЙ ЛИСТ из базы. В промпте используй приметы, но не копируй имена:\n"
            f"{visual_sheet.strip()}\n\n"
        )
    prompts_by_id: dict[int, str] = {}
    batches = _chunks(list(enumerate(voice_tracks, 1)), 4)
    for batch_index, batch in enumerate(batches, 1):
        payload = [{"scene_id": scene_id, "voiceover_ru": voice} for scene_id, voice in batch]
        log(f"Промпты text-to-video, пакет {batch_index}/{len(batches)} ({len(batch)} шотов)...")
        raw = call_lm_mcp(
            prompt=(
                f"Длительность шота: {shot_duration} сек (диапазон {lo}-{hi}, ориентир {target}). "
                "Для каждого scene_id напиши video_prompt_en четырьмя английскими предложениями: "
                "Camera, Location, Characters, Action. "
                "Без имён персонажей, без знака + и без хвоста Visual style reference. "
                "Не переноси события из одного шота в другой.\n\n"
                f"{sheet_block}"
                f"{json.dumps(payload, ensure_ascii=False, indent=2)}"
            ),
            system_prompt=system_prompt,
            model=model,
            temperature=0.4,
            use_mcp=False,
            prefer_json=True,
        )
        prompts_by_id.update(_prompts_from_response(raw))

    scenes = []
    for scene_id, voice in enumerate(voice_tracks, 1):
        words = len(re.findall(r"\w+", voice, flags=re.UNICODE))
        duration = int(round(words / WORDS_PER_SECOND)) if words else target
        duration = max(lo, min(hi, duration))
        prompt_en = polish_video_prompt(prompts_by_id.get(scene_id, ""))
        if not prompt_en:
            log(f"Шот {scene_id}: модель не вернула видеопромпт.")
        scenes.append({
            "scene_id": scene_id,
            "duration_sec": duration,
            "voiceover_ru": voice,
            "video_prompt_en": prompt_en,
        })
    return scenes


def format_prompts_txt(scenes: list[dict]) -> str:
    blocks = []
    for scene in scenes:
        blocks.append(
            f"=== SCENE {scene['scene_id']} | {scene['duration_sec']}s ===\n"
            f"VO (RU):\n{scene['voiceover_ru']}\n\n"
            f"VIDEO PROMPT (EN):\n{scene['video_prompt_en']}\n"
        )
    return "\n".join(blocks)


def format_clean_prompts(scenes: list[dict]) -> str:
    blocks = [scene["video_prompt_en"].strip() for scene in scenes if scene.get("video_prompt_en", "").strip()]
    return ("\n\n".join(blocks) + "\n") if blocks else ""


def format_voiceover(scenes: list[dict]) -> str:
    blocks = [scene["voiceover_ru"].strip() for scene in scenes if scene.get("voiceover_ru", "").strip()]
    return ("\n\n".join(blocks) + "\n") if blocks else ""


def run_prompts(
    canon_path: str = "output/canon_script.md",
    json_path: str = "output/video_prompts.json",
    txt_path: str = "output/video_prompts.txt",
    clean_path: str = "",
    voice_path: str = "",
    model: str = "",
    shot_duration: str = "5-10",
    setting: str = "",
    mcp_id: str = "",
    series: str = "",
):
    canon_text = Path(canon_path).read_text(encoding="utf-8")
    lo, hi, target = parse_shot_duration(shot_duration)
    pacing = shot_pacing(lo, hi)
    mode = {
        "short": "короткие динамичные шоты",
        "long": "крупные сцены с таймкодами",
        "medium": "сцены средней длины",
    }[pacing]
    count = estimate_scene_count(canon_text, target)
    log("[1/3] Визуальный лист: внешность и места из базы, без имён в кадре...")
    visual_sheet = build_visual_sheet(
        canon_text,
        model=model,
        mcp_id=mcp_id or "mcp/sqlite-rag",
        setting=setting,
        series=series,
    )
    if visual_sheet:
        log("Визуальный лист собран.")
    else:
        log("Визуальный лист пуст: приметы возьмутся только из закадра.")
    log(f"[2/3] Раскадровка ({mode}, {lo}-{hi} сек, ориентир {target}, около {count} шт.)...")
    scenes = generate_prompts(
        canon_text,
        shot_duration=shot_duration,
        model=model,
        setting=setting,
        visual_sheet=visual_sheet,
    )
    log(f"Сцен/шотов: {len(scenes)}")

    out_json = Path(json_path)
    out_txt = Path(txt_path)
    out_clean = Path(clean_path) if clean_path else out_txt.with_name("clean_prompts_en.txt")
    out_voice = Path(voice_path) if voice_path else out_txt.with_name("voiceover_ru.txt")
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(scenes, ensure_ascii=False, indent=2), encoding="utf-8")
    out_txt.write_text(format_prompts_txt(scenes), encoding="utf-8")
    out_clean.write_text(format_clean_prompts(scenes), encoding="utf-8")
    out_voice.write_text(format_voiceover(scenes), encoding="utf-8")
    log(f"[3/3] Сохранено: {out_json.name}, {out_txt.name}, {out_clean.name}, {out_voice.name}")
    log("Раскадровка завершена.")


def main():
    configure_stdio()
    parser = argparse.ArgumentParser(description="Режиссёрская раскадровка → видеопромпты")
    parser.add_argument("--canon", default="output/canon_script.md")
    parser.add_argument("--json-out", default="output/video_prompts.json")
    parser.add_argument("--txt-out", default="output/video_prompts.txt")
    parser.add_argument("--clean-en", default="")
    parser.add_argument("--voiceover", default="")
    parser.add_argument("--model", default="")
    parser.add_argument("--shot-duration", default="5-10")
    parser.add_argument("--setting", default="")
    parser.add_argument("--mcp", default="mcp/sqlite-rag")
    parser.add_argument("--series", default="")
    parser.add_argument("--api-key", default="")
    args = parser.parse_args()
    set_api_key(args.api_key)
    run_prompts(
        canon_path=args.canon,
        json_path=args.json_out,
        txt_path=args.txt_out,
        clean_path=args.clean_en,
        voice_path=args.voiceover,
        model=args.model,
        shot_duration=args.shot_duration,
        setting=args.setting,
        mcp_id=args.mcp,
        series=args.series,
    )


if __name__ == "__main__":
    main()
