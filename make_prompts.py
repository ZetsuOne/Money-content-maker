import argparse
import json
import re
import urllib.request
from pathlib import Path

# Переиспользуем вызов LM Studio из check_lore (общий фоллбэк output/choices)
from check_lore import call_lm_mcp, extract_json

OUTPUT_DIR = Path("output")


def parse_shot_duration(raw: str) -> tuple[int, int, int]:
    """
    Разобрать пресет длительности сцены.
    Возвращает (min_sec, max_sec, target_sec).
    Примеры: '5-8' -> (5, 8, 6); '300' -> (300, 300, 300).
    """
    text = (raw or "").strip().replace(" ", "")
    if not text:
        return 5, 8, 6

    range_match = re.fullmatch(r"(\d+)\s*[-–—]\s*(\d+)", text)
    if range_match:
        lo, hi = int(range_match.group(1)), int(range_match.group(2))
        if lo > hi:
            lo, hi = hi, lo
        target = max(1, (lo + hi) // 2)
        return lo, hi, target

    num_match = re.fullmatch(r"(\d+)", text)
    if num_match:
        n = max(1, int(num_match.group(1)))
        return n, n, n

    raise ValueError(f"Некорректная длительность сцены: {raw!r}. Ожидается число или диапазон вроде 5-8.")


def build_director_prompt(lo: int, hi: int, target: int, setting: str = "") -> str:
    setting_hint = f" Сеттинг/вселенная (контекст сюжета): {setting}." if setting else ""
    is_short = hi <= 12
    is_long = lo >= 60

    if is_short:
        pacing = (
            f"Длительность КАЖДОГО шота: {lo}-{hi} секунд (цель ~{target} сек). "
            "Разбей сценарий на МНОГО коротких динамичных шотов. "
            "Каждый шот — одно чёткое действие/ракурс. Не объединяй разные действия."
        )
    elif is_long:
        pacing = (
            f"Длительность КАЖДОЙ сцены: {lo}-{hi} секунд (цель ~{target} сек). "
            "Объедини сюжет в КРУПНЫЕ последовательные сцены. "
            "Внутри video_prompt_en укажи внутренние таймкоды этапов "
            f"(например 0-{max(10, target // 3)}s / {max(10, target // 3)}-{max(20, 2 * target // 3)}s / ...), "
            "описывая развитие действия внутри длинной сцены."
        )
    else:
        pacing = (
            f"Длительность КАЖДОЙ сцены: {lo}-{hi} секунд (цель ~{target} сек). "
            "Дели сценарий на сцены среднего размера с ясным началом и концом действия."
        )

    return (
        "Ты — Режиссёр визуальной раскадровки для генерации видео (Wan / LTX и аналоги)."
        f"{setting_hint}\n"
        f"{pacing}\n"
        "Правила видеопромптов:\n"
        "1) Любые лорные имена, титулы и термины ПЕРЕВОДИ в физически наблюдаемое: "
        "материалы, силуэты доспехов/одежды, пропорции, свет, погода, движение камеры. "
        "Не оставляй необъяснённых имён вселенных в английском промпте "
        "(вместо имени — визуальный дескриптор: например 'towering warrior in scarred ceramic plate armour').\n"
        "2) Формула КАЖДОГО video_prompt_en строго:\n"
        "   [Shot & Camera movement] + [Subject & physical motion] + [Environment & lighting]\n"
        "3) voiceover_ru — фрагмент закадрового текста на русском, соответствующий этой сцене "
        "(можно слегка сжать, но сохранить смысл).\n"
        "4) duration_sec — целое число секунд в заданном диапазоне.\n"
        "5) Верни СТРОГО JSON-массив объектов без markdown:\n"
        '[{"scene_id": 1, "duration_sec": N, "voiceover_ru": "...", "video_prompt_en": "..."}]'
    )


def generate_prompts(
    canon_text: str,
    shot_duration: str,
    model: str = "",
    setting: str = "",
) -> list[dict]:
    lo, hi, target = parse_shot_duration(shot_duration)
    system_prompt = build_director_prompt(lo, hi, target, setting=setting)
    raw = call_lm_mcp(
        prompt=(
            f"Целевая длительность одной сцены/шота: {shot_duration} "
            f"(диапазон {lo}-{hi} сек, ориентир {target} сек).\n\n"
            f"КАНОНИЧНЫЙ СЦЕНАРИЙ:\n{canon_text}"
        ),
        system_prompt=system_prompt,
        model=model,
        temperature=0.45,
        use_mcp=False,
    )
    scenes = extract_json(raw)
    if not isinstance(scenes, list):
        raise ValueError("Ожидался JSON-массив сцен.")

    normalized = []
    for i, scene in enumerate(scenes, 1):
        if not isinstance(scene, dict):
            continue
        try:
            duration = int(scene.get("duration_sec", target))
        except (TypeError, ValueError):
            duration = target
        duration = max(lo, min(hi, duration))
        normalized.append({
            "scene_id": int(scene.get("scene_id", i)),
            "duration_sec": duration,
            "voiceover_ru": str(scene.get("voiceover_ru", "")).strip(),
            "video_prompt_en": str(scene.get("video_prompt_en", "")).strip(),
        })
    if not normalized:
        raise ValueError("Модель не вернула ни одной валидной сцены.")
    return normalized


def format_prompts_txt(scenes: list[dict]) -> str:
    blocks = []
    for s in scenes:
        blocks.append(
            f"=== SCENE {s['scene_id']} | {s['duration_sec']}s ===\n"
            f"VO (RU):\n{s['voiceover_ru']}\n\n"
            f"VIDEO PROMPT (EN):\n{s['video_prompt_en']}\n"
        )
    return "\n".join(blocks)


def run_prompts(
    canon_path: str = "output/canon_script.md",
    json_path: str = "output/video_prompts.json",
    txt_path: str = "output/video_prompts.txt",
    model: str = "",
    shot_duration: str = "5-8",
    setting: str = "",
):
    canon_text = Path(canon_path).read_text(encoding="utf-8")
    lo, hi, target = parse_shot_duration(shot_duration)
    mode = "короткие динамичные шоты" if hi <= 12 else (
        "крупные сцены с таймкодами" if lo >= 60 else "сцены средней длины"
    )
    print(f"[1/2] Раскадровка ({mode}, {lo}-{hi} сек, ориентир {target})...")
    scenes = generate_prompts(
        canon_text,
        shot_duration=shot_duration,
        model=model,
        setting=setting,
    )
    print(f"Сцен/шотов: {len(scenes)}")

    out_json = Path(json_path)
    out_txt = Path(txt_path)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(scenes, ensure_ascii=False, indent=2), encoding="utf-8")
    out_txt.write_text(format_prompts_txt(scenes), encoding="utf-8")
    print(f"[2/2] Сохранено: {out_json} и {out_txt}")
    print("Раскадровка завершена.")


def main():
    parser = argparse.ArgumentParser(description="Режиссёрская раскадровка → видеопромпты")
    parser.add_argument("--canon", default="output/canon_script.md")
    parser.add_argument("--json-out", default="output/video_prompts.json")
    parser.add_argument("--txt-out", default="output/video_prompts.txt")
    parser.add_argument("--model", default="")
    parser.add_argument("--shot-duration", default="5-8")
    parser.add_argument("--setting", default="")
    args = parser.parse_args()
    run_prompts(
        canon_path=args.canon,
        json_path=args.json_out,
        txt_path=args.txt_out,
        model=args.model,
        shot_duration=args.shot_duration,
        setting=args.setting,
    )


if __name__ == "__main__":
    main()
