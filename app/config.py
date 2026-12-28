"""Persistent settings and transcript history."""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT_DIR / "web"
MODELS_DIR = ROOT_DIR / "models"
DATA_DIR = ROOT_DIR / ".tinyasr_data"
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

POLISH_PRESETS: dict[str, list[dict[str, Any]]] = {
    "math_graph": [
        {"from": "یال ای", "to": "یال a", "enabled": True, "whole_word": False},
        {"from": "یال بی", "to": "یال b", "enabled": True, "whole_word": False},
        {"from": "به ای وصل", "to": "به a وصل", "enabled": True, "whole_word": False},
        {"from": "به بی وصل", "to": "به b وصل", "enabled": True, "whole_word": False},
    ],
}

DEFAULT_POLISH_RULES: list[dict[str, Any]] = []


def model_exists(model_file: str) -> bool:
    return (MODELS_DIR / f"{model_file}.gz").exists() or (MODELS_DIR / model_file).exists()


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
    theme: str = "light"  # "light" (default), "dark", "system" — independent of pill_style
    pill_style: str = "obsidian"  # "obsidian", "island", "porcelain", "pearl", "frost_island", "titanium"
    mic_device: int | None = None  # None = system default
    auto_paste: bool = True
    restore_clipboard: bool = True
    sound_cues: bool = True
    pill_position: str = "bottom-center"  # bottom-center/left/right, top-center/left/right, custom
    pill_x: int | None = None
    pill_y: int | None = None
    start_with_windows: bool = False
    polish_enabled: bool = False
    polish_rules: list[dict[str, Any]] = field(
        default_factory=lambda: [dict(r) for r in DEFAULT_POLISH_RULES]
    )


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


def append_history(text: str, model_file: str, lang: str) -> list[dict[str, Any]]:
    cleaned = text.strip()
    if not cleaned:
        return load_history()
    items = load_history()
    items.insert(
        0,
        {
            "text": cleaned,
            "model": model_file,
            "lang": lang,
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        },
    )
    items = items[:MAX_HISTORY]
    ensure_data_dir()
    tmp = HISTORY_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, HISTORY_FILE)
    return items


def clear_history() -> None:
    ensure_data_dir()
    HISTORY_FILE.write_text("[]", encoding="utf-8")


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
            out = re.sub(pattern, dst, out)
        else:
            out = out.replace(src, dst)
    return out
