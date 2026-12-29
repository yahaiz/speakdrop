"""Optional on-device neural translation powered by TinyTranslate (Apache-2.0)."""

from __future__ import annotations

import os
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Signal

from app.config import MODELS_DIR, ROOT_DIR
from app.model_catalog import LANG_NAMES, LANG_NAMES_FA

RAW_TT_BASE = "https://raw.githubusercontent.com/dkaraush/tinytranslate/main/models"
CORE_FILE = "core.ttpack.gz"
CHUNK_SIZE = 128 * 1024

# Curated primary languages displayed first (all 82 TinyTranslate languages work via code lookup).
FEATURED_TRANSLATE_LANGS: list[str] = [
    "fa", "en", "ar", "ru", "de", "tr", "fr", "es",
    "uk", "zh", "ja", "ko", "it", "pt", "nl", "pl",
    "hi", "ur", "uz", "az", "ku", "he", "sv", "no",
]


def _models_bases() -> tuple[Path, ...]:
    return (MODELS_DIR, ROOT_DIR / "models")


def lang_pack_files(code: str) -> tuple[str, str, str]:
    c = str(code or "").strip().lower()
    return (f"{c}.ttpack.gz", f"{c}_in.ttpack.gz", f"{c}_out.ttpack.gz")


def _file_exists(filename: str) -> bool:
    return any((base / filename).is_file() for base in _models_bases())


def _file_size(filename: str) -> int:
    for base in _models_bases():
        p = base / filename
        if p.is_file():
            try:
                return int(p.stat().st_size)
            except OSError:
                return 0
    return 0


def is_core_installed() -> bool:
    return _file_exists(CORE_FILE)


def is_lang_installed(code: str) -> bool:
    return all(_file_exists(fn) for fn in lang_pack_files(code))


def is_pair_ready(src: str, tgt: str) -> bool:
    return is_core_installed() and is_lang_installed(src) and is_lang_installed(tgt)


def format_translate_lang(code: str, ui_lang: str = "en") -> str:
    c = str(code or "").strip().lower()
    table = LANG_NAMES_FA if ui_lang == "fa" else LANG_NAMES
    return table.get(c, LANG_NAMES.get(c, c.upper()))


def get_translate_languages(ui_lang: str = "en") -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for code in FEATURED_TRANSLATE_LANGS:
        installed = is_lang_installed(code)
        bytes_local = sum(_file_size(fn) for fn in lang_pack_files(code)) if installed else 0
        out.append(
            {
                "code": code,
                "name": format_translate_lang(code, ui_lang),
                "installed": installed,
                "size_mb": round(bytes_local / (1024 * 1024), 1) if bytes_local > 0 else 10.0,
            }
        )
    return out


def get_core_size_mb() -> float:
    sz = _file_size(CORE_FILE)
    return round(sz / (1024 * 1024), 1) if sz > 0 else 24.0


def delete_lang_pack(code: str) -> bool:
    removed = False
    for fn in lang_pack_files(code):
        for base in _models_bases():
            p = base / fn
            if p.is_file():
                try:
                    p.unlink()
                    removed = True
                except OSError:
                    pass
    return removed


def delete_core_pack() -> bool:
    removed = False
    for base in _models_bases():
        p = base / CORE_FILE
        if p.is_file():
            try:
                p.unlink()
                removed = True
            except OSError:
                pass
    return removed


class TranslateDownloader(QObject):
    """Downloads TinyTranslate core + per-language modular packs atomically with cancellation."""

    progress = Signal(str, int, int)  # key ("core" or lang code), bytes_done, bytes_total
    finished = Signal(str)  # key
    cancelled = Signal(str)  # key
    failed = Signal(str, str)  # key, error

    def __init__(self, models_dir: Path = MODELS_DIR, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._models_dir = models_dir
        self._active: dict[str, threading.Event] = {}
        self._lock = threading.Lock()

    def cancel(self, key: str) -> bool:
        with self._lock:
            ev = self._active.get(key)
            if ev is None:
                return False
            ev.set()
            return True

    def download_core(self) -> bool:
        return self._start("core", [CORE_FILE])

    def download_lang(self, code: str) -> bool:
        c = str(code or "").strip().lower()
        if not c or not c.isalpha():
            self.failed.emit(c, "Invalid language code.")
            return False
        files = [f for f in lang_pack_files(c) if not _file_exists(f)]
        if not files:
            self.finished.emit(c)
            return True
        return self._start(c, files)

    def download_pair(self, src: str, tgt: str) -> bool:
        """Download core (if missing) and both source + target packs in one clean queue."""
        key = f"pair:{src}->{tgt}"
        files: list[str] = []
        if not is_core_installed():
            files.append(CORE_FILE)
        for code in (src, tgt):
            for fn in lang_pack_files(code):
                if fn not in files and not _file_exists(fn):
                    files.append(fn)
        if not files:
            self.finished.emit(key)
            return True
        return self._start(key, files)

    def _start(self, key: str, filenames: list[str]) -> bool:
        cancel_ev = threading.Event()
        with self._lock:
            if key in self._active:
                return False
            self._active[key] = cancel_ev
        threading.Thread(target=self._worker, args=(key, filenames, cancel_ev), daemon=True).start()
        return True

    def _worker(self, key: str, filenames: list[str], cancel_ev: threading.Event) -> None:
        self._models_dir.mkdir(parents=True, exist_ok=True)
        current_part: Path | None = None
        try:
            # Estimate total bytes via HEAD (best-effort) so progress bar is smooth across multiple files.
            sizes: dict[str, int] = {}
            for fn in filenames:
                if cancel_ev.is_set():
                    raise InterruptedError("cancelled")
                try:
                    req = urllib.request.Request(
                        f"{RAW_TT_BASE}/{fn}", method="HEAD", headers={"User-Agent": "SpeakDrop/1.3"}
                    )
                    with urllib.request.urlopen(req, timeout=12) as resp:
                        sizes[fn] = int(resp.headers.get("Content-Length") or 0)
                except Exception:
                    sizes[fn] = 0
            total_all = sum(sizes.values())
            done_all = 0
            last_emit = 0.0

            for fn in filenames:
                dest = self._models_dir / fn
                current_part = self._models_dir / f"{fn}.part"
                req = urllib.request.Request(
                    f"{RAW_TT_BASE}/{fn}", headers={"User-Agent": "SpeakDrop/1.3"}
                )
                with urllib.request.urlopen(req, timeout=45) as resp:
                    if not sizes.get(fn):
                        cl = int(resp.headers.get("Content-Length") or 0)
                        if cl > 0:
                            total_all += cl
                    with open(current_part, "wb") as fh:
                        while True:
                            if cancel_ev.is_set():
                                raise InterruptedError("cancelled")
                            chunk = resp.read(CHUNK_SIZE)
                            if not chunk:
                                break
                            fh.write(chunk)
                            done_all += len(chunk)
                            now = time.monotonic()
                            if now - last_emit >= 0.14 or (total_all > 0 and done_all >= total_all):
                                self.progress.emit(key, done_all, total_all)
                                last_emit = now
                if cancel_ev.is_set():
                    raise InterruptedError("cancelled")
                os.replace(current_part, dest)
                current_part = None
            self.finished.emit(key)
        except InterruptedError:
            if current_part and current_part.exists():
                try:
                    current_part.unlink()
                except Exception:
                    pass
            self.cancelled.emit(key)
        except Exception as exc:
            if current_part and current_part.exists():
                try:
                    current_part.unlink()
                except Exception:
                    pass
            self.failed.emit(key, str(exc))
        finally:
            with self._lock:
                self._active.pop(key, None)
