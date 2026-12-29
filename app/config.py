"""Persistent settings and transcript history."""

from __future__ import annotations

import json
import os
import re
import sys
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

if getattr(sys, "frozen", False):
    ROOT_DIR = Path(sys.executable).resolve().parent
    DATA_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "SpeakDrop"
    MODELS_DIR = DATA_DIR / "models"
else:
    ROOT_DIR = Path(__file__).resolve().parent.parent
    DATA_DIR = ROOT_DIR / ".tinyasr_data"
    MODELS_DIR = ROOT_DIR / "models"

WEB_DIR = ROOT_DIR / "web"

REQUIRED_HELPER_FILES: tuple[str, ...] = (
    "silero_vad.onnx.gz",
    "tinypar.tpar.gz",
    "tinylid.bin.gz",
)
SETTINGS_FILE = DATA_DIR / "settings.json"
HISTORY_FILE = DATA_DIR / "history.json"

MAX_HISTORY = 50

AVAILABLE_MODELS: list[dict[str, Any]] = [
    {
        "id": "en-fa",
        "file": "en-fa.tzf",
        "langs": ["fa", "en"],
        "default_lang": "fa",
        "size_mb": 28.7,
        "label_key": "model_en_fa",
    },
    {
        "id": "fa",
        "file": "fa.tzf",
        "langs": ["fa"],
        "default_lang": "fa",
        "size_mb": 34.2,
        "label_key": "model_fa",
    },
    {
        "id": "en-ru-uk",
        "file": "en-ru-uk.tzf",
        "langs": ["en", "ru", "uk"],
        "default_lang": "en",
        "size_mb": 33.4,
        "label_key": "model_en_ru_uk",
    },
]

DEFAULT_POLISH_RULES: list[dict[str, Any]] = []


def model_exists(model_file: str) -> bool:
    for base in (MODELS_DIR, ROOT_DIR / "models"):
        if (base / f"{model_file}.gz").exists() or (base / model_file).exists():
            return True
    return False


def helper_file_exists(filename: str) -> bool:
    for base in (MODELS_DIR, ROOT_DIR / "models"):
        if (base / filename).exists():
            return True
    return False


def find_model(model_file: str) -> dict[str, Any]:
    for m in AVAILABLE_MODELS:
        if m["file"] == model_file:
            return m
    return AVAILABLE_MODELS[0]


@dataclass
class Settings:
    hotkey: str = "ctrl+space"
    recording_mode: str = "hold"  # "hold" (Hold-to-Talk) or "toggle"
    model_file: str = "en-fa.tzf"
    lang: str = "fa"
    ui_lang: str = "fa"  # "en", "fa", "ru", "de", "ar"
    ui_mode: str = "simple"  # "simple" (jargon-free) or "advanced" (full power controls)
    onboarding_done: bool = False
    theme: str = "light"  # "light" (default), "dark", "system" — independent of pill_style
    pill_style: str = "obsidian"  # "obsidian", "island", "porcelain", "pearl", "frost_island", "titanium"
    pill_motion: str = "bloom"  # "bloom", "aurora", "eq", "prism", "morph"
    pill_transition: str = "droplet"  # "silk", "droplet", "shutter", "carry", "focus"
    pill_edge_attach: bool = False  # True = living droplet fused flush to monitor edge
    pill_respect_taskbar: bool = True  # True = use availableGeometry (all taskbar sides)
    mic_device: int | None = None  # None = system default
    auto_paste: bool = True
    restore_clipboard: bool = True
    sound_cues: bool = False  # OFF by default (quiet, minimal)
    sound_pack: str = "wood"  # "wood" | "bubble" | "glass"
    sound_volume: int = 45  # 0 .. 100
    pill_position: str = "bottom-center"  # top/middle/bottom + left/center/right, custom
    pill_x: int | None = None
    pill_y: int | None = None
    start_with_windows: bool = False
    polish_enabled: bool = False
    polish_rules: list[dict[str, Any]] = field(
        default_factory=lambda: [dict(r) for r in DEFAULT_POLISH_RULES]
    )
    # Optional on-device translation (TinyTranslate, Apache-2.0) — OFF by default.
    translate_dictation: bool = False
    translate_src: str = "fa"
    translate_tgt: str = "en"
    translate_formality: int = 0  # 0=auto, 2=informal, 4=formal, 8=plural


def ensure_data_dir() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def load_settings() -> Settings:
    ensure_data_dir()
    if not SETTINGS_FILE.exists():
        s = Settings()
        save_settings(s)
        return s
    try:
        raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        valid = {k: v for k, v in raw.items() if k in Settings.__dataclass_fields__}
        return Settings(**valid)
    except Exception:
        return Settings()


def save_settings(settings: Settings) -> None:
    ensure_data_dir()
    tmp = SETTINGS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(settings), ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, SETTINGS_FILE)


def load_history() -> list[dict[str, Any]]:
    ensure_data_dir()
    if not HISTORY_FILE.exists():
        return []
    try:
        data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_history(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ensure_data_dir()
    trimmed = items[:MAX_HISTORY]
    tmp = HISTORY_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(trimmed, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, HISTORY_FILE)
    return trimmed


def append_history(
    text: str,
    model_file: str,
    lang: str,
    words: list[dict[str, Any]] | None = None,
    source: str | None = None,
) -> list[dict[str, Any]]:
    cleaned = text.strip()
    if not cleaned:
        return load_history()
    items = load_history()
    entry: dict[str, Any] = {
        "id": uuid.uuid4().hex[:12],
        "text": cleaned,
        "model": model_file,
        "lang": lang,
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    if source:
        entry["source"] = source
    if words:
        entry["words"] = words
    items.insert(0, entry)
    return _save_history(items)


def delete_history_item(index: int, item_id: str | None = None) -> list[dict[str, Any]]:
    items = load_history()
    if item_id:
        filtered = [it for it in items if it.get("id") != item_id]
        if len(filtered) != len(items):
            return _save_history(filtered)
    if 0 <= index < len(items):
        items.pop(index)
        return _save_history(items)
    return items


def clear_history() -> None:
    ensure_data_dir()
    HISTORY_FILE.write_text("[]", encoding="utf-8")


def reset_app_data() -> Settings:
    """Delete saved settings and history while keeping downloaded models and catalog cache."""
    ensure_data_dir()
    for path in (SETTINGS_FILE, HISTORY_FILE):
        try:
            if path.exists():
                path.unlink()
        except OSError:
            pass
    clear_history()
    fresh = Settings()
    save_settings(fresh)
    return fresh


def _srt_time(seconds: float) -> str:
    ms = max(0, int(round(seconds * 1000.0)))
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def format_txt(items: list[dict[str, Any]]) -> str:
    blocks: list[str] = []
    for it in items:
        txt = str(it.get("text", "")).strip()
        if not txt:
            continue
        blocks.append(txt)
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def _vtt_time(seconds: float) -> str:
    ms = max(0, int(round(seconds * 1000.0)))
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def group_word_segments(
    words: list[dict[str, Any]] | None,
    text: str = "",
    max_chars: int = 48,
    max_dur: float = 5.5,
) -> list[dict[str, Any]]:
    """Group word timestamps into readable, monotonic subtitle/viewer segments."""
    if not words:
        cleaned = text.strip()
        if not cleaned:
            return []
        dur = max(2.0, min(12.0, len(cleaned.split()) * 0.45))
        return [{"start": 0.0, "end": dur, "text": cleaned}]

    cues: list[dict[str, Any]] = []
    cur_words: list[str] = []
    cur_start: float | None = None
    cur_end: float = 0.0
    prev_cue_end: float = 0.0

    for w in words:
        wt = str(w.get("text", ""))
        if not wt or wt in ("\n", "\n\n"):
            if cur_words and cur_start is not None:
                st = max(cur_start, prev_cue_end)
                en = max(cur_end, st + 0.4)
                cues.append({"start": st, "end": en, "text": " ".join(cur_words).strip()})
                prev_cue_end = en
                cur_words, cur_start = [], None
            continue
        raw_s = w.get("start")
        raw_e = w.get("end")
        ws = max(0.0, float(raw_s)) if isinstance(raw_s, (int, float)) else cur_end
        we = max(ws + 0.1, float(raw_e)) if isinstance(raw_e, (int, float)) else ws + 0.25
        if cur_start is None:
            cur_start = max(ws, prev_cue_end)
        if bool(w.get("join")) and cur_words:
            cur_words[-1] += wt
        else:
            cur_words.append(wt)
        cur_end = max(cur_end, we, cur_start + 0.1)

        joined = " ".join(cur_words)
        if len(joined) >= max_chars or (cur_end - cur_start) >= max_dur or wt.endswith((".", "!", "?", "؟")):
            st = max(cur_start, prev_cue_end)
            en = max(cur_end, st + 0.4)
            cues.append({"start": st, "end": en, "text": joined.strip()})
            prev_cue_end = en
            cur_words, cur_start = [], None

    if cur_words and cur_start is not None:
        st = max(cur_start, prev_cue_end)
        en = max(cur_end, st + 0.4)
        cues.append({"start": st, "end": en, "text": " ".join(cur_words).strip()})
    return cues


def format_srt(entry: dict[str, Any], max_chars: int = 48, max_dur: float = 5.5) -> str:
    """Format a history entry or job into valid UTF-8 SRT subtitles."""
    segs = entry.get("segments") or group_word_segments(
        entry.get("words") or [], str(entry.get("text", "")), max_chars, max_dur
    )
    lines = [
        f"{idx}\n{_srt_time(seg['start'])} --> {_srt_time(seg['end'])}\n{seg['text']}"
        for idx, seg in enumerate(segs, start=1)
    ]
    return "\n\n".join(lines) + ("\n" if lines else "")


def format_vtt(entry: dict[str, Any], max_chars: int = 48, max_dur: float = 5.5) -> str:
    """Format a history entry or job into valid UTF-8 WebVTT subtitles."""
    segs = entry.get("segments") or group_word_segments(
        entry.get("words") or [], str(entry.get("text", "")), max_chars, max_dur
    )
    if not segs:
        return ""
    body = [f"{_vtt_time(seg['start'])} --> {_vtt_time(seg['end'])}\n{seg['text']}" for seg in segs]
    return "WEBVTT\n\n" + "\n\n".join(body) + "\n"


def apply_text_polish(text: str, settings: Settings) -> str:
    if not settings.polish_enabled or not text:
        return text
    rules = [
        r
        for r in settings.polish_rules
        if r.get("enabled", True) and str(r.get("from", "")).strip()
    ]
    # Apply longer phrases first so specific rules win over shorter overlaps.
    rules.sort(key=lambda r: len(str(r["from"])), reverse=True)
    out = text
    for rule in rules:
        src = str(rule["from"])
        dst = str(rule.get("to", ""))
        if rule.get("whole_word", False):
            pattern = rf"(?<![\w\u200c]){re.escape(src)}(?![\w\u200c])"
            # Use lambda so backslashes like \1 in replacement text never trigger re.error.
            out = re.sub(pattern, lambda _m, rep=dst: rep, out)
        else:
            out = out.replace(src, dst)
    return out
