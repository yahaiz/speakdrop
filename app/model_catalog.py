"""Dynamic remote model catalog synced from dkaraush/tinyasr with offline JSON caching."""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Signal

from app.config import AVAILABLE_MODELS, DATA_DIR, ensure_data_dir

CATALOG_API = "https://api.github.com/repos/dkaraush/tinyasr/contents/models"
CATALOG_CACHE_FILE = DATA_DIR / "model_catalog.json"
CACHE_TTL_SECONDS = 24 * 3600

LANG_NAMES: dict[str, str] = {
    "af": "Afrikaans", "am": "Amharic", "ar": "Arabic", "as": "Assamese",
    "az": "Azerbaijani", "ba": "Bashkir", "be": "Belarusian", "bg": "Bulgarian",
    "bn": "Bengali", "bs": "Bosnian", "cs": "Czech", "da": "Danish",
    "de": "German", "el": "Greek", "en": "English", "es": "Spanish",
    "et": "Estonian", "fa": "Persian", "fi": "Finnish", "fr": "French",
    "gu": "Gujarati", "he": "Hebrew", "hi": "Hindi", "hr": "Croatian",
    "hu": "Hungarian", "hy": "Armenian", "id": "Indonesian", "is": "Icelandic",
    "it": "Italian", "ja": "Japanese", "ka": "Georgian", "kk": "Kazakh",
    "km": "Khmer", "kn": "Kannada", "ko": "Korean", "ku": "Kurdish",
    "ky": "Kyrgyz", "lo": "Lao", "lt": "Lithuanian", "lv": "Latvian",
    "mk": "Macedonian", "ml": "Malayalam", "mn": "Mongolian", "mr": "Marathi",
    "ms": "Malay", "my": "Burmese", "nl": "Dutch", "no": "Norwegian",
    "or": "Odia", "pa": "Punjabi", "pl": "Polish", "pt": "Portuguese",
    "ro": "Romanian", "ru": "Russian", "si": "Sinhala", "sk": "Slovak",
    "sl": "Slovenian", "sq": "Albanian", "sr": "Serbian", "sv": "Swedish",
    "ta": "Tamil", "te": "Telugu", "tg": "Tajik", "th": "Thai",
    "tk": "Turkmen", "tr": "Turkish", "tt": "Tatar", "uk": "Ukrainian",
    "ur": "Urdu", "uz": "Uzbek", "vi": "Vietnamese", "yue": "Cantonese",
}


LANG_NAMES_FA: dict[str, str] = {
    "af": "آفریکانس", "am": "آمهری", "ar": "عربی", "as": "آسامی",
    "az": "آذربایجانی", "ba": "باشقیری", "be": "بلاروسی", "bg": "بلغاری",
    "bn": "بنگالی", "bs": "بوسنیایی", "cs": "چکی", "da": "دانمارکی",
    "de": "آلمانی", "el": "یونانی", "en": "انگلیسی", "es": "اسپانیایی",
    "et": "استونیایی", "fa": "فارسی", "fi": "فنلاندی", "fr": "فرانسوی",
    "gu": "گجراتی", "he": "عبری", "hi": "هندی", "hr": "کرواتی",
    "hu": "مجاری", "hy": "ارمنی", "id": "اندونزیایی", "is": "ایسلندی",
    "it": "ایتالیایی", "ja": "ژاپنی", "ka": "گرجی", "kk": "قزاقی",
    "km": "خمری", "kn": "کانادایی", "ko": "کره‌ای", "ku": "کردی",
    "ky": "قرقیزی", "lo": "لائوسی", "lt": "لیتوانیایی", "lv": "لتونیایی",
    "mk": "مقدونی", "ml": "مالایالامی", "mn": "مغولی", "mr": "مراتی",
    "ms": "مالایی", "my": "برمه‌ای", "nl": "هلندی", "no": "نروژی",
    "or": "اودیه", "pa": "پنجابی", "pl": "لهستانی", "pt": "پرتغالی",
    "ro": "رومانیایی", "ru": "روسی", "si": "سینهالی", "sk": "اسلواکی",
    "sl": "اسلوونیایی", "sq": "آلبانیایی", "sr": "صربی", "sv": "سوئدی",
    "ta": "تامیلی", "te": "تلوگو", "tg": "تاجیکی", "th": "تایلندی",
    "tk": "ترکمنی", "tr": "ترکی", "tt": "تاتاری", "uk": "اوکراینی",
    "ur": "اردو", "uz": "ازبکی", "vi": "ویتنامی", "yue": "کانتونی",
}


def format_model_label(langs: list[str], model_id: str, ui_lang: str = "en") -> str:
    """Format every built-in and remote model label with one consistent naming scheme."""
    table = LANG_NAMES_FA if ui_lang == "fa" else LANG_NAMES
    parts = [table.get(c, LANG_NAMES.get(c, c.upper())) for c in langs]
    return f"{' / '.join(parts)} ({model_id})"


def parse_github_models_payload(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Parse GitHub contents API listing into normalized SpeakDrop model descriptors."""
    models: list[dict[str, Any]] = []
    for item in items or []:
        name = str(item.get("name") or "")
        if not name.endswith(".tzf.gz"):
            continue
        model_file = name[: -len(".gz")]  # e.g. "tr-az.tzf"
        model_id = model_file[: -len(".tzf")]  # e.g. "tr-az"
        langs = [part.lower() for part in model_id.split("-") if part]
        if not langs:
            continue
        readable = " / ".join(LANG_NAMES.get(c, c.upper()) for c in langs)
        size_bytes = int(item.get("size") or 0)
        size_mb = round(size_bytes / (1024 * 1024), 1) if size_bytes > 0 else 0.0
        models.append(
            {
                "id": model_id,
                "file": model_file,
                "langs": langs,
                "default_lang": langs[0],
                "size_mb": size_mb,
                "display_label": f"{readable} ({model_id})",
                "remote": True,
            }
        )
    models.sort(key=lambda m: m["id"])
    return models


def load_cached_catalog(cache_file: Path = CATALOG_CACHE_FILE) -> list[dict[str, Any]]:
    if not cache_file.exists():
        return []
    try:
        raw = json.loads(cache_file.read_text(encoding="utf-8"))
        models = raw.get("models") if isinstance(raw, dict) else raw
        return models if isinstance(models, list) else []
    except Exception:
        return []


def cache_is_stale(cache_file: Path = CATALOG_CACHE_FILE, ttl: int = CACHE_TTL_SECONDS) -> bool:
    if not cache_file.exists():
        return True
    try:
        return (time.time() - cache_file.stat().st_mtime) > ttl
    except OSError:
        return True


def save_cached_catalog(models: list[dict[str, Any]], cache_file: Path = CATALOG_CACHE_FILE) -> None:
    ensure_data_dir()
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache_file.with_suffix(".tmp")
    tmp.write_text(
        json.dumps({"updated_at": int(time.time()), "models": models}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    os.replace(tmp, cache_file)


def get_merged_models(cache_file: Path = CATALOG_CACHE_FILE) -> list[dict[str, Any]]:
    """Return built-in featured models first, followed by any remote models from cache."""
    merged: list[dict[str, Any]] = [dict(m) for m in AVAILABLE_MODELS]
    seen = {m["file"] for m in merged}
    for rm in load_cached_catalog(cache_file):
        mf = str(rm.get("file") or "")
        if not mf or mf in seen:
            continue
        seen.add(mf)
        merged.append(dict(rm))
    return merged


def check_model_has_update(model_file: str, models_dirs: list[Path]) -> dict[str, Any]:
    """Check whether remote .tzf.gz on GitHub differs in size from the local copy (HEAD only)."""
    remote_name = f"{model_file}.gz"
    local_bytes = 0
    for base in models_dirs:
        cand = base / remote_name
        if cand.is_file():
            try:
                local_bytes = cand.stat().st_size
            except OSError:
                local_bytes = 0
            break

    url = f"https://raw.githubusercontent.com/dkaraush/tinyasr/main/models/{remote_name}"
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "SpeakDrop/1.3"})
        with urllib.request.urlopen(req, timeout=12) as resp:
            remote_bytes = int(resp.headers.get("Content-Length") or 0)
        if remote_bytes > 0 and local_bytes > 0 and remote_bytes != local_bytes:
            return {
                "model": model_file,
                "status": "update_available",
                "remote_mb": round(remote_bytes / (1024 * 1024), 1),
            }
        return {"model": model_file, "status": "latest", "remote_mb": round(remote_bytes / (1024 * 1024), 1)}
    except Exception as exc:
        return {"model": model_file, "status": "error", "error": str(exc)}


class ModelCatalogSync(QObject):
    """Fetches the latest TinyASR model list from GitHub in the background."""

    catalog_updated = Signal(int)  # total remote models discovered
    catalog_failed = Signal(str)

    def __init__(self, cache_file: Path = CATALOG_CACHE_FILE, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._cache_file = cache_file
        self._busy = False
        self._lock = threading.Lock()

    def refresh(self) -> bool:
        with self._lock:
            if self._busy:
                return False
            self._busy = True
        threading.Thread(target=self._worker, daemon=True).start()
        return True

    def _worker(self) -> None:
        try:
            req = urllib.request.Request(
                CATALOG_API,
                headers={
                    "User-Agent": "SpeakDrop/1.3",
                    "Accept": "application/vnd.github+json",
                },
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            if not isinstance(data, list):
                raise RuntimeError("Unexpected GitHub API response.")
            models = parse_github_models_payload(data)
            save_cached_catalog(models, self._cache_file)
            self.catalog_updated.emit(len(models))
        except Exception as exc:
            self.catalog_failed.emit(str(exc))
        finally:
            with self._lock:
                self._busy = False
